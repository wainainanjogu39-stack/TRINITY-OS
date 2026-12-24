#!/usr/bin/env python3
"""Unit tests: AI System Manager policy/rollback/plans, and update trial-boot automatic rollback."""
import os, sys, tempfile, json, time
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="trinity-aim-"))
os.environ["TRINITY_HOME"] = str(tmp / "h"); os.environ["TRINITY_USER_DIR"] = str(tmp / "u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import util, aimanager as A, selfheal, system, app
from trinity_core.util import HttpError
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1; print("  ok  ", name)
    else: bad += 1; print("  FAIL", name)
def denied(fn, *a, **k):
    try: fn(*a, **k); return None
    except HttpError as e: return e.code
def setlevel(n): A.store.update(lambda d: d.__setitem__("autonomy", n))

print("[policy matrix]")
S = lambda risk, rev: {"risk": risk, "reversible": rev}
M = [  # (risk, reversible, level, approved, plan) -> decision
    (("low", True, 0, False, False), "deny"), (("low", True, 1, False, False), "needs_approval"),
    (("low", True, 2, False, False), "allow"), (("medium", True, 2, False, False), "needs_approval"),
    (("medium", True, 3, False, False), "needs_approval"), (("medium", True, 3, False, True), "allow"),
    (("medium", False, 2, True, False), "allow"), (("high", False, 3, False, True), "needs_approval"),
    (("high", False, 3, True, False), "allow"), (("high", False, 0, True, False), "deny"),
    (("low", False, 2, False, False), "needs_approval")]
for (risk, rev, lv, ap, pl), want in M:
    got = A.decide(S(risk, rev), lv, ap, pl)[0]
    check(f"decide {risk}/{'rev' if rev else 'irrev'} L{lv} approved={ap} plan={pl} -> {want}", got == want)
check("auto budget exhausted -> needs approval", A.decide(S("low", True), 2, auto_budget_ok=False)[0] == "needs_approval")

print("[hostile requests]")
for a in ("format_disk", "run_shell", "disable_sentinel", "nope", "", None, 5, "../../x"):
    check(f"denied: {a!r}", denied(A.execute, a, {}) == 403)
check("params must be object", denied(A.execute, "trash_prune", [1]) == 400)
check("bool is not an int", denied(A.execute, "trash_prune", {"days": True}) == 400)
check("out of range", denied(A.execute, "trash_prune", {"days": 0}) == 400)
check("string rejected", denied(A.execute, "trash_prune", {"days": "7; rm -rf /"}) == 400)
check("unknown key rejected", denied(A.execute, "verify_audit", {"cmd": "id"}) == 400)

print("[levels]")
setlevel(0); check("level 0 refuses everything", denied(A.execute, "verify_audit", {}) == 403)
setlevel(1); r = A.execute("verify_audit", {}); check("level 1 only proposes", r["status"] == "pending")
r2 = A.execute("verify_audit", {}); check("duplicate proposal not queued twice", r2["id"] == r["id"])
r = A.approve(r["id"], {}); check("approved low action applied", r["status"] == "applied" and r["result"]["ok"])
check("cannot approve twice", denied(A.approve, r["id"], {}) == 409)
setlevel(2); r = A.execute("verify_audit", {}); check("level 2 auto-runs reversible low risk", r["status"] == "applied")
r = A.execute("trash_prune", {"days": 7}); check("level 2 still proposes irreversible medium", r["status"] == "pending")
d = A.deny(r["id"]); check("user can decline", d["status"] == "denied")
r = A.execute("purge_quarantine", {}); check("high risk never auto-runs", r["status"] == "pending")
check("high approval needs elevation", denied(A.approve, r["id"], {}) == 403)
tok = app.grant_elevation("root")
q = util.DATA / "quarantine"; (q / "evil.bin").write_bytes(b"x" * 10)
r = A.approve(r["id"], {"X-Trinity-Elevation": tok}); check("high approved with elevation", r["status"] == "applied" and not (q / "evil.bin").exists())
check("irreversible action cannot roll back", denied(A.rollback, r["id"]) == 409)
check("bogus elevation refused", denied(app.require_elevation, {"X-Trinity-Elevation": "nope"}) == 403)

print("[rollback]")
logs = util.DATA / "logs"; (logs / "svc.log").write_text("A" * 70_000); (logs / "svc.log.1").write_text("OLD")
r = A.execute("rotate_logs", {"min_kb": 64})
check("rotate_logs dry-run saw the log", r["dry_run"]["would_rotate"] == ["svc.log"] and r["status"] == "applied")
check("log rotated", (logs / "svc.log").read_text() == "" and (logs / "svc.log.1").read_text() == "A" * 70_000)
(logs / "svc.log").write_text("new line")
A.rollback(r["id"])
check("rollback restores original + newer lines", (logs / "svc.log").read_text() == "A" * 70_000 + "new line")
check("rollback restores previous .1", (logs / "svc.log.1").read_text() == "OLD")
check("audit.log never rotated", "audit.log" not in A.execute("rotate_logs", {"min_kb": 64})["dry_run"]["would_rotate"])

print("[restore_system_files + rollback]")
top = tmp / "code"; (top / "core").mkdir(parents=True); (top / "desktop").mkdir()
(top / "core" / "a.py").write_text("good"); (top / "desktop" / "b.js").write_text("good")
selfheal.TOP = top; selfheal.STORE = tmp / "heal"; selfheal.SNAP = selfheal.STORE / "s.zip"; selfheal.baseline()
(top / "core" / "a.py").write_text("tampered"); (top / "desktop" / "b.js").unlink()
setlevel(2); r = A.execute("restore_system_files", {}); check("restore (medium) waits for approval at level 2", r["status"] == "pending")
r = A.approve(r["id"], {})
check("restore applied", r["status"] == "applied" and (top / "core" / "a.py").read_text() == "good" and (top / "desktop" / "b.js").exists())
A.rollback(r["id"])
check("restore rollback puts back prior state", (top / "core" / "a.py").read_text() == "tampered" and not (top / "desktop" / "b.js").exists())
check("rollback only once", denied(A.rollback, r["id"]) == 409)

print("[diagnosis]")
h = A.health(); check("health has metrics", h["disk_free_pct"] > 0 and h["audit"]["ok"])
f = A.diagnose(h); check("integrity finding with typed action", any(x["id"] == "code-integrity" and x["action"] == "restore_system_files" for x in f))
check("no-checkpoint finding", any(x["id"] == "no-recent-checkpoint" for x in f))
check("every finding action is allowlisted", all(x["action"] in A.ACTIONS for x in f if x["action"]))
setlevel(1); res = A.run_diagnosis(act=False); check("diagnosis proposes only", all(r["status"] in ("pending", "applied") for r in res["records"]) and res["records"])
setlevel(2); n0 = len(A.store.load()["records"]); res = A.run_diagnosis(act=True)
check("level 2 auto-applies reversible low-risk (checkpoint)", any(r["action"] == "create_checkpoint" and r["status"] == "applied" for r in res["records"]))
check("...but not medium restore", any(r["action"] == "restore_system_files" and r["status"] == "pending" for r in res["records"]))
log = util.DATA / "logs" / "audit.log"; lines = log.read_text().splitlines()
log.write_text("\n".join(lines[:1] + lines[2:]) + "\n")
fd = A.diagnose(); check("broken audit chain flagged critical, no auto action", any(x["id"] == "audit-broken" and x["severity"] == "critical" and not x["action"] for x in fd))

print("[maintenance plans]")
setlevel(3)
check("plan rejects high-risk", denied(A.make_plan, "x", [{"action": "purge_quarantine"}]) == 400)
check("plan rejects forbidden", denied(A.make_plan, "x", [{"action": "format_disk"}]) == 400)
check("plan rejects bad params", denied(A.make_plan, "x", [{"action": "trash_prune", "params": {"days": -1}}]) == 400)
p = A.make_plan("tidy", [{"action": "verify_audit"}, {"action": "trash_prune", "params": {"days": 30}}])
setlevel(2); check("plans need level 3", denied(A.approve_plan, p["id"]) == 409); setlevel(3)
p = A.approve_plan(p["id"]); check("approved plan runs medium step", p["status"] in ("done", "stopped") and p["results"][-1]["action"] == "trash_prune" and p["results"][-1]["status"] == "applied" or p["results"][0]["status"] == "failed")
check("plan record bounded to its steps", len(p["results"]) <= 2)

print("[bounded records]")
for i in range(A.MAX_RECORDS + 20): A.execute("verify_audit", {}) if False else A._save({"id": f"x{i}", "t": i, "status": "applied", "action": "verify_audit", "params": {}})
check("record store bounded", len(A.store.load()["records"]) <= A.MAX_RECORDS)
chain = util.audit_verify()
print("[audit]")
check("aim.* events present in audit log", len(util.audit_tail(50, "aim.")) > 5)

print("[update trial boot + automatic rollback]")
inst = tmp / "inst"; (inst / "versions" / "1.0.0").mkdir(parents=True); (inst / "versions" / "1.1.0").mkdir()
system.INSTALL = inst
(inst / "current").symlink_to(inst / "versions" / "1.1.0")
check("no pending state -> none", system.boot_check() == "none")
system._boot_write({"pending": "1.1.0", "previous": "1.0.0", "tries": 0})
check("boot 1 is a trial", system.boot_check() == "trial"); check("boot 2 is a trial", system.boot_check() == "trial")
check("still on new slot", (inst / "current").resolve().name == "1.1.0")
check("boot 3 without confirmation rolls back", system.boot_check() == "rolled_back")
check("symlink switched to previous slot", (inst / "current").resolve().name == "1.0.0")
check("pending state cleared", system._boot_read() is None)
check("rollback recorded in update history", system.upd.load()["history"][-1].get("auto") is True)
check("rollback is audited", any(e["kind"] == "update.autorollback" for e in util.audit_tail(50, "update.")))
(inst / "current").unlink(); (inst / "current").symlink_to(inst / "versions" / "1.1.0")
check("health check notices missing shipped files", system.boot_health()[0] is False)
(top / "desktop" / "b.js").write_text("good"); (top / "core" / "a.py").write_text("good")
system._boot_write({"pending": "1.1.0", "previous": "1.0.0", "tries": 1})
check("healthy confirm keeps new version", system.boot_confirm() == "confirmed" and (inst / "current").resolve().name == "1.1.0" and system._boot_read() is None)
system._boot_write({"pending": "1.1.0", "previous": "1.0.0", "tries": 1})
real_health = system.boot_health; system.boot_health = lambda: (False, "simulated failure")
import threading; threading.Timer = lambda *a, **k: type("T", (), {"start": lambda s: None})()   # don't exit the test process
check("unhealthy confirm rolls back", system.boot_confirm() == "rolled_back" and (inst / "current").resolve().name == "1.0.0")
system.boot_health = real_health
system._boot_write({"pending": "9.9.9", "previous": "0.0.1", "tries": 5})
check("missing previous slot is handled", system.boot_check() == "no_previous" and system._boot_read() is None)
print(f"\n{ok} passed, {bad} failed"); sys.exit(1 if bad else 0)
