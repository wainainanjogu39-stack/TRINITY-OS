# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY Autonomous System Intelligence Engine (blueprint section 10).

A policy-controlled system manager, NOT an unrestricted root agent:
  Health Monitor -> Diagnostic Engine -> Policy Engine -> Repair Orchestrator -> verification -> audit trail.
  * Only typed actions from the ACTIONS allowlist can run; there is no shell or free-form command path.
  * Every request is validated, classified by risk, and decided by decide() against the autonomy level.
  * Every applied action has a dry-run, a checkpoint and (where reversible) a rollback.
  * High-risk actions always need explicit user approval plus administrator step-up confirmation.
  * Everything lands in the hash-chained audit log (kind "aim.*"). No data leaves the machine.
Rule-based (no model needed); an optional local model could later feed diagnose() but never bypass decide().
"""
import json, os, shutil, secrets, threading, time
from pathlib import Path
from . import util
from .app import route, require_elevation
from .util import DATA, HttpError, Store, audit, notify, now

store = Store("aimanager", {"autonomy": 1, "records": [], "plans": [], "last_tick": 0})
CK = DATA / "aimanager"
CK.mkdir(parents=True, exist_ok=True)

LEVELS = {0: "Observe and report", 1: "Recommend actions", 2: "Auto-run reversible low-risk actions",
          3: "Execute approved maintenance plans"}
FORBIDDEN = {"format_disk", "disable_sentinel", "disable_firewall", "change_account", "rotate_keys", "delete_all",
             "flash_firmware", "run_shell", "disable_protection", "install_driver"}
MAX_AUTO_PER_HOUR = 20          # bounded autonomy
MAX_RECORDS = 300
_lock = threading.RLock()


# ------------------------------------------------------------------ typed repair actions
def _p_int(lo, hi, default):
    return ("int", lo, hi, default)


def _check_params(spec, params):
    """Strict schema: unknown keys, wrong types and out-of-range values are rejected (never coerced)."""
    if not isinstance(params, dict):
        raise HttpError(400, "params must be an object")
    schema = spec["params"]
    extra = set(params) - set(schema)
    if extra:
        raise HttpError(400, f"unknown parameter(s): {', '.join(sorted(extra))}")
    out = {}
    for k, (typ, lo, hi, default) in schema.items():
        v = params.get(k, default)
        if typ == "int":
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise HttpError(400, f"{k} must be an integer {lo}..{hi}")
        out[k] = v
    return out


def _a_verify_audit(p, ck, dry):
    return util.audit_verify()


def _a_checkpoint(p, ck, dry):
    if dry:
        return {"would": "create a System Time Machine checkpoint"}
    from . import vault
    cp = vault.checkpoint("Created by System Manager", "manual")
    (ck / "meta.json").write_text(json.dumps({"id": cp["id"]}))
    return {"checkpoint": cp["id"], "files": cp["files"]}


def _r_checkpoint(ck):
    from . import vault
    m = json.loads((ck / "meta.json").read_text())
    (vault.SNAP / f"{Path(m['id']).name}.json").unlink(missing_ok=True)
    vault.prune()
    return {"removed_checkpoint": m["id"]}


def _a_rotate_logs(p, ck, dry):
    """Rotate large service logs (never audit.log): current -> .1; the previous .1 is kept for rollback."""
    big = [f for f in (DATA / "logs").glob("*.log") if f.name != "audit.log" and f.stat().st_size > p["min_kb"] * 1024]
    if dry:
        return {"would_rotate": [f.name for f in big], "bytes": sum(f.stat().st_size for f in big)}
    meta = []
    for f in big:
        old1 = f.with_name(f.name + ".1")
        shutil.copy2(f, ck / f.name)
        had = old1.exists()
        if had:
            shutil.copy2(old1, ck / (f.name + ".1.orig"))
        os.replace(f, old1)
        f.write_text("")
        meta.append({"name": f.name, "had_old": had})
    (ck / "meta.json").write_text(json.dumps(meta))
    return {"rotated": [m["name"] for m in meta]}


def _r_rotate_logs(ck):
    for m in json.loads((ck / "meta.json").read_text()):
        f = DATA / "logs" / m["name"]
        since = f.read_bytes() if f.exists() else b""
        f.write_bytes((ck / m["name"]).read_bytes() + since)          # original + anything logged since
        old1 = f.with_name(f.name + ".1")
        if m["had_old"]:
            shutil.copy2(ck / (m["name"] + ".1.orig"), old1)
        else:
            old1.unlink(missing_ok=True)
    return {"restored": [m["name"] for m in json.loads((ck / "meta.json").read_text())]}


def _a_restore_files(p, ck, dry):
    """Restore missing/modified TRINITY code files from the signed-off self-heal snapshot."""
    from . import selfheal
    c = selfheal.check()
    names = c["missing"] + c["changed"]
    if dry:
        return {"would_restore": names, "missing": len(c["missing"]), "changed": len(c["changed"])}
    saved = []
    for n in c["changed"]:
        dst = ck / "files" / n
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(selfheal.TOP / n, dst)
        saved.append(n)
    (ck / "meta.json").write_text(json.dumps({"saved": saved, "created": c["missing"]}))
    selfheal.restore(names)
    return {"restored": names}


def _r_restore_files(ck):
    from . import selfheal
    m = json.loads((ck / "meta.json").read_text())
    for n in m["saved"]:
        shutil.copy2(ck / "files" / n, selfheal.TOP / n)
    for n in m["created"]:
        (selfheal.TOP / n).unlink(missing_ok=True)
    return {"reverted": m["saved"] + m["created"]}


def _a_trash_prune(p, ck, dry):
    """Permanently delete Trash entries older than N days. IRREVERSIBLE, so it is never auto-run."""
    cutoff = now() - p["days"] * 86400
    t = DATA / "trash"
    old = [f for f in t.iterdir() if f.is_file() and not f.name.endswith(".meta") and f.stat().st_mtime < cutoff] if t.exists() else []
    if dry:
        return {"would_delete": len(old), "bytes": sum(f.stat().st_size for f in old)}
    for f in old:
        f.unlink(missing_ok=True)
        f.with_name(f.name + ".meta").unlink(missing_ok=True)
    return {"deleted": len(old)}


def _a_purge_quarantine(p, ck, dry):
    q = DATA / "quarantine"
    items = [f for f in q.iterdir() if f.is_file()] if q.exists() else []
    if dry:
        return {"would_delete": len(items), "bytes": sum(f.stat().st_size for f in items)}
    for f in items:
        f.unlink(missing_ok=True)
    audit("aim.quarantine_purged", {"files": len(items)}, "aimanager")
    return {"deleted": len(items)}


ACTIONS = {
    "verify_audit": {"risk": "low", "reversible": True, "desc": "Verify the tamper-evident audit chain (read-only)",
                     "params": {}, "apply": _a_verify_audit, "rollback": None},
    "create_checkpoint": {"risk": "low", "reversible": True, "desc": "Create a System Time Machine checkpoint",
                          "params": {}, "apply": _a_checkpoint, "rollback": _r_checkpoint},
    "rotate_logs": {"risk": "low", "reversible": True, "desc": "Rotate oversized service logs (never the audit log)",
                    "params": {"min_kb": _p_int(64, 10_000_000, 10_240)}, "apply": _a_rotate_logs, "rollback": _r_rotate_logs},
    "restore_system_files": {"risk": "medium", "reversible": True, "desc": "Restore missing or modified TRINITY files from the self-heal snapshot",
                             "params": {}, "apply": _a_restore_files, "rollback": _r_restore_files},
    "trash_prune": {"risk": "medium", "reversible": False, "desc": "Permanently delete Trash items older than N days",
                    "params": {"days": _p_int(7, 3650, 30)}, "apply": _a_trash_prune, "rollback": None},
    "purge_quarantine": {"risk": "high", "reversible": False, "desc": "Permanently delete all quarantined files",
                         "params": {}, "apply": _a_purge_quarantine, "rollback": None},
}


# ------------------------------------------------------------------ policy engine
def decide(spec, level, approved=False, plan_approved=False, auto_budget_ok=True):
    """Pure policy function -> (decision, reason). decision in allow | needs_approval | deny."""
    if level == 0:
        return "deny", "autonomy level 0: observe and report only"
    risk = spec["risk"]
    if risk == "high":
        return ("allow", "explicit user approval") if approved else ("needs_approval", "high-risk: always needs explicit approval")
    if approved:
        return "allow", "approved by user"
    if level == 1:
        return "needs_approval", "level 1 only recommends"
    lowrev = risk == "low" and spec["reversible"]
    if lowrev and auto_budget_ok:
        return "allow", "reversible low-risk action on the allowlist"
    if lowrev:
        return "needs_approval", f"autonomous budget ({MAX_AUTO_PER_HOUR}/hour) exhausted"
    if level >= 3 and plan_approved and risk == "medium":
        return "allow", "part of a user-approved maintenance plan"
    return "needs_approval", f"{risk}-risk{'' if spec['reversible'] else ', irreversible'} action needs approval"


def _auto_budget_ok():
    cutoff = now() - 3600
    return sum(1 for r in store.load()["records"] if r.get("source") == "auto" and r.get("applied_t", 0) > cutoff) < MAX_AUTO_PER_HOUR


def _save(rec):
    def f(d):
        for i, r in enumerate(d["records"]):
            if r["id"] == rec["id"]:
                d["records"][i] = rec
                break
        else:
            d["records"].append(rec)
        if len(d["records"]) > MAX_RECORDS:                 # bounded storage; never drop what still awaits a decision
            keep = [r for r in d["records"] if r["status"] == "pending"]
            rest = [r for r in d["records"] if r["status"] != "pending"][-(MAX_RECORDS - len(keep)):]
            d["records"] = sorted(keep + rest, key=lambda r: r["t"])
    store.update(f)
    return rec


def _get(rid):
    r = next((r for r in store.load()["records"] if r["id"] == rid), None)
    if not r:
        raise HttpError(404, "no such record")
    return r


def _level():
    return store.load()["autonomy"]


def execute(action, params=None, source="agent", approved=False, plan_approved=False, propose_only=False, finding=None):
    """The only door to system changes. Returns the record (status: applied|pending|denied|failed)."""
    with _lock:
        spec = ACTIONS.get(action)
        base = {"id": secrets.token_hex(6), "t": now(), "action": str(action)[:60], "source": source, "finding": finding}
        if action in FORBIDDEN or spec is None:
            rec = _save({**base, "params": {}, "risk": "forbidden" if action in FORBIDDEN else "unknown", "status": "denied",
                         "policy": {"decision": "deny", "reason": "action is forbidden" if action in FORBIDDEN else "action is not on the allowlist"}})
            audit("aim.denied", {"id": rec["id"], "action": rec["action"], "reason": rec["policy"]["reason"], "source": source}, "aimanager")
            raise HttpError(403, rec["policy"]["reason"])
        p = _check_params(spec, params or {})
        level = _level()
        dec, why = decide(spec, level, approved and not propose_only, plan_approved and not propose_only,
                          _auto_budget_ok() or source != "auto")
        if propose_only and dec == "allow":
            dec, why = "needs_approval", "proposed for review"
        rec = {**base, "params": p, "risk": spec["risk"], "reversible": spec["reversible"], "desc": spec["desc"],
               "policy": {"decision": dec, "reason": why, "level": level}, "dry_run": None, "result": None, "status": "pending"}
        if dec == "deny":
            rec["status"] = "denied"
            _save(rec)
            audit("aim.denied", {"id": rec["id"], "action": action, "reason": why}, "aimanager")
            raise HttpError(403, why)
        try:
            rec["dry_run"] = spec["apply"](p, CK / "dry", True)
        except Exception as e:
            rec.update(status="failed", result={"error": f"dry-run failed: {e!r}"})
            _save(rec)
            audit("aim.failed", {"id": rec["id"], "action": action, "error": repr(e)}, "aimanager")
            return rec
        if dec == "needs_approval":
            # one open proposal per identical request
            dup = next((r for r in store.load()["records"] if r["status"] == "pending" and r["action"] == action and r["params"] == p), None)
            if dup:
                return dup
            _save(rec)
            audit("aim.proposed", {"id": rec["id"], "action": action, "risk": spec["risk"], "why": why, "evidence": finding}, "aimanager")
            return rec
        return _apply(rec, spec, p)


def _apply(rec, spec, p):
    ck = CK / rec["id"]
    ck.mkdir(parents=True, exist_ok=True)
    rec["applied_t"] = now()
    try:
        rec["result"] = spec["apply"](p, ck, False)
        rec["status"] = "applied"
        audit("aim.applied", {"id": rec["id"], "action": rec["action"], "risk": rec["risk"], "decision": rec["policy"], "result": rec["result"],
                              "evidence": rec.get("finding"), "source": rec["source"]}, "aimanager")
    except Exception as e:
        rec["result"], rec["status"] = {"error": repr(e)}, "failed"
        if spec["rollback"]:                                   # a failed action must not leave a half-applied state
            try:
                spec["rollback"](ck)
                rec["result"]["rolled_back"] = True
            except Exception as e2:
                rec["result"]["rollback_error"] = repr(e2)
        audit("aim.failed", {"id": rec["id"], "action": rec["action"], "error": repr(e)}, "aimanager")
    return _save(rec)


def approve(rid, headers):
    with _lock:
        rec = _get(rid)
        if rec["status"] != "pending":
            raise HttpError(409, f"record is {rec['status']}")
        if rec["risk"] == "high":
            require_elevation(headers)                              # step-up for the riskiest changes
        spec = ACTIONS[rec["action"]]
        if _level() == 0:
            raise HttpError(403, "autonomy level 0: observe and report only")
        rec["policy"] = {**rec["policy"], "decision": "allow", "reason": "approved by user"}
        audit("aim.approved", {"id": rid, "action": rec["action"], "risk": rec["risk"]}, "aimanager")
        return _apply(rec, spec, _check_params(spec, rec["params"]))


def deny(rid):
    with _lock:
        rec = _get(rid)
        if rec["status"] != "pending":
            raise HttpError(409, f"record is {rec['status']}")
        rec["status"] = "denied"
        rec["policy"] = {**rec["policy"], "decision": "deny", "reason": "declined by user"}
        audit("aim.declined", {"id": rid, "action": rec["action"]}, "aimanager")
        return _save(rec)


def rollback(rid):
    with _lock:
        rec = _get(rid)
        spec = ACTIONS.get(rec["action"])
        if rec["status"] != "applied" or not spec or not spec["rollback"]:
            raise HttpError(409, "this action cannot be rolled back")
        try:
            out = spec["rollback"](CK / rid)
        except Exception as e:
            audit("aim.rollback_failed", {"id": rid, "error": repr(e)}, "aimanager")
            raise HttpError(500, f"rollback failed: {e!r}")
        rec["status"], rec["rollback"] = "rolled_back", {"t": now(), "result": out}
        audit("aim.rolled_back", {"id": rid, "action": rec["action"], "result": out}, "aimanager")
        return _save(rec)


# ------------------------------------------------------------------ health monitor + diagnostic engine
def _dir_bytes(p):
    try:
        return sum(f.stat().st_size for f in Path(p).iterdir() if f.is_file())
    except OSError:
        return 0


def health():
    """Approved local metrics only: disk, memory, load, log/trash/quarantine sizes, audit chain, code integrity, update state."""
    du = shutil.disk_usage(DATA)
    mem = None
    try:
        m = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}
        mem = round(100 * m["MemAvailable"] / m["MemTotal"], 1)
    except (OSError, KeyError, ValueError, IndexError):
        pass
    integrity = None
    try:
        from . import selfheal
        if selfheal.SNAP.exists():
            c = selfheal.check()
            integrity = {"missing": len(c["missing"]), "changed": len(c["changed"])}
    except Exception:
        pass
    boot = None
    try:
        from . import system
        boot = system._boot_read()
    except Exception:
        pass
    from . import vault
    cps = vault._manifests()
    return {"t": now(), "disk_free_pct": round(100 * du.free / du.total, 1), "disk_free_bytes": du.free, "mem_available_pct": mem,
            "load1": os.getloadavg()[0] if hasattr(os, "getloadavg") else None, "cpus": os.cpu_count(),
            "log_bytes": sum(f.stat().st_size for f in (DATA / "logs").glob("*.log") if f.name != "audit.log"),
            "trash_bytes": _dir_bytes(DATA / "trash"), "quarantine_bytes": _dir_bytes(DATA / "quarantine"),
            "audit": util.audit_verify(), "code_integrity": integrity, "update_pending": boot,
            "last_checkpoint": max((m["t"] for m in cps), default=None)}


def diagnose(h=None):
    """Correlate metrics into findings, each with evidence, confidence and (optionally) a typed proposed action."""
    h = h or health()
    out = []

    def add(fid, sev, title, evidence, conf, action=None, params=None):
        out.append({"id": fid, "severity": sev, "title": title, "evidence": evidence, "confidence": conf,
                    "action": action, "params": params or {}})
    if not h["audit"]["ok"]:
        add("audit-broken", "critical", "Audit log failed its integrity check",
            [f"first bad line: {h['audit']['first_bad_line']}"], 0.95)       # no auto-repair: evidence must be preserved
    ci = h["code_integrity"]
    if ci and (ci["missing"] or ci["changed"]):
        add("code-integrity", "warn" if not ci["missing"] else "critical", "TRINITY files differ from the trusted snapshot",
            [f"{ci['missing']} missing", f"{ci['changed']} modified"], 0.9 if ci["missing"] else 0.6, "restore_system_files")
    if h["disk_free_pct"] < 10:
        sev = "critical" if h["disk_free_pct"] < 5 else "warn"
        add("disk-low", sev, "Low disk space", [f"{h['disk_free_pct']}% free"], 0.95,
            "trash_prune" if h["trash_bytes"] > 0 else None, {"days": 7} if h["trash_bytes"] > 0 else None)
    if h["log_bytes"] > 50 * 2 ** 20:
        add("logs-large", "info", "Service logs are large", [f"{h['log_bytes'] // 2**20} MB"], 0.9, "rotate_logs", {"min_kb": 10240})
    if h["quarantine_bytes"] > 50 * 2 ** 20:
        add("quarantine-large", "info", "Quarantine is using space", [f"{h['quarantine_bytes'] // 2**20} MB"], 0.8, "purge_quarantine")
    if h["mem_available_pct"] is not None and h["mem_available_pct"] < 8:
        add("memory-low", "warn", "Little memory available", [f"{h['mem_available_pct']}% available"], 0.8)
    if h["last_checkpoint"] is None or now() - h["last_checkpoint"] > 7 * 86400:
        add("no-recent-checkpoint", "info", "No recent restore point",
            ["none yet" if h["last_checkpoint"] is None else f"{int((now() - h['last_checkpoint']) / 86400)} days old"], 0.9, "create_checkpoint")
    if h["update_pending"]:
        add("update-trial", "info", "A new version is on trial boot",
            [f"version {h['update_pending'].get('pending')}, {h['update_pending'].get('tries')} boot(s)"], 1.0)
    return out


def run_diagnosis(act=False):
    """Diagnose and act on findings through the policy engine. act=False only records proposals."""
    h = health()
    findings = diagnose(h)
    recs = []
    for f in findings:
        if not f["action"]:
            continue
        try:
            recs.append(execute(f["action"], f["params"], source="auto" if act else "diagnosis", propose_only=not act,
                                finding={"id": f["id"], "evidence": f["evidence"], "confidence": f["confidence"]}))
        except HttpError:
            pass
    audit("aim.diagnosed", {"findings": [f["id"] for f in findings], "act": act}, "aimanager")
    return {"health": h, "findings": findings, "records": recs}


def tick():
    """Scheduler hook (every ~6 h, level >= 1): diagnose; level >= 2 may auto-run allowlisted low-risk actions."""
    d = store.load()
    if d["autonomy"] >= 1 and now() - d["last_tick"] > 6 * 3600:
        store.update(lambda x: x.__setitem__("last_tick", now()))
        run_diagnosis(act=d["autonomy"] >= 2)


# ------------------------------------------------------------------ maintenance plans (autonomy level 3)
def make_plan(name, items):
    if not isinstance(items, list) or not 1 <= len(items) <= 10:
        raise HttpError(400, "a plan needs 1-10 actions")
    steps = []
    for it in items:
        spec = ACTIONS.get(it.get("action")) if isinstance(it, dict) else None
        if not spec or it.get("action") in FORBIDDEN:
            raise HttpError(400, "unknown or forbidden action in plan")
        if spec["risk"] == "high":
            raise HttpError(400, "high-risk actions cannot be part of a plan; approve them one by one")
        steps.append({"action": it["action"], "params": _check_params(spec, it.get("params") or {}), "risk": spec["risk"],
                      "dry_run": spec["apply"](_check_params(spec, it.get("params") or {}), CK / "dry", True)})
    plan = {"id": secrets.token_hex(6), "t": now(), "name": str(name)[:80], "steps": steps, "status": "pending"}
    store.update(lambda d: d["plans"].append(plan))
    audit("aim.plan_created", {"id": plan["id"], "steps": [s["action"] for s in steps]}, "aimanager")
    return plan


def approve_plan(pid):
    with _lock:
        d = store.load()
        plan = next((p for p in d["plans"] if p["id"] == pid), None)
        if not plan:
            raise HttpError(404, "no such plan")
        if plan["status"] != "pending":
            raise HttpError(409, f"plan is {plan['status']}")
        if d["autonomy"] < 3:
            raise HttpError(409, "maintenance plans need autonomy level 3")
        results = []
        for s in plan["steps"]:
            try:
                r = execute(s["action"], s["params"], source="plan", plan_approved=True)
            except HttpError as e:
                r = {"status": "denied", "error": e.msg}
            results.append({"action": s["action"], "status": r["status"], "id": r.get("id")})
            if r["status"] in ("failed", "denied"):
                break                                                  # stop at the first problem
        plan["status"] = "done" if all(x["status"] == "applied" for x in results) and len(results) == len(plan["steps"]) else "stopped"
        plan["results"] = results
        store.update(lambda x: x.__setitem__("plans", [plan if p["id"] == pid else p for p in x["plans"]]))
        audit("aim.plan_run", {"id": pid, "status": plan["status"], "results": results}, "aimanager")
        return plan


# ------------------------------------------------------------------ HTTP API
@route("GET", "/api/aim/status")
def api_status(r):
    d = store.load()
    return {"autonomy": d["autonomy"], "level_name": LEVELS[d["autonomy"]], "levels": LEVELS, "health": health(),
            "pending": sum(1 for x in d["records"] if x["status"] == "pending"), "auto_budget_per_hour": MAX_AUTO_PER_HOUR}


@route("GET", "/api/aim/actions")
def api_actions(r):
    return [{"name": k, "risk": v["risk"], "reversible": v["reversible"], "desc": v["desc"],
             "params": {p: {"min": s[1], "max": s[2], "default": s[3]} for p, s in v["params"].items()}} for k, v in ACTIONS.items()]


@route("POST", "/api/aim/diagnose")
def api_diagnose(r):
    return run_diagnosis(act=bool(r.body.get("act")) and _level() >= 2)


@route("GET", "/api/aim/records")
def api_records(r):
    recs = store.load()["records"]
    if r.q.get("status"):
        recs = [x for x in recs if x["status"] == r.q["status"]]
    return recs[-100:][::-1]


@route("POST", "/api/aim/run")
def api_run(r):
    """Typed-action interface for the engine / other agents. The policy engine decides; this never bypasses it."""
    return execute(r.body.get("action"), r.body.get("params"), source="agent")


@route("POST", "/api/aim/approve")
def api_approve(r):
    return approve(str(r.body.get("id", "")), r.headers)


@route("POST", "/api/aim/decline")
def api_decline(r):
    return deny(str(r.body.get("id", "")))


@route("POST", "/api/aim/rollback")
def api_rollback(r):
    return rollback(str(r.body.get("id", "")))


@route("POST", "/api/aim/autonomy", level="admin")
def api_autonomy(r):
    lv = r.body.get("level")
    if isinstance(lv, bool) or lv not in LEVELS:
        raise HttpError(400, "level must be 0, 1, 2 or 3")
    old = _level()
    store.update(lambda d: d.__setitem__("autonomy", lv))
    audit("aim.autonomy", {"from": old, "to": lv}, "aimanager")
    return {"autonomy": lv, "level_name": LEVELS[lv]}


@route("POST", "/api/aim/plan")
def api_plan(r):
    return make_plan(r.body.get("name", "Maintenance"), r.body.get("actions"))


@route("POST", "/api/aim/plan/approve")
def api_plan_approve(r):
    return approve_plan(str(r.body.get("id", "")))


@route("GET", "/api/aim/audit")
def api_audit(r):
    return util.audit_tail(int(r.q.get("n", 200)), "aim.")
