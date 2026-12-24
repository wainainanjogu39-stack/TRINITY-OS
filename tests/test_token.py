# SPDX-License-Identifier: GPL-3.0-only
"""The session token changes after a reboot and survives a Core restart within one boot."""
import os, sys, tempfile
d = tempfile.mkdtemp()
os.environ.update(HOME=d, TRINITY_HOME=d + "/h", TRINITY_USER_DIR=d + "/u")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "core"))
from trinity_core import app

bad = []
def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    ok or bad.append(name)

app.boot_id = lambda: "boot-1"
old = app.TOKEN
app.renew_token()
first = app.TOKEN
check("first start renews the token", first != old and (app.DATA / "session.token").read_text() == first)
app.renew_token()
check("restart in the same boot keeps it", app.TOKEN == first)
app.boot_id = lambda: "boot-2"
app.renew_token()
check("reboot renews it", app.TOKEN != first and (app.DATA / "session.token").read_text() == app.TOKEN)
app.boot_id = lambda: ""
last = app.TOKEN
app.renew_token()
check("without a boot id every start renews", app.TOKEN != last)
print(f"{len(bad)} failed")
sys.exit(1 if bad else 0)
