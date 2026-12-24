# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Offline vulnerability matching (OSV records) and file integrity monitoring."""
import json, os, platform, re, shutil, subprocess
from importlib import metadata
from .app import route
from . import util
from .util import safe, rel, HttpError, Store, audit, sha256_file

feed = Store("vuln_feed", {"imported": None, "source": "", "advisories": []})
fim = Store("fim", {"paths": {}})


def os_ecosystem():
    try:
        kv = dict(l.strip().split("=", 1) for l in open("/etc/os-release") if "=" in l)
        return kv.get("ID", "").strip('"'), kv.get("VERSION_ID", "").strip('"')
    except OSError:
        return "", ""


def inventory():
    """[(ecosystem, name, version)] for dpkg packages (by source name) and Python distributions."""
    out = []
    if shutil.which("dpkg-query"):
        r = subprocess.run(["dpkg-query", "-W", "-f=${db:Status-Abbrev}\t${source:Package}\t${source:Version}\n"],
                           capture_output=True, text=True, timeout=60)
        out += {("dpkg", p[1], p[2]) for p in (l.split("\t") for l in r.stdout.splitlines()) if p[0].startswith("ii")}
    for d in metadata.distributions():
        if d.metadata["Name"]:
            out.append(("pypi", re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower(), d.version))
    return out


def less(kind, a, b):
    """True/False, or None when the versions cannot be compared reliably."""
    if kind == "dpkg":
        return subprocess.run(["dpkg", "--compare-versions", a, "lt", b]).returncode == 0
    if not all(re.fullmatch(r"\d+(\.\d+)*", v) for v in (a, b)):
        return None
    x, y = ([int(n) for n in v.split(".")] for v in (a, b))
    size = max(len(x), len(y))
    return x + [0] * (size - len(x)) < y + [0] * (size - len(y))


def affected(kind, ver, entry):
    """'match', 'possible' (not enough evidence) or None. Returns (state, fixed_version)."""
    if ver in entry.get("versions", []):
        return "match", ""
    unsure = False
    for rng in entry.get("ranges", []):
        if rng.get("type") == "GIT":
            continue
        inside, fixed = False, ""
        for ev in rng.get("events", []):
            if "introduced" in ev:
                below = False if ev["introduced"] == "0" else less(kind, ver, ev["introduced"])
                unsure |= below is None
                inside = inside or below is False
            elif "fixed" in ev or "last_affected" in ev:
                end = ev.get("fixed") or ev["last_affected"]
                past = less(kind, ver, end) if "fixed" in ev else less(kind, end, ver)
                if past is None:
                    unsure, inside = True, False
                elif inside and (past is (False if "fixed" in ev else True)):
                    inside = False
                elif inside:
                    fixed = ev.get("fixed", "")
                    return "match", fixed
        if inside:
            return "match", fixed
    return ("possible", "") if unsure else (None, "")


def match(advisories, packages, distro, release):
    have = {}
    for kind, name, ver in packages:
        have.setdefault((kind, name), []).append(ver)
    out = []
    for adv in advisories:
        if adv.get("withdrawn"):
            continue
        for e in adv.get("affected", []):
            pkg = e.get("package", {})
            eco, _, rel_ = pkg.get("ecosystem", "").partition(":")
            kind = "pypi" if eco == "PyPI" else "dpkg" if eco.lower() == distro else None
            if not kind:
                continue
            name = pkg.get("name", "")
            if kind == "pypi":
                name = re.sub(r"[-_.]+", "-", name).lower()
            for ver in have.get((kind, name), []):
                state, fixed = affected(kind, ver, e)
                if not state:
                    continue
                # A distro advisory for an unknown or different release is not evidence for this one.
                if kind == "dpkg" and release not in rel_.split(":"):
                    state = "possible"
                sev = (adv.get("database_specific") or {}).get("severity") or "Unrated"
                out.append({"id": adv.get("id"), "asset": f"{name} {ver}", "title": adv.get("summary", "")[:200],
                            "severity": str(sev).title(), "confidence": "high" if state == "match" else "low",
                            "status": "affected version" if state == "match" else "possible match",
                            "evidence": f"installed {kind} package {name} {ver}", "published": adv.get("published", ""),
                            "remediation": f"Update to {fixed} or later" if fixed else "Check the advisory for a fix"})
    return sorted(out, key=lambda f: (f["confidence"] != "high", f["asset"]))


@route("POST", "/api/vulns/feed", level="admin")
def import_feed(r):
    """Import a file holding a JSON array of OSV records. Unsigned: trust rests on the administrator."""
    p = safe(r.body.get("path", ""))
    try:
        data = json.loads(p.read_text())
        assert isinstance(data, list) and data and all(isinstance(a, dict) and a.get("id") and a.get("affected") for a in data)
    except (OSError, ValueError, AssertionError):
        raise HttpError(400, "Expected a JSON array of OSV advisories; the previous feed was kept")
    feed.save({"imported": util.now(), "source": p.name, "advisories": data})
    audit("vulns.feed", f"imported {len(data)} advisories from {p.name}", "sentinel")
    return {"ok": True, "count": len(data)}


@route("GET", "/api/vulns/scan")
def scan(r):
    f = feed.load()
    if not f["imported"]:
        return {"state": "no-feed", "findings": []}
    pk = inventory()
    return {"state": "stale" if util.now() - f["imported"] > 7 * 86400 else "ok", "source": f["source"],
            "imported": f["imported"], "advisories": len(f["advisories"]), "packages": len(pk),
            "generated": util.now(), "findings": match(f["advisories"], pk, *os_ecosystem()),
            "limitations": "Covers dpkg and Python packages against the imported feed only. No findings does not mean safe."}


def snapshot(root):
    files = [root] if root.is_file() else (p for p in root.rglob("*") if p.is_file() and not p.is_symlink())
    out = {}
    for p in files:
        if len(out) >= 5000:
            raise HttpError(400, "Too many files to monitor; choose a smaller folder")
        try:
            out[rel(p)] = sha256_file(p)
        except OSError:
            out[rel(p)] = "unreadable"
    return out


@route("POST", "/api/vulns/integrity/baseline", level="admin")
def baseline(r):
    p = safe(r.body.get("path", ""))
    if not p.exists():
        raise HttpError(404, "No such file or folder")
    snap = snapshot(p)
    fim.update(lambda s: s["paths"].update({str(p): {"t": util.now(), "files": snap}}))
    audit("integrity.baseline", f"{rel(p)}: {len(snap)} files", "sentinel")
    return {"ok": True, "files": len(snap)}


@route("GET", "/api/vulns/integrity")
def integrity(r):
    out = []
    for path, base in fim.load()["paths"].items():
        now, old = snapshot(safe(path)), base["files"]
        out.append({"path": rel(safe(path)), "baseline": base["t"], "added": sorted(now.keys() - old.keys()),
                    "removed": sorted(old.keys() - now.keys()),
                    "changed": sorted(k for k in now.keys() & old.keys() if now[k] != old[k])})
    return out
