# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY Core - shared utilities: paths, atomic JSON stores, safe path handling, events."""
import json, os, threading, time, hashlib, secrets, shutil
from pathlib import Path

VERSION = "1.0.0"
CODENAME = "Aurora"


def _env_path(name, default):
    return Path(os.environ.get(name) or default).expanduser()


DATA = _env_path("TRINITY_HOME", "~/.trinity")            # system/user service data
ROOT = _env_path("TRINITY_USER_DIR", "~")                  # the user's file space
ASSETS = Path(__file__).resolve().parent.parent.parent / "desktop"
PKG_SRC = Path(__file__).resolve().parent.parent.parent / "packages"
HOME_FOLDERS = ["Documents", "Desktop", "Downloads", "Pictures", "Music", "Videos", "Projects", "Archives"]

for sub in ("", "stores", "quarantine", "snapshots", "apps", "logs", "shares", "vault", "trash", "backup"):
    (DATA / sub).mkdir(parents=True, exist_ok=True)
    try:
        (DATA / sub).chmod(0o700)
    except OSError:
        pass
ROOT.mkdir(parents=True, exist_ok=True)
for _f in HOME_FOLDERS:
    (ROOT / _f).mkdir(exist_ok=True)


class Store:
    """A tiny transactional JSON document store (atomic writes, thread safe)."""
    _locks = {}

    def __init__(self, name, default=None):
        self.path = DATA / "stores" / f"{name}.json"
        self.default = default if default is not None else {}
        self.lock = Store._locks.setdefault(name, threading.RLock())

    def load(self):
        with self.lock:
            try:
                return json.loads(self.path.read_text())
            except (FileNotFoundError, json.JSONDecodeError):
                return json.loads(json.dumps(self.default))

    def save(self, data):
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1))
            os.replace(tmp, self.path)
            try:
                self.path.chmod(0o600)
            except OSError:
                pass

    def update(self, fn):
        with self.lock:
            d = self.load()
            r = fn(d)
            self.save(d)
            return r


class Collection:
    """List-of-records store with ids, used by notes/tasks/events/contacts/..."""

    def __init__(self, name):
        self.s = Store(name, {"items": []})

    def all(self):
        return self.s.load()["items"]

    def get(self, id_):
        return next((i for i in self.all() if i["id"] == id_), None)

    def add(self, rec):
        rec = dict(rec)
        rec["id"] = rec.get("id") or secrets.token_hex(6)
        rec["created"] = rec.get("created") or now()
        rec["updated"] = now()
        self.s.update(lambda d: d["items"].append(rec))
        return rec

    def update(self, id_, patch):
        def f(d):
            for i in d["items"]:
                if i["id"] == id_:
                    i.update(patch)
                    i["updated"] = now()
                    return i
        return self.s.update(f)

    def delete(self, id_):
        def f(d):
            n = len(d["items"])
            d["items"] = [i for i in d["items"] if i["id"] != id_]
            return n != len(d["items"])
        return self.s.update(f)


def now():
    return time.time()


class HttpError(Exception):
    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


def safe(path):
    """Resolve a user supplied path inside ROOT (or DATA/trash etc.). Rejects escapes."""
    p = Path(str(path or "")).expanduser()
    if not p.is_absolute():
        p = ROOT / p
    real = Path(os.path.realpath(p))
    root = Path(os.path.realpath(ROOT))
    if real != root and root not in real.parents:
        raise HttpError(403, "Path is outside your TRINITY user space")
    return real


def rel(p):
    try:
        return str(Path(p).relative_to(ROOT))
    except ValueError:
        return str(p)


def sha256_file(p, bufsize=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(bufsize)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


# ---- event bus: notifications + audit trail shared by every service ----
_events = Collection("events_log")
_notif = []
_notif_lock = threading.Lock()


def notify(title, body="", level="info", app="system", actions=None):
    n = {"id": secrets.token_hex(5), "t": now(), "title": title, "body": body, "level": level,
         "app": app, "actions": actions or []}
    with _notif_lock:
        _notif.append(n)
        del _notif[:-200]
    return n


def notifications(since=0):
    with _notif_lock:
        return [n for n in _notif if n["t"] > since]


_audit_lock = threading.Lock()
_audit_head = {}


def _audit_hash(prev, body):
    return hashlib.sha256((prev + body).encode()).hexdigest()


def audit(kind, detail, app="system"):
    """Append-only, hash-chained audit event: each line commits to the previous one, so edits, deletions or
    reordering are detectable with audit_verify(). (Detects tampering; a root attacker can still truncate the tail.)"""
    path = DATA / "logs" / "audit.log"
    with _audit_lock:
        prev = _audit_head.get(path)
        if prev is None:
            prev = "0" * 64
            if path.exists():
                for l in reversed(path.read_text().splitlines()):
                    try:
                        prev = json.loads(l).get("h", prev); break
                    except json.JSONDecodeError:
                        continue
        body = json.dumps({"t": now(), "kind": kind, "app": app, "detail": detail}, sort_keys=True)
        h = _audit_hash(prev, body)
        _audit_head[path] = h
        with open(path, "a") as f:
            f.write(json.dumps({**json.loads(body), "p": prev, "h": h}) + "\n")


def audit_verify():
    """Returns {ok, entries, legacy, first_bad_line}. Legacy (pre-chain) lines are counted, not trusted."""
    path = DATA / "logs" / "audit.log"
    prev, n, legacy = "0" * 64, 0, 0
    if not path.exists():
        return {"ok": True, "entries": 0, "legacy": 0, "first_bad_line": None}
    for i, l in enumerate(path.read_text().splitlines(), 1):
        try:
            e = json.loads(l)
        except json.JSONDecodeError:
            return {"ok": False, "entries": n, "legacy": legacy, "first_bad_line": i}
        if "h" not in e:
            legacy += 1; continue
        h, p = e.pop("h"), e.pop("p", None)
        if p != prev or _audit_hash(prev, json.dumps(e, sort_keys=True)) != h:
            return {"ok": False, "entries": n, "legacy": legacy, "first_bad_line": i}
        prev, n = h, n + 1
    return {"ok": True, "entries": n, "legacy": legacy, "first_bad_line": None}


def audit_tail(n=200, kind=None):
    p = DATA / "logs" / "audit.log"
    if not p.exists():
        return []
    out = []
    for l in p.read_text().splitlines()[-2000:]:
        try:
            e = json.loads(l)
        except json.JSONDecodeError:
            continue
        if kind is None or e["kind"].startswith(kind):
            out.append(e)
    return out[-n:]


def free_bytes(p):
    return shutil.disk_usage(p).free
