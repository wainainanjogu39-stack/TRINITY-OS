#!/bin/sh
# Boots the KSELFTEST image headless; success = serial shows PASS and QEMU exits via isa-debug-exit (status 33).
IMG="${1:?image}"; command -v qemu-system-x86_64 >/dev/null || { echo "qemu-system-x86_64 not installed: SKIPPED"; exit 77; }
LOG="$(mktemp)"
timeout 60 qemu-system-x86_64 -drive format=raw,file="$IMG" -m 128 -display none -serial file:"$LOG" -no-reboot \
  -device isa-debug-exit,iobase=0xf4,iosize=0x04
RC=$?; cat "$LOG"
[ "$RC" -eq 33 ] && grep -q "TRINITY-SELFTEST: PASS" "$LOG" && { echo "QEMU SELFTEST PASS"; exit 0; }
echo "QEMU SELFTEST FAIL (qemu exit $RC)"; exit 1
