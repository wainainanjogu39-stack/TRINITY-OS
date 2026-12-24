#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Build + validate the BIOS bring-up disk image: MBR (sector 0) + kernel (sector 1..). Fails loudly on bad input.
usage: mkimage.py <mbr.S> <kernel.bin> <out.img> <gcc> <ld>"""
import sys, subprocess, hashlib, json, os, tempfile
mbr_src, kbin, out, gcc, ld = sys.argv[1:6]
MAX_KERNEL = 0x9F000 - 0x10000
k = open(kbin, "rb").read()
if not k: sys.exit("kernel.bin is empty")
if len(k) > MAX_KERNEL: sys.exit(f"kernel.bin {len(k)} bytes exceeds the {MAX_KERNEL} bytes available below 640 KiB")
pad = (-len(k)) % 512
k += b"\0" * pad
sectors = len(k) // 512
with tempfile.TemporaryDirectory() as t:
    o, b = os.path.join(t, "m.o"), os.path.join(t, "m.bin")
    subprocess.check_call([gcc, "-c", f"-DSECTORS={sectors}", mbr_src, "-o", o])
    subprocess.check_call([ld, "-Ttext=0x7C00", "-e", "mbr", "--oformat", "binary", o, "-o", b])
    mbr = open(b, "rb").read()
if len(mbr) != 512: sys.exit(f"MBR is {len(mbr)} bytes, must be exactly 512")
if mbr[510:512] != b"\x55\xaa": sys.exit("MBR boot signature missing")
img = mbr + k
img += b"\0" * (-len(img) % (1 << 20) if len(img) < (1 << 20) else 0)
img += b"\0" * (-len(img) % 512)
open(out, "wb").write(img)
man = {"image": os.path.basename(out), "bytes": len(img), "kernel_sectors": sectors, "kernel_bytes": len(k) - pad,
       "sha256": hashlib.sha256(img).hexdigest(), "boot": "BIOS MBR (UEFI not implemented)"}
json.dump(man, open(out + ".json", "w"), indent=1)
print(f"{out}: {len(img)} bytes, kernel {sectors} sectors, sha256 {man['sha256'][:16]}...")
