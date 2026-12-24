# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY System Time Machine + TRINITY Backup.
Content-addressed, deduplicated checkpoints of user files AND service settings, with compare,
selective restore, retention policy and encrypted external backup destinations."""
import os, re, json, shutil, time, hashlib, secrets, base64
from pathlib import Path
from .app import route
from . import util
from .util import DATA, ROOT, HttpError, safe, rel, Store, audit, notify

SNAP = DATA / "snapshots"
OBJ = SNAP / "objects"
OBJ.mkdir(parents=True, exist_ok=True)
cfg = Store("backup", {"folders": ["Documents", "Desktop", "Pictures", "Projects", "Music"], "retention": 15,
                       "interval_hours": 24, "destination": "", "last_auto": 0, "max_file_mb": 200})


def _put(p: Path):
    h = util.sha256_file(p)
    dst = OBJ / h[:2] / h
    if not dst.exists():
        dst.parent.mkdir(exist_ok=True)
        shutil.copy2(p, dst)
    return h


def _files():
    c = cfg.load()
    lim = c["max_file_mb"] * 2 ** 20
    for f in c["folders"]:
        base = ROOT / f
        for dp, dn, fn in os.walk(base):
            dn[:] = [d for d in dn if not d.startswith(".") and d != "node_modules"]
            for n in fn:
                p = Path(dp) / n
                try:
                    if p.is_file() and not p.is_symlink() and p.stat().st_size <= lim:
                        yield p
                except OSError:
                    pass


def checkpoint(name="Manual checkpoint", reason="manual"):
    cid = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
    files = {}
    for p in _files():
        try:
            files[rel(p)] = {"h": _put(p), "size": p.stat().st_size, "mtime": p.stat().st_mtime}
        except OSError:
            continue
    settings = {}
    for s in (DATA / "stores").glob("*.json"):
        if s.stem not in ("events_log",):
            settings[s.name] = s.read_text()
    m = {"id": cid, "name": name, "reason": reason, "t": util.now(), "files": files, "settings": settings}
    (SNAP / f"{cid}.json").write_text(json.dumps(m))
    prune()
    audit("timemachine.checkpoint", {"id": cid, "name": name, "files": len(files)}, "timemachine")
    return {"id": cid, "name": name, "files": len(files), "t": m["t"]}


def _manifests():
    out = []
    for f in sorted(SNAP.glob("*.json")):
        try:
            out.append(json.loads(f.read_text()))
        except json.JSONDecodeError:
            pass
    return out


def prune():
    keep = cfg.load()["retention"]
    ms = _manifests()
    manual = [m for m in ms if m["reason"] != "auto"]
    auto = [m for m in ms if m["reason"] == "auto"]
    drop = auto[:-keep] if len(auto) > keep else []
    drop += manual[:-max(keep, 30)] if len(manual) > max(keep, 30) else []
    for m in drop:
        (SNAP / f"{m['id']}.json").unlink(missing_ok=True)
    if drop:
        live = {f["h"] for m in _manifests() for f in m["files"].values()}
        for d in OBJ.iterdir():
            for o in d.iterdir():
                if o.name not in live:
                    o.unlink()


@route("GET", "/api/tm/list")
def tm_list(r):
    return [{"id": m["id"], "name": m["name"], "reason": m["reason"], "t": m["t"], "files": len(m["files"])}
            for m in reversed(_manifests())]


@route("POST", "/api/tm/checkpoint")
def tm_cp(r):
    return checkpoint(r.body.get("name") or "Manual checkpoint", r.body.get("reason", "manual"))


def _get(cid):
    f = SNAP / f"{Path(cid).name}.json"
    if not f.exists():
        raise HttpError(404, "no such checkpoint")
    return json.loads(f.read_text())


@route("GET", "/api/tm/diff")
def tm_diff(r):
    m = _get(r.q["id"])
    added, removed, modified = [], [], []
    cur = {rel(p): p for p in _files()}
    for k, v in m["files"].items():
        if k not in cur:
            removed.append(k)               # existed in checkpoint, gone now
        elif util.sha256_file(cur[k]) != v["h"]:
            modified.append(k)
    added = [k for k in cur if k not in m["files"]]
    return {"id": m["id"], "deleted_since": removed, "modified_since": modified, "new_since": added}


@route("GET", "/api/tm/search")
def tm_search(r):
    q = r.q["q"].lower()
    hits = []
    for m in reversed(_manifests()):
        for k, v in m["files"].items():
            if q in k.lower():
                hits.append({"checkpoint": m["id"], "t": m["t"], "path": k, "size": v["size"]})
        if len(hits) > 200:
            break
    return hits


@route("POST", "/api/tm/restore")
def tm_restore(r):
    """Restore one file, a folder prefix, a single service's settings, or everything."""
    m = _get(r.body["id"])
    restored = []
    mode = r.body.get("mode", "file")
    if mode in ("file", "folder", "all"):
        pref = r.body.get("path", "")
        for k, v in m["files"].items():
            if mode == "file" and k != pref:
                continue
            if mode == "folder" and not (k == pref or k.startswith(pref.rstrip("/") + "/")):
                continue
            dst = safe(k)
            if dst.exists() and util.sha256_file(dst) == v["h"]:
                continue
            if dst.exists() and not r.body.get("overwrite", True):
                dst = dst.with_name(dst.stem + ".restored" + dst.suffix)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(OBJ / v["h"][:2] / v["h"], dst)
            restored.append(k)
    if mode == "settings":
        name = r.body["name"]
        if name in m["settings"]:
            (DATA / "stores" / Path(name).name).write_text(m["settings"][name])
            restored.append(name)
    elif mode == "all" and r.body.get("include_settings"):
        for name, txt in m["settings"].items():
            (DATA / "stores" / Path(name).name).write_text(txt)
            restored.append("settings/" + name)
    audit("timemachine.restore", {"id": m["id"], "mode": mode, "n": len(restored)}, "timemachine")
    return {"restored": restored}


@route("POST", "/api/tm/delete")
def tm_delete(r):
    (SNAP / f"{Path(r.body['id']).name}.json").unlink(missing_ok=True)
    prune()
    return {"ok": True}


@route("GET", "/api/tm/config")
def tm_cfg(r):
    return cfg.load()


@route("POST", "/api/tm/config")
def tm_cfg_set(r):
    def f(d):
        for k in ("folders", "retention", "interval_hours", "destination", "max_file_mb"):
            if k in r.body:
                d[k] = r.body[k]
    cfg.update(f)
    return cfg.load()


# ------------------------------ external / encrypted backup ----------------------------------
def _fernet(pw, salt):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 300_000)))


_MANIFEST = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}\.json(\.enc)?")


def _backups(dest):
    """Only files TRINITY wrote; the folder may hold other people's .json files."""
    mine = (x for x in dest.glob("*.json*") if _MANIFEST.fullmatch(x.name))
    return sorted(mine, key=lambda x: (x.name[:15], x.stat().st_mtime_ns))     # names only resolve to a second


def _objects(dest, pw):
    """Each password gets its own object folder, so a later password never reuses another's files."""
    if not pw:
        return dest / "objects"
    salt = (dest / "salt.bin").read_bytes()
    return dest / ("objects-" + hashlib.sha256(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 300_000)).hexdigest()[:12])


@route("POST", "/api/backup/run")
def backup_run(r):
    where = r.body.get("destination") or cfg.load()["destination"]
    if not where:
        raise HttpError(400, "choose a backup destination first")
    dest = Path(where).expanduser()
    dest.mkdir(parents=True, exist_ok=True)
    pw = r.body.get("password")
    cp = checkpoint("Backup " + time.strftime("%Y-%m-%d %H:%M"), "backup")
    salt_f = dest / "salt.bin"
    if pw and not salt_f.exists():
        salt_f.write_bytes(secrets.token_bytes(16))
    f = _fernet(pw, salt_f.read_bytes()) if pw else None
    store = _objects(dest, pw)
    store.mkdir(exist_ok=True)
    copied = 0
    m = _get(cp["id"])
    for fi in m["files"].values():
        t = store / fi["h"]
        if not t.exists():
            data = (OBJ / fi["h"][:2] / fi["h"]).read_bytes()
            part = t.with_name(t.name + ".part")     # an interrupted copy must not look complete
            part.write_bytes(f.encrypt(data) if f else data)
            os.replace(part, t)
            copied += 1
    man = json.dumps(m).encode()
    (dest / f"{cp['id']}.json{'.enc' if f else ''}").write_bytes(f.encrypt(man) if f else man)
    keep = _backups(dest)[:-cfg.load()["retention"]]
    for k in keep:
        k.unlink()
    audit("backup.run", {"dest": str(dest), "checkpoint": cp["id"], "new_objects": copied}, "backup")
    notify("Backup complete", f"{len(m['files'])} files, {copied} new objects -> {dest}", "ok", "backup")
    return {"ok": True, "checkpoint": cp["id"], "new_objects": copied, "encrypted": bool(f)}


@route("POST", "/api/backup/restore")
def backup_restore(r):
    """Recover a backup from an external destination (also works on a fresh install)."""
    dest = Path(r.body["destination"]).expanduser()
    pw = r.body.get("password")
    mans = _backups(dest)
    if not mans:
        raise HttpError(404, "no backups found there")
    mf = next((x for x in mans if r.body.get("id") and x.name.startswith(r.body["id"])), mans[-1])
    raw = mf.read_bytes()
    f = None
    if mf.name.endswith(".enc"):
        if not pw:
            raise HttpError(400, "this backup is encrypted - password required")
        f = _fernet(pw, (dest / "salt.bin").read_bytes())
        try:
            raw = f.decrypt(raw)
        except Exception:
            raise HttpError(403, "wrong password")
    m = json.loads(raw)
    store = _objects(dest, pw if f else None)
    checkpoint("Before backup restore", "manual")          # lets the person undo an overwrite
    n = 0
    for k, fi in m["files"].items():
        src = store / fi["h"]
        data = (src if src.exists() else dest / "objects" / fi["h"]).read_bytes()   # older backups used objects/
        data = f.decrypt(data) if f else data
        if hashlib.sha256(data).hexdigest() != fi["h"]:
            raise HttpError(500, f"integrity check failed for {k}")
        dst = safe(k)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        n += 1
    return {"ok": True, "restored": n}


@route("POST", "/api/backup/recovery-media")
def recovery_media(r):
    """Export a self-contained recovery bundle: hardware report, settings, manifest of installed packages."""
    out = safe(r.body.get("path", "Archives/trinity-recovery-kit.json"))
    from . import hardware
    kit = {"created": util.now(), "version": util.VERSION, "hardware": hardware.inventory(),
           "settings": {s.name: s.read_text() for s in (DATA / "stores").glob("*.json") if s.stem != "events_log"},
           "how_to_use": "Boot a TRINITY OS installer USB, choose Recovery > Import kit, then restore data from your backup destination."}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(kit, indent=1))
    return {"ok": True, "path": rel(out)}


def tick():
    """Called by the scheduler: automatic checkpoints per the configured interval."""
    c = cfg.load()
    if c["interval_hours"] and util.now() - c["last_auto"] > c["interval_hours"] * 3600:
        cfg.update(lambda d: d.__setitem__("last_auto", util.now()))
        checkpoint("Automatic checkpoint", "auto")
