# TRINITY boot protocol v1 and memory-map contract

Source of truth: `native/kernel/boot/protocol.h`. Today only the **BIOS MBR** loader (`boot/mbr.S`) produces it. **UEFI is not implemented**; a UEFI loader must produce the same structure so the kernel does not change.

## Contract
The loader places a `boot_info_t` at physical `0x600` (`BOOT_INFO_ADDR`) and passes its address in `%ebx`/`%rdi`.

| Field | Meaning |
|---|---|
| `magic` | `0x54524E5942303031` ("TRNYB001") |
| `version` | `1`; the kernel rejects any other value |
| `flags` | bit0 framebuffer valid, bit1 initrd valid |
| `mmap_count` | 1..64 entries; anything else is rejected |
| `mmap[]` | `{base, length, type, attrs}`, types follow E820: 1 usable, 2 reserved, 3 ACPI reclaim, 4 ACPI NVS, 5 bad |
| `kernel_start/end` | physical extent of the kernel image |
| `initrd_base/size` | cpio initramfs (when flag set) |
| `fb_*` | framebuffer base, width, height, pitch, bpp (when flag set) |

## Kernel-side rules
1. `boot_info_validate()` runs before anything else. It checks magic, version, entry count and `base + length` overflow. Failure is a panic with a clear serial message (an invalid handoff is rejected, never trusted).
2. Only `MEM_USABLE` ranges feed the physical allocator. Reserved, ACPI, bad memory, the kernel image, the initrd, the boot-info page and low memory stay reserved; the allocator never frees reserved ranges.
3. Entries may be unsorted or overlap; the kernel must not assume otherwise (a reserved overlap wins).
4. The boot log prints the validated memory map so a boot can be audited from the serial console.

## Versioning
Add fields only at the end and bump `BOOT_VERSION`; the kernel refuses versions it does not know.

## Status
Validation logic is unit-tested on the host. The BIOS loader and handoff have booted in QEMU, **not on hardware**. Required for the UEFI milestone: a UEFI loader, kernel-image signature validation, and a QEMU+OVMF boot test.
