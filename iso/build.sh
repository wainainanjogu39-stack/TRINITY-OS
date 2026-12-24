#!/usr/bin/env bash
# Builds trinity-os-<ver>-amd64.iso (hybrid BIOS+UEFI USB image).  Run on a Debian/Ubuntu host with internet:
#   sudo apt-get install -y live-build debootstrap xorriso squashfs-tools && sudo ./iso/build.sh
# STATUS: written but NOT boot-tested (the authoring sandbox has no access to Debian mirrors, qemu or live-build).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; SRC="$(dirname "$HERE")"; WORK="${WORK:-$SRC/iso-work}"
[ "$(id -u)" = 0 ] || exec sudo -E "$0" "$@"
for c in lb debootstrap xorriso; do command -v $c >/dev/null || { echo "missing $c: apt-get install live-build debootstrap xorriso"; exit 1; }; done
VER=$(python3 -c "import json;print(json.load(open('$SRC/VERSION.json'))['version'])" 2>/dev/null || (cd "$SRC" && python3 tools/build_release.py >/dev/null && python3 -c "import json;print(json.load(open('VERSION.json'))['version'])"))
rm -rf "$WORK"; mkdir -p "$WORK"; cd "$WORK"
lb config --distribution trixie --architectures amd64 --binary-images iso-hybrid --bootloaders "syslinux,grub-efi" --bootappend-live "boot=live components quiet splash" \
  --iso-application "TRINITY OS" --iso-volume "TRINITY_OS_${VER}" --iso-publisher "TRINITY OS" --debian-installer live --debian-installer-gui false \
  --archive-areas "main contrib non-free-firmware" --firmware-chroot true --apt-recommends false --security true --updates true
cp -a "$HERE/config/." config/
# bake the release into the image; the chroot hook runs the same installer used on real machines
mkdir -p config/includes.chroot/usr/src; rm -rf config/includes.chroot/usr/src/trinity; mkdir -p config/includes.chroot/usr/src/trinity
tar -C "$SRC" --exclude=iso-work --exclude=dist --exclude=signing --exclude=__pycache__ -cf - . | tar -C config/includes.chroot/usr/src/trinity -xf -
mkdir -p config/includes.installer; cp "$HERE/preseed.cfg" config/includes.installer/preseed.cfg
lb build 2>&1 | tee build.log
ISO=$(ls *.iso | head -1); mv "$ISO" "$SRC/dist/trinity-os-${VER}-amd64.iso" 2>/dev/null || { mkdir -p "$SRC/dist"; mv "$ISO" "$SRC/dist/trinity-os-${VER}-amd64.iso"; }
( cd "$SRC/dist" && sha256sum "trinity-os-${VER}-amd64.iso" > "trinity-os-${VER}-amd64.iso.sha256" ); echo "ISO: $SRC/dist/trinity-os-${VER}-amd64.iso"
