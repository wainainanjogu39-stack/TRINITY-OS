#!/usr/bin/env python3
"""Unit tests: vault recovery key, Private Space (envelope encryption), fleet management."""
import os, sys, tempfile, json, base64, time
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="trinity-ent-"))
os.environ["TRINITY_HOME"] = str(tmp / "h"); os.environ["TRINITY_USER_DIR"] = str(tmp / "u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import util, pim, privatespace as P, fleet as F, system, gov
from trinity_core.util import HttpError
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1; print("  ok  ", name)
    else: bad += 1; print("  FAIL", name)
def code(fn, *a, **k):
    try: fn(*a, **k); return None
    except HttpError as e: return e.code
class R:
    def __init__(s, body=None): s.body = body or {}; s.q = {}; s.headers = {}

print("[vault recovery key]")
s = pim.wv_unlock(R({"password": "master-pass-1"}))["session"]
pim.wv_add(R({"session": s, "site": "ex.com", "user": "me", "password": "hunter2"}))
check("recovery needs correct password", code(pim.wv_rec_create, R({"password": "nope"})) == 403)
check("use before create refused", code(pim.wv_rec_use, R({"recovery_key": "X", "new": "another-master-2"})) == 409)
rk = pim.wv_rec_create(R({"password": "master-pass-1"}))["recovery_key"]
check("recovery key is 160-bit grouped base32", len(rk.replace("-", "")) == 32)
raw = (util.DATA / "stores" / "web_vault.json").read_text()
check("master password not stored in clear", "master-pass-1" not in raw and rk not in raw)
check("wrong recovery key refused", code(pim.wv_rec_use, R({"recovery_key": "AAAA-BBBB", "new": "another-master-2"})) == 403)
check("weak new password refused", code(pim.wv_rec_use, R({"recovery_key": rk, "new": "short"})) == 400)
res = pim.wv_rec_use(R({"recovery_key": rk.lower().replace("-", " "), "new": "another-master-2"}))
check("recovery resets master password", res["ok"] and res["items"] == 1)
check("old master rejected", code(pim.wv_unlock, R({"password": "master-pass-1"})) == 403)
s2 = pim.wv_unlock(R({"password": "another-master-2"}))["session"]
iid = pim.wv_list(R({"session": s2}))[0]["id"]
check("item survives recovery", pim.wv_get(R({"session": s2, "id": iid}))["password"] == "hunter2")
check("recovery key is single-use after rotation", code(pim.wv_rec_use, R({"recovery_key": rk, "new": "third-master-pass"})) == 409)

print("[private space]")
check("unlock before create -> 404", code(P.unlock, "x" * 12) == 404)
check("weak password refused", code(P.create, "short") == 400)
rec = P.create("space-password-1")
check("cannot create twice", code(P.create, "space-password-1") == 409)
tok = P.unlock("space-password-1")
secret = b"TOP SECRET payroll " * 100
P.put(tok, "payroll.csv", secret)
blob = b"".join(f.read_bytes() for f in (util.DATA / "private").glob("*.bin")) + (util.DATA / "private" / "meta.json").read_bytes()
check("nothing readable on disk", b"TOP SECRET" not in blob and b"payroll" not in blob)
check("round trip", P.get(tok, "payroll.csv") == secret and P.listing(tok)[0]["name"] == "payroll.csv")
check("file names stay out of the audit log", "payroll" not in json.dumps(util.audit_tail(100, "private.")))
for bad_name in ("", "../x", "a/b", "..", "a\\b"):
    check(f"bad name {bad_name!r}", code(P.put, tok, bad_name, b"x") == 400)
check("size limit", code(P.put, tok, "big", b"x" * (P.MAX_FILE + 1)) == 413)
check("wrong password refused", code(P.unlock, "wrong-password-1") == 403)
check("locked session refused", code(P.listing, "deadbeef") == 401)
for _ in range(4): code(P.unlock, "wrong-password-1")
check("brute force throttled", code(P.unlock, "space-password-1") == 429)
P._fails.update(n=0, until=0)
P.change_password("space-password-1", "space-password-2")
check("old session killed by password change", code(P.listing, tok) == 401)
check("old password refused", code(P.unlock, "space-password-1") == 403)
tok = P.unlock("space-password-2"); check("files survive password change", P.get(tok, "payroll.csv") == secret)
check("wrong recovery key refused", code(P.recover, "AAAA-AAAA", "space-password-3") == 403)
new_rec = P.recover(rec, "space-password-3")
check("recovery works and issues a new key", P.get(P.unlock("space-password-3"), "payroll.csv") == secret and new_rec != rec)
check("old recovery key dead", code(P.recover, rec, "space-password-4") == 403)
P.delete(P.unlock("space-password-3"), "payroll.csv"); check("delete removes data", not list((util.DATA / "private").glob("*.bin")))
meta = json.loads((util.DATA / "private" / "meta.json").read_text())
check("data key never stored unwrapped", "gAAAA" in meta["pw"]["blob"])

print("[fleet: enrollment]")
check("no org key yet", code(F.make_token) == 409)
pub = F.org_init(); check("org key created, 0600", len(base64.b64decode(pub)) == 32 and oct(F.KEYFILE.stat().st_mode)[-3:] == "600")
check("org init only once", code(F.org_init) == 409)
t = F.make_token("canary"); did = "dev-aaaaaaaa"
check("bad token refused", code(F.enroll, "nope", did, "x", {}) == 403)
check("invalid device id refused", code(F.enroll, t, "../x", "x", {}) == 400)
t = F.make_token("canary")
res = F.enroll(t, did, "laptop-1", {"os": "TRINITY", "cpus": 4, "evil": "x", "mem_mb": 8000})
check("enrolled with secret + org key", res["device_secret"] and res["org_pub"] == pub and res["ring"] == "canary")
check("token is one-time", code(F.enroll, t, "dev-bbbbbbbb", "y", {}) == 403)
check("unknown inventory keys dropped", "evil" not in F.srv.load()["devices"][did]["inventory"])
check("secret stored only hashed", res["device_secret"] not in (util.DATA / "stores" / "fleet_server.json").read_text())
check("wrong device secret refused", code(F.checkin, did, "wrong") == 403)
check("unknown device refused", code(F.checkin, "dev-zzzzzzzz", "x") == 403)
t2 = F.make_token("broad"); F.srv.update(lambda d: [v.__setitem__("exp", time.time() - 1) for v in d["tokens"].values()])
check("expired token refused", code(F.enroll, t2, "dev-cccccccc", "z", {}) == 403)
F.device_enroll_result(did, res)

print("[fleet: signed profiles]")
check("unmanageable setting refused", code(F.publish_profile, "x", {"setup_done": True}) == 400)
check("org cannot force telemetry on", code(F.publish_profile, "x", {"telemetry": "on"}) == 400)
check("bad value refused", code(F.publish_profile, "x", {"autolock_minutes": 0}) == 400)
check("bool is not an int", code(F.publish_profile, "x", {"autolock_minutes": True}) == 400)
check("unknown block rule refused", code(F.publish_profile, "x", {"blocked": ["everything"]}) == 400)
p1 = F.publish_profile("baseline", {"autolock_minutes": 5, "update_channel": "stable", "blocked": ["terminal"]})
out = F.checkin(did, res["device_secret"], F.device_inventory(), F.compliance())
check("checkin delivers profile", out["profile"]["body"]["version"] == 1)
tampered = json.loads(json.dumps(p1)); tampered["body"]["settings"]["autolock_minutes"] = 240
check("tampered profile rejected", code(F.apply_profile, tampered) == 403)
other = F.publish_profile("p", {"autolock_minutes": 7})   # v2, sign ok
forged = json.loads(json.dumps(other)); forged["sig"] = p1["sig"]
check("signature from another profile rejected", code(F.apply_profile, forged) == 403)
check("profile applied", F.apply_profile(p1)["applied"] == 1 and system.settings.load()["autolock_minutes"] == 5)
check("blocked rules enforced via gov policy", gov.store.load()["blocked"] == ["terminal"])
check("replay refused", code(F.apply_profile, p1) == 409)
check("newer profile applies", F.apply_profile(other)["applied"] == 2 and system.settings.load()["autolock_minutes"] == 7)
check("rollback to older profile refused", code(F.apply_profile, p1) == 409)
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
evil = {"body": {"version": 99, "name": "evil", "ring": None, "settings": {"autolock_minutes": 1}, "issued": 0}}
evil["sig"] = base64.b64encode(Ed25519PrivateKey.generate().sign(F._canon(evil["body"]))).decode()
check("profile signed by another key rejected", code(F.apply_profile, evil) == 403)
ring_prof = F.publish_profile("broad only", {"autolock_minutes": 9}, "broad")
check("ring-scoped profile not sent to other ring", F.checkin(did, res["device_secret"])["profile"]["body"]["version"] == 2)
check("canary device does not get broad profile", F.checkin(did, res["device_secret"])["profile"]["body"]["ring"] is None)
check("profile audit events exist", len(util.audit_tail(100, "fleet.profile_")) >= 5)

print("[fleet: patch rings]")
ids = {}
for ring, n in (("canary", 3), ("broad", 1)):
    for i in range(n):
        d_ = f"{ring}-dev-{i:04d}x"; tk = F.make_token(ring); r_ = F.enroll(tk, d_, d_, {}); ids[d_] = (r_["device_secret"], ring)
check("no directive before a release", F.checkin(did, res["device_secret"])["update"] is None)
F.set_release("9.9.9", {"early": 3600, "broad": 7200})
check("canary gets update immediately", F.checkin(did, res["device_secret"])["update"] == {"install_version": "9.9.9"})
bd = [k for k, v in ids.items() if v[1] == "broad"][0]
check("broad ring waits for its delay", F.checkin(bd, ids[bd][0])["update"] is None)
F.srv.update(lambda d: d["release"].__setitem__("t", time.time() - 8000))
check("broad ring gets it after the delay", F.checkin(bd, ids[bd][0])["update"] == {"install_version": "9.9.9"})
cds = [k for k, v in ids.items() if v[1] == "canary"]
F.checkin(cds[0], ids[cds[0]][0], update_result={"version": "9.9.9", "ok": False})
check("a single failure report does not pause (needs >= 2 reporters)", not F.srv.load()["rings_paused"])
F.checkin(did, res["device_secret"], update_result={"version": "9.9.9", "ok": True})
check("1 of 2 failed (>=25%) pauses the rollout", F.srv.load()["rings_paused"])
check("paused rollout sends no directive", F.checkin(bd, ids[bd][0])["update"] is None)
st = F.fleet_status(); check("status counts devices and rings", st["devices"] == 5 and st["rings"]["canary"] == 4 and st["rollout_paused"])
F.srv.update(lambda d: d.__setitem__("rings_paused", False)); check("resume works", F.checkin(bd, ids[bd][0])["update"] is not None)

print("[fleet: compliance + remote support]")
c = F.compliance(); check("compliance has named checks, no paths", {x["check"] for x in c} >= {"audit_chain", "disk_free_over_10pct"} and all(set(x) == {"check", "ok"} for x in c))
F.checkin(did, res["device_secret"], compliance=c)
check("manager stores compliance", F.srv.load()["devices"][did]["compliance"])
check("no support session by default", not F.support_active() and code(F.support_diagnostics, "x") == 403)
check("support length bounded", code(F.support_grant, 0) == 400 and code(F.support_grant, 61) == 400)
g = F.support_grant(5); check("grant is visible", F.support_active())
check("wrong support token refused", code(F.support_diagnostics, "nope") == 403)
d_ = F.support_diagnostics(g["token"])
check("diagnostics are read-only data without secrets", "health" in d_ and not any(x in json.dumps(d_) for x in ("hunter2", "master-pass", "another-master", "space-password", rk, rec, res["device_secret"], "payroll")))
F.dev.update(lambda d: d["support"].__setitem__("until", time.time() - 1))
check("support expires automatically", code(F.support_diagnostics, g["token"]) == 403 and not F.support_active())
g = F.support_grant(5); F.support_revoke(); check("user can revoke", code(F.support_diagnostics, g["token"]) == 403)
check("support events audited", len(util.audit_tail(100, "fleet.support_")) >= 5)
check("audit chain intact", util.audit_verify()["ok"])
print(f"\n{ok} passed, {bad} failed"); sys.exit(1 if bad else 0)
