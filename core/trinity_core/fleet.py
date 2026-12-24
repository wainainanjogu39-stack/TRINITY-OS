# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY Fleet: enterprise enrollment, signed configuration profiles, patch rings, compliance and consent-based remote support.

Two roles live in this module (separate stores): the FLEET MANAGER (an organisation's Core, admin routes need step-up
confirmation) and the DEVICE AGENT (any enrolled Core). Trust model:
  * The manager owns an Ed25519 org key. Devices learn the org PUBLIC key at enrollment (one-time, expiring token).
  * Profiles are signed canonical JSON with a monotonically increasing version; devices verify the signature, refuse
    replays/rollbacks, and re-validate a strict allowlist of settings locally. A profile can never run code.
  * Device calls use a per-device secret (only its hash is stored). Everything is audited ("fleet.*").
  * Remote support is read-only diagnostics, user-granted, time-limited (<= 60 min), visible, and revocable.
Network transport between devices and manager is the caller's job (run the manager with --host on a trusted LAN/VPN, TLS
terminated by a reverse proxy). This module does not implement remote control, MDM-style wipe, or identity-provider/MFA integration."""
import base64, hashlib, json, secrets, time
from . import util
from .app import route
from .util import DATA, HttpError, Store, audit, notify, now

API = "/api/fleet/v1"
srv = Store("fleet_server", {"devices": {}, "tokens": {}, "profiles": [], "release": None, "rings_paused": False})
dev = Store("fleet_device", {"enrolled": False, "org_pub": None, "device_id": None, "secret": None, "applied_version": 0, "support": None})
RINGS = {"canary": 0, "early": 86400, "broad": 3 * 86400}          # default delay after release, seconds
ALLOWED_SETTINGS = {"update_channel": ("stable", "preview", "developer"), "update_policy": ("notify", "auto", "manual"),
                    "autolock_minutes": range(1, 241), "telemetry": ("off",)}      # org cannot force telemetry on
ALLOWED_BLOCK = ("terminal", "web", "store", "sharing")
FAIL_PAUSE_RATIO = 0.25                                            # pause a rollout when >=25% of reporters in a ring failed
MAX_DEVICES = 10000
KEYFILE = DATA / "fleet_org.key"


def _canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":")).encode()


def _h(s):
    return hashlib.sha256(s.encode()).hexdigest()


# ------------------------------------------------------------------ manager: org key, tokens, enrollment
def org_init():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization as S
    if KEYFILE.exists():
        raise HttpError(409, "organisation key already exists")
    k = Ed25519PrivateKey.generate()
    KEYFILE.write_bytes(k.private_bytes(S.Encoding.Raw, S.PrivateFormat.Raw, S.NoEncryption()))
    KEYFILE.chmod(0o600)
    audit("fleet.org_init", "", "fleet")
    return org_pub()


def _key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    if not KEYFILE.exists():
        raise HttpError(409, "run organisation init first")
    return Ed25519PrivateKey.from_private_bytes(KEYFILE.read_bytes())


def org_pub():
    from cryptography.hazmat.primitives import serialization as S
    return base64.b64encode(_key().public_key().public_bytes(S.Encoding.Raw, S.PublicFormat.Raw)).decode()


def make_token(ring="broad", ttl=86400):
    if ring not in RINGS:
        raise HttpError(400, "unknown ring")
    _key()                                                   # an organisation key must exist before devices can enroll
    tok = secrets.token_urlsafe(24)
    exp = now() + max(60, min(int(ttl), 7 * 86400))
    srv.update(lambda d: (d["tokens"].update({_h(tok): {"ring": ring, "exp": exp}}),
                          [d["tokens"].pop(k) for k in [k for k, v in d["tokens"].items() if v["exp"] < now()]]))
    audit("fleet.token_created", {"ring": ring}, "fleet")
    return tok


def enroll(token, device_id, name, inventory):
    """Manager side. One-time token; returns this device's secret and the org public key."""
    did = str(device_id)
    if not 8 <= len(did) <= 64 or not did.replace("-", "").isalnum():
        raise HttpError(400, "invalid device id")
    secret = secrets.token_urlsafe(32)

    def f(d):
        t = d["tokens"].pop(_h(str(token)), None)            # consumed even if later checks fail
        if not t or t["exp"] < now():
            raise HttpError(403, "invalid or expired enrollment token")
        if did in d["devices"]:
            raise HttpError(409, "device already enrolled")
        if len(d["devices"]) >= MAX_DEVICES:
            raise HttpError(409, "fleet is full")
        d["devices"][did] = {"name": str(name)[:60], "ring": t["ring"], "secret": _h(secret), "enrolled": now(), "last_seen": now(),
                             "inventory": _clean_inv(inventory), "applied_version": 0, "update": None, "compliance": []}
    srv.update(f)
    audit("fleet.enrolled", {"device": did}, "fleet")
    return {"device_secret": secret, "org_pub": org_pub(), "ring": srv.load()["devices"][did]["ring"]}


def _clean_inv(i):
    i = i if isinstance(i, dict) else {}
    return {k: (str(i[k])[:80] if not isinstance(i[k], (int, float)) else i[k]) for k in ("os", "version", "arch", "cpus", "mem_mb", "disk_free_pct") if k in i}


def _auth_device(did, secret):
    d = srv.load()["devices"].get(str(did))
    if not d or not secrets.compare_digest(d["secret"], _h(str(secret))):
        audit("fleet.auth_failed", {"device": str(did)[:64]}, "fleet")
        raise HttpError(403, "device not recognised")
    return d


# ------------------------------------------------------------------ manager: signed profiles, release rings
def validate_settings(s):
    """Shared by signer and device: strict allowlist. Returns a cleaned dict or raises."""
    if not isinstance(s, dict):
        raise HttpError(400, "settings must be an object")
    out = {}
    for k, v in s.items():
        if k == "blocked":
            if not isinstance(v, list) or any(x not in ALLOWED_BLOCK for x in v):
                raise HttpError(400, f"blocked may only contain {ALLOWED_BLOCK}")
            out[k] = sorted(set(v))
        elif k in ALLOWED_SETTINGS:
            ok = v in ALLOWED_SETTINGS[k] if not isinstance(ALLOWED_SETTINGS[k], range) else (isinstance(v, int) and not isinstance(v, bool) and v in ALLOWED_SETTINGS[k])
            if not ok:
                raise HttpError(400, f"invalid value for {k}")
            out[k] = v
        else:
            raise HttpError(400, f"setting '{k}' cannot be managed")
    return out


def publish_profile(name, settings, ring=None):
    st = validate_settings(settings)
    if ring is not None and ring not in RINGS:
        raise HttpError(400, "unknown ring")
    d = srv.load()
    ver = max([p["body"]["version"] for p in d["profiles"]], default=0) + 1
    body = {"version": ver, "name": str(name)[:60], "ring": ring, "settings": st, "issued": now()}
    sig = base64.b64encode(_key().sign(_canon(body))).decode()
    srv.update(lambda x: x["profiles"].append({"body": body, "sig": sig}))
    audit("fleet.profile_published", {"version": ver, "ring": ring, "keys": sorted(st)}, "fleet")
    return {"body": body, "sig": sig}


def set_release(version, delays=None):
    delays = {**RINGS, **(delays or {})}
    if any(not isinstance(v, int) or v < 0 for v in delays.values()):
        raise HttpError(400, "ring delays must be non-negative integers (seconds)")
    srv.update(lambda d: d.update(release={"version": str(version)[:20], "t": now(), "delays": delays}, rings_paused=False))
    audit("fleet.release_set", {"version": version, "delays": delays}, "fleet")


def _ring_stats(d, ring):
    rep = [v["update"] for v in d["devices"].values() if v["ring"] == ring and v["update"] and v["update"].get("version") == (d["release"] or {}).get("version")]
    return len(rep), sum(1 for u in rep if not u["ok"])


def checkin(did, secret, inventory=None, compliance=None, update_result=None):
    """Device -> manager. Returns what the device should do now: newest signed profile for it and an update directive."""
    _auth_device(did, secret)

    def f(d):
        dv = d["devices"][did]
        dv["last_seen"] = now()
        if inventory is not None:
            dv["inventory"] = _clean_inv(inventory)
        if isinstance(compliance, list):
            dv["compliance"] = [{"check": str(c.get("check"))[:40], "ok": bool(c.get("ok"))} for c in compliance[:30] if isinstance(c, dict)]
        if isinstance(update_result, dict) and "version" in update_result:
            dv["update"] = {"version": str(update_result["version"])[:20], "ok": bool(update_result.get("ok")), "t": now()}
            n, bad = _ring_stats(d, dv["ring"])                     # automatic halt on a failing ring
            if d["release"] and n >= 2 and bad / n >= FAIL_PAUSE_RATIO and not d["rings_paused"]:
                d["rings_paused"] = True
                audit("fleet.rollout_paused", {"ring": dv["ring"], "failed": bad, "reported": n}, "fleet")
        return dict(dv), d["release"], d["rings_paused"], d["profiles"]
    dv, rel_, paused, profiles = srv.update(f)
    mine = [p for p in profiles if p["body"]["ring"] in (None, dv["ring"])]
    profile = max(mine, key=lambda p: p["body"]["version"], default=None)
    directive = None
    if rel_ and not paused and now() >= rel_["t"] + rel_["delays"].get(dv["ring"], 0):
        directive = {"install_version": rel_["version"]}
    return {"profile": profile if profile and profile["body"]["version"] > 0 else None, "update": directive, "paused": paused}


def fleet_status():
    d = srv.load()
    devs = d["devices"]
    return {"devices": len(devs), "rings": {r: sum(1 for v in devs.values() if v["ring"] == r) for r in RINGS},
            "noncompliant": sorted(k for k, v in devs.items() if any(not c["ok"] for c in v["compliance"])),
            "stale": sorted(k for k, v in devs.items() if now() - v["last_seen"] > 7 * 86400),
            "release": d["release"], "rollout_paused": d["rings_paused"],
            "devices_detail": [{"id": k, "name": v["name"], "ring": v["ring"], "last_seen": v["last_seen"], "inventory": v["inventory"],
                                "applied_version": v["applied_version"], "update": v["update"]} for k, v in sorted(devs.items())]}


# ------------------------------------------------------------------ device agent
def compliance():
    """Local checks reported to the manager. Contains no file names or personal data."""
    from . import aimanager
    h = aimanager.health()
    ci = h["code_integrity"]
    return [{"check": "audit_chain", "ok": bool(h["audit"]["ok"])}, {"check": "disk_free_over_10pct", "ok": h["disk_free_pct"] >= 10},
            {"check": "code_integrity", "ok": not ci or not (ci["missing"] or ci["changed"])},
            {"check": "recent_restore_point", "ok": bool(h["last_checkpoint"]) and now() - h["last_checkpoint"] < 7 * 86400},
            {"check": "no_update_on_trial", "ok": not h["update_pending"]}]


def device_inventory():
    import platform, os
    from . import system
    return {"os": platform.platform()[:80], "version": util.VERSION, "arch": platform.machine(), "cpus": os.cpu_count(),
            "disk_free_pct": round(100 * util.free_bytes(DATA) / __import__("shutil").disk_usage(DATA).total, 1)}


def device_enroll_result(device_id, res):
    dev.save({**dev.load(), "enrolled": True, "org_pub": res["org_pub"], "device_id": device_id, "secret": res["device_secret"], "applied_version": 0})
    audit("fleet.device_enrolled", {"id": device_id}, "fleet")


def apply_profile(p):
    """Device side. Verifies the org signature, refuses replays/rollbacks, re-validates settings, then applies."""
    st = dev.load()
    if not st["enrolled"]:
        raise HttpError(409, "device is not enrolled")
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(st["org_pub"])).verify(base64.b64decode(p["sig"]), _canon(p["body"]))
    except Exception:
        audit("fleet.profile_rejected", {"reason": "bad signature"}, "fleet")
        raise HttpError(403, "profile signature invalid - refusing")
    body = p["body"]
    if not isinstance(body.get("version"), int) or body["version"] <= st["applied_version"]:
        audit("fleet.profile_rejected", {"reason": "not newer", "version": body.get("version")}, "fleet")
        raise HttpError(409, "profile is not newer than the applied one")
    s = validate_settings(body["settings"])
    from . import system, gov
    blocked = s.pop("blocked", None)
    if s:
        system.settings.update(lambda d: d.update(s))
    if blocked is not None:
        gov.store.update(lambda d: d.__setitem__("blocked", blocked))
    dev.update(lambda d: d.__setitem__("applied_version", body["version"]))
    audit("fleet.profile_applied", {"version": body["version"], "keys": sorted(list(s) + (["blocked"] if blocked is not None else []))}, "fleet")
    notify("Managed by your organisation", f"Configuration profile v{body['version']} applied", "info", "fleet")
    return {"applied": body["version"]}


def support_grant(minutes):
    """The device owner starts a visible, time-limited, read-only diagnostics session."""
    m = int(minutes)
    if not 1 <= m <= 60:
        raise HttpError(400, "support sessions last 1-60 minutes")
    tok = secrets.token_urlsafe(18)
    s = {"hash": _h(tok), "until": now() + m * 60, "scope": "read-only diagnostics"}
    dev.update(lambda d: d.__setitem__("support", s))
    audit("fleet.support_granted", {"minutes": m, "scope": s["scope"]}, "fleet")
    notify("Remote support is ACTIVE", f"Read-only diagnostics for {m} minutes. Revoke any time in System Manager.", "warn", "fleet")
    return {"token": tok, "until": s["until"], "scope": s["scope"]}


def support_revoke():
    dev.update(lambda d: d.__setitem__("support", None))
    audit("fleet.support_revoked", "", "fleet")


def support_active():
    s = dev.load()["support"]
    return bool(s and s["until"] > now())


def support_diagnostics(token):
    s = dev.load()["support"]
    if not s or s["until"] < now() or not secrets.compare_digest(s["hash"], _h(str(token))):
        audit("fleet.support_denied", "", "fleet")
        raise HttpError(403, "no active support session")
    from . import aimanager
    audit("fleet.support_read", "", "fleet")
    return {"health": aimanager.health(), "compliance": compliance(), "audit_tail": util.audit_tail(100), "inventory": device_inventory(),
            "note": "read-only; no files, credentials or vault contents are included"}


# ------------------------------------------------------------------ HTTP: manager (admin) and device (own auth)
@route("POST", API + "/org/init", level="admin")
def api_org_init(r):
    return {"org_pub": org_init()}


@route("POST", API + "/tokens", level="admin")
def api_token(r):
    return {"token": make_token(r.body.get("ring", "broad"), r.body.get("ttl", 86400))}


@route("POST", API + "/profiles", level="admin")
def api_profile(r):
    return publish_profile(r.body.get("name", "Profile"), r.body.get("settings", {}), r.body.get("ring"))


@route("POST", API + "/release", level="admin")
def api_release(r):
    set_release(r.body.get("version", ""), r.body.get("delays"))
    return {"ok": True}


@route("POST", API + "/resume", level="admin")
def api_resume(r):
    srv.update(lambda d: d.__setitem__("rings_paused", False))
    audit("fleet.rollout_resumed", "", "fleet")
    return {"ok": True}


@route("GET", API + "/devices")
def api_devices(r):
    return fleet_status()


@route("GET", API + "/export", level="admin")
def api_export(r):
    return {"status": fleet_status(), "audit": util.audit_tail(2000, "fleet.")}


@route("POST", API + "/enroll", public=True)
def api_enroll(r):
    return enroll(r.body.get("token", ""), r.body.get("device_id", ""), r.body.get("name", ""), r.body.get("inventory"))


@route("POST", API + "/checkin", public=True)
def api_checkin(r):
    return checkin(str(r.body.get("device_id", "")), r.body.get("secret", ""), r.body.get("inventory"), r.body.get("compliance"), r.body.get("update_result"))


@route("GET", "/api/fleet/device")
def api_device_status(r):
    s = dev.load()
    return {"enrolled": s["enrolled"], "device_id": s["device_id"], "applied_version": s["applied_version"], "support_active": support_active(),
            "compliance": compliance()}


@route("POST", "/api/fleet/device/enroll-result", level="admin")
def api_dev_enroll(r):
    device_enroll_result(str(r.body["device_id"]), r.body)
    return {"ok": True}


@route("POST", "/api/fleet/device/apply-profile", level="admin")
def api_apply(r):
    return apply_profile(r.body)


@route("POST", "/api/fleet/support/grant")
def api_sgrant(r):
    return support_grant(r.body.get("minutes", 15))


@route("POST", "/api/fleet/support/revoke")
def api_srevoke(r):
    support_revoke()
    return {"ok": True}


@route("POST", "/api/fleet/support/diagnostics", public=True)
def api_sdiag(r):
    return support_diagnostics(r.body.get("token", ""))
