#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Build + sign .tpkg application packages.  pack.py <srcdir> [outdir] [--unsigned]"""
import sys, zipfile, hashlib, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root / "core"))
from trinity_core import sigs
args = [a for a in sys.argv[1:] if not a.startswith("--")]
src = pathlib.Path(args[0]); out = pathlib.Path(args[1] if len(args) > 1 else root / "packages"); out.mkdir(exist_ok=True)
files = sorted(p for p in src.rglob("*") if p.is_file())
sums = "\n".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(src)}" for p in files) + "\n"
dst = out / f"{src.name}.tpkg"
with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
    for p in files: z.write(p, p.relative_to(src))
    if "--unsigned" not in sys.argv:
        z.writestr("CHECKSUMS", sums); z.writestr("SIGNATURE", sigs.sign(sums.encode(), next((a[6:] for a in sys.argv if a.startswith("--key=")), root / "signing" / "release.key")))
print("built", dst)
