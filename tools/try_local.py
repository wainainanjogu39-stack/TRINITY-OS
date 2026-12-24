#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Try the TRINITY desktop locally with separate test data. Installs nothing; Ctrl+C stops it."""
import os, socket, subprocess, sys, time, webbrowser
from pathlib import Path

root = Path(__file__).resolve().parent.parent
test = Path.home() / "TrinityTest"          # outside the project, so it is never uploaded
(test / "files").mkdir(parents=True, exist_ok=True)
PORT = 7788
def listening():
    with socket.socket() as s: return s.connect_ex(("127.0.0.1", PORT)) == 0
if listening(): raise SystemExit(f"Port {PORT} is busy. Close the other test window first.")
env = dict(os.environ, TRINITY_HOME=str(test / "data"), TRINITY_USER_DIR=str(test / "files"),
           TRINITY_PORT=str(PORT), TRINITY_HOST="127.0.0.1", PYTHONPATH=str(root / "core"), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
server = subprocess.Popen([sys.executable, "-m", "trinity_core"], env=env)
try:
    for _ in range(60):
        if listening() or server.poll() is not None: break
        time.sleep(0.5)
    if server.poll() is not None or not listening(): raise SystemExit("TRINITY did not start. Copy the error above.")
    url = f"http://127.0.0.1:{PORT}/?t=" + (test / "data" / "session.token").read_text().strip()
    print(f"\nOpen this if no browser appears:\n{url}\n\nPress Ctrl+C to stop. Test data: {test}")
    if "--no-browser" not in sys.argv: webbrowser.open(url)
    server.wait()
except KeyboardInterrupt:
    pass
finally:
    server.terminate()
