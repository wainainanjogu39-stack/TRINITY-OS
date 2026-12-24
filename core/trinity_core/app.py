# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY Core HTTP service: authenticated local API + static desktop host."""
import json, re, secrets, mimetypes, sys, os, threading, argparse, time, signal
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, unquote
from . import util
from .util import HttpError, DATA, ASSETS

ROUTES = []


class Raw:
    def __init__(self, data, ctype="application/octet-stream", headers=None, code=200):
        self.data, self.ctype, self.headers, self.code = data, ctype, headers or {}, code


class Req:
    def __init__(self, h, q, body, params, raw):
        self.h, self.q, self.body, self.params, self.raw = h, q, body, params, raw
        self.headers = h.headers


def route(method, pattern, public=False, level="session"):
    """level: "session" = any authenticated session; "admin" = additionally needs a fresh elevation grant
    (POST /api/auth/elevate with an administrator's password/PIN, valid ELEVATION_TTL seconds)."""
    assert level in ("session", "admin")
    rx = re.compile("^" + re.sub(r"<(\w+)>", r"(?P<\1>[^/]+)", pattern) + "$")

    def deco(fn):
        ROUTES.append((method, rx, fn, public, level))
        return fn
    return deco


ELEVATION_TTL = 300
_elevations = {}                      # grant token -> (admin user, expiry)
_elev_lock = threading.Lock()


def grant_elevation(user):
    tok = secrets.token_urlsafe(24)
    with _elev_lock:
        for k in [k for k, v in _elevations.items() if v[1] < time.time()]:
            del _elevations[k]
        _elevations[tok] = (user, time.time() + ELEVATION_TTL)
    return tok


def require_elevation(headers):
    """Raise 403 unless the request carries a live elevation grant. Returns the admin user name."""
    tok = headers.get("X-Trinity-Elevation") or ""
    with _elev_lock:
        v = _elevations.get(tok)
    if not tok or not v or v[1] < time.time():
        raise HttpError(403, "administrator confirmation required (POST /api/auth/elevate)")
    return v[0]


def token():
    p = DATA / "session.token"
    if not p.exists():
        p.write_text(secrets.token_urlsafe(32))
        p.chmod(0o600)
    return p.read_text().strip()


TOKEN = token()


def boot_id():
    try:
        return open("/proc/sys/kernel/random/boot_id").read().strip()
    except OSError:
        return ""                       # no boot id (e.g. Windows): renew on every start


def renew_token():
    """New session token after each reboot. A Core restart within one boot keeps it, so the open desktop stays signed in."""
    global TOKEN
    mark, current = DATA / "session.boot", boot_id()
    if current and mark.exists() and mark.read_text() == current:
        return
    p = DATA / "session.token"
    TOKEN = secrets.token_urlsafe(32)
    p.write_text(TOKEN)
    p.chmod(0o600)
    mark.write_text(current)
ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
LAN = False


class Handler(BaseHTTPRequestHandler):
    server_version = "TrinityCore/" + util.VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _authed(self):
        c = self.headers.get("Cookie", "")
        m = re.search(r"trinity_session=([\w\-]+)", c)
        t = (m.group(1) if m else None) or self.headers.get("X-Trinity-Token")
        return bool(t) and secrets.compare_digest(t, TOKEN)

    def _send(self, code, data, ctype, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj).encode(), "application/json", {"Cache-Control": "no-store"})

    def handle_any(self):
        u = urlparse(self.path)
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if not LAN and host not in ALLOWED_HOSTS:            # DNS-rebinding guard
            return self._json(403, {"error": "bad host"})
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        path = unquote(u.path)
        # login bootstrap: /?t=TOKEN sets the session cookie
        if path in ("/", "/index.html") and q.get("t") and secrets.compare_digest(q["t"], TOKEN):
            return self._send(302, b"", "text/plain", {
                "Location": "/", "Set-Cookie": f"trinity_session={TOKEN}; Path=/; HttpOnly; SameSite=Strict"})
        for method, rx, fn, public, level in ROUTES:
            if method != self.command:
                continue
            m = rx.match(path)
            if not m:
                continue
            if not public and not self._authed():
                return self._json(401, {"error": "unauthorized"})
            raw = b""
            body = {}
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                raw = self.rfile.read(n)
                if "json" in (self.headers.get("Content-Type") or ""):
                    try:
                        body = json.loads(raw or b"{}")
                    except json.JSONDecodeError:
                        return self._json(400, {"error": "bad json"})
            if self.command == "POST" and not public and "json" not in (self.headers.get("Content-Type") or "") \
                    and not path.startswith("/api/files/upload"):
                return self._json(415, {"error": "json required"})
            try:
                from . import gov
                gov.enforce(path, body)
                if level == "admin":
                    try:
                        require_elevation(self.headers)
                    except HttpError:
                        util.audit("auth.elevation_required", f"{self.command} {path}")
                        raise
                r = fn(Req(self, q, body, m.groupdict(), raw))
            except HttpError as e:
                return self._json(e.code, {"error": e.msg})
            except Exception as e:                           # never crash the service
                util.audit("core.error", f"{path}: {e!r}")
                return self._json(500, {"error": f"{type(e).__name__}: {e}"})
            if isinstance(r, Raw):
                return self._send(r.code, r.data, r.ctype, r.headers)
            return self._json(200, r if r is not None else {"ok": True})
        if self.command in ("GET", "HEAD"):
            return self._static(path)
        self._json(404, {"error": "not found"})

    def _static(self, path):
        if not self._authed() and path not in ("/login.html",):
            if path in ("/", "/index.html"):
                return self._send(401, LOGIN_HTML.encode(), "text/html")
            return self._json(401, {"error": "unauthorized"})
        rel_ = "index.html" if path == "/" else path.lstrip("/")
        f = (ASSETS / rel_).resolve()
        if ASSETS.resolve() not in f.parents or not f.is_file():
            return self._json(404, {"error": "not found"})
        ct = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        self._send(200, f.read_bytes(), ct, {"Cache-Control": "no-cache"})

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = handle_any


LOGIN_HTML = """<!doctype html><meta charset=utf-8><title>TRINITY OS</title>
<body style="font:16px system-ui;background:#0a1628;color:#e8f4ff;display:grid;place-items:center;height:100vh;margin:0">
<div style="text-align:center"><h1 style="letter-spacing:.3em">TRINITY OS</h1>
<p>Session required. Start the desktop with <code>trinity desktop</code> or open the link printed by <code>trinity url</code>.</p></div>"""


def load_services():
    from . import (hardware, files, sentinel, vault, trust, knowledge, automation,  # noqa: F401
                   workspace, system, pim, experiment, selfheal, gov, publish, aimanager, privatespace, fleet, vulns, shield, assess, posture, respond, soc, autosoc, simple, hwcheck)


def serve(host="127.0.0.1", port=7777):
    global LAN
    LAN = host not in ("127.0.0.1", "localhost", "::1")
    load_services()
    from . import selfheal, system
    selfheal.startup()
    if system.boot_check() == "rolled_back":         # failed update: previous version restored, restart into it
        util.audit("update.autorollback.restart", "restarting into previous version")
        os._exit(75)
    confirm = threading.Timer(system.BOOT_CONFIRM_SECS, system.boot_confirm)
    confirm.daemon = True                   # must not keep Core alive after a shutdown request
    confirm.start()
    from . import automation
    automation.start_scheduler()
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    renew_token()                       # after the port is ours, so a second launch cannot change a running Core's token
    util.audit("core.start", f"TRINITY Core {util.VERSION} on {host}:{port}")
    signal.signal(signal.SIGTERM, lambda *a: threading.Thread(target=srv.shutdown).start())
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        util.audit("core.stop", "shutdown")


def main():
    ap = argparse.ArgumentParser("trinity-core")
    ap.add_argument("--host", default=os.environ.get("TRINITY_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("TRINITY_PORT", 7777)))
    a = ap.parse_args()
    print(f"TRINITY Core {util.VERSION} listening on http://{a.host}:{a.port}", flush=True)
    serve(a.host, a.port)


if __name__ == "__main__":
    main()
