# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""CyberShield: scoped port audit, hardening audit, startup monitor, forensic cases, SBOM and reports."""
import html, ipaddress, json, os, re, secrets, shutil, socket, stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .app import route
from . import util, vulns
from .util import safe, rel, HttpError, Store, audit, sha256_file, DATA, ROOT

db = Store("shield", {"scope": None, "startup": None, "cases": {}, "findings": []})
LAN = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")]


def finding(title, asset, evidence, severity, remediation, confidence="high"):
    return {"title": title, "asset": asset, "evidence": evidence, "severity": severity,
            "confidence": confidence, "remediation": remediation, "t": util.now()}


def keep(kind, items):
    db.update(lambda s: s.update(findings=[f for f in s["findings"] if f["kind"] != kind]
                                 + [dict(f, kind=kind) for f in items]))


# ---- authorization scope and port audit ----
@route("POST", "/api/shield/scope", level="admin")
def set_scope(r):
    try:
        net = ipaddress.ip_network(str(r.body.get("network", "")).strip())
        hours = min(max(float(r.body.get("hours", 8)), 0.1), 72)
    except ValueError:
        raise HttpError(400, "Give a network such as 192.168.1.0/24")
    if net.version != 4 or net.prefixlen < 24 or not any(net.subnet_of(n) for n in LAN):
        raise HttpError(400, "Scope must be a private or loopback IPv4 network, /24 or smaller")
    owner = str(r.body.get("authorization", "")).strip()[:200]
    if not owner:
        raise HttpError(400, "State who authorized this assessment")
    scope = {"network": str(net), "authorization": owner, "expires": util.now() + hours * 3600}
    db.update(lambda s: s.update(scope=scope))
    audit("shield.scope", f"{net} authorized by {owner}", "sentinel")
    return scope


def in_scope(target):
    sc = db.load()["scope"]
    if not sc or util.now() > sc["expires"]:
        raise HttpError(403, "No active authorization scope")
    try:
        if ipaddress.ip_address(target) in ipaddress.ip_network(sc["network"]):
            return sc
    except ValueError:
        pass
    raise HttpError(403, "Target is outside the authorized scope")


RISKY = {21: "FTP", 23: "Telnet", 445: "SMB", 3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL", 5900: "VNC", 6379: "Redis"}
PORTS = sorted({22, 25, 53, 80, 110, 139, 143, 443, 8080, 8443, *RISKY})


@route("POST", "/api/shield/portscan", level="admin")
def portscan(r):
    target = str(r.body.get("target", "")).strip()
    sc = in_scope(target)

    def probe(port):
        with socket.socket() as s:
            s.settimeout(0.7)
            if s.connect_ex((target, port)):
                return None
            try:
                banner = s.recv(120).decode("ascii", "replace").strip()     # only what the service volunteers
            except OSError:
                banner = ""
            return port, "".join(c for c in banner if c.isprintable())

    with ThreadPoolExecutor(16) as pool:
        opened = [x for x in pool.map(probe, PORTS) if x]
    out = [finding(f"Open port {p}" + (f" ({RISKY[p]})" if p in RISKY else ""), f"{target}:{p}", "Service said: " + banner if banner else "TCP connect succeeded",
                   "Medium" if p in RISKY else "Informational", "Close or firewall the service if it is not needed")
           for p, banner in opened]
    keep("ports:" + target, out)
    audit("shield.portscan", f"{target}: {len(opened)} open (scope {sc['network']})", "sentinel")
    return {"target": target, "checked": len(PORTS), "findings": out}


# ---- host hardening (read only) ----
def read(p):
    try:
        return Path(p).read_text(errors="replace")
    except OSError:
        return None


@route("GET", "/api/shield/hardening")
def hardening(r):
    out, checked, skipped = [], [], []
    for name, path, ok, sev, fix in (
            ("Address space randomisation", "/proc/sys/kernel/randomize_va_space", "2", "Medium", "Set kernel.randomize_va_space=2"),
            ("TCP SYN cookies", "/proc/sys/net/ipv4/tcp_syncookies", "1", "Low", "Set net.ipv4.tcp_syncookies=1")):
        v = read(path)
        (skipped if v is None else checked).append(name)
        if v is not None and v.strip() != ok:
            out.append(finding(name + " is weak", path, "value " + v.strip(), sev, fix))
    ssh = read("/etc/ssh/sshd_config")
    (skipped if ssh is None else checked).append("SSH server settings")
    for key, sev in (("PermitRootLogin", "High"), ("PasswordAuthentication", "Low"), ("PermitEmptyPasswords", "High")):
        m = re.search(rf"(?im)^\s*{key}\s+(\S+)", ssh or "")
        if m and m[1].lower() == "yes":
            out.append(finding(f"SSH {key} is enabled", "/etc/ssh/sshd_config", m[0].strip(), sev, f"Set {key} no",
                               "medium"))
    pw = read("/etc/passwd")
    (skipped if pw is None else checked).append("Extra root accounts")
    for line in (pw or "").splitlines():
        f = line.split(":")
        if len(f) > 2 and f[2] == "0" and f[0] != "root":
            out.append(finding("Extra account with root privileges", f[0], "UID 0", "High", "Remove or renumber it"))
    checked.append("TRINITY data folder permissions")
    mode = stat.S_IMODE(os.stat(DATA).st_mode)
    if mode & 0o077:
        out.append(finding("TRINITY data folder is open to other users", str(DATA), oct(mode), "Medium", "chmod 700"))
    keep("hardening", out)
    return {"findings": out, "checked": checked, "skipped": skipped}


# ---- startup entries ----
def startup_entries():
    home = Path.home()
    out = {}
    for d in (home / ".config/autostart", home / ".config/systemd/user", Path("/etc/cron.d"), Path("/etc/systemd/system")):
        for p in (d.glob("*") if d.is_dir() else []):
            try:
                if p.is_file():
                    out[str(p)] = sha256_file(p)
            except OSError:
                out[str(p)] = "unreadable"
    return out


@route("POST", "/api/shield/startup/baseline", level="admin")
def startup_baseline(r):
    snap = startup_entries()
    db.update(lambda s: s.update(startup={"t": util.now(), "files": snap}))
    return {"ok": True, "files": len(snap)}


@route("GET", "/api/shield/startup")
def startup_check(r):
    base = db.load()["startup"]
    if not base:
        return {"baseline": None}
    now, old = startup_entries(), base["files"]
    return {"baseline": base["t"], "added": sorted(now.keys() - old.keys()), "removed": sorted(old.keys() - now.keys()),
            "changed": sorted(k for k in now.keys() & old.keys() if now[k] != old[k])}


# ---- forensic cases: originals are only read, work happens on copies ----
def custody(case, action, **info):
    case["custody"].append({"t": util.now(), "action": action, **info})


@route("POST", "/api/shield/case")
def new_case(r):
    name = str(r.body.get("name", "")).strip()[:100]
    if not name:
        raise HttpError(400, "Name the case")
    cid = secrets.token_hex(6)
    db.update(lambda s: s["cases"].update({cid: {"name": name, "evidence": [], "custody": []}}))
    audit("shield.case", f"opened {name}", "sentinel")
    return {"id": cid}


@route("POST", "/api/shield/case/evidence")
def add_evidence(r):
    src = safe(r.body.get("path", ""))
    cid, collector = r.body.get("id"), str(r.body.get("collector", "")).strip()[:100]
    if not src.is_file() or cid not in db.load()["cases"] or not collector:
        raise HttpError(400, "Need an existing case, a file and the collector's name")
    folder = DATA / "cases" / cid
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    copy = folder / (secrets.token_hex(4) + "-" + src.name)
    digest = sha256_file(src)
    shutil.copyfile(src, copy)
    if sha256_file(copy) != digest:
        copy.unlink()
        raise HttpError(409, "File changed while being collected; try again")
    copy.chmod(0o400)
    item = {"source": rel(src), "copy": copy.name, "sha256": digest, "size": copy.stat().st_size}

    def f(s):
        s["cases"][cid]["evidence"].append(item)
        custody(s["cases"][cid], "collected", collector=collector, source=item["source"], sha256=digest)
    db.update(f)
    audit("shield.evidence", f"{item['source']} {digest}", "sentinel")
    return item


@route("GET", "/api/shield/cases")
def cases(r):
    out = db.load()["cases"]
    for cid, c in out.items():
        for e in c["evidence"]:
            p = DATA / "cases" / cid / e["copy"]
            e["intact"] = p.is_file() and sha256_file(p) == e["sha256"]
    return out


# ---- reports and SBOM ----
def export(name, text):
    d = ROOT / "Documents"
    d.mkdir(exist_ok=True)
    p = safe(str(d / name))
    p.write_text(text)
    return {"path": rel(p)}


@route("GET", "/api/shield/findings")
def findings(r):
    order = ["Critical", "High", "Medium", "Low", "Informational"]
    return sorted(db.load()["findings"], key=lambda f: order.index(f["severity"]))


@route("POST", "/api/shield/report")
def report(r):
    items, sc = findings(r), db.load()["scope"]
    cols = ["severity", "title", "asset", "evidence", "confidence", "remediation"]
    rows = "".join("<tr>" + "".join(f"<td>{html.escape(str(f[c]))}</td>" for c in cols) + "</tr>" for f in items)
    head = "".join(f"<th>{c.title()}</th>" for c in cols)
    note = "Covers only the checks run. Package vulnerability results are listed in the app and are not included."
    return export(f"security-report-{int(util.now())}.html",
                  f"<!doctype html><meta charset=utf-8><title>Security report</title><h1>TRINITY security report</h1>"
                  f"<p>Version {html.escape(util.VERSION)}. Scope: {html.escape(json.dumps(sc))}</p><p>{note}</p>"
                  f"<table border=1><tr>{head}</tr>{rows}</table>")


@route("POST", "/api/shield/sbom")
def sbom(r):
    comps = [{"type": "library", "name": n, "version": v, "purl": f"pkg:{'deb' if k == 'dpkg' else 'pypi'}/{n}@{v}"}
             for k, n, v in sorted(vulns.inventory())]
    return export("sbom.cdx.json", json.dumps({"bomFormat": "CycloneDX", "specVersion": "1.5", "components": comps}, indent=1))
