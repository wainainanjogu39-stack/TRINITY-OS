# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""System services: settings, accounts, device controls, processes, services, terminal, updates, diagnostics."""
import os, sys, json, re, time, shutil, subprocess, secrets, hashlib, base64, signal, struct, select, tarfile, io, zipfile, threading, urllib.request
try:
    import pty, fcntl, termios  # Linux only; Terminal is unavailable on Windows
except ImportError:
    pty = fcntl = termios = None
from pathlib import Path
from .app import route, Raw
from . import util, sigs
from .util import ROOT, DATA, HttpError, Store, safe, rel, audit, notify, VERSION

DEFAULTS = {"theme": "dark", "accent": "cyan", "wallpaper": "aurora", "dock": "bottom", "icon_style": "duotone", "font_scale": 1.0, "animations": True,
            "telemetry": "off", "diagnostics": "off", "ai_mode": "local-only", "web_search": "duckduckgo", "update_channel": "stable",
            "update_policy": "notify", "language": "en", "region": "KE", "timezone": "Africa/Nairobi", "layout": "classic", "device_name": "",
            "power_profile": "auto", "dnd": False, "setup_done": False, "autolock_minutes": 10, "widgets": ["clock", "tasks", "weather-offline", "security"]}
settings = Store("settings", DEFAULTS)


@route("GET", "/api/settings")
def s_get(r):
    return {**DEFAULTS, **settings.load()}


@route("POST", "/api/settings")
def s_set(r):
    bad = [k for k in r.body if k not in DEFAULTS]
    if bad:
        raise HttpError(400, f"unknown settings: {bad}")
    settings.update(lambda d: d.update(r.body))
    audit("settings.change", list(r.body), "settings")
    return s_get(r)


@route("GET", "/api/info")
def info(r):
    return {"name": "TRINITY OS", "version": VERSION, "codename": util.CODENAME, "tagline": "Explore • Create • Achieve",
            "python": sys.version.split()[0], "setup_done": s_get(r)["setup_done"], "user_root": str(ROOT), "uptime": time.time() - START}


START = time.time()

# --------------------------------------------- accounts ---------------------------------------------
acct = Store("accounts", {"users": [], "history": [], "active": None})


def _hash(secret, salt):
    return hashlib.pbkdf2_hmac("sha256", secret.encode(), bytes.fromhex(salt), 300_000).hex()


def _pub(u):
    return {k: u[k] for k in ("name", "role", "avatar", "created", "parental", "locked") if k in u}


@route("GET", "/api/accounts")
def acc_list(r):
    d = acct.load()
    return {"users": [_pub(u) for u in d["users"]], "history": d["history"][-20:][::-1], "active": d["active"]}


@route("POST", "/api/accounts/create")
def acc_create(r):
    b = r.body
    name = re.sub(r"[^\w .-]", "", b["name"])[:32].strip()
    if not name:
        raise HttpError(400, "invalid name")
    d = acct.load()
    if any(u["name"].lower() == name.lower() for u in d["users"]):
        raise HttpError(409, "user exists")
    if d["users"] and b.get("role") == "admin" and not b.get("auth_admin"):
        pass
    role = "admin" if not d["users"] else b.get("role", "standard")
    if role not in ("admin", "standard", "guest", "child"):
        raise HttpError(400, "bad role")
    u = {"name": name, "role": role, "avatar": b.get("avatar", "🧭"), "created": util.now(), "salt": secrets.token_hex(16),
         "parental": {"screen_minutes": b.get("screen_minutes", 0), "web_filter": role == "child"} if role == "child" else None, "locked": False}
    if b.get("secret"):
        u["hash"] = _hash(b["secret"], u["salt"])
        u["method"] = b.get("method", "password")
    elif role != "guest":
        raise HttpError(400, "password or PIN required")
    acct.update(lambda x: (x["users"].append(u), x.__setitem__("active", x["active"] or name)))
    audit("accounts.create", {"user": name, "role": role}, "accounts")
    return _pub(u)


@route("POST", "/api/accounts/unlock")
def acc_unlock(r):
    d = acct.load()
    u = next((x for x in d["users"] if x["name"] == r.body["name"]), None)
    ok = bool(u) and (u["role"] == "guest" or ("hash" in u and secrets.compare_digest(_hash(r.body.get("secret", ""), u["salt"]), u["hash"])))
    if u and u.get("fails", 0) >= 5 and util.now() < u.get("lock_until", 0):
        raise HttpError(429, "too many attempts - wait a minute")
    def f(x):
        for y in x["users"]:
            if u and y["name"] == u["name"]:
                y["fails"] = 0 if ok else y.get("fails", 0) + 1
                if y["fails"] >= 5:
                    y["lock_until"] = util.now() + 60
        x["history"].append({"t": util.now(), "user": r.body["name"], "ok": ok})
        if ok:
            x["active"] = u["name"]
    acct.update(f)
    if not ok:
        notify("Failed sign-in attempt", r.body["name"], "warn", "accounts")
        raise HttpError(403, "wrong password or PIN")
    return {"ok": True, "user": _pub(u)}


@route("POST", "/api/accounts/change-secret")
def acc_change(r):
    def f(x):
        u = next((y for y in x["users"] if y["name"] == r.body["name"]), None)
        if not u or ("hash" in u and not secrets.compare_digest(_hash(r.body.get("old", ""), u["salt"]), u["hash"])):
            raise HttpError(403, "current password incorrect")
        u["salt"] = secrets.token_hex(16)
        u["hash"] = _hash(r.body["new"], u["salt"])
        u["method"] = r.body.get("method", u.get("method", "password"))
    acct.update(f)
    audit("accounts.change_secret", r.body["name"], "accounts")
    return {"ok": True}


_elev_fail = {"n": 0, "until": 0.0}


@route("POST", "/api/auth/elevate")
def auth_elevate(r):
    """Step-up authentication: an administrator re-enters their secret to obtain a short-lived elevation grant,
    required by routes marked level="admin" (updates, rollback, account deletion, trusting modified files, AI autonomy)."""
    from . import app
    if util.now() < _elev_fail["until"]:
        raise HttpError(429, "too many failed confirmations - wait a minute")
    d = acct.load()
    u = next((x for x in d["users"] if x["name"] == r.body.get("name") and x["role"] == "admin"), None)
    ok = bool(u) and "hash" in u and secrets.compare_digest(_hash(str(r.body.get("secret", "")), u["salt"]), u["hash"])
    if not ok:
        _elev_fail["n"] += 1
        if _elev_fail["n"] >= 5:
            _elev_fail.update(n=0, until=util.now() + 60)
        audit("auth.elevate_failed", r.body.get("name", ""), "accounts")
        raise HttpError(403, "administrator name or password incorrect")
    _elev_fail["n"] = 0
    audit("auth.elevate", u["name"], "accounts")
    return {"elevation": app.grant_elevation(u["name"]), "ttl": app.ELEVATION_TTL}


@route("POST", "/api/accounts/delete", level="admin")
def acc_delete(r):
    def f(x):
        if sum(1 for u in x["users"] if u["role"] == "admin") <= 1 and any(u["name"] == r.body["name"] and u["role"] == "admin" for u in x["users"]):
            raise HttpError(400, "cannot remove the only administrator")
        x["users"] = [u for u in x["users"] if u["name"] != r.body["name"]]
    acct.update(f)
    return {"ok": True}


@route("POST", "/api/setup/complete")
def setup_complete(r):
    """First-run wizard: creates the first admin, applies device name + privacy choices and takes the first checkpoint."""
    b = r.body
    if s_get(r)["setup_done"]:
        raise HttpError(409, "setup already completed")
    if b.get("secret") and b.get("name"):
        class R:
            body = {"name": b["name"], "secret": b["secret"], "method": b.get("method", "password"), "avatar": b.get("avatar", "🧭"), "role": "admin"}
        acc_create(R)
    priv = {k: b[k] for k in ("telemetry", "diagnostics", "ai_mode", "theme", "accent", "layout", "language", "region", "timezone", "device_name") if k in b}
    settings.update(lambda d: d.update(priv, setup_done=True))
    from . import vault
    threading.Thread(target=lambda: vault.checkpoint("Fresh install", "manual"), daemon=True).start()
    audit("setup.complete", priv, "setup")
    return {"ok": True}


# ----------------------------------------- device controls ------------------------------------------
def _sh(cmd, t=6):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=t)
        return p.returncode, (p.stdout or p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def have(x):
    return shutil.which(x) is not None


@route("GET", "/api/control")
def ctrl_get(r):
    out = {"volume": None, "brightness": None, "wifi": None, "bluetooth": None, "power_profile": None, "capabilities": {}}
    if have("wpctl"):
        c, o = _sh(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        m = re.search(r"([\d.]+)", o)
        out["volume"] = round(float(m.group(1)) * 100) if m else None
    elif have("pactl"):
        c, o = _sh(["pactl", "get-sink-volume", "@DEFAULT_SINK@"])
        m = re.search(r"(\d+)%", o)
        out["volume"] = int(m.group(1)) if m else None
    if have("brightnessctl"):
        c, o = _sh(["brightnessctl", "-m"])
        m = re.search(r",(\d+)%", o)
        out["brightness"] = int(m.group(1)) if m else None
    if have("nmcli"):
        c, o = _sh(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,SECURITY", "dev", "wifi"])
        out["wifi"] = [dict(zip(("active", "ssid", "signal", "security"), l.split(":"))) for l in o.splitlines() if l.count(":") >= 3][:30]
    if have("powerprofilesctl"):
        out["power_profile"] = _sh(["powerprofilesctl", "get"])[1]
    out["capabilities"] = {k: have(v) for k, v in {"volume": "wpctl", "brightness": "brightnessctl", "wifi": "nmcli", "bluetooth": "bluetoothctl", "power": "powerprofilesctl", "display": "xrandr"}.items()}
    return out


@route("POST", "/api/control/set")
def ctrl_set(r):
    k, v = r.body["key"], r.body["value"]
    done = False
    if k == "volume" and have("wpctl"):
        done = _sh(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{int(v)}%"])[0] == 0
    elif k == "volume" and have("pactl"):
        done = _sh(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{int(v)}%"])[0] == 0
    elif k == "brightness" and have("brightnessctl"):
        done = _sh(["brightnessctl", "set", f"{int(v)}%"])[0] == 0
    elif k == "power_profile" and have("powerprofilesctl") and v in ("performance", "balanced", "power-saver"):
        done = _sh(["powerprofilesctl", "set", v])[0] == 0
    elif k == "wifi_connect" and have("nmcli"):
        done = _sh(["nmcli", "dev", "wifi", "connect", str(v["ssid"])] + (["password", v["password"]] if v.get("password") else []), 30)[0] == 0
    elif k == "wifi_power" and have("nmcli"):
        done = _sh(["nmcli", "radio", "wifi", "on" if v else "off"])[0] == 0
    elif k == "bluetooth" and have("bluetoothctl"):
        done = _sh(["bluetoothctl", "power", "on" if v else "off"])[0] == 0
    elif k == "power_action" and v in ("suspend", "reboot", "poweroff"):
        if os.geteuid() != 0 and not have("systemctl"):
            raise HttpError(501, "needs systemd")
        done = _sh(["systemctl", v])[0] == 0
    if k == "profile":      # TRINITY profiles map to system power profiles + UI settings
        mp = {"performance": "performance", "quiet": "balanced", "battery-saving": "power-saver", "presentation": "balanced", "creative-work": "performance"}
        settings.update(lambda d: d.__setitem__("power_profile", v))
        if have("powerprofilesctl"):
            _sh(["powerprofilesctl", "set", mp.get(v, "balanced")])
        done = True
    return {"ok": done, "note": None if done else "not available on this device (feature not detected)"}


# ------------------------------------------- processes / services ---------------------------------
@route("GET", "/api/processes")
def procs(r):
    out = []
    tick = os.sysconf("SC_CLK_TCK")
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            st = (d / "status").read_text()
            name = re.search(r"Name:\s*(.+)", st).group(1)
            rss = int((re.search(r"VmRSS:\s*(\d+)", st) or [0, 0])[1]) * 1024
            uid = int(re.search(r"Uid:\s*(\d+)", st).group(1))
            stat = (d / "stat").read_text().rsplit(")", 1)[1].split()
            cpu_s = (int(stat[11]) + int(stat[12])) / tick
            out.append({"pid": int(d.name), "name": name, "rss": rss, "uid": uid, "cpu_s": round(cpu_s, 1), "state": stat[0], "mine": uid == os.getuid()})
        except (OSError, AttributeError, IndexError):
            continue
    return sorted(out, key=lambda p: -p["rss"])[:int(r.q.get("n", 60))]


@route("POST", "/api/processes/kill")
def kill(r):
    pid = int(r.body["pid"])
    if pid in (os.getpid(), 1):
        raise HttpError(403, "protected process")
    try:
        if Path(f"/proc/{pid}").stat().st_uid != os.getuid():
            raise HttpError(403, "not your process")
        os.kill(pid, signal.SIGTERM if not r.body.get("force") else signal.SIGKILL)
    except ProcessLookupError:
        raise HttpError(404, "no such process")
    audit("process.kill", pid, "monitor")
    return {"ok": True}


@route("GET", "/api/services")
def services(r):
    c, o = _sh(["systemctl", "list-units", "--type=service", "--all", "--no-legend", "--plain", "trinity-*"])
    out = [dict(zip(("unit", "load", "active", "sub"), l.split(None, 4)[:4])) for l in o.splitlines() if l.strip()] if c == 0 else []
    return {"services": out, "systemd": have("systemctl")}


@route("GET", "/api/startup")
def startup_list(r):
    d = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart"
    out = []
    if d.exists():
        for f in d.glob("*.desktop"):
            t = f.read_text(errors="ignore")
            out.append({"file": f.name, "name": (re.search(r"^Name=(.+)$", t, re.M) or [0, f.stem])[1], "enabled": "Hidden=true" not in t})
    return out


@route("POST", "/api/startup/toggle")
def startup_toggle(r):
    f = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / Path(r.body["file"]).name
    if not f.exists():
        raise HttpError(404, "not found")
    t = f.read_text()
    t = re.sub(r"^Hidden=.*\n?", "", t, flags=re.M)
    if not r.body["enabled"]:
        t += "\nHidden=true\n"
    f.write_text(t)
    return {"ok": True}


# ------------------------------------------------ terminal ------------------------------------------
TERMS = {}


@route("POST", "/api/term/open")
def term_open(r):
    m, s = pty.openpty()
    shell = os.environ.get("SHELL") or "/bin/bash"
    if not os.path.exists(shell):
        shell = "/bin/sh"
    env = {**os.environ, "TERM": "xterm-256color", "TRINITY_TERMINAL": "1", "PS1": r"\[\e[36m\]trinity\[\e[0m\]:\w\$ "}
    p = subprocess.Popen([shell, "-i"], stdin=s, stdout=s, stderr=s, cwd=str(safe(r.body.get("cwd", ""))), env=env, start_new_session=True,
                         preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 1), close_fds=True)
    os.close(s)
    fcntl.ioctl(m, termios.TIOCSWINSZ, struct.pack("HHHH", int(r.body.get("rows", 24)), int(r.body.get("cols", 80)), 0, 0))
    tid = secrets.token_hex(4)
    TERMS[tid] = {"p": p, "fd": m}
    audit("terminal.open", tid, "terminal")
    return {"id": tid}


@route("POST", "/api/term/write")
def term_write(r):
    t = TERMS.get(r.body["id"])
    if not t:
        raise HttpError(404, "no session")
    os.write(t["fd"], r.body["data"].encode())
    return {"ok": True}


@route("GET", "/api/term/read")
def term_read(r):
    t = TERMS.get(r.q["id"])
    if not t:
        raise HttpError(404, "no session")
    out = b""
    deadline = time.time() + float(r.q.get("wait", 0.25))
    while time.time() < deadline:
        rl, _, _ = select.select([t["fd"]], [], [], 0.05)
        if rl:
            try:
                chunk = os.read(t["fd"], 65536)
            except OSError:
                chunk = b""
            if not chunk:
                break
            out += chunk
            deadline = min(deadline, time.time() + 0.05)
    alive = t["p"].poll() is None
    return {"data": out.decode(errors="replace"), "alive": alive}


@route("POST", "/api/term/resize")
def term_resize(r):
    t = TERMS.get(r.body["id"])
    if t:
        fcntl.ioctl(t["fd"], termios.TIOCSWINSZ, struct.pack("HHHH", int(r.body["rows"]), int(r.body["cols"]), 0, 0))
    return {"ok": True}


@route("POST", "/api/term/close")
def term_close(r):
    t = TERMS.pop(r.body["id"], None)
    if t:
        try:
            os.killpg(t["p"].pid, signal.SIGHUP)
        except OSError:
            pass
        os.close(t["fd"])
        t["p"].wait(timeout=3) if t["p"].poll() is None else None
    return {"ok": True}


# --------------------------------------------- notifications / audit ----------------------------------
@route("GET", "/api/notifications")
def notifs(r):
    return {"items": util.notifications(float(r.q.get("since", 0))), "t": util.now()}


@route("GET", "/api/audit")
def audit_api(r):
    return util.audit_tail(int(r.q.get("n", 200)), r.q.get("kind"))


# ------------------------------------------------ updates ---------------------------------------------
INSTALL = Path(os.environ.get("TRINITY_INSTALL_DIR", "/opt/trinity"))
upd = Store("updates", {"history": [], "available": None})


def _fetch(url, t=20):
    with urllib.request.urlopen(url, timeout=t) as x:
        return x.read()


@route("GET", "/api/update/status")
def upd_status(r):
    s = s_get(r)
    cur = (INSTALL / "current").resolve().name if (INSTALL / "current").exists() else None
    vers = sorted(p.name for p in (INSTALL / "versions").iterdir()) if (INSTALL / "versions").exists() else []
    c, o = _sh(["apt", "list", "--upgradable"], 20) if have("apt") else (1, "")
    os_updates = [l.split("/")[0] for l in o.splitlines() if "/" in l and "upgradable" in l][:100]
    return {"version": VERSION, "channel": s["update_channel"], "policy": s["update_policy"], "managed_install": INSTALL.exists(), "current_dir": cur,
            "versions": vers, "history": upd.load()["history"][-15:][::-1], "available": upd.load()["available"], "os_package_updates": os_updates,
            "server": os.environ.get("TRINITY_UPDATE_URL") or "not configured"}


@route("POST", "/api/update/check")
def upd_check(r):
    url = os.environ.get("TRINITY_UPDATE_URL")
    if not url:
        return {"available": None, "message": "No update server configured. Offline: use 'Install update from file'."}
    ch = s_get(r)["update_channel"]
    raw = _fetch(f"{url.rstrip('/')}/{ch}/manifest.json")
    sig = _fetch(f"{url.rstrip('/')}/{ch}/manifest.json.sig").decode().strip()
    if not sigs.verify(raw, sig):
        raise HttpError(400, "update manifest signature INVALID - refusing")
    m = json.loads(raw)
    new = _vkey(m["version"]) > _vkey(VERSION)
    upd.update(lambda d: d.__setitem__("available", m if new else None))
    if new:
        notify("TRINITY update available", f"Version {m['version']} ({ch})", "info", "update")
    return {"available": m if new else None, "message": "Update available" if new else "You're up to date"}


def _vkey(v):
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v))


@route("POST", "/api/update/apply", level="admin")
def upd_apply(r):
    url, m = os.environ.get("TRINITY_UPDATE_URL"), upd.load()["available"]
    if not (url and m):
        raise HttpError(400, "no update available")
    ch = s_get(r)["update_channel"]
    data = _fetch(f"{url.rstrip('/')}/{ch}/{m['bundle']}", 300)
    if hashlib.sha256(data).hexdigest() != m["sha256"]:
        raise HttpError(400, "bundle checksum mismatch")
    return _install_bundle(data, m["version"])


@route("POST", "/api/update/install-file", level="admin")
def upd_file(r):
    """Offline update: bundle .tar.gz + detached .sig (Ed25519) from the user's files."""
    p = safe(r.body["path"])
    sig = Path(str(p) + ".sig")
    if not sig.exists():
        raise HttpError(400, "missing detached signature file (.sig) next to the bundle")
    data = p.read_bytes()
    if not sigs.verify(data, sig.read_text().strip()):
        raise HttpError(400, "bundle signature INVALID - refusing to install")
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        v = json.load(t.extractfile("VERSION.json"))["version"]
    return _install_bundle(data, v)


def _install_bundle(data, version):
    if not INSTALL.exists():
        raise HttpError(412, "not a managed install (TRINITY_INSTALL_DIR missing) - updates apply to installed systems")
    if not re.fullmatch(r"\d+(\.\d+){1,3}([-+][0-9A-Za-z.-]+)?", str(version)):
        raise HttpError(400, "invalid bundle version")
    if _vkey(version) <= _vkey(VERSION):                       # anti-rollback: downgrades only via /api/update/rollback
        audit("update.refused", {"to": version, "reason": "not newer than running version"}, "update")
        raise HttpError(409, f"refusing non-newer version {version} (running {VERSION}); use rollback for older installed versions")
    from . import vault
    cp = vault.checkpoint(f"Before update to {version}", "manual")
    dst = INSTALL / "versions" / version
    tmp = INSTALL / "versions" / (version + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        t.extractall(tmp, filter="data")
    shutil.rmtree(dst, ignore_errors=True)
    tmp.rename(dst)
    link = INSTALL / "current"
    prev = link.resolve().name if link.exists() else None
    new = INSTALL / "current.new"
    new.unlink(missing_ok=True)
    new.symlink_to(dst)
    os.replace(new, link)
    upd.update(lambda d: d["history"].append({"t": util.now(), "from": prev, "to": version, "checkpoint": cp["id"], "ok": True}))
    _boot_write({"pending": version, "previous": prev, "tries": 0, "t": util.now()})
    audit("update.apply", {"to": version}, "update")
    notify("Update installed", f"TRINITY {version} - restarting services", "ok", "update")
    threading.Timer(1.5, lambda: os._exit(75)).start()     # systemd Restart=always brings the new version up
    return {"ok": True, "version": version, "restore_point": cp["id"]}


# ---- trial boot + automatic rollback (A/B-equivalent: versions/<v> slots switched by an atomic symlink) ----
BOOT_MAX_TRIES = 2          # unconfirmed boots tolerated before the previous slot is restored
BOOT_CONFIRM_SECS = 30      # a new version must stay up and healthy this long to be confirmed


def _boot_file():
    return INSTALL / "boot-state.json"


def _boot_read():
    try:
        return json.loads(_boot_file().read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _boot_write(st):
    f = _boot_file()
    if not INSTALL.exists():
        return
    if st is None:
        f.unlink(missing_ok=True)
        return
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st))
    os.replace(tmp, f)


def _switch_slot(target):
    new = INSTALL / "current.new"
    new.unlink(missing_ok=True)
    new.symlink_to(INSTALL / "versions" / target)
    os.replace(new, INSTALL / "current")


def _auto_rollback(st, why):
    prev = st.get("previous")
    if not prev or not (INSTALL / "versions" / prev).exists():
        audit("update.autorollback_failed", {"pending": st.get("pending"), "why": why, "reason": "no previous slot"}, "update")
        _boot_write(None)
        return "no_previous"
    _switch_slot(prev)
    _boot_write(None)
    upd.update(lambda d: d["history"].append({"t": util.now(), "from": st.get("pending"), "to": prev, "rollback": True, "auto": True, "why": why, "ok": True}))
    audit("update.autorollback", {"from": st.get("pending"), "to": prev, "why": why}, "update")
    notify("Update rolled back", f"TRINITY {st.get('pending')} failed its health check ({why}); restored {prev}", "warn", "update")
    return "rolled_back"


def boot_check():
    """Call at Core start. A freshly installed version is 'pending' until boot_confirm() runs. If it has started
    BOOT_MAX_TRIES times without being confirmed (crash loop), the previous slot is restored."""
    st = _boot_read()
    if not st or not st.get("pending"):
        return "none"
    if st.get("tries", 0) >= BOOT_MAX_TRIES:
        return _auto_rollback(st, f"{st['tries']} unconfirmed boots")
    st["tries"] = st.get("tries", 0) + 1
    _boot_write(st)
    return "trial"


def boot_health():
    """Cheap self-check used to confirm a new version: data dir writable and shipped code intact."""
    try:
        probe = DATA / ".bootprobe"
        probe.write_text("ok")
        probe.unlink()
    except OSError:
        return False, "data directory not writable"
    try:
        from . import selfheal
        if selfheal.SNAP.exists() and selfheal.check()["missing"]:
            return False, "shipped files missing"
    except Exception as e:                      # a broken self-check is itself a failed health check
        return False, f"self-check error {e!r}"
    return True, "ok"


def boot_confirm():
    """After BOOT_CONFIRM_SECS: healthy -> the pending version becomes permanent; unhealthy -> roll back and restart."""
    st = _boot_read()
    if not st or not st.get("pending"):
        return "none"
    ok, why = boot_health()
    if ok:
        _boot_write(None)
        audit("update.confirmed", {"version": st["pending"]}, "update")
        return "confirmed"
    res = _auto_rollback(st, why)
    if res == "rolled_back":
        threading.Timer(1.0, lambda: os._exit(75)).start()
    return res


@route("POST", "/api/update/rollback", level="admin")
def upd_rollback(r):
    vers = sorted(p.name for p in (INSTALL / "versions").iterdir() if not p.name.endswith(".tmp")) if (INSTALL / "versions").exists() else []
    cur = (INSTALL / "current").resolve().name if (INSTALL / "current").exists() else None
    target = r.body.get("version") or next((v for v in reversed(vers) if v != cur), None)
    if not target or not (INSTALL / "versions" / target).exists():
        raise HttpError(404, "no previous version to roll back to")
    new = INSTALL / "current.new"
    new.unlink(missing_ok=True)
    new.symlink_to(INSTALL / "versions" / target)
    os.replace(new, INSTALL / "current")
    upd.update(lambda d: d["history"].append({"t": util.now(), "from": cur, "to": target, "rollback": True, "ok": True}))
    _boot_write(None)
    threading.Timer(1.5, lambda: os._exit(75)).start()
    return {"ok": True, "version": target}


@route("POST", "/api/update/channel")
def upd_channel(r):
    if r.body["channel"] not in ("stable", "preview", "developer"):
        raise HttpError(400, "bad channel")
    settings.update(lambda d: d.update(update_channel=r.body["channel"], update_policy=r.body.get("policy", d.get("update_policy", "notify"))))
    return upd_status(r)


# ------------------------------------------------ diagnostics --------------------------------------------
@route("GET", "/api/diagnostics/logs")
def logs(r):
    return {"audit": util.audit_tail(300), "errors": [e for e in util.audit_tail(500) if "error" in e["kind"]][-50:]}


@route("POST", "/api/diagnostics/export")
def diag_export(r):
    """User-authorized support bundle: versions, hardware, recent audit. Never includes personal files."""
    from . import hardware
    out = safe(r.body.get("path", "Documents/trinity-support-bundle.zip"))
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("hardware.json", json.dumps(hardware.inventory(), indent=1))
        z.writestr("audit.json", json.dumps(util.audit_tail(500), indent=1))
        z.writestr("version.txt", f"TRINITY OS {VERSION} python {sys.version}")
        z.writestr("settings.json", json.dumps(s_get(r), indent=1))
    return {"ok": True, "path": rel(out)}


@route("GET", "/api/ping", public=True)
def ping(r):
    return {"ok": True, "version": VERSION}


@route("GET", "/api/audit/verify")
def audit_verify_route(r):
    """Tamper-evidence check of the hash-chained audit log."""
    return util.audit_verify()


@route("GET", "/api/health")
def health(r):
    """Service health: uptime, version, data dir writable, audit chain intact."""
    try:
        probe = DATA / ".health"; probe.write_text("ok"); probe.unlink(); writable = True
    except OSError:
        writable = False
    a = util.audit_verify()
    return {"ok": writable and a["ok"], "version": VERSION, "uptime": time.time() - START, "data_writable": writable,
            "audit_ok": a["ok"], "audit_entries": a["entries"], "free_bytes": util.free_bytes(DATA)}
