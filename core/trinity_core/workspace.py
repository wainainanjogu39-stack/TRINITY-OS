# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Living Workspace, Continuity Fabric, Offline-Ready Personal Cloud (shares + device sync),
Digital Legacy & Emergency Access, Accessibility Personalization profiles."""
import os, json, time, secrets, hashlib, base64, socket, threading, shutil, urllib.request
from pathlib import Path
from .app import route, Raw
from . import util
from .util import ROOT, DATA, HttpError, Store, Collection, safe, rel, audit, notify

ws_c = Collection("workspaces")
TEMPLATES = [{"name": "Personal", "apps": ["notes", "tasks", "calendar"]}, {"name": "Study", "apps": ["write", "notes", "web", "tasks"], "focus": True},
             {"name": "Work", "apps": ["mail", "calendar", "write", "grid"]}, {"name": "Creative", "apps": ["pixel", "motion", "media", "files"]},
             {"name": "Travel", "apps": ["calendar", "notes", "web", "pdf"]}, {"name": "Development", "apps": ["code", "terminal", "web"]}]


@route("GET", "/api/workspaces")
def ws_list(r):
    return {"workspaces": ws_c.all(), "templates": TEMPLATES}


@route("POST", "/api/workspaces/save")
def ws_save(r):
    b = r.body
    rec = {"name": b["name"][:60], "template": b.get("template"), "files": b.get("files", []), "windows": b.get("windows", []),
           "tabs": b.get("tabs", []), "notes": b.get("notes", []), "tasks": b.get("tasks", []), "meeting_links": b.get("meeting_links", []),
           "focus": bool(b.get("focus"))}
    if b.get("id") and ws_c.get(b["id"]):
        w = ws_c.get(b["id"])
        rec["timeline"] = w.get("timeline", []) + [{"t": util.now(), "kind": "saved", "text": "Workspace state saved"}]
        ws_c.update(b["id"], rec)
        return ws_c.get(b["id"])
    rec["timeline"] = [{"t": util.now(), "kind": "created", "text": "Workspace created"}]
    return ws_c.add(rec)


@route("POST", "/api/workspaces/milestone")
def ws_milestone(r):
    w = ws_c.get(r.body["id"])
    if not w:
        raise HttpError(404, "no such workspace")
    ws_c.update(w["id"], {"timeline": w.get("timeline", []) + [{"t": util.now(), "kind": "milestone", "text": r.body["text"][:200]}]})
    return {"ok": True}


@route("POST", "/api/workspaces/delete")
def ws_del(r):
    return {"ok": ws_c.delete(r.body["id"])}


# ------------------------------------------ Continuity Fabric --------------------------------------
dev = Store("continuity", {"self": {}, "devices": {}, "history": [], "inbox": [], "pair": None})


def me():
    def f(d):
        if not d["self"]:
            d["self"] = {"id": secrets.token_hex(8), "name": socket.gethostname()}
        return d["self"]
    return dev.update(f)


def _fernet(key_b64):
    from cryptography.fernet import Fernet
    return Fernet(key_b64.encode() if isinstance(key_b64, str) else key_b64)


def _code_key(code, salt):
    return base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", code.encode(), salt, 400_000))


@route("GET", "/api/continuity/status")
def c_status(r):
    d = dev.load()
    s = me()
    out = []
    for i, x in d["devices"].items():
        out.append({"id": i, "name": x["name"], "address": x["address"], "added": x["added"], "expires": x.get("expires"), "last": x.get("last"),
                    "expired": bool(x.get("expires") and x["expires"] < util.now())})
    return {"self": s, "devices": out, "history": d["history"][-30:][::-1], "inbox": d["inbox"][-20:][::-1], "pair": bool(d["pair"] and d["pair"]["exp"] > util.now())}


@route("POST", "/api/continuity/pair/start")
def c_pair_start(r):
    code = "".join(secrets.choice("0123456789") for _ in range(10))
    dev.update(lambda d: d.__setitem__("pair", {"code": code, "exp": util.now() + 300, "salt": base64.b64encode(secrets.token_bytes(16)).decode(), "tries": 0}))
    return {"code": code, "expires_in": 300, "device": me()}


@route("POST", "/api/continuity/pair/accept", public=True)
def c_pair_accept(r):
    """Called by the joining device. Shared key is returned encrypted under the pairing code (one-time, 5 min, 5 tries)."""
    d = dev.load()
    p = d["pair"]
    if not p or p["exp"] < util.now() or p["tries"] >= 5:
        raise HttpError(403, "pairing not open")
    salt = base64.b64decode(p["salt"])
    proof = hashlib.pbkdf2_hmac("sha256", (r.body["nonce"] + p["code"]).encode(), salt, 1000).hex()
    if not secrets.compare_digest(proof, r.body.get("proof", "")):
        dev.update(lambda s: s["pair"].__setitem__("tries", s["pair"]["tries"] + 1))
        raise HttpError(403, "wrong pairing code")
    from cryptography.fernet import Fernet
    key = Fernet.generate_key().decode()
    exp = util.now() + float(r.body.get("trust_days", 90)) * 86400
    dev.update(lambda s: (s["devices"].__setitem__(r.body["id"], {"name": r.body["name"], "key": key, "address": r.body["address"], "added": util.now(), "expires": exp}),
                          s.__setitem__("pair", None)))
    audit("continuity.pair", {"device": r.body["name"]}, "continuity")
    notify("New device trusted", r.body["name"], "ok", "continuity")
    return {"salt": p["salt"], "enc_key": _fernet(_code_key(p["code"], salt)).encrypt(key.encode()).decode(), "device": me(), "expires": exp}


@route("POST", "/api/continuity/pair/join")
def c_pair_join(r):
    addr, code = r.body["address"].rstrip("/"), r.body["code"]
    s = me()
    nonce = secrets.token_hex(8)
    # we need the salt first: ask for it by sending a failing-safe probe is wasteful; salt is returned with success only,
    # so the proof uses the code with a salt derived from the nonce-exchange: both sides know the code, A recomputes with its salt.
    # To keep the protocol simple the salt is fetched from a public endpoint.
    salt_b64 = json.load(urllib.request.urlopen(addr + "/api/continuity/pair/salt", timeout=8))["salt"]
    proof = hashlib.pbkdf2_hmac("sha256", (nonce + code).encode(), base64.b64decode(salt_b64), 1000).hex()
    my_addr = r.body.get("my_address") or f"http://{_lan_ip()}:{os.environ.get('TRINITY_PORT', 7777)}"
    body = json.dumps({"id": s["id"], "name": s["name"], "nonce": nonce, "proof": proof, "address": my_addr}).encode()
    req = urllib.request.Request(addr + "/api/continuity/pair/accept", body, {"Content-Type": "application/json"})
    try:
        res = json.load(urllib.request.urlopen(req, timeout=15))
    except urllib.error.HTTPError as e:
        raise HttpError(403, json.load(e).get("error", "pairing failed"))
    key = _fernet(_code_key(code, base64.b64decode(res["salt"]))).decrypt(res["enc_key"].encode()).decode()
    dev.update(lambda d: d["devices"].__setitem__(res["device"]["id"], {"name": res["device"]["name"], "key": key, "address": addr, "added": util.now(), "expires": res["expires"]}))
    return {"ok": True, "device": res["device"]}


@route("GET", "/api/continuity/pair/salt", public=True)
def c_salt(r):
    p = dev.load()["pair"]
    if not p or p["exp"] < util.now():
        raise HttpError(403, "pairing not open")
    return {"salt": p["salt"]}


def _lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


@route("POST", "/api/continuity/send")
def c_send(r):
    d = dev.load()
    t = d["devices"].get(r.body["device"])
    if not t:
        raise HttpError(404, "unknown device")
    if t.get("expires") and t["expires"] < util.now():
        raise HttpError(403, "trust for this device has expired - pair again")
    s = me()
    pkt = json.dumps({"from": s["id"], "name": s["name"], "kind": r.body["kind"], "payload": r.body["payload"], "ts": util.now(), "nonce": secrets.token_hex(8)})
    tok = _fernet(t["key"]).encrypt(pkt.encode()).decode()
    req = urllib.request.Request(t["address"].rstrip("/") + "/api/continuity/receive", json.dumps({"from": s["id"], "token": tok}).encode(),
                                 {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15).read()
    except Exception as e:
        raise HttpError(502, f"could not reach {t['name']}: {e}")
    dev.update(lambda x: x["history"].append({"t": util.now(), "dir": "out", "device": t["name"], "kind": r.body["kind"]}))
    audit("continuity.send", {"device": t["name"], "kind": r.body["kind"]}, "continuity")
    return {"ok": True}


_nonces = set()


@route("POST", "/api/continuity/receive", public=True)
def c_receive(r):
    d = dev.load()
    t = d["devices"].get(r.body.get("from"))
    if not t or (t.get("expires") and t["expires"] < util.now()):
        raise HttpError(403, "untrusted device")
    try:
        pkt = json.loads(_fernet(t["key"]).decrypt(r.body["token"].encode(), ttl=300))
    except Exception:
        raise HttpError(403, "bad or expired packet")
    if pkt["nonce"] in _nonces:
        raise HttpError(403, "replay")
    _nonces.add(pkt["nonce"])
    item = {"id": secrets.token_hex(4), "t": util.now(), "from": t["name"], "kind": pkt["kind"], "payload": pkt["payload"]}
    if pkt["kind"] == "file":
        name = Path(pkt["payload"]["name"]).name
        dst = ROOT / "Downloads" / name
        n = 1
        while dst.exists():
            dst = ROOT / "Downloads" / f"{dst.stem.split(' (')[0]} ({n}){dst.suffix}"
            n += 1
        dst.write_bytes(base64.b64decode(pkt["payload"]["data"]))
        item["payload"] = {"name": dst.name, "saved": rel(dst)}
    dev.update(lambda x: (x["inbox"].append(item), x["history"].append({"t": util.now(), "dir": "in", "device": t["name"], "kind": pkt["kind"]}),
                          x["devices"][r.body["from"]].__setitem__("last", util.now())))
    notify("Handoff from " + t["name"], pkt["kind"], "info", "continuity", [{"label": "Resume", "open": "continuity"}])
    return {"ok": True}


@route("POST", "/api/continuity/revoke")
def c_revoke(r):
    dev.update(lambda d: d["devices"].pop(r.body["id"], None))
    audit("continuity.revoke", r.body["id"], "continuity")
    return {"ok": True}


@route("POST", "/api/continuity/send-file")
def c_send_file(r):
    p = safe(r.body["path"])
    if p.stat().st_size > 25_000_000:
        raise HttpError(413, "file over 25MB: use a share link instead")
    r.body = {"device": r.body["device"], "kind": "file", "payload": {"name": p.name, "data": base64.b64encode(p.read_bytes()).decode()}}
    return c_send(r)


@route("POST", "/api/continuity/inbox/clear")
def c_inbox_clear(r):
    dev.update(lambda d: d.__setitem__("inbox", []))
    return {"ok": True}


# discovery of nearby devices (UDP broadcast, LAN only)
DISC_PORT = 7778


def _discovery_listener():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", DISC_PORT))
    except OSError:
        return
    while True:
        try:
            data, addr = s.recvfrom(256)
            if data == b"TRINITY?":
                me_ = me()
                s.sendto(json.dumps({"id": me_["id"], "name": me_["name"], "port": int(os.environ.get("TRINITY_PORT", 7777))}).encode(), addr)
        except OSError:
            break


@route("GET", "/api/continuity/discover")
def c_discover(r):
    found = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(0.6)
    try:
        s.sendto(b"TRINITY?", ("255.255.255.255", DISC_PORT))
        t0 = time.time()
        while time.time() - t0 < 1.2:
            try:
                data, addr = s.recvfrom(512)
                j = json.loads(data)
                if j["id"] != me()["id"]:
                    found[j["id"]] = {"name": j["name"], "address": f"http://{addr[0]}:{j['port']}"}
            except socket.timeout:
                pass
            except (ValueError, KeyError):
                pass
    except OSError:
        pass
    finally:
        s.close()
    return list(found.values())


# --------------------------------- Personal Cloud: share links ----------------------------------
shares = Store("shares", {"items": {}})


def cloud_status():
    d = dev.load()
    return {"paired_devices": len(d["devices"]), "active_shares": len([1 for s in shares.load()["items"].values() if s["expires"] > util.now()]),
            "hosting": "user-hosted (this device)", "sync_folder": "Sync"}


@route("GET", "/api/cloud/status")
def cloud_status_api(r):
    return cloud_status()


@route("POST", "/api/cloud/share")
def share_create(r):
    p = safe(r.body["path"])
    if not p.is_file():
        raise HttpError(400, "only files can be shared (zip a folder first)")
    tok = secrets.token_urlsafe(18)
    rec = {"path": str(p), "name": p.name, "expires": util.now() + float(r.body.get("hours", 24)) * 3600, "max": int(r.body.get("max_downloads", 0)),
           "count": 0, "created": util.now(), "sha256": util.sha256_file(p)}
    if r.body.get("password"):
        rec["pw"] = hashlib.pbkdf2_hmac("sha256", r.body["password"].encode(), tok.encode(), 100_000).hex()
    shares.update(lambda d: d["items"].__setitem__(tok, rec))
    audit("cloud.share", {"file": rel(p), "hours": r.body.get("hours", 24)}, "cloud")
    return {"token": tok, "path": f"/s/{tok}", "expires": rec["expires"]}


@route("GET", "/api/cloud/shares")
def share_list(r):
    return [{"token": k, **{x: v[x] for x in ("name", "expires", "max", "count", "created")}, "protected": "pw" in v, "active": v["expires"] > util.now() and (not v["max"] or v["count"] < v["max"])}
            for k, v in shares.load()["items"].items()]


@route("POST", "/api/cloud/revoke")
def share_revoke(r):
    shares.update(lambda d: d["items"].pop(r.body["token"], None))
    return {"ok": True}


@route("GET", "/s/<tok>", public=True)
def share_get(r):
    tok = r.params["tok"]
    d = shares.load()["items"].get(tok)
    if not d or d["expires"] < util.now() or (d["max"] and d["count"] >= d["max"]):
        return Raw(b"This link has expired or been revoked.", "text/plain", code=410)
    if "pw" in d:
        pw = r.q.get("pw", "")
        if hashlib.pbkdf2_hmac("sha256", pw.encode(), tok.encode(), 100_000).hex() != d["pw"]:
            return Raw(b"Password required: append ?pw=...", "text/plain", code=401)
    p = Path(d["path"])
    if not p.exists():
        return Raw(b"File no longer exists.", "text/plain", code=404)
    shares.update(lambda s: s["items"][tok].__setitem__("count", s["items"][tok]["count"] + 1))
    return Raw(p.read_bytes(), "application/octet-stream", {"Content-Disposition": f'attachment; filename="{d["name"]}"', "X-Content-SHA256": d["sha256"]})


# --------------------- device-to-device folder sync (pull, conflict-aware) -----------------------
SYNC = ROOT / "Sync"


def _manifest():
    SYNC.mkdir(exist_ok=True)
    m = {}
    for dp, _, fn in os.walk(SYNC):
        for n in fn:
            p = Path(dp) / n
            m[str(p.relative_to(SYNC))] = {"h": util.sha256_file(p), "mtime": p.stat().st_mtime, "size": p.stat().st_size}
    return m


@route("POST", "/api/continuity/sync-manifest", public=True)
def c_sync_manifest(r):
    d = dev.load()
    t = d["devices"].get(r.body.get("from"))
    if not t or (t.get("expires") and t["expires"] < util.now()):
        raise HttpError(403, "untrusted device")
    try:
        req = json.loads(_fernet(t["key"]).decrypt(r.body["token"].encode(), ttl=120))
    except Exception:
        raise HttpError(403, "bad packet")
    if req["op"] == "manifest":
        out = _manifest()
    else:
        p = (SYNC / req["path"]).resolve()
        if SYNC.resolve() not in p.parents:
            raise HttpError(403, "bad path")
        out = {"data": base64.b64encode(p.read_bytes()).decode()}
    return {"token": _fernet(t["key"]).encrypt(json.dumps(out).encode()).decode()}


def _remote(t, s, op, path=None):
    tok = _fernet(t["key"]).encrypt(json.dumps({"op": op, "path": path, "n": secrets.token_hex(4)}).encode()).decode()
    req = urllib.request.Request(t["address"].rstrip("/") + "/api/continuity/sync-manifest", json.dumps({"from": s["id"], "token": tok}).encode(), {"Content-Type": "application/json"})
    res = json.load(urllib.request.urlopen(req, timeout=30))
    return json.loads(_fernet(t["key"]).decrypt(res["token"].encode(), ttl=120))


@route("POST", "/api/cloud/sync", )
def cloud_sync(r):
    """Pull ~/Sync from a paired device. Both-changed files are kept as conflict copies; nothing is lost."""
    d = dev.load()
    t = d["devices"].get(r.body["device"])
    if not t:
        raise HttpError(404, "unknown device")
    s = me()
    remote = _remote(t, s, "manifest")
    local = _manifest()
    base = Store("syncbase_" + r.body["device"], {}).load()
    pulled, conflicts = [], []
    for name, rm in remote.items():
        lm = local.get(name)
        if lm and lm["h"] == rm["h"]:
            continue
        dst = (SYNC / name)
        if lm and base.get(name) not in (None, lm["h"]) and base.get(name) != rm["h"]:
            dst = dst.with_name(f"{dst.stem} (conflict from {t['name']}){dst.suffix}")
            conflicts.append(name)
        elif lm and base.get(name) == rm["h"]:
            continue                                            # only we changed it
        data = base64.b64decode(_remote(t, s, "file", name)["data"])
        if hashlib.sha256(data).hexdigest() != rm["h"]:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        pulled.append(name)
    Store("syncbase_" + r.body["device"], {}).save({n: m["h"] for n, m in _manifest().items()})
    audit("cloud.sync", {"device": t["name"], "pulled": len(pulled), "conflicts": len(conflicts)}, "cloud")
    return {"pulled": pulled, "conflicts": conflicts}


# ---------------------------------------- Digital Legacy -----------------------------------------
leg = Store("legacy", {"contacts": [], "inactive_days": 90, "last_checkin": 0, "items": [], "audit": [], "released": False, "enabled": False})


def _lf(pw, salt):
    return _fernet(base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 400_000)))


def _la(d, text):
    d["audit"].append({"t": util.now(), "text": text})


@route("GET", "/api/legacy")
def legacy_get(r):
    d = leg.load()
    due = d["enabled"] and d["last_checkin"] and (util.now() - d["last_checkin"]) > d["inactive_days"] * 86400
    return {**{k: d[k] for k in ("contacts", "inactive_days", "last_checkin", "released", "enabled", "audit")},
            "items": [{"id": i["id"], "name": i["name"], "t": i["t"]} for i in d["items"]], "release_due": bool(due),
            "recovery_plan": {"devices": len(dev.load()["devices"]), "backup_destination": Store("backup", {}).load().get("destination", ""),
                              "last_backup_checkpoint": next(iter(sorted(Path(DATA / "snapshots").glob("*.json"))[-1:]), None) and sorted(Path(DATA / "snapshots").glob("*.json"))[-1].stem}}


@route("POST", "/api/legacy/config")
def legacy_cfg(r):
    def f(d):
        for k in ("contacts", "inactive_days", "enabled"):
            if k in r.body:
                d[k] = r.body[k]
        if r.body.get("enabled"):
            d["last_checkin"] = util.now()
            d["released"] = False
        _la(d, "configuration changed (consent recorded)")
    leg.update(f)
    return legacy_get(r)


@route("POST", "/api/legacy/checkin")
def legacy_checkin(r):
    leg.update(lambda d: (d.__setitem__("last_checkin", util.now()), d.__setitem__("released", False), _la(d, "check-in")))
    return {"ok": True}


@route("POST", "/api/legacy/vault/add")
def legacy_add(r):
    salt = secrets.token_bytes(16)
    blob = base64.b64encode(salt + _lf(r.body["password"], salt).encrypt(json.dumps({"name": r.body["name"], "text": r.body["text"]}).encode())).decode()
    leg.update(lambda d: (d["items"].append({"id": secrets.token_hex(4), "name": r.body["name"][:80], "t": util.now(), "blob": blob}), _la(d, f"added vault item {r.body['name'][:40]}")))
    return {"ok": True}


@route("POST", "/api/legacy/vault/open")
def legacy_open(r):
    it = next((i for i in leg.load()["items"] if i["id"] == r.body["id"]), None)
    if not it:
        raise HttpError(404, "no such item")
    raw = base64.b64decode(it["blob"])
    try:
        out = json.loads(_lf(r.body["password"], raw[:16]).decrypt(raw[16:]))
    except Exception:
        raise HttpError(403, "wrong password")
    leg.update(lambda d: _la(d, f"opened vault item {it['name']}"))
    return out


@route("POST", "/api/legacy/vault/delete")
def legacy_del(r):
    leg.update(lambda d: (d.__setitem__("items", [i for i in d["items"] if i["id"] != r.body["id"]]), _la(d, "deleted vault item")))
    return {"ok": True}


def legacy_tick():
    d = leg.load()
    if d["enabled"] and not d["released"] and d["last_checkin"] and util.now() - d["last_checkin"] > d["inactive_days"] * 86400:
        leg.update(lambda x: (x.__setitem__("released", True), _la(x, "inactivity threshold reached: contacts notified")))
        try:
            from . import pim
            for c in d["contacts"]:
                if c.get("email") and c.get("consented"):
                    pim.send_mail(c["email"], "TRINITY emergency access notice",
                                  "You were named as a trusted contact. The owner has been inactive beyond their chosen period. "
                                  "Contact them directly; if they cannot respond, use the passphrase they gave you separately to open the emergency vault.")
        except Exception as e:
            audit("legacy.mail_error", repr(e), "legacy")
        notify("Emergency access released", "Trusted contacts were notified. Check in to cancel.", "warn", "legacy")


# ------------------------------------ Accessibility profiles ------------------------------------
acc = Store("accessibility", {"profiles": {"Default": {"scale": 1, "contrast": "normal", "motion": "full", "captions": False, "key_delay": 0, "focus_ring": False, "simple": False}},
                              "active": "Default"})
ACC_PRESETS = {"Low vision": {"scale": 1.4, "contrast": "high", "motion": "reduced", "captions": False, "key_delay": 0, "focus_ring": True, "simple": False},
               "Hearing": {"scale": 1, "contrast": "normal", "motion": "full", "captions": True, "key_delay": 0, "focus_ring": False, "simple": False},
               "Motor": {"scale": 1.15, "contrast": "normal", "motion": "reduced", "captions": False, "key_delay": 400, "focus_ring": True, "simple": True},
               "Focus": {"scale": 1.1, "contrast": "normal", "motion": "reduced", "captions": False, "key_delay": 0, "focus_ring": False, "simple": True},
               "Reading": {"scale": 1.25, "contrast": "normal", "motion": "reduced", "captions": False, "key_delay": 0, "focus_ring": True, "simple": True, "dyslexic_font": True}}


@route("GET", "/api/accessibility")
def acc_get(r):
    return {**acc.load(), "presets": ACC_PRESETS}


@route("POST", "/api/accessibility")
def acc_set(r):
    def f(d):
        if r.body.get("save"):
            d["profiles"][r.body["save"]["name"][:40]] = r.body["save"]["settings"]
        if r.body.get("activate") in d["profiles"]:
            d["active"] = r.body["activate"]
        if r.body.get("delete") and r.body["delete"] != "Default":
            d["profiles"].pop(r.body["delete"], None)
            if d["active"] == r.body["delete"]:
                d["active"] = "Default"
        if r.body.get("import"):
            d["profiles"].update(r.body["import"])
    acc.update(f)
    return acc_get(r)


def start_background():
    if os.environ.get("TRINITY_LAN") == "1":          # nearby discovery only when the user enabled LAN features
        threading.Thread(target=_discovery_listener, daemon=True).start()


start_background()
