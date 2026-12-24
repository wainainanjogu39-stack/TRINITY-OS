# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Continuous change monitoring with incident correlation, and triage of raw disk or memory images."""
import re, struct, threading, time
from .app import route
from . import util, vulns, shield, autosoc
from .util import HttpError, Store, notify, audit, DATA

store = Store("soc", {"seen": {}, "events": []})
INTERVAL = 60


def current():
    """{(source, path): hash} for baselined folders and startup entries, with each source's baseline."""
    out = []
    for path, base in vulns.fim.load()["paths"].items():
        try:
            out.append(("file:" + path, base["files"], vulns.snapshot(util.safe(path))))
        except (HttpError, OSError) as e:
            audit("soc.monitor.error", f"{path}: {e}", "sentinel")
    start = shield.db.load()["startup"]
    if start:
        out.append(("startup", start["files"], shield.startup_entries()))
    return out


def check():
    """One monitoring pass. Records each distinct change once."""
    new = []

    def f(s):
        for source, old, now in current():
            diff = {k: now.get(k, "removed") for k in old.keys() | now.keys() if old.get(k) != now.get(k)}
            prior = s["seen"].get(source, {})
            for k, v in diff.items():
                if prior.get(k) != v:
                    new.append({"t": util.now(), "source": "startup" if source == "startup" else "file",
                                "path": k, "change": "removed" if v == "removed" else "added" if k not in old else "changed"})
            s["seen"][source] = diff
        s["events"] = (s["events"] + new)[-1000:]
    store.update(f)
    if new:
        notify("Integrity changes detected", f"{len(new)} change(s); open CyberShield incidents", "warn", "sentinel")
        audit("soc.changes", f"{len(new)} changes", "sentinel")
        autosoc.respond(new)
    return new


def correlate(events, gap=600):
    """Events less than `gap` seconds apart form one incident. Severity is a triage rule, not a verdict."""
    groups = []
    for e in sorted(events, key=lambda e: e["t"]):
        if groups and e["t"] - groups[-1][-1]["t"] <= gap:
            groups[-1].append(e)
        else:
            groups.append([e])
    out = []
    for g in groups:
        startup = any(e["source"] == "startup" for e in g)
        sev = "High" if startup and len({e["source"] for e in g}) > 1 or len(g) >= 20 else "Medium" if startup else "Low"
        out.append({"start": g[0]["t"], "end": g[-1]["t"], "severity": sev, "count": len(g), "events": g[:50]})
    return out[::-1]


@route("GET", "/api/shield/incidents")
def incidents(r):
    check()
    return correlate(store.load()["events"])


def loop():
    while True:
        time.sleep(INTERVAL)
        try:
            check()
        except Exception as e:      # the monitor must survive any single failed pass
            audit("soc.monitor.error", str(e), "sentinel")


threading.Thread(target=loop, daemon=True).start()

MAGIC = {"jpeg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n", "pdf": b"%PDF-", "zip": b"PK\x03\x04",
         "elf": b"\x7fELF", "sqlite": b"SQLite format 3\x00"}
IOC = {"url": rb"https?://[\w.\-]{3,100}[\w./?=&%\-]{0,200}", "email": rb"[\w.+\-]{1,64}@[\w\-]{1,63}\.[a-z]{2,10}",
       "ipv4": rb"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])"}


def partitions(head):
    """Primary MBR entries. A type 0xee entry means GPT, which is reported but not expanded."""
    if len(head) < 512 or head[510:512] != b"\x55\xaa":
        return []
    out = []
    for i in range(4):
        kind = head[450 + 16 * i]
        start, size = struct.unpack_from("<II", head, 454 + 16 * i)
        if kind and size:
            out.append({"type": "GPT" if kind == 0xee else hex(kind), "start_sector": start, "sectors": size})
    return out


def triage(path, chunk=4 << 20, overlap=512, limit=2 << 30):
    found, iocs, pos, tail, parts = {k: set() for k in MAGIC}, {k: set() for k in IOC}, 0, b"", None
    with open(path, "rb") as f:
        while pos < limit and (block := f.read(chunk)):
            parts = partitions(block) if parts is None else parts
            data, base = tail + block, pos - len(tail)
            for name, magic in MAGIC.items():
                i = data.find(magic)
                while i >= 0 and len(found[name]) < 200:
                    found[name].add(base + i)
                    i = data.find(magic, i + 1)
            for name, rx in IOC.items():
                for m in re.finditer(rx, data):
                    if len(iocs[name]) < 200 and (m.end() < len(data) - 1 or f.peek(1) == b""):
                        iocs[name].add(m.group().decode("ascii", "replace"))
            pos += len(block)
            tail = data[-overlap:]
        truncated = bool(f.read(1))
    return {"bytes": pos, "truncated": truncated, "partitions": parts or [],
            "signatures": {k: sorted(v) for k, v in found.items() if v},
            "indicators": {k: sorted(v)[:200] for k, v in iocs.items() if v},
            "limitations": "Raw byte scan: no filesystem, deleted-file or process reconstruction"}


@route("POST", "/api/shield/case/analyze")
def analyze(r):
    cid = r.body.get("id")
    case = shield.db.load()["cases"].get(cid)
    item = next((e for e in (case or {}).get("evidence", []) if e["copy"] == r.body.get("copy")), None)
    if not item:
        raise HttpError(404, "No such evidence")
    path = DATA / "cases" / cid / item["copy"]
    if util.sha256_file(path) != item["sha256"]:
        raise HttpError(409, "Evidence copy no longer matches its recorded hash")
    out = triage(path)
    shield.db.update(lambda s: shield.custody(s["cases"][cid], "analyzed", source=item["source"], sha256=item["sha256"]))
    return out
