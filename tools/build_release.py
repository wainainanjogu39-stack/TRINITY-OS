#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Build dist/trinity-os-<ver>.tar.gz (+ signed update bundle trinity-update-<ver>.tgz/.sig)."""
import io, json, os, sys, tarfile, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
from trinity_core import util, sigs
V = util.VERSION
INC = ["core", "desktop", "definitions", "packages", "docs", "installer", "iso", "tools", "tests", "packages-src", "README.md"]
skip = lambda p: "__pycache__" in p.parts or p.suffix == ".pyc" or "signing" in p.parts

def add(t, p, arc):
    if skip(p): return
    if p.is_dir():
        for c in sorted(p.iterdir()): add(t, c, arc + "/" + c.name)
    else: t.add(p, arc)
(ROOT / "VERSION.json").write_text(json.dumps({"version": V, "codename": util.CODENAME}))
out = ROOT / "dist"; out.mkdir(exist_ok=True)
full = out / f"trinity-os-{V}.tar.gz"
with tarfile.open(full, "w:gz") as t:
    t.add(ROOT / "VERSION.json", f"trinity-os-{V}/VERSION.json")
    for n in INC:
        if (ROOT / n).exists(): add(t, ROOT / n, f"trinity-os-{V}/{n}")
# update bundle: what _install_bundle extracts into versions/<v>/ (flat: VERSION.json, core, desktop, ...)
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as t:
    t.add(ROOT / "VERSION.json", "VERSION.json")
    for n in ["core", "desktop", "definitions", "packages", "docs"]:
        add(t, ROOT / n, n)
    for f in (ROOT / "installer" / "bin").iterdir(): t.add(f, "bin/" + f.name)
data = buf.getvalue(); (out / f"trinity-update-{V}.tgz").write_bytes(data)
key = ROOT / "signing" / "release.key"
if key.exists():
    (out / f"trinity-update-{V}.tgz.sig").write_text(sigs.sign(data, key))
print(full, full.stat().st_size, hashlib.sha256(full.read_bytes()).hexdigest())
