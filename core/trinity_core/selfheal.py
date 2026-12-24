# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Self-healing: snapshot the OS code, detect damage, restore it."""
import hashlib, zipfile
from . import util
from .app import route

TOP = util.ASSETS.parent
STORE = util.DATA / "heal"
SNAP = STORE / (hashlib.sha256(f"{TOP}|{util.VERSION}".encode()).hexdigest()[:12] + ".zip")


def current():
    return {p.relative_to(TOP).as_posix(): p for d in ("core", "desktop") for p in (TOP / d).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}


def baseline():
    STORE.mkdir(exist_ok=True)
    with zipfile.ZipFile(SNAP, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in current().items():
            z.write(p, name)


def check():
    have = current()
    with zipfile.ZipFile(SNAP) as z:
        missing = [n for n in z.namelist() if n not in have or (not have[n].stat().st_size and z.getinfo(n).file_size)]
        changed = [n for n in z.namelist() if n not in missing and have[n].read_bytes() != z.read(n)]
    return {"missing": missing, "changed": changed}


def restore(names):
    with zipfile.ZipFile(SNAP) as z:
        for n in names:
            (TOP / n).parent.mkdir(parents=True, exist_ok=True)
            (TOP / n).write_bytes(z.read(n))
            util.audit("heal.restore", n)


def startup():
    """Automatically restore only missing/emptied files; edits are reported, never silently reverted."""
    try:
        if not SNAP.exists():
            return baseline()
        r = check()
        restore(r["missing"])
        if r["missing"] or r["changed"]:
            util.notify("System repair", f"{len(r['missing'])} restored, {len(r['changed'])} changed", "warn")
    except (OSError, zipfile.BadZipFile) as e:
        util.audit("heal.error", str(e))


@route("GET", "/api/heal/check")
def api_check(r):
    return check()


@route("POST", "/api/heal/repair")
def api_repair(r):
    c = check()
    restore(c["missing"] + c["changed"])
    return check()


@route("POST", "/api/heal/accept", level="admin")
def api_accept(r):
    baseline()
    return check()
