# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""TRINITY Universal Personal Automation: inspectable workflows, triggers, confirmations, logs, rollback."""
import os, re, time, json, shutil, secrets, threading, fnmatch
from pathlib import Path
from .app import route
from . import util
from .util import ROOT, HttpError, Store, Collection, safe, rel, audit, notify

wf_c = Collection("workflows")
runs = Store("workflow_runs", {"runs": [], "pending": []})
SENSITIVE = {"delete_file", "send_mail", "empty_trash"}
STEP_TYPES = {
    "move_file": "Move the triggering file to a folder", "copy_file": "Copy the file to a folder", "rename_file": "Rename using a pattern ({name} {date} {ext})",
    "notify": "Show a notification", "scan": "Scan with Sentinel", "checkpoint": "Create a Time Machine checkpoint", "backup": "Run the backup",
    "create_task": "Create a task", "create_note": "Create a note", "confirm": "Ask the user to confirm", "delete_file": "Move file to Trash",
    "send_mail": "Send an email", "wait": "Wait (seconds)",
}
TRIGGERS = {"manual": "Run by hand", "interval": "Every N minutes", "daily": "Every day at a time", "file_added": "A file appears in a folder"}

TEMPLATES = [
    {"name": "File documents automatically", "description": "Move PDFs and Office files from Downloads into Documents/Inbox",
     "trigger": {"type": "file_added", "folder": "Downloads"}, "conditions": [{"type": "ext_in", "value": ".pdf,.docx,.xlsx,.pptx,.odt"}],
     "steps": [{"type": "move_file", "to": "Documents/Inbox"}, {"type": "notify", "title": "Filed {name}", "body": "Moved to Documents/Inbox"}]},
    {"name": "Sort new photos", "description": "File new pictures from Downloads by month",
     "trigger": {"type": "file_added", "folder": "Downloads"}, "conditions": [{"type": "ext_in", "value": ".jpg,.jpeg,.png,.heic,.webp"}],
     "steps": [{"type": "move_file", "to": "Pictures/{year}-{month}"}]},
    {"name": "Scan every new download", "description": "Sentinel scans each new file the moment it arrives",
     "trigger": {"type": "file_added", "folder": "Downloads"}, "conditions": [], "steps": [{"type": "scan"}]},
    {"name": "Daily reminder", "description": "A notification each morning",
     "trigger": {"type": "daily", "at": "09:00"}, "conditions": [], "steps": [{"type": "notify", "title": "Good morning", "body": "Review your tasks for today"}]},
    {"name": "Nightly backup", "description": "Checkpoint then back up every night",
     "trigger": {"type": "daily", "at": "22:30"}, "conditions": [], "steps": [{"type": "checkpoint"}, {"type": "backup"}]},
    {"name": "Weekly report note", "description": "Create a weekly review note every 7 days",
     "trigger": {"type": "interval", "minutes": 10080}, "conditions": [], "steps": [{"type": "create_note", "title": "Weekly review {date}", "body": "## Wins\n\n## Blockers\n\n## Next week\n"}]},
    {"name": "Clean old installers (with confirmation)", "description": "Offer to delete installers from Downloads",
     "trigger": {"type": "file_added", "folder": "Downloads"}, "conditions": [{"type": "ext_in", "value": ".exe,.msi,.deb,.rpm,.dmg"}],
     "steps": [{"type": "confirm", "message": "Delete installer {name}?"}, {"type": "delete_file"}]},
]


def validate(wf):
    if not wf.get("name"):
        raise HttpError(400, "workflow needs a name")
    t = wf.get("trigger", {}).get("type")
    if t not in TRIGGERS:
        raise HttpError(400, "unknown trigger")
    seen_confirm = False
    for s in wf.get("steps", []):
        if s["type"] not in STEP_TYPES:
            raise HttpError(400, f"unknown step {s['type']}")
        if s["type"] == "confirm":
            seen_confirm = True
        if s["type"] in SENSITIVE and not seen_confirm:
            raise HttpError(400, f"'{s['type']}' is a sensitive action: add a confirmation step before it")


def fmt(s, ctx):
    d = time.localtime()
    name = ctx.get("file").stem if ctx.get("file") else ""
    ext = ctx.get("file").suffix if ctx.get("file") else ""
    return (str(s).replace("{name}", ctx["file"].name if ctx.get("file") else "").replace("{stem}", name).replace("{ext}", ext)
            .replace("{date}", time.strftime("%Y-%m-%d", d)).replace("{year}", time.strftime("%Y", d)).replace("{month}", time.strftime("%m", d)))


def cond_ok(conds, f):
    for c in conds:
        v = c.get("value", "")
        if c["type"] == "ext_in" and f.suffix.lower() not in [x.strip().lower() for x in v.split(",")]:
            return False
        if c["type"] == "name_contains" and v.lower() not in f.name.lower():
            return False
        if c["type"] == "name_matches" and not fnmatch.fnmatch(f.name.lower(), v.lower()):
            return False
        if c["type"] == "size_gt" and f.stat().st_size <= float(v) * 1024:
            return False
    return True


def execute(wf, ctx, start=0, run=None):
    from . import sentinel, vault, knowledge
    run = run or {"id": secrets.token_hex(5), "wf": wf["id"], "name": wf["name"], "t": util.now(), "log": [], "undo": [], "state": "running",
                  "file": str(ctx["file"]) if ctx.get("file") else None}
    steps = wf["steps"]
    for i in range(start, len(steps)):
        s = steps[i]
        try:
            ty = s["type"]
            f = ctx.get("file")
            if ty == "confirm":
                pend = {"id": secrets.token_hex(5), "run": run["id"], "wf": wf["id"], "step": i + 1, "message": fmt(s.get("message", "Continue?"), ctx),
                        "file": str(f) if f else None, "t": util.now()}
                runs.update(lambda d: d["pending"].append(pend))
                run["state"] = "waiting for you"
                run["log"].append({"step": i, "type": ty, "msg": "Waiting for confirmation: " + pend["message"]})
                notify("Automation needs you", pend["message"], "warn", "automation", [{"label": "Review", "open": "automation"}])
                break
            elif ty in ("move_file", "copy_file"):
                dst_dir = safe(fmt(s["to"], ctx))
                dst_dir.mkdir(parents=True, exist_ok=True)
                dst = dst_dir / f.name
                n = 1
                while dst.exists():
                    dst = dst_dir / f"{f.stem} ({n}){f.suffix}"
                    n += 1
                if ty == "move_file":
                    shutil.move(str(f), str(dst))
                    run["undo"].append({"from": str(dst), "to": str(f)})
                    ctx["file"] = dst
                else:
                    shutil.copy2(f, dst)
                run["log"].append({"step": i, "type": ty, "msg": f"{rel(f)} -> {rel(dst)}"})
            elif ty == "rename_file":
                dst = f.with_name(fmt(s["pattern"], ctx))
                f.rename(dst)
                run["undo"].append({"from": str(dst), "to": str(f)})
                ctx["file"] = dst
                run["log"].append({"step": i, "type": ty, "msg": f"renamed to {dst.name}"})
            elif ty == "notify":
                notify(fmt(s.get("title", "Automation"), ctx), fmt(s.get("body", ""), ctx), "info", "automation")
                run["log"].append({"step": i, "type": ty, "msg": "notified"})
            elif ty == "scan":
                fnd = sentinel.scan_file(f) if f else []
                if fnd:
                    sentinel.quarantine(f, fnd)
                    ctx["file"] = None
                    notify("Sentinel blocked a download", fnd[0]["name"], "danger", "sentinel")
                    run["log"].append({"step": i, "type": ty, "msg": "THREAT: " + fnd[0]["name"] + " - quarantined; workflow stopped"})
                    run["state"] = "stopped (threat)"
                    break
                run["log"].append({"step": i, "type": ty, "msg": "clean"})
            elif ty == "checkpoint":
                c = vault.checkpoint("Automation: " + wf["name"], "auto")
                run["log"].append({"step": i, "type": ty, "msg": f"checkpoint {c['id']}"})
            elif ty == "backup":
                class R: body = {}
                try:
                    vault.backup_run(R)
                    run["log"].append({"step": i, "type": ty, "msg": "backup done"})
                except HttpError as e:
                    run["log"].append({"step": i, "type": ty, "msg": "backup skipped: " + e.msg})
            elif ty == "create_task":
                knowledge.tasks_c.add({"title": fmt(s["title"], ctx), "done": False, "priority": s.get("priority", "normal"), "list": "Automation"})
                run["log"].append({"step": i, "type": ty, "msg": "task created"})
            elif ty == "create_note":
                knowledge.notes_c.add({"title": fmt(s["title"], ctx), "body": fmt(s.get("body", ""), ctx), "tags": ["automation"]})
                run["log"].append({"step": i, "type": ty, "msg": "note created"})
            elif ty == "delete_file":
                dst = util.DATA / "trash" / f"{int(time.time()*1000)}-{f.name}"
                shutil.move(str(f), str(dst))
                (util.DATA / "trash" / (dst.name + ".meta")).write_text(json.dumps({"orig": str(f), "t": util.now()}))
                run["log"].append({"step": i, "type": ty, "msg": f"{f.name} moved to Trash"})
            elif ty == "wait":
                time.sleep(min(float(s.get("seconds", 1)), 30))
                run["log"].append({"step": i, "type": ty, "msg": "waited"})
            elif ty == "send_mail":
                from . import pim
                pim.send_mail(s["to"], fmt(s["subject"], ctx), fmt(s.get("body", ""), ctx))
                run["log"].append({"step": i, "type": ty, "msg": "mail sent"})
        except Exception as e:
            run["log"].append({"step": i, "type": s["type"], "msg": "ERROR: " + str(e)})
            run["state"] = "error"
            if s.get("on_error") != "continue":
                break
    else:
        run["state"] = "done"
    _save(run)
    audit("automation.run", {"wf": wf["name"], "state": run["state"]}, "automation")
    return run


def _save(run):
    def f(d):
        d["runs"] = [r for r in d["runs"] if r["id"] != run["id"]] + [run]
        d["runs"] = d["runs"][-200:]
    runs.update(f)


def fire(wf, f=None):
    if f is not None and not cond_ok(wf.get("conditions", []), f):
        return None
    return execute(wf, {"file": f})


@route("GET", "/api/automation/list")
def a_list(r):
    return {"workflows": wf_c.all(), "templates": TEMPLATES, "step_types": STEP_TYPES, "triggers": TRIGGERS}


@route("POST", "/api/automation/save")
def a_save(r):
    wf = r.body
    validate(wf)
    wf.setdefault("enabled", True)
    wf.setdefault("conditions", [])
    if wf.get("id") and wf_c.get(wf["id"]):
        wf_c.update(wf["id"], wf)
        return wf_c.get(wf["id"])
    wf["last_run"] = 0
    wf["state"] = {}
    return wf_c.add(wf)


@route("POST", "/api/automation/delete")
def a_del(r):
    return {"ok": wf_c.delete(r.body["id"])}


@route("POST", "/api/automation/toggle")
def a_toggle(r):
    w = wf_c.get(r.body["id"])
    if not w:
        raise HttpError(404, "no such workflow")
    wf_c.update(w["id"], {"enabled": not w["enabled"]})
    return {"enabled": not w["enabled"]}


@route("POST", "/api/automation/run")
def a_run(r):
    w = wf_c.get(r.body["id"])
    if not w:
        raise HttpError(404, "no such workflow")
    f = safe(r.body["file"]) if r.body.get("file") else None
    return execute(w, {"file": f})


@route("GET", "/api/automation/log")
def a_log(r):
    d = runs.load()
    return {"runs": list(reversed(d["runs"]))[:50], "pending": d["pending"]}


@route("POST", "/api/automation/confirm")
def a_confirm(r):
    d = runs.load()
    p = next((x for x in d["pending"] if x["id"] == r.body["id"]), None)
    if not p:
        raise HttpError(404, "no such confirmation")
    runs.update(lambda s: s.__setitem__("pending", [x for x in s["pending"] if x["id"] != p["id"]]))
    run = next((x for x in d["runs"] if x["id"] == p["run"]), None)
    w = wf_c.get(p["wf"])
    if not r.body.get("approve") or not w or not run:
        if run:
            run["state"] = "declined"
            run["log"].append({"step": p["step"] - 1, "type": "confirm", "msg": "declined by user"})
            _save(run)
        return {"ok": True, "state": "declined"}
    run["log"].append({"step": p["step"] - 1, "type": "confirm", "msg": "approved by user"})
    f = Path(p["file"]) if p["file"] else None
    return execute(w, {"file": f}, start=p["step"], run=run)


@route("POST", "/api/automation/rollback")
def a_rollback(r):
    run = next((x for x in runs.load()["runs"] if x["id"] == r.body["id"]), None)
    if not run:
        raise HttpError(404, "no such run")
    n = 0
    for u in reversed(run["undo"]):
        try:
            Path(u["to"]).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(u["from"], u["to"])
            n += 1
        except OSError:
            pass
    run["undo"] = []
    run["state"] = "rolled back"
    _save(run)
    return {"ok": True, "reverted": n}


# --------------------------------------- scheduler ----------------------------------------
_started = [False]


def tick():
    from . import vault, pim, workspace
    vault.tick()
    pim.tick()
    workspace.legacy_tick()
    from . import aimanager
    aimanager.tick()
    for w in wf_c.all():
        if not w.get("enabled"):
            continue
        t = w["trigger"]
        st = w.get("state", {})
        try:
            if t["type"] == "interval" and util.now() - w.get("last_run", 0) >= t["minutes"] * 60:
                wf_c.update(w["id"], {"last_run": util.now()})
                fire(w)
            elif t["type"] == "daily":
                today = time.strftime("%Y-%m-%d")
                if time.strftime("%H:%M") >= t["at"] and st.get("last_day") != today:
                    wf_c.update(w["id"], {"state": {**st, "last_day": today}, "last_run": util.now()})
                    fire(w)
            elif t["type"] == "file_added":
                folder = safe(t["folder"])
                cur = sorted(p.name for p in folder.iterdir() if p.is_file() and not p.name.startswith(".") and not p.name.endswith((".part", ".crdownload", ".tmp")))
                if "seen" not in st:
                    wf_c.update(w["id"], {"state": {**st, "seen": cur}})
                    continue
                new = [n for n in cur if n not in st["seen"]]
                if new:
                    wf_c.update(w["id"], {"state": {**st, "seen": cur}, "last_run": util.now()})
                    for n in new:
                        fire(w, folder / n)
                elif cur != st["seen"]:
                    wf_c.update(w["id"], {"state": {**st, "seen": cur}})
        except Exception as e:
            audit("automation.error", f"{w['name']}: {e!r}", "automation")


def start_scheduler():
    if _started[0]:
        return
    _started[0] = True

    def loop():
        while True:
            time.sleep(3)
            try:
                tick()
            except Exception as e:
                audit("automation.error", repr(e), "automation")
    threading.Thread(target=loop, daemon=True).start()
