#!/usr/bin/env python3
"""Unit tests for Core hardening: audit hash chain, manifest schema, update anti-rollback."""
import os, sys, tempfile, json, io, zipfile
from pathlib import Path
tmp = Path(tempfile.mkdtemp(prefix="trinity-hard-"))
os.environ["TRINITY_HOME"] = str(tmp / "h"); os.environ["TRINITY_USER_DIR"] = str(tmp / "u")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import util, trust
from trinity_core.util import HttpError
ok = bad = 0
def check(name, cond):
    global ok, bad
    if cond: ok += 1; print("  ok  ", name)
    else: bad += 1; print("  FAIL", name)

log = util.DATA / "logs" / "audit.log"
for i in range(5): util.audit("test.event", {"i": i})
v = util.audit_verify(); check("fresh chain verifies", v["ok"] and v["entries"] == 5)
check("audit_tail still works", len(util.audit_tail(10, "test.")) == 5)
lines = log.read_text().splitlines()
log.write_text("\n".join(lines[:2] + [lines[2].replace('"i": 2', '"i": 99')] + lines[3:]) + "\n")
v = util.audit_verify(); check("edited entry detected", not v["ok"] and v["first_bad_line"] == 3)
log.write_text("\n".join(lines[:1] + lines[2:]) + "\n")
check("deleted entry detected", not util.audit_verify()["ok"])
log.write_text("\n".join([lines[0], lines[2], lines[1]] + lines[3:]) + "\n")
check("reordered entries detected", not util.audit_verify()["ok"])
log.write_text("\n".join(lines) + "\n"); util._audit_head.clear()
util.audit("test.after", 1); check("restored log + new entry verifies", util.audit_verify()["ok"])
log.write_text('{"t":1,"kind":"old","app":"x","detail":1}\n'); util._audit_head.clear()
util.audit("test.new", 1); v = util.audit_verify(); check("legacy lines counted, chain continues", v["ok"] and v["legacy"] == 1 and v["entries"] == 1)

good = {"id": "demo-app", "name": "Demo", "version": "1.0.0", "publisher": "me", "entry": "index.html", "permissions": []}
names = ["manifest.json", "index.html"]
def rejects(m, n=names):
    try: trust.validate_manifest(m, n); return False
    except HttpError: return True
check("valid manifest accepted", not rejects(good))
for label, patch in [("bad id", {"id": "../x"}), ("empty name", {"name": " "}), ("non-string version", {"version": 1}),
                     ("bad version", {"version": "latest"}), ("entry traversal", {"entry": "../index.html"}),
                     ("entry absolute", {"entry": "/etc/passwd"}), ("entry missing from package", {"entry": "nope.html"}),
                     ("permissions not list", {"permissions": "files.read"}), ("deps not object", {"dependencies": []}),
                     ("name too long", {"name": "x" * 200})]:
    check("rejects " + label, rejects({**good, **patch}))
check("rejects non-object manifest", rejects([1, 2]))
check("rejects missing key", rejects({k: v for k, v in good.items() if k != "publisher"}))
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z: z.writestr("manifest.json", json.dumps({**good, "entry": "gone.html"})); z.writestr("index.html", "x")
try: trust.verify_pkg(buf.getvalue()); check("verify_pkg enforces schema", False)
except HttpError: check("verify_pkg enforces schema", True)

from trinity_core import system
check("version ordering", system._vkey("1.10.0") > system._vkey("1.9.9"))
os.environ["TRINITY_INSTALL_DIR"] = str(tmp / "inst")
system.INSTALL = tmp / "inst"; (tmp / "inst").mkdir()
for v in ("1.0.0", "0.9.0", "garbage"):
    try: system._install_bundle(b"", v); check(f"refuses bundle {v}", False)
    except HttpError as e: check(f"refuses bundle {v} ({e.code})", e.code in (400, 409))
F = json.loads((Path(__file__).resolve().parent.parent / "docs" / "FEATURES.json").read_text())
check("FEATURES.json uses only known states", all(f["state"] in F["states"] for f in F["features"]))
check("no feature claims hardware-tested/production-ready without evidence", not any(f["state"] in ("hardware-tested", "security-reviewed", "production-ready") for f in F["features"]))
check("feature ids unique", len({f["id"] for f in F["features"]}) == len(F["features"]))
print(f"\n{ok} passed, {bad} failed"); sys.exit(1 if bad else 0)
