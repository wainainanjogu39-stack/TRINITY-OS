# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Standard Mode: security and computer health in everyday language."""
import shutil
from .app import route
from .util import ROOT
from . import shield, vulns, autosoc

WHEN = {"Critical": "Fix today", "High": "Fix today", "Medium": "Fix this week"}


def summarize(found, actions, disk_free, protected):
    items = [{"text": f["title"], "when": WHEN[f["severity"]], "todo": f["remediation"]}
             for f in found if f["severity"] in WHEN]
    waiting = sum(a["status"] == "proposed" for a in actions)
    if waiting:
        items.append({"text": f"{waiting} suspicious file(s) need your decision", "when": "Fix today",
                      "todo": "Switch to Cyber Mode and open SOC actions"})
    if disk_free < 0.1:
        items.append({"text": "Your storage is almost full", "when": "Fix this week",
                      "todo": "Delete or move files you no longer need"})
    if not protected:
        items.append({"text": "Change detection is not set up", "when": "Recommended",
                      "todo": "Press Protect my Documents"})
    urgent = any(i["when"] == "Fix today" for i in items)
    level = "red" if urgent else "yellow" if items else "green"
    title = {"red": "Action needed", "yellow": "A few things to look at", "green": "No problems found by the checks run"}
    return {"level": level, "title": title[level], "items": items[:10]}


@route("GET", "/api/shield/simple")
def simple(r):
    d = shutil.disk_usage(ROOT)
    return summarize(shield.db.load()["findings"], autosoc.store.load()["actions"], d.free / d.total,
                     bool(vulns.fim.load()["paths"]))
