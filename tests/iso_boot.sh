#!/bin/sh
# Boot the ISO's kernel and live filesystem in QEMU; pass only if TRINITY Core's service starts.
# Does NOT test the boot menu, installer, desktop display or real hardware.
ISO="${1:?usage: iso_boot.sh file.iso}"; T=$(mktemp -d); LOG="${2:-iso-boot.log}"; : > "$LOG"
xorriso -osirrox on -indev "$ISO" -extract /live "$T/live" >/dev/null 2>&1 || { echo "cannot read ISO"; exit 1; }
qemu-system-x86_64 -accel kvm -accel tcg -m 2048 -display none -no-reboot -serial file:"$LOG" \
  -kernel "$(ls "$T"/live/vmlinuz* | head -1)" -initrd "$(ls "$T"/live/initrd* | head -1)" -cdrom "$ISO" \
  -append "boot=live components console=ttyS0 systemd.journald.forward_to_console=1" &
Q=$!; i=0
while [ $i -lt 180 ] && kill -0 $Q 2>/dev/null; do
  grep -q "Started .*TRINITY Core" "$LOG" && break; sleep 5; i=$((i+1))
done
sleep 20; kill $Q 2>/dev/null
grep -q "Started .*TRINITY Core" "$LOG" && ! grep -qE "trinity-core.service: (Failed|Main process exited)" "$LOG" \
  && { echo "ISO BOOT PASS"; exit 0; }
tail -60 "$LOG"; echo "ISO BOOT FAIL"; exit 1
