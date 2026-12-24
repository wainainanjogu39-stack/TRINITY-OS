# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Scoped discovery, web/API checks and an offline password audit."""
import hashlib, http.client, ipaddress, socket, ssl, threading
from concurrent.futures import ThreadPoolExecutor
from .app import route
from .util import HttpError, audit
from .shield import db, finding, keep, in_scope


STOP = threading.Event()


@route("POST", "/api/shield/cancel")
def cancel(r):
    STOP.set()
    return {"ok": True}


@route("POST", "/api/shield/discover", level="admin")
def discover(r):
    sc = db.load()["scope"]
    if not sc:
        raise HttpError(403, "No active authorization scope")
    hosts = [str(h) for h in ipaddress.ip_network(sc["network"]).hosts()] or [sc["network"].split("/")[0]]
    in_scope(hosts[0])

    STOP.clear()

    def alive(ip):
        if STOP.is_set():
            return None
        for port in (22, 80, 443, 445):
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex((ip, port)) in (0, 111):     # open, or refused (Linux): something answered
                    return ip

    with ThreadPoolExecutor(64) as pool:
        found = [ip for ip in pool.map(alive, hosts) if ip]
    audit("shield.discover", f"{sc['network']}: {len(found)} responded", "sentinel")
    return {"cancelled": STOP.is_set(), "hosts": found, "limitations": "TCP probes of 4 ports; silent or filtered hosts are missed"}


def fetch(ip, port, tls, path):
    """One GET, no redirects followed, so a response can never move us out of scope."""
    if tls:
        conn = http.client.HTTPSConnection(ip, port, timeout=5, context=ssl._create_unverified_context())
    else:
        conn = http.client.HTTPConnection(ip, port, timeout=5)
    try:
        conn.request("GET", path)
        res = conn.getresponse()
        return res.status, {k.lower(): v for k, v in res.getheaders()}
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise HttpError(502, f"Request failed: {e}")
    finally:
        conn.close()


@route("POST", "/api/shield/webcheck", level="admin")
def webcheck(r):
    target, path = str(r.body.get("target", "")).strip(), str(r.body.get("path", "/")) or "/"
    in_scope(target)
    tls, api = bool(r.body.get("tls")), bool(r.body.get("api"))
    try:
        port = int(r.body.get("port") or (443 if tls else 80))
        assert 0 < port < 65536 and path.startswith("/")
    except (ValueError, AssertionError):
        raise HttpError(400, "Give a valid port and a path starting with /")
    status, head = fetch(target, port, tls, path)
    asset = f"{'https' if tls else 'http'}://{target}:{port}{path}"
    out = []

    def add(title, evidence, sev, fix, conf="high"):
        out.append(finding(title, asset, evidence, sev, fix, conf))

    if not tls:
        add("Served without TLS", "plain HTTP answered", "Medium", "Serve over HTTPS")
    if api and 200 <= status < 300:
        add("Endpoint answered without credentials", f"HTTP {status}", "Medium",
            "Require authentication unless this endpoint is meant to be public", "low")
    if not api:
        wanted = ["content-security-policy", "x-content-type-options"] + (["strict-transport-security"] if tls else [])
        for h in wanted:
            if h not in head:
                add(f"Missing {h} header", f"HTTP {status}", "Low", f"Send the {h} header")
    if head.get("access-control-allow-origin") == "*":
        add("Any origin may read responses (CORS *)", "Access-Control-Allow-Origin: *", "Low", "Restrict origins", "medium")
    if any(c.isdigit() for c in head.get("server", "")):
        add("Server version disclosed", head["server"], "Informational", "Hide the version")
    cookie = head.get("set-cookie", "").lower()
    if cookie and ("httponly" not in cookie or (tls and "secure" not in cookie)):
        add("Cookie lacks protective flags", "Set-Cookie header", "Low", "Set HttpOnly and Secure")
    keep("web:" + asset, out)
    audit("shield.webcheck", f"{asset}: {len(out)} findings", "sentinel")
    return {"status": status, "findings": out, "limitations": "One request, passive checks; TLS certificate not verified"}


COMMON = {"password", "123456", "12345678", "qwerty", "admin", "letmein", "welcome", "password1", "iloveyou", "abc123"}
ALGOS = {32: "md5", 40: "sha1", 64: "sha256"}


@route("POST", "/api/shield/passwords", level="admin")
def passwords(r):
    """Lines of `label:unsalted-hex-hash`. Recovered passwords are never returned or stored."""
    if not str(r.body.get("authorization", "")).strip():
        raise HttpError(400, "State who authorized auditing these hashes")
    words = COMMON | set(str(r.body.get("words", "")).split()[:10000])
    tables = {a: {hashlib.new(a, w.encode()).hexdigest() for w in words} for a in ALGOS.values()}
    weak, unsupported, total = [], [], 0
    for line in str(r.body.get("hashes", "")).splitlines()[:5000]:
        label, _, digest = line.strip().rpartition(":")
        algo = ALGOS.get(len(digest))
        if not algo:
            unsupported += [label or "unlabelled"] if line.strip() else []
            continue
        total += 1
        if digest.lower() in tables[algo]:
            weak.append(label or "unlabelled")
    keep("passwords", [finding("Guessable password", w, "hash matched a common or supplied word", "High",
                               "Change it and use a salted, slow hash") for w in weak])
    audit("shield.passwords", f"{total} hashes, {len(weak)} weak", "sentinel")
    return {"checked": total, "weak": weak, "unsupported": unsupported}
