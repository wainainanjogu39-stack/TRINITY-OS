# TRINITY Native Edition (standalone kernel)

Implements the "Standalone kernel" track of the Enhancement Blueprint. Independent of Linux; the existing Linux
Edition (installer/, iso/, core/, desktop/) is untouched and still works. The old `kernel/` bring-up experiment is kept as-is.

    cd native/kernel
    make            # build/trinity-native.img  (BIOS MBR bring-up image; UEFI is NOT implemented)
    make test       # host unit tests under ASan/UBSan (508 checks)
    make run        # qemu-system-x86_64 (needs QEMU)
    make qemu-test  # boots the KSELFTEST build headless, asserts "TRINITY-SELFTEST: PASS" on serial

## What exists (blueprint section -> code)
| Area | Implementation |
|---|---|
| Boot protocol | `boot/protocol.h` (validated boot_info + E820 map), `boot/mbr.S` (chunked LBA load, E820, A20, PM) |
| CPU/interrupts | `arch/x86_64`: GDT+TSS (IST for #DF), per-vector stubs with full register frame, spurious-IRQ handling, PIT 100 Hz, PIC |
| Panic/diagnostics | serial + VGA register dump, #PF decode, log-ring tail, recursion guard; QEMU exit device in self-test builds |
| Memory | `mm/pmm.c` bitmap allocator (reserved ranges never freed, double-free detected); `mm/vmm.c` 4-level paging, W^X, guard pages, NX, UC MMIO, per-process spaces, safe copy_from/to_user; `mm/heap.c` coalescing heap with redzones |
| Scheduling | `sched/`: preemptive 4-level priority round-robin, sleep, wait queues, zombie reaping, kernel stacks with guard pages |
| Processes/ABI | ELF64 loader (rejects W+X, overlaps, kernel addresses), ring-3 entry, `int 0x80` syscall ABI v1 (`include/uapi`), capabilities + audit |
| Drivers | serial, VGA console, PS/2 keyboard (make/break, modifiers, E0, ring buffer with overflow count), PCI enumeration, driver framework (probe/start/stop, match tables), ACPI RSDP/MADT parser |
| Storage/FS | GPT parser (CRC + bounds + overlap checks), cpio initramfs + read-only VFS, CRC-32 |
| Userland | `/bin/init` (syscall + hostile-pointer checks) and `/bin/crash` (NULL deref must only kill the process) from the initramfs |
| Filesystem | `fs/tfs.c` TFS: writable, journaled, fsck/repair; host-tested with power-cut injection (not yet attached to a block driver or the VFS) |
| Network | `net/net.c`: Ethernet/ARP/IPv4/ICMP/UDP core, default-deny, fuzzed (no NIC driver, no TCP) |
| Tooling | `tools/mkimage.py` (size/signature checks, sha256 manifest), `tools/mkinitramfs.py`, QEMU runner |

## Not implemented yet (be accurate when describing the product)
UEFI boot and Secure Boot; APIC/SMP (PIC mode only); demand paging, swap, copy-on-write; IPC and handle tables;
virtio/NVMe/AHCI/USB; a block driver, mounting TFS through the VFS; NIC drivers, TCP/IPv6/DHCP/DNS, sockets; libc; framebuffer/GUI; ARM64.
The desktop and Core services still run on the Linux Edition only.

## Verification status
Host unit tests cover all pure logic. The self-test image passed under QEMU (see `docs/evidence/qemu-boot-2026-12-22.txt`).
The kernel has not been booted on physical hardware.
