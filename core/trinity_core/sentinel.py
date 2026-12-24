# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY SENTINEL - signature + heuristic scanner, real-time monitor, quarantine,
ransomware guard, web guard, firewall rules and security center."""
import os, re, json, math, time, threading, secrets, shutil, hashlib, subprocess, stat
from pathlib import Path
from urllib.parse import urlparse
from .app import route
from . import util, sigs
from .util import safe, rel, HttpError, DATA, ROOT, Store, notify, audit

BUNDLED = Path(__file__).resolve().parent.parent.parent / "definitions"
QDIR = DATA / "quarantine"
state = Store("sentinel", {"history": [], "settings": {"realtime": True, "auto_quarantine": True,
                                                       "protected": ["Documents", "Pictures", "Desktop"],
                                                       "scan_removable": True},
                           "firewall": {"enabled": True, "default_in": "deny", "default_out": "allow", "rules": []}})
JOBS = {}
_defs = {"version": "none", "patterns": [], "hashes": {}, "verified": False}


def load_defs():
    for d in (DATA / "intel", BUNDLED):
        f, s = d / "intel.json", d / "intel.json.sig"
        if f.exists() and s.exists():
            raw = f.read_bytes()
            ok = sigs.verify(raw, s.read_text().strip())
            if not ok:
                audit("sentinel.defs", f"signature INVALID for {d}; ignored")
                continue
            j = json.loads(raw)
            _defs.update(version=j["version"], verified=True,
                         patterns=[{**p, "rx": re.compile(p["regex"].encode(), re.S | re.I)} for p in j["patterns"]],
                         hashes={h["sha256"]: h["name"] for h in j["hashes"]})
            return True
    return False


load_defs()


def entropy(b: bytes):
    if not b:
        return 0.0
    c = [0] * 256
    for x in b:
        c[x] += 1
    n = len(b)
    return -sum(v / n * math.log2(v / n) for v in c if v)


DOUBLE_EXT = re.compile(r"\.(pdf|docx?|xlsx?|jpg|png|txt|mp4)\.(exe|scr|bat|cmd|js|vbs|sh|com|jar)$", re.I)


def scan_file(p: Path):
    """Return list of findings for a file."""
    f = []
    try:
        st = p.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size > 200_000_000:
            return f
        with open(p, "rb") as fh:
            head = fh.read(2_000_000)
        h = util.sha256_file(p) if st.st_size < 50_000_000 else None
    except OSError:
        return f
    if h and h in _defs["hashes"]:
        f.append({"type": "signature", "name": _defs["hashes"][h], "severity": "high", "detail": "known malware hash"})
    for pat in _defs["patterns"]:
        if pat["rx"].search(head):
            f.append({"type": "signature", "name": pat["name"], "severity": pat["severity"], "detail": pat["id"]})
    # --- behavioural / heuristic rules ---
    if DOUBLE_EXT.search(p.name):
        f.append({"type": "heuristic", "name": "Deceptive double extension", "severity": "medium", "detail": p.name})
    is_exec = head[:4] == b"\x7fELF" or head[:2] == b"MZ"
    if is_exec and entropy(head[:200000]) > 7.4 and st.st_size > 20000:
        f.append({"type": "heuristic", "name": "Packed/encrypted executable", "severity": "medium",
                  "detail": f"entropy {entropy(head[:200000]):.2f}"})
    if is_exec and p.suffix.lower() in (".pdf", ".jpg", ".png", ".docx", ".txt", ".xlsx"):
        f.append({"type": "heuristic", "name": "Executable disguised as document", "severity": "high", "detail": p.suffix})
    return f


def _walk(paths):
    for b in paths:
        if b.is_file():
            yield b
            continue
        for dp, dn, fn in os.walk(b):
            dn[:] = [d for d in dn if d not in (".trinity", "node_modules", ".git")]
            for n in fn:
                yield Path(dp) / n


def quarantine(p: Path, findings):
    qid = secrets.token_hex(6)
    dst = QDIR / qid
    shutil.move(str(p), str(dst))
    dst.chmod(0o000)
    meta = {"id": qid, "orig": str(p), "name": p.name, "t": util.now(), "findings": findings,
            "sha256": None, "size": 0}
    (QDIR / (qid + ".json")).write_text(json.dumps(meta))
    audit("sentinel.quarantine", {"file": str(p), "findings": findings}, "sentinel")
    return meta


def _run_scan(job):
    paths = job["paths"]
    files = list(_walk(paths))
    job["total"] = len(files)
    for i, p in enumerate(files):
        if job.get("cancel"):
            break
        job["current"] = rel(p)
        fnd = scan_file(p)
        if fnd:
            threat = {"path": rel(p), "findings": fnd, "quarantined": False}
            if job["auto_quarantine"] and any(x["severity"] in ("high", "medium") for x in fnd):
                try:
                    threat["qid"] = quarantine(p, fnd)["id"]
                    threat["quarantined"] = True
                except OSError as e:
                    threat["error"] = str(e)
            job["threats"].append(threat)
        job["scanned"] = i + 1
    job["state"] = "cancelled" if job.get("cancel") else "done"
    job["ended"] = util.now()
    summary = {k: job[k] for k in ("id", "kind", "started", "ended", "scanned", "state")}
    summary["threats"] = job["threats"]
    state.update(lambda d: (d["history"].append(summary), d.__setitem__("history", d["history"][-50:])))
    if job["threats"]:
        notify("Sentinel: threats found", f"{len(job['threats'])} item(s) detected in {job['kind']} scan", "danger", "sentinel")
    audit("sentinel.scan", {"kind": job["kind"], "scanned": job["scanned"], "threats": len(job["threats"])}, "sentinel")


@route("POST", "/api/sentinel/scan")
def scan(r):
    kind = r.body.get("kind", "quick")
    if kind == "quick":
        paths = [ROOT / "Downloads", ROOT / "Desktop", ROOT / "Documents"]
    elif kind == "full":
        paths = [ROOT]
    elif kind == "removable":
        paths = [Path(m) for m in _removable_mounts()]
    else:
        paths = [safe(p) for p in r.body.get("paths", [])]
    paths = [p for p in paths if p.exists()]
    job = {"id": secrets.token_hex(5), "kind": kind, "paths": paths, "state": "running", "scanned": 0, "total": 0,
           "threats": [], "started": util.now(), "current": "",
           "auto_quarantine": r.body.get("quarantine", state.load()["settings"]["auto_quarantine"])}
    JOBS[job["id"]] = job
    threading.Thread(target=_run_scan, args=(job,), daemon=True).start()
    return {"id": job["id"]}


def _removable_mounts():
    out = []
    try:
        j = json.loads(subprocess.run(["lsblk", "-J", "-o", "NAME,RM,MOUNTPOINT"], capture_output=True, text=True, timeout=5).stdout)
        def walk(n):
            if n.get("rm") in (True, "1", 1) and n.get("mountpoint"):
                out.append(n["mountpoint"])
            for c in n.get("children", []):
                walk(c)
        for d in j["blockdevices"]:
            walk(d)
    except Exception:
        pass
    return out


@route("GET", "/api/sentinel/job")
def job_status(r):
    j = JOBS.get(r.q.get("id"))
    if not j:
        raise HttpError(404, "no such scan")
    return {k: v for k, v in j.items() if k != "paths"}


@route("POST", "/api/sentinel/cancel")
def cancel(r):
    if r.body.get("id") in JOBS:
        JOBS[r.body["id"]]["cancel"] = True
    return {"ok": True}


@route("GET", "/api/sentinel/quarantine")
def q_list(r):
    return sorted((json.loads(f.read_text()) for f in QDIR.glob("*.json")), key=lambda m: -m["t"])


@route("POST", "/api/sentinel/quarantine/restore")
def q_restore(r):
    qid = Path(r.body["id"]).name
    meta = json.loads((QDIR / f"{qid}.json").read_text())
    f = QDIR / qid
    f.chmod(0o600)
    dst = Path(meta["orig"]).with_name(Path(meta["orig"]).name + ".restored")
    shutil.move(str(f), str(dst))
    (QDIR / f"{qid}.json").unlink()
    audit("sentinel.restore", str(dst), "sentinel")
    return {"ok": True, "path": rel(dst)}


@route("POST", "/api/sentinel/quarantine/delete")
def q_delete(r):
    qid = Path(r.body["id"]).name
    f = QDIR / qid
    if f.exists():
        f.chmod(0o600)
        f.unlink()
    (QDIR / f"{qid}.json").unlink(missing_ok=True)
    return {"ok": True}


# ------------------------------- real-time protection ----------------------------------
_seen = {}
_primed = [False]


def realtime_loop():
    """On-access style monitor: polls watched folders for new/changed files and scans them."""
    while True:
        time.sleep(4)
        try:
            s = state.load()["settings"]
            if not s["realtime"]:
                continue
            for folder in ("Downloads", "Desktop", "Documents"):
                for p in _walk([ROOT / folder]):
                    try:
                        k = (p.stat().st_mtime, p.stat().st_size)
                    except OSError:
                        continue
                    if _seen.get(str(p)) == k:
                        continue
                    _seen[str(p)] = k
                    if not _primed[0]:
                        continue
                    fnd = scan_file(p)
                    if fnd:
                        if s["auto_quarantine"] and any(x["severity"] in ("high", "medium") for x in fnd):
                            quarantine(p, fnd)
                            notify("Sentinel blocked a threat", f"{p.name}: {fnd[0]['name']} - moved to quarantine", "danger", "sentinel")
                        else:
                            notify("Sentinel warning", f"{p.name}: {fnd[0]['name']}", "warn", "sentinel")
            _primed[0] = True
            ransomware_check()
        except Exception as e:                    # monitor must never die
            audit("sentinel.error", repr(e), "sentinel")


# ------------------------------------ ransomware guard ------------------------------------
_baseline = {}


def _sample_entropy(p):
    try:
        with open(p, "rb") as f:
            return entropy(f.read(8192))
    except OSError:
        return 0


def ransomware_check(force_report=False):
    prot = [ROOT / x for x in state.load()["settings"]["protected"]]
    changed, hits = 0, []
    cur = {}
    for p in _walk([x for x in prot if x.exists()]):
        try:
            st = p.stat()
        except OSError:
            continue
        cur[str(p)] = (st.st_mtime, st.st_size)
        b = _baseline.get(str(p))
        if b and b[0] != st.st_mtime:
            e0, e1 = b[2], _sample_entropy(p)
            if e1 > 7.6 and e0 < 6.5 and p.suffix.lower() not in (".zip", ".png", ".jpg", ".jpeg", ".mp4", ".mp3", ".gz", ".pdf", ".docx", ".xlsx", ".webp", ".tenc"):
                hits.append(rel(p))
    for k, v in cur.items():
        b = _baseline.get(k)
        e = b[2] if b and b[0] == v[0] else _sample_entropy(k)
        _baseline[k] = (v[0], v[1], e)
    if len(hits) >= 5:
        notify("RANSOMWARE ALERT", f"{len(hits)} protected files were rewritten with encrypted-looking data. Take a restore point: System Time Machine can recover them.",
               "danger", "sentinel")
        audit("sentinel.ransomware", hits[:20], "sentinel")
    return hits


@route("GET", "/api/sentinel/ransomware")
def rw(r):
    return {"protected": state.load()["settings"]["protected"], "suspicious": ransomware_check(), "tracked_files": len(_baseline)}


# ------------------------------------- web guard ------------------------------------------
BAD_TLD = {"zip", "mov", "tk", "gq", "ml", "cf", "ga", "top", "xyz", "click", "country"}
BRANDS = ["paypal", "google", "microsoft", "apple", "amazon", "facebook", "netflix", "bank", "trinity", "mpesa", "safaricom"]


def url_check(url):
    u = urlparse(url if "://" in url else "https://" + url)
    host = (u.hostname or "").lower()
    reasons, score = [], 0
    if u.scheme == "http":
        reasons.append("Connection is not encrypted (HTTP)"); score += 1
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host):
        reasons.append("Site uses a raw IP address"); score += 2
    if host.startswith("xn--") or ".xn--" in host:
        reasons.append("Internationalised look-alike domain (punycode)"); score += 2
    if host.split(".")[-1] in BAD_TLD:
        reasons.append("Top-level domain frequently abused"); score += 1
    if host.count(".") >= 4:
        reasons.append("Unusually many sub-domains"); score += 1
    if "@" in (u.netloc or ""):
        reasons.append("Credentials in URL (spoofing trick)"); score += 3
    for b in BRANDS:
        reg = ".".join(host.split(".")[-2:])
        if b in host and not reg.startswith(b + ".") and reg != b + ".com":
            reasons.append(f"Impersonates brand '{b}'"); score += 3
            break
    if re.search(r"\.(exe|scr|msi|apk|bat|cmd|jar)$", u.path, re.I):
        reasons.append("Direct download of a program"); score += 2
    blocked = [d for d in state.load().get("blocklist", []) if host == d or host.endswith("." + d)]
    if blocked:
        reasons.append("On Sentinel blocklist"); score += 5
    verdict = "dangerous" if score >= 3 else ("suspicious" if score >= 1 else "safe")
    return {"url": url, "host": host, "verdict": verdict, "score": score, "reasons": reasons}


@route("GET", "/api/sentinel/url")
def api_url(r):
    return url_check(r.q.get("url", ""))


# ---------------------------------------- firewall ----------------------------------------
@route("GET", "/api/sentinel/firewall")
def fw_get(r):
    return state.load()["firewall"]


@route("POST", "/api/sentinel/firewall")
def fw_set(r):
    def f(d):
        fw = d["firewall"]
        for k in ("enabled", "default_in", "default_out"):
            if k in r.body:
                fw[k] = r.body[k]
        if r.body.get("add"):
            a = r.body["add"]
            fw["rules"].append({"id": secrets.token_hex(3), "action": a.get("action", "deny") if a.get("action") in ("allow", "deny") else "deny",
                                "direction": a.get("direction", "in") if a.get("direction") in ("in", "out") else "in",
                                "proto": a.get("proto", "tcp") if a.get("proto") in ("tcp", "udp") else "tcp",
                                "port": int(a.get("port", 0)), "label": str(a.get("label", ""))[:60]})
        if r.body.get("remove"):
            fw["rules"] = [x for x in fw["rules"] if x["id"] != r.body["remove"]]
        return fw
    fw = state.update(f)
    return {**fw, "applied": apply_firewall(fw)}


def firewall_script(fw):
    """Generate an nftables ruleset from the TRINITY firewall model."""
    pol = lambda d: "drop" if d == "deny" else "accept"
    lines = ["flush table inet trinity", "table inet trinity {", " chain input {", f"  type filter hook input priority 0; policy {pol(fw['default_in'])};",
             "  ct state established,related accept", "  iif lo accept", "  ip protocol icmp accept"]
    for x in fw["rules"]:
        if x["direction"] == "in":
            lines.append(f"  {x['proto']} dport {x['port']} {pol(x['action'])}")
    lines += [" }", " chain output {", f"  type filter hook output priority 0; policy {pol(fw['default_out'])};"]
    for x in fw["rules"]:
        if x["direction"] == "out":
            lines.append(f"  {x['proto']} dport {x['port']} {pol(x['action'])}")
    lines += [" }", "}"]
    return "\n".join(lines)


def apply_firewall(fw):
    if not fw["enabled"]:
        return "disabled"
    if os.geteuid() != 0 or not shutil.which("nft"):
        return "saved (applies on the system service: needs root + nftables)"
    script = "add table inet trinity\n" + firewall_script(fw)
    pr = subprocess.run(["nft", "-f", "-"], input=script, capture_output=True, text=True)
    return "applied" if pr.returncode == 0 else "error: " + pr.stderr[:200]


@route("GET", "/api/sentinel/firewall/script")
def fw_script(r):
    return {"script": firewall_script(state.load()["firewall"])}


# ----------------------------- settings / intelligence / center ----------------------------
@route("GET", "/api/sentinel/status")
def status(r):
    s = state.load()
    hist = s["history"]
    qn = len(list(QDIR.glob("*.json")))
    checks = [
        {"name": "Real-time protection", "ok": s["settings"]["realtime"]},
        {"name": "Threat definitions signed & verified", "ok": _defs["verified"], "detail": _defs["version"]},
        {"name": "Firewall", "ok": s["firewall"]["enabled"]},
        {"name": "Ransomware guard", "ok": bool(s["settings"]["protected"])},
        {"name": "Recent scan (7 days)", "ok": bool(hist) and util.now() - hist[-1]["ended"] < 7 * 86400},
        {"name": "Quarantine empty", "ok": qn == 0, "detail": f"{qn} item(s)"},
    ]
    ok = sum(c["ok"] for c in checks)
    return {"score": round(100 * ok / len(checks)), "checks": checks, "settings": s["settings"], "history": hist[-10:][::-1],
            "definitions": {"version": _defs["version"], "signatures": len(_defs["patterns"]) + len(_defs["hashes"]), "verified": _defs["verified"]},
            "quarantined": qn}


@route("POST", "/api/sentinel/settings")
def set_settings(r):
    def f(d):
        for k, v in r.body.items():
            if k in d["settings"]:
                d["settings"][k] = v
    state.update(f)
    return {"ok": True}


@route("POST", "/api/sentinel/definitions/update")
def defs_update(r):
    """Import a signed definitions bundle ({data: <json str>, sig: <b64>}). Unsigned bundles are rejected."""
    data, sig = r.body.get("data", ""), r.body.get("sig", "")
    if not sigs.verify(data.encode(), sig):
        raise HttpError(400, "Signature verification failed - bundle rejected")
    d = DATA / "intel"
    d.mkdir(exist_ok=True)
    (d / "intel.json").write_text(data)
    (d / "intel.json.sig").write_text(sig)
    load_defs()
    audit("sentinel.defs", f"updated to {_defs['version']}", "sentinel")
    return {"ok": True, "version": _defs["version"]}


@route("POST", "/api/sentinel/blocklist")
def blocklist(r):
    d = r.body.get("domain", "").lower().strip()
    if d:
        state.update(lambda s: s.setdefault("blocklist", []).append(d))
    return {"ok": True, "blocklist": state.load().get("blocklist", [])}


@route("GET", "/api/sentinel/report")
def report(r):
    return {"generated": util.now(), "status": status(r), "audit": util.audit_tail(100, "sentinel")}


def start_realtime():
    threading.Thread(target=realtime_loop, daemon=True).start()


start_realtime()
