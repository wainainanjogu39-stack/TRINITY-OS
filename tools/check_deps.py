#!/usr/bin/env python3
"""Build gate: check_deps.py osv-feed.json  (exit 1 on a confirmed match in this environment)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
from trinity_core import vulns

hits = [f for f in vulns.match(json.loads(Path(sys.argv[1]).read_text()), vulns.inventory(), *vulns.os_ecosystem())
        if f["confidence"] == "high"]
for f in hits:
    print(f["id"], f["asset"], f["remediation"])
sys.exit(1 if hits else 0)
