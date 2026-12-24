# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Autonomous response: fixed rules decide, the only action is a reversible quarantine."""
import re, secrets, shutil, threading
from pathlib import Path
from .app import route
from . import util
from .util import safe, HttpError, Store, notify, audit, sha256_file, DATA

store = Store("autosoc", {"mode": "observe", "actions": []})
LOCK = threading.RLock()
VAULT = DATA / "soc-quarantine"
MAX_PER_PASS = 5
BAD = re.compile(rb"(curl|wget)[^\n|]*\|\s*(ba)?sh\b|/dev/tcp/|base64\s+(-d|--decode)[^\n]*\|\s*(ba)?sh\b|\bnc\s+[^\n]*-e\s")


def target(event):
    return Path(event["path"]) if event["source"] == "startup" else safe(event["path"].lstrip("/"))


def reason(event):
    """Why this change warrants containment, or None. No model is consulted."""
    if event["change"] == "removed":
        return None
    try:
        p = target(event)
        if p.is_symlink() or not p.is_file():
            return None
        with p.open("rb") as f:
            if BAD.search(f.read(200_000)):
                return "content matches a download-and-run or reverse-shell pattern"
    except (OSError, HttpError):
        return None
    if event["source"] == "startup" and event["change"] == "added" and Path.home() in p.parents:
        return "new startup entry since the baseline"
    return None


def contain(a):
    src = Path(a["path"])
    if not src.is_file() or src.is_symlink() or sha256_file(src) != a["sha256"]:
        a["status"] = "skipped: file changed or gone"
        return
    VAULT.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        shutil.move(str(src), VAULT / a["id"])
        (VAULT / a["id"]).chmod(0o400)
        a["status"] = "quarantined"
    except OSError as e:
        a["status"] = f"failed: {e.strerror}"
    audit("autosoc.contain", f"{a['path']}: {a['status']}", "sentinel")


def respond(events):
    with LOCK:
        s, done = store.load(), 0
        for e in events:
            why = reason(e)
            if not why:
                continue
            p = target(e)
            digest = sha256_file(p)
            if [str(p), digest] in s.get("allowed", []):
                continue
            a = {"id": secrets.token_hex(6), "t": util.now(), "path": str(p), "reason": why,
                 "sha256": digest, "mode": p.stat().st_mode & 0o777, "status": "proposed"}
            if s["mode"] == "auto" and done < MAX_PER_PASS:
                contain(a)
                done += 1
            if s["mode"] != "observe":
                s["actions"].append(a)
            notify("SOC: " + a["status"], f"{p}: {why}", "warn", "sentinel")
        store.save(s)


@route("POST", "/api/shield/soc/mode", level="admin")
def set_mode(r):
    mode = r.body.get("mode")
    if mode not in ("observe", "approve", "auto"):
        raise HttpError(400, "Mode must be observe, approve or auto")
    with LOCK:
        store.update(lambda s: s.update(mode=mode))
    audit("autosoc.mode", mode, "sentinel")
    return {"mode": mode}


@route("GET", "/api/shield/soc")
def status(r):
    return store.load()


@route("POST", "/api/shield/soc/action", level="admin")
def act(r):
    with LOCK:
        s = store.load()
        a = next((x for x in s["actions"] if x["id"] == r.body.get("id")), None)
        if a and a["status"] == "proposed":
            contain(a)
        elif a and a["status"] == "quarantined":
            dest = Path(a["path"])
            if dest.exists():
                raise HttpError(409, "A file already exists at the original location")
            held = VAULT / a["id"]
            held.chmod(a["mode"])
            shutil.move(str(held), dest)
            a["status"] = "restored"
            s["allowed"] = (s.get("allowed", []) + [[a["path"], a["sha256"]]])[-500:]
            audit("autosoc.restore", a["path"], "sentinel")
        else:
            raise HttpError(404, "No action to apply")
        store.save(s)
        return a
