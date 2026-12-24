# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Private Space: an encrypted store for sensitive files (envelope encryption).

A random 256-bit data key encrypts every file (Fernet = AES-128-CBC + HMAC-SHA256 from the `cryptography` library; no
home-made crypto). The data key is wrapped twice: by a key derived from the user's password (PBKDF2-SHA256, 300k) and by a
key derived from a one-time recovery key. So a password change or a recovery never re-encrypts the files, and nothing
readable is stored. File names live in an encrypted index. This protects files at rest inside TRINITY; it is NOT full-disk
encryption (that is an OS/installer feature, see docs/STATUS.md)."""
import base64, hashlib, json, secrets, threading
from . import util
from .app import route
from .util import DATA, HttpError, audit, now

DIR = DATA / "private"
DIR.mkdir(parents=True, exist_ok=True)
META = DIR / "meta.json"
MAX_FILE = 50 * 2 ** 20
MAX_FILES = 2000
_sessions = {}
_lock = threading.RLock()


def _kdf(secret, salt):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", secret.encode(), salt, 300_000)))


def _norm_rec(k):
    return str(k).replace("-", "").replace(" ", "").upper()


def _meta():
    try:
        return json.loads(META.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def _save_meta(m):
    tmp = META.with_suffix(".tmp")
    tmp.write_text(json.dumps(m))
    tmp.chmod(0o600)
    tmp.replace(META)


def _new_recovery():
    raw = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def _wrap(dkey, secret, norm=False):
    salt = secrets.token_bytes(16)
    return {"salt": base64.b64encode(salt).decode(), "blob": _kdf(_norm_rec(secret) if norm else secret, salt).encrypt(dkey).decode()}


def _unwrap(w, secret, norm=False):
    try:
        return _kdf(_norm_rec(secret) if norm else secret, base64.b64decode(w["salt"])).decrypt(w["blob"].encode())
    except Exception:
        raise HttpError(403, "wrong recovery key" if norm else "wrong password")


def create(password):
    from cryptography.fernet import Fernet
    if _meta():
        raise HttpError(409, "Private Space already exists")
    if len(password) < 10:
        raise HttpError(400, "password needs at least 10 characters")
    dkey = Fernet.generate_key()
    rec = _new_recovery()
    _save_meta({"v": 1, "pw": _wrap(dkey, password), "rec": _wrap(dkey, rec, True), "index": Fernet(dkey).encrypt(b"{}").decode()})
    audit("private.create", "", "private")
    return rec


def _open(dkey_or_none, tok):
    from cryptography.fernet import Fernet
    s = _sessions.get(tok)
    if not s or s[1] < now():
        _sessions.pop(tok, None)
        raise HttpError(401, "Private Space is locked")
    _sessions[tok] = (s[0], now() + 600)
    return Fernet(s[0])


def _new_session(dkey):
    tok = secrets.token_hex(12)
    _sessions[tok] = (dkey, now() + 600)
    return tok


_fails = {"n": 0, "until": 0.0}


def _throttle():
    if now() < _fails["until"]:
        raise HttpError(429, "too many failed attempts - wait a minute")


def _fail():
    _fails["n"] += 1
    if _fails["n"] >= 5:
        _fails.update(n=0, until=now() + 60)


def unlock(password):
    _throttle()
    m = _meta()
    if not m:
        raise HttpError(404, "Private Space has not been created")
    try:
        dkey = _unwrap(m["pw"], password)
    except HttpError:
        _fail()
        audit("private.unlock_failed", "", "private")
        raise
    _fails["n"] = 0
    return _new_session(dkey)


def _index(f, m):
    return json.loads(f.decrypt(m["index"].encode()))


def put(tok, name, data):
    with _lock:
        f, m = _open(None, tok), _meta()
        name = str(name).strip()[:120]
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            raise HttpError(400, "invalid file name")
        if len(data) > MAX_FILE:
            raise HttpError(413, "file too large for Private Space (50 MB)")
        idx = _index(f, m)
        if name not in idx and len(idx) >= MAX_FILES:
            raise HttpError(409, "Private Space is full")
        fid = idx.get(name, {}).get("id") or secrets.token_hex(12)
        (DIR / f"{fid}.bin").write_bytes(f.encrypt(data))
        idx[name] = {"id": fid, "size": len(data), "t": now()}
        m["index"] = f.encrypt(json.dumps(idx).encode()).decode()
        _save_meta(m)
        audit("private.put", {"size": len(data)}, "private")       # names are never written to the audit log


def listing(tok):
    f = _open(None, tok)
    return [{"name": k, "size": v["size"], "t": v["t"]} for k, v in sorted(_index(f, _meta()).items())]


def get(tok, name):
    f, m = _open(None, tok), _meta()
    e = _index(f, m).get(name)
    if not e:
        raise HttpError(404, "no such file")
    audit("private.get", "", "private")
    return f.decrypt((DIR / f"{e['id']}.bin").read_bytes())


def delete(tok, name):
    with _lock:
        f, m = _open(None, tok), _meta()
        idx = _index(f, m)
        e = idx.pop(name, None)
        if not e:
            raise HttpError(404, "no such file")
        (DIR / f"{e['id']}.bin").unlink(missing_ok=True)
        m["index"] = f.encrypt(json.dumps(idx).encode()).decode()
        _save_meta(m)
        audit("private.delete", "", "private")


def change_password(old, new):
    with _lock:
        m = _meta()
        if len(new) < 10:
            raise HttpError(400, "password needs at least 10 characters")
        dkey = _unwrap(m["pw"], old)
        m["pw"] = _wrap(dkey, new)
        _save_meta(m)
        _sessions.clear()
        audit("private.password_changed", "", "private")


def recover(recovery_key, new_password):
    """Forgotten password: recovery key + new password. Issues a NEW recovery key (the old one stops working)."""
    _throttle()
    with _lock:
        m = _meta()
        if not m:
            raise HttpError(404, "Private Space has not been created")
        if len(new_password) < 10:
            raise HttpError(400, "password needs at least 10 characters")
        try:
            dkey = _unwrap(m["rec"], recovery_key, True)
        except HttpError:
            _fail()
            audit("private.recovery_failed", "", "private")
            raise
        rec = _new_recovery()
        m["pw"], m["rec"] = _wrap(dkey, new_password), _wrap(dkey, rec, True)
        _save_meta(m)
        _sessions.clear()
        audit("private.recovered", "", "private")
        return rec


@route("GET", "/api/private/status")
def api_status(r):
    m = _meta()
    return {"created": bool(m), "unlocked_sessions": sum(1 for s in _sessions.values() if s[1] > now())}


@route("POST", "/api/private/create")
def api_create(r):
    return {"recovery_key": create(str(r.body.get("password", ""))), "warning": "Store this recovery key offline. It is shown once."}


@route("POST", "/api/private/unlock")
def api_unlock(r):
    return {"session": unlock(str(r.body.get("password", "")))}


@route("POST", "/api/private/lock")
def api_lock(r):
    _sessions.pop(str(r.body.get("session", "")), None)
    return {"ok": True}


@route("POST", "/api/private/list")
def api_list(r):
    return listing(str(r.body.get("session", "")))


@route("POST", "/api/private/put")
def api_put(r):
    try:
        data = base64.b64decode(str(r.body.get("data_b64", "")), validate=True)
    except Exception:
        raise HttpError(400, "data_b64 must be base64")
    put(str(r.body.get("session", "")), r.body.get("name", ""), data)
    return {"ok": True}


@route("POST", "/api/private/get")
def api_get(r):
    return {"data_b64": base64.b64encode(get(str(r.body.get("session", "")), r.body.get("name", ""))).decode()}


@route("POST", "/api/private/delete")
def api_delete(r):
    delete(str(r.body.get("session", "")), r.body.get("name", ""))
    return {"ok": True}


@route("POST", "/api/private/change-password")
def api_chpw(r):
    change_password(str(r.body.get("old", "")), str(r.body.get("new", "")))
    return {"ok": True}


@route("POST", "/api/private/recover")
def api_recover(r):
    return {"recovery_key": recover(str(r.body.get("recovery_key", "")), str(r.body.get("new", ""))), "warning": "Your old recovery key no longer works. Store this new one offline."}
