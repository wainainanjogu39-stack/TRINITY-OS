#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Build + sign the Sentinel threat-intelligence bundle. Usage: make_defs.py [version]"""
import json, sys, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "core"))
from trinity_core import sigs
root = pathlib.Path(__file__).resolve().parent.parent
ver = sys.argv[1] if len(sys.argv) > 1 else time.strftime("%Y.%m.%d")
d = {"version": ver,
 "patterns": [
  {"id": "TS-0001", "name": "EICAR Anti-Virus Test File", "severity": "high",
   "regex": r"X5O!P%@AP\[4\\PZX54\(P\^\)7CC\)7\}\$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!\$H\+H\*"},
  {"id": "TS-0100", "name": "Reverse shell (bash /dev/tcp)", "severity": "high", "regex": r"bash\s+-i\s+>&\s*/dev/tcp/\d"},
  {"id": "TS-0101", "name": "Reverse shell (netcat -e)", "severity": "high", "regex": r"\bnc(at)?\s+(-\w+\s+)*-e\s+/bin/(ba)?sh"},
  {"id": "TS-0102", "name": "Reverse shell (python socket+dup2)", "severity": "high", "regex": r"socket\.socket\(.{0,200}dup2\(.{0,200}(/bin/sh|/bin/bash)"},
  {"id": "TS-0110", "name": "Obfuscated payload execution (base64 | shell)", "severity": "high", "regex": r"base64\s+(-d|--decode)[^\n|]*\|\s*(ba)?sh"},
  {"id": "TS-0111", "name": "Remote script piped to shell with persistence", "severity": "medium", "regex": r"(curl|wget)[^\n]*\|\s*(sudo\s+)?(ba)?sh[^\n]*(crontab|systemctl enable|\.bashrc)"},
  {"id": "TS-0120", "name": "Cryptominer (stratum pool)", "severity": "high", "regex": r"stratum\+(tcp|ssl)://"},
  {"id": "TS-0130", "name": "Ransom note text", "severity": "high", "regex": r"your (files|documents) (have been|are) (encrypted|locked).{0,200}(bitcoin|btc|monero|decrypt)"},
  {"id": "TS-0140", "name": "Windows macro dropper (PowerShell -enc)", "severity": "medium", "regex": r"powershell(\.exe)?\s+(-\w+\s+)*-e(nc|ncodedcommand)\s+[A-Za-z0-9+/=]{40,}"},
 ],
 "hashes": [
  {"sha256": "275a021bbfb6489e54d471899f7db9d1663fc695ec2fe2a2c4538aabf651fd0f", "name": "EICAR-Test-File (hash)"}
 ]}
raw = json.dumps(d, indent=1).encode()
out = root / "definitions"; out.mkdir(exist_ok=True)
(out / "intel.json").write_bytes(raw)
(out / "intel.json.sig").write_text(sigs.sign(raw, root / "signing" / "release.key"))
print("signed definitions", ver, len(d["patterns"]), "patterns")
