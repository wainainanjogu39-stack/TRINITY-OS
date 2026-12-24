# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY Unified App Trust + TRINITY Store (.tpkg) + SDK permission broker + Personal Data Compass."""
import os, re, io, json, time, zipfile, hashlib, shutil, secrets, base64
from pathlib import Path
from .app import route, Raw
from . import util, sigs
from .util import DATA, ROOT, PKG_SRC, HttpError, Store, safe, rel, audit, notify

reg = Store("trust", {"apps": {}, "alerts": {"sensitive_access": True}})
APPS = DATA / "apps"
PERMS = {"files.read": "Read files you choose", "files.write": "Create and change files in its own folder",
         "network": "Connect to the internet", "camera": "Use the camera", "microphone": "Use the microphone",
         "location": "See your location", "notifications": "Show notifications", "clipboard": "Use the clipboard",
         "documents": "Read your Documents folder"}
SENSITIVE = {"camera", "microphone", "location", "documents", "network"}

NATIVE = {  # first-party apps: id -> permissions they use (shown in Compass / Trust)
    "write": ["files.read", "files.write"], "grid": ["files.read", "files.write"], "stage": ["files.read", "files.write"],
    "mail": ["network", "notifications"], "calendar": ["notifications"], "notes": [], "tasks": ["notifications"],
    "web": ["network", "camera", "microphone", "location", "notifications", "clipboard"], "meet": ["camera", "microphone", "network"],
    "capture": ["files.write"], "cloud": ["network", "files.read", "files.write"], "sentinel": ["files.read"],
    "ai": ["files.read"], "backup": ["files.read", "files.write"], "pixel": ["files.read", "files.write"], "media": ["files.read"],
}


_ID_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_VER_RX = re.compile(r"^\d{1,6}(\.\d{1,6}){1,3}([-+][0-9A-Za-z.-]{1,32})?$")


def validate_manifest(m, names):
    """Strict manifest schema check; raises HttpError(400) with the first problem found."""
    if not isinstance(m, dict):
        raise HttpError(400, "manifest must be a JSON object")
    types = {"id": str, "name": str, "version": str, "publisher": str, "entry": str}
    for k, t in types.items():
        if k not in m:
            raise HttpError(400, f"manifest missing '{k}'")
        if not isinstance(m[k], t) or not m[k].strip():
            raise HttpError(400, f"manifest '{k}' must be a non-empty string")
    if not _ID_RX.match(m["id"]):
        raise HttpError(400, "invalid app id")
    if not _VER_RX.match(m["version"]):
        raise HttpError(400, "invalid version (use e.g. 1.2.3)")
    if len(m["name"]) > 80 or len(m["publisher"]) > 80:
        raise HttpError(400, "name/publisher too long")
    ent = Path(m["entry"])
    if ent.is_absolute() or ".." in ent.parts or m["entry"] not in names:
        raise HttpError(400, "entry must be a relative path to a file inside the package")
    for k in ("permissions",):
        if k in m and (not isinstance(m[k], list) or not all(isinstance(x, str) for x in m[k])):
            raise HttpError(400, f"manifest '{k}' must be a list of strings")
    if "dependencies" in m and not isinstance(m["dependencies"], dict):
        raise HttpError(400, "manifest 'dependencies' must be an object")


def verify_pkg(data: bytes):
    """Return (manifest, trust_level, problems). Verifies per-file hashes and the Ed25519 signature."""
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    for n in names:
        if n.startswith("/") or ".." in Path(n).parts:
            raise HttpError(400, "package contains unsafe path")
    if "manifest.json" not in names:
        raise HttpError(400, "package has no manifest.json")
    m = json.loads(z.read("manifest.json"))
    validate_manifest(m, names)
    bad = [p for p in m.get("permissions", []) if p not in PERMS]
    if bad:
        raise HttpError(400, f"unknown permissions: {bad}")
    problems, level = [], "unknown"
    if "SIGNATURE" in names and "CHECKSUMS" in names:
        sums = z.read("CHECKSUMS").decode()
        ok_sig = sigs.verify(sums.encode(), z.read("SIGNATURE").decode().strip())
        listed = dict(l.split("  ", 1)[::-1] for l in sums.splitlines() if l.strip())
        mism = [n for n, h in listed.items() if n not in names or hashlib.sha256(z.read(n)).hexdigest() != h]
        extra = [n for n in names if n not in listed and n not in ("CHECKSUMS", "SIGNATURE") and not n.endswith("/")]
        from . import publish
        third = not ok_sig and publish.signed_by_publisher(m["publisher"], sums.encode(), z.read("SIGNATURE").decode().strip())
        ok_sig = ok_sig or third
        if ok_sig and not mism and not extra:
            level = "publisher" if third else "verified"
        else:
            problems.append("signature invalid" if not ok_sig else f"files altered: {mism + extra}")
            level = "tampered"
    else:
        problems.append("package is unsigned")
        level = "unknown"
    return m, level, problems, z


def catalog():
    cat = []
    installed = reg.load()["apps"]
    if PKG_SRC.exists():
        for f in sorted(__import__("trinity_core.publish").publish.packages().values()):
            try:
                m, level, pr, z = verify_pkg(f.read_bytes())
            except Exception:
                continue
            cat.append({**{k: m.get(k) for k in ("id", "name", "version", "publisher", "description", "icon", "category", "permissions")},
                        "trust": level, "file": f.name, "installed": m["id"] in installed,
                        "size": f.stat().st_size, "rating": m.get("rating", 4.5)})
    return cat


@route("GET", "/api/store/catalog")
def store_catalog(r):
    q = r.q.get("q", "").lower()
    return [a for a in catalog() if q in (a["name"] + a["description"] + (a["category"] or "")).lower()]


def _install(data: bytes, allow_unsigned=False, source="store"):
    m, level, problems, z = verify_pkg(data)
    if level == "tampered":
        raise HttpError(400, "Package failed integrity check: " + "; ".join(problems))
    if level == "unknown" and not allow_unsigned:
        raise HttpError(412, "unsigned:This package is unsigned. Install as unknown software?")
    from . import publish
    have = reg.load()["apps"]
    for dep, want in m.get("dependencies", {}).items():
        if dep not in have or not publish.satisfies(have[dep]["version"], want):
            raise HttpError(409, f"Needs {dep} {want}: install it from the Store first")
    dst = APPS / m["id"]
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    for n in z.namelist():
        if n.endswith("/"):
            continue
        t = (dst / n).resolve()
        if dst.resolve() not in t.parents:
            raise HttpError(400, "unsafe path")
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_bytes(z.read(n))
    rec = {"manifest": m, "trust": level, "source": source, "installed": util.now(), "granted": {},
           "publisher": m["publisher"], "version": m["version"], "problems": problems}
    reg.update(lambda d: d["apps"].__setitem__(m["id"], rec))
    audit("trust.install", {"id": m["id"], "trust": level, "source": source}, "store")
    notify(f"Installed {m['name']}", f"{level} app from {m['publisher']}", "ok", "store")
    return rec


@route("POST", "/api/store/install")
def store_install(r):
    from . import publish
    f = publish.packages().get(Path(r.body["file"]).name)
    if not f:
        raise HttpError(404, "package not in catalog")
    for p in publish.plan(f, reg.load()["apps"]):
        rec = _install(p.read_bytes(), r.body.get("allow_unsigned", False))
    return rec


@route("POST", "/api/store/sideload")
def store_sideload(r):
    p = safe(r.body["path"])
    return _install(p.read_bytes(), r.body.get("allow_unsigned", False), "sideload")


@route("POST", "/api/store/uninstall")
def store_uninstall(r):
    aid = Path(r.body["id"]).name
    users = [k for k, a in reg.load()["apps"].items() if aid in a["manifest"].get("dependencies", {})]
    if users:
        raise HttpError(409, "Required by: " + ", ".join(users))
    shutil.rmtree(APPS / aid, ignore_errors=True)
    if r.body.get("remove_data", True):
        shutil.rmtree(DATA / "appdata" / aid, ignore_errors=True)
    reg.update(lambda d: d["apps"].pop(aid, None))
    audit("trust.uninstall", aid, "store")
    return {"ok": True}


@route("GET", "/api/apps")
def installed(r):
    out = []
    for aid, a in reg.load()["apps"].items():
        out.append({"id": aid, **{k: a["manifest"].get(k) for k in ("name", "icon", "description", "category")},
                    "version": a["version"], "publisher": a["publisher"], "trust": a["trust"],
                    "permissions": a["manifest"].get("permissions", []), "granted": a["granted"], "source": a["source"]})
    return out


@route("GET", "/api/apps/<aid>/bundle")
def app_bundle(r):
    """Return the app entry HTML for sandboxed srcdoc hosting (apps never get same-origin access)."""
    aid = Path(r.params["aid"]).name
    a = reg.load()["apps"].get(aid)
    if not a:
        raise HttpError(404, "not installed")
    entry = (APPS / aid / a["manifest"]["entry"]).resolve()
    if (APPS / aid).resolve() not in entry.parents:
        raise HttpError(400, "bad entry")
    return {"id": aid, "html": entry.read_text(), "permissions": a["manifest"].get("permissions", []), "granted": a["granted"],
            "trust": a["trust"], "name": a["manifest"]["name"]}


@route("POST", "/api/trust/grant")
def grant(r):
    aid, perm, mode = r.body["id"], r.body["perm"], r.body["mode"]   # mode: persistent|session|denied|revoke
    if perm not in PERMS:
        raise HttpError(400, "unknown permission")

    def f(d):
        a = d["apps"].get(aid)
        if not a:
            raise HttpError(404, "not installed")
        if perm not in a["manifest"].get("permissions", []):
            raise HttpError(403, "app did not declare this permission")
        if mode == "revoke":
            a["granted"].pop(perm, None)
        else:
            a["granted"][perm] = mode
    reg.update(f)
    audit("trust.grant", {"app": aid, "perm": perm, "mode": mode}, "trust")
    return {"ok": True}


@route("POST", "/api/trust/action")
def trust_action(r):
    """Central revoke / isolate / repair / remove-data."""
    aid, act = r.body["id"], r.body["action"]
    if act == "revoke-all":
        reg.update(lambda d: d["apps"][aid].__setitem__("granted", {}))
    elif act == "isolate":
        reg.update(lambda d: d["apps"][aid].update(isolated=True, granted={}))
    elif act == "unisolate":
        reg.update(lambda d: d["apps"][aid].update(isolated=False))
    elif act == "remove-data":
        shutil.rmtree(DATA / "appdata" / Path(aid).name, ignore_errors=True)
    elif act == "repair":
        a = reg.load()["apps"][aid]
        f = PKG_SRC / f"{aid}.tpkg"
        if f.exists():
            _install(f.read_bytes(), True, "repair")
        else:
            raise HttpError(404, "original package not available offline")
    else:
        raise HttpError(400, "unknown action")
    audit("trust.action", {"app": aid, "action": act}, "trust")
    return {"ok": True}


@route("GET", "/api/trust/policy")
def policy_get(r):
    return reg.load().get("policy", {"verified": "allow", "signed_external": "ask", "unknown": "ask-sandboxed"})


@route("POST", "/api/trust/policy")
def policy_set(r):
    reg.update(lambda d: d.__setitem__("policy", r.body))
    return {"ok": True}


# ---------------------------- SDK broker: what store apps may do ----------------------------------
def _check(aid, perm):
    a = reg.load()["apps"].get(aid)
    if not a or a.get("isolated"):
        raise HttpError(403, "app is isolated or not installed")
    if a["granted"].get(perm) not in ("persistent", "session"):
        audit("sdk.denied", {"app": aid, "perm": perm}, aid)
        raise HttpError(403, f"permission '{perm}' not granted")
    audit("sdk.access", {"app": aid, "perm": perm}, aid)
    return a


def _appdir(aid):
    d = DATA / "appdata" / Path(aid).name
    d.mkdir(parents=True, exist_ok=True)
    return d


@route("POST", "/api/sdk/storage")
def sdk_storage(r):
    aid, op, k = r.body["app"], r.body["op"], str(r.body.get("key", ""))[:100]
    if aid not in reg.load()["apps"]:
        raise HttpError(404, "unknown app")
    f = _appdir(aid) / "kv.json"
    kv = json.loads(f.read_text()) if f.exists() else {}
    if op == "get":
        return {"value": kv.get(k)}
    if op == "set":
        kv[k] = r.body.get("value")
        if len(json.dumps(kv)) > 5_000_000:
            raise HttpError(413, "app storage quota exceeded")
        f.write_text(json.dumps(kv))
    elif op == "remove":
        kv.pop(k, None)
        f.write_text(json.dumps(kv))
    return {"ok": True}


@route("POST", "/api/sdk/files")
def sdk_files(r):
    aid, op = r.body["app"], r.body["op"]
    name = Path(str(r.body.get("name", "file"))).name
    if op in ("write", "list", "read"):
        _check(aid, "files.write" if op == "write" else "files.read")
    d = _appdir(aid) / "files"
    d.mkdir(exist_ok=True)
    if op == "write":
        (d / name).write_text(str(r.body.get("content", ""))[:5_000_000])
        return {"ok": True}
    if op == "read":
        return {"content": (d / name).read_text()}
    if op == "list":
        return {"files": [f.name for f in d.iterdir()]}
    raise HttpError(400, "bad op")


@route("POST", "/api/sdk/notify")
def sdk_notify(r):
    a = _check(r.body["app"], "notifications")
    notify(str(r.body.get("title", ""))[:80], str(r.body.get("body", ""))[:300], "info", a["manifest"]["name"])
    return {"ok": True}


@route("POST", "/api/sdk/permission-used")
def sdk_perm_used(r):
    """Browser-mediated permissions (camera, mic, location, clipboard): shell reports usage for the activity view."""
    _check(r.body["app"], r.body["perm"])
    return {"ok": True}


# ---------------------------------- Personal Data Compass ---------------------------------------
def _size(p: Path):
    t = 0
    if p.is_file():
        return p.stat().st_size
    for dp, _, fn in os.walk(p):
        for n in fn:
            try:
                t += (Path(dp) / n).stat().st_size
            except OSError:
                pass
    return t


@route("GET", "/api/compass")
def compass(r):
    stores = {s.stem: s.stat().st_size for s in (DATA / "stores").glob("*.json")}
    locs = [{"area": f, "where": f"~/{f}", "kind": "your files", "size": _size(ROOT / f), "synced": False, "exportable": True}
            for f in util.HOME_FOLDERS]
    locs += [{"area": "Native app databases", "where": "~/.trinity/stores", "kind": "app data", "size": sum(stores.values()), "synced": False, "exportable": True,
              "detail": sorted(stores)},
             {"area": "Browser profile", "where": "~/.trinity/stores/web*", "kind": "browser", "size": sum(v for k, v in stores.items() if k.startswith("web")), "synced": False, "exportable": True},
             {"area": "Time Machine snapshots", "where": "~/.trinity/snapshots", "kind": "backup", "size": _size(DATA / "snapshots"), "synced": False, "exportable": False},
             {"area": "Quarantine", "where": "~/.trinity/quarantine", "kind": "security", "size": _size(DATA / "quarantine"), "synced": False, "exportable": False},
             {"area": "Installed app data", "where": "~/.trinity/appdata", "kind": "app data", "size": _size(DATA / "appdata") if (DATA / "appdata").exists() else 0, "synced": False, "exportable": True}]
    st = reg.load()
    perms = []
    for aid, ps in NATIVE.items():
        perms.append({"app": aid, "name": "TRINITY " + aid.capitalize(), "trust": "system", "publisher": "TRINITY", "permissions": ps, "granted": ps})
    for aid, a in st["apps"].items():
        perms.append({"app": aid, "name": a["manifest"]["name"], "trust": a["trust"], "publisher": a["publisher"],
                      "permissions": a["manifest"].get("permissions", []), "granted": [k for k, v in a["granted"].items() if v != "denied"]})
    usage = [e for e in util.audit_tail(300) if e["kind"] in ("sdk.access", "sdk.denied", "trust.grant", "perm.use", "trust.action")]
    from . import workspace
    sync = {"personal_cloud": workspace.cloud_status(), "provider_hosted": "none - no data leaves this device unless you enable it"}
    s = _sett()
    return {"locations": locs, "permission_map": perms, "activity": usage[-50:][::-1], "sync": sync,
            "privacy": {"telemetry": s.get("telemetry", "off"), "diagnostics": s.get("diagnostics", "off"), "ai_processing": s.get("ai_mode", "local-only")},
            "explanations": {"retention": "Time Machine keeps the newest checkpoints per your retention setting; trash keeps items until emptied; "
                                           "the audit log keeps 90 days of activity.", "alerts": st.get("alerts", {})}}


def _sett():
    return Store("settings", {}).load()


@route("POST", "/api/compass/alerts")
def compass_alerts(r):
    reg.update(lambda d: d["alerts"].update(r.body))
    return {"ok": True}


@route("POST", "/api/compass/export")
def compass_export(r):
    """Export all of a user's data (files + app databases) into a zip - GDPR-style portability."""
    out = safe(r.body.get("path", "Archives/trinity-data-export.zip"))
    out.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in util.HOME_FOLDERS:
            if f == "Archives":
                continue
            for dp, dn, fn in os.walk(ROOT / f):
                for name in fn:
                    p = Path(dp) / name
                    z.write(p, f"files/{rel(p)}")
                    n += 1
        for s in (DATA / "stores").glob("*.json"):
            if s.stem != "events_log":
                z.write(s, f"app-data/{s.name}")
                n += 1
    audit("compass.export", rel(out), "compass")
    return {"ok": True, "path": rel(out), "items": n}


@route("POST", "/api/compass/delete-app-data")
def compass_delete(r):
    name = Path(r.body["store"]).stem
    if name in ("trust", "settings", "sentinel"):
        raise HttpError(403, "system data cannot be deleted from here")
    (DATA / "stores" / f"{name}.json").unlink(missing_ok=True)
    audit("compass.delete", name, "compass")
    return {"ok": True}
