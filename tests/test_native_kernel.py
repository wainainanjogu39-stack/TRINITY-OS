#!/usr/bin/env python3
"""Builds the native kernel (normal + self-test configs) and runs its host unit tests; boots QEMU if installed."""
import subprocess, sys, pathlib, shutil
K = pathlib.Path(__file__).resolve().parent.parent / "native" / "kernel"
def run(*a, **kw):
    r = subprocess.run(a, cwd=K, capture_output=True, text=True, **kw); print(r.stdout[-1500:], r.stderr[-1500:]); return r.returncode
rc = run("make", "clean")
rc |= run("make", "-j4")
rc |= run("make", "test")
rc |= run("make", "clean") | run("make", "EXTRA=-DKSELFTEST", "-j4")
q = subprocess.run(["tests/qemu/run.sh", "build/trinity-native.img"], cwd=K, capture_output=True, text=True)
print(q.stdout[-1500:])
if q.returncode == 77: print("NOTE: QEMU not installed - kernel boot NOT verified")
elif q.returncode: rc |= 1
run("make", "clean")
sys.exit(rc)
