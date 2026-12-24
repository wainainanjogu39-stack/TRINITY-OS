#!/usr/bin/env python3
# Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Pack files into a cpio 'newc' archive and emit a C source embedding it. usage: mkinitramfs.py out.c name=path ..."""
import sys

def entry(name, mode, data, ino):
    nm = name.encode() + b"\0"
    h = "070701" + "".join("%08X" % v for v in (ino, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(nm), 0))
    b = h.encode() + nm
    b += b"\0" * (-len(b) % 4) + data
    return b + b"\0" * (-len(b) % 4)

def main():
    out, items = sys.argv[1], sys.argv[2:]
    arch, ino = b"", 1
    for d in ("bin", "etc"):
        arch += entry(d, 0o040755, b"", ino); ino += 1
    for it in items:
        name, path = it.split("=", 1)
        data = open(path, "rb").read()
        arch += entry(name, 0o100755 if name.startswith("bin/") else 0o100644, data, ino); ino += 1
    arch += entry("TRAILER!!!", 0, b"", 0)
    with open(out, "w") as f:
        f.write("const unsigned long initramfs_size = %d;\nconst unsigned char initramfs_data[] __attribute__((aligned(4))) = {\n" % len(arch))
        for i in range(0, len(arch), 16):
            f.write(",".join(str(c) for c in arch[i:i + 16]) + ",\n")
        f.write("0};\n")
main()
