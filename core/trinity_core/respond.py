# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Source review, reviewable remediation script and incident timeline."""
import time
import re
from .app import route
from . import util
from .util import safe, rel, HttpError, ROOT, DATA
from .shield import db, findings

RULES = [(r"\b(eval|exec)\s*\(", "High", "Runs text as code; parse the input instead"),
         (r"shell\s*=\s*True|os\.system\s*\(", "High", "Shell injection risk; pass an argument list"),
         (r"pickle\.loads?\s*\(", "High", "Unsafe deserialisation; use JSON for untrusted data"),
         (r"verify\s*=\s*False|_create_unverified_context", "Medium", "TLS verification disabled"),
         (r"\.innerHTML\s*=\s*(?![\"']{2})", "Medium", "Possible script injection; use textContent"),
         (r"hashlib\.(md5|sha1)\b", "Low", "Weak hash; use SHA-256, or a password hash for passwords"),
         (r"(?i)(password|secret|api_?key)\s*=\s*[\"'][^\"']{6,}[\"']", "High", "Secret written into source")]


@route("POST", "/api/shield/review")
def review(r):
    p = safe(r.body.get("path", ""))
    if not p.is_file() or p.stat().st_size > 1_000_000:
        raise HttpError(400, "Pick a source file under 1 MB")
    out = [{"line": n, "severity": sev, "issue": msg}
           for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1)
           for rx, sev, msg in RULES if re.search(rx, line)]
    return {"file": rel(p), "issues": out, "limitations": "Line patterns only; expect false positives and misses"}


# Fixed commands only: finding text is never turned into a command.
FIXES = {"Address space randomisation is weak": "sysctl -w kernel.randomize_va_space=2",
         "TCP SYN cookies is weak": "sysctl -w net.ipv4.tcp_syncookies=1",
         "TRINITY data folder is open to other users": f"chmod 700 '{DATA}'"}


def save(name, text):
    (ROOT / "Documents").mkdir(exist_ok=True)
    p = safe(str(ROOT / "Documents" / name))
    p.write_text(text)
    return {"path": rel(p)}


@route("POST", "/api/shield/remediation")
def remediation(r):
    lines = ["#!/bin/sh", "# Review every line before running. TRINITY never runs this file.", "set -eu"]
    for f in findings(r):
        cmd = FIXES.get(f["title"])
        lines.append(cmd if cmd else "# Manual: " + " ".join(f"{f['title']} - {f['remediation']}".split()))
    return save("remediation.sh", "\n".join(lines) + "\n")


@route("POST", "/api/shield/timeline")
def timeline(r):
    case = db.load()["cases"].get(r.body.get("id"))
    if not case:
        raise HttpError(404, "No such case")
    events = [(c["t"], f"{c['action']}: {c.get('source', '')} by {c.get('collector', '')}") for c in case["custody"]]
    for e in case["evidence"]:
        try:
            events.append((safe(e["source"].lstrip("/")).stat().st_mtime, f"source last modified: {e['source']}"))
        except (OSError, HttpError):
            pass
    text = "\n".join(f"{time.strftime('%Y-%m-%d %H:%M:%SZ', time.gmtime(t))}  {d}" for t, d in sorted(events))
    return save(f"timeline-{int(util.now())}.txt", f"Case: {case['name']}\n{text}\n")
