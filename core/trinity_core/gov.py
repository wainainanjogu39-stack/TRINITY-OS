# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Government/organisation policy: admin-locked feature restrictions and audit export."""
import hashlib, secrets
from . import util
from .app import route
from .util import HttpError

store = util.Store("gov_policy")
RULES = {"terminal": ("/api/term/",), "web": ("/api/web/fetch", "/api/web/open-native"),
         "store": ("/api/store/install", "/api/store/sideload"), "sharing": ("/api/cloud/", "/api/continuity/")}


def digest(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 300_000).hex()


def enforce(path, body):
    blocked = store.load().get("blocked", [])
    if any(path.startswith(p) for k in blocked for p in RULES.get(k, ())):
        util.audit("policy.denied", path)
        raise HttpError(403, "Blocked by your organisation's policy")


@route("GET", "/api/gov/policy")
def get(r):
    d = store.load()
    return {"rules": list(RULES), "blocked": d.get("blocked", []), "locked": "hash" in d}


@route("POST", "/api/gov/policy")
def put(r):
    pw, d = str(r.body.get("password", "")), store.load()
    if len(pw) < 10:
        raise HttpError(400, "Admin password needs at least 10 characters")
    if "hash" in d and not secrets.compare_digest(digest(pw, d["salt"]), d["hash"]):
        util.audit("policy.badpassword", "")
        raise HttpError(403, "Wrong admin password")
    salt = d.get("salt") or secrets.token_hex(16)
    blocked = [k for k in r.body.get("blocked", []) if k in RULES]
    store.save({"salt": salt, "hash": digest(pw, salt), "blocked": blocked})
    util.audit("policy.changed", ",".join(blocked))
    return get(r)


@route("GET", "/api/gov/audit")
def audit(r):
    return util.audit_tail(2000)
