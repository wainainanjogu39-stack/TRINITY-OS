#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Static checks: Python and JS syntax, secrets, undeclared Python dependencies."""
import ast, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from github_sync import SECRET, BAD_NAME, ROOT
errors = []
files = [f for f in subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0") if f]
declared = {"cryptography", "pypdf"}
local = {"trinity_core"} | {Path(f).stem for f in files if f.endswith(".py")}
for f in files:
    p = ROOT / f
    if f.startswith(("iso/", "installer/")) and any("NOPASSWD" in l and not l.lstrip().startswith(("#", "//")) for l in p.read_text(errors="replace").splitlines()):
        errors.append(f"{f}: passwordless sudo is not allowed")
    if BAD_NAME.search(f) or SECRET.search(p.read_bytes()): errors.append(f"{f}: possible secret")
    if f.endswith((".py", ".pyw")):
        try: tree = ast.parse(p.read_bytes(), f)
        except SyntaxError as e: errors.append(f"{f}: {e}"); continue
        for n in ast.walk(tree):
            names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module] if isinstance(n, ast.ImportFrom) and not n.level and n.module else []
            for m in (x.split(".")[0] for x in names):
                if m not in sys.stdlib_module_names and m not in declared | local: errors.append(f"{f}: undeclared dependency '{m}'")
    if f.startswith("desktop/") and f.endswith(".js"):
        r = subprocess.run(["node", "--input-type=module", "--check"], input=p.read_bytes(), capture_output=True)
        if r.returncode: errors.append(f"{f}: JavaScript syntax error")
print("\n".join(errors) or f"checks passed on {len(files)} files"); sys.exit(1 if errors else 0)
