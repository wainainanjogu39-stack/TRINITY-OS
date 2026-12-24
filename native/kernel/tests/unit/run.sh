#!/bin/sh
# Host unit tests (ASan+UBSan). Usage: tests/unit/run.sh [outdir]
set -e
K="$(cd "$(dirname "$0")/../.." && pwd)"; OUT="${1:-${TMPDIR:-/tmp}/trinity-ktest}"; mkdir -p "$OUT"
CC="${CC:-gcc}"; F="-DTRINITY_HOST_TEST -g -fsanitize=address,undefined -fno-sanitize-recover=undefined -Wall -Wextra -std=gnu11 -I$K"
$CC $F "$K/tests/unit/test_mm.c" "$K/mm/pmm.c" "$K/mm/vmm.c" "$K/mm/heap.c" "$K/lib/printf.c" "$K/kernel/log.c" -o "$OUT/test_mm"
$CC $F "$K/tests/unit/test_kernel.c" "$K/mm/pmm.c" "$K/mm/vmm.c" "$K/mm/heap.c" "$K/lib/printf.c" "$K/kernel/log.c" \
    "$K/sched/scheduler.c" "$K/sched/process.c" "$K/kernel/syscall.c" "$K/kernel/elf.c" "$K/security/capability.c" \
    "$K/fs/cpio.c" "$K/fs/vfs.c" "$K/fs/gpt.c" "$K/lib/crc32.c" "$K/dev/kbd.c" "$K/dev/pci.c" "$K/dev/driver.c" "$K/dev/acpi.c" -o "$OUT/test_kernel"
$CC $F "$K/tests/unit/test_fs.c" "$K/fs/tfs.c" "$K/lib/crc32.c" "$K/lib/printf.c" "$K/kernel/log.c" -o "$OUT/test_fs"
$CC $F "$K/tests/unit/test_net.c" "$K/net/net.c" "$K/lib/printf.c" "$K/kernel/log.c" -o "$OUT/test_net"
"$OUT/test_mm"
"$OUT/test_kernel"
"$OUT/test_fs"
"$OUT/test_net"
