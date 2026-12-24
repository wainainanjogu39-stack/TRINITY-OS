/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* TRINITY boot protocol v1: what any boot stage (BIOS MBR today, UEFI later) hands to the kernel.
 * The loader places a boot_info_t at BOOT_INFO_ADDR and passes its address in %ebx/%rdi. */
#pragma once
#include "../include/types.h"

#define BOOT_MAGIC        0x54524E5942303031ULL      /* "TRNYB001" */
#define BOOT_VERSION      1
#define BOOT_INFO_ADDR    0x600UL
#define BOOT_MMAP_MAX     64

enum { MEM_USABLE = 1, MEM_RESERVED = 2, MEM_ACPI_RECLAIM = 3, MEM_ACPI_NVS = 4, MEM_BAD = 5 };  /* = E820 types */

typedef struct PACKED {
    uint64_t base;
    uint64_t length;
    uint32_t type;
    uint32_t attrs;          /* ACPI 3.0 extended attributes (bit0 = valid entry) */
} boot_mmap_entry_t;

typedef struct PACKED {
    uint64_t magic;
    uint32_t version;
    uint32_t flags;          /* bit0: framebuffer valid, bit1: initrd valid */
    uint32_t mmap_count;
    uint32_t boot_drive;
    uint64_t kernel_start, kernel_end;
    uint64_t initrd_base, initrd_size;
    uint64_t fb_base;
    uint32_t fb_width, fb_height, fb_pitch, fb_bpp;
    boot_mmap_entry_t mmap[BOOT_MMAP_MAX];
} boot_info_t;

#define BOOT_FLAG_FB      1u
#define BOOT_FLAG_INITRD  2u

/* Validate loader-provided data; never trust it blindly. Returns 0 or a negative errno. */
static inline int boot_info_validate(const boot_info_t *b) {
    if (!b || b->magic != BOOT_MAGIC || b->version != BOOT_VERSION) return -22;
    if (b->mmap_count == 0 || b->mmap_count > BOOT_MMAP_MAX) return -22;
    for (uint32_t i = 0; i < b->mmap_count; i++) {
        const boot_mmap_entry_t *e = &b->mmap[i];
        if (e->length == 0) continue;
        if (e->base + e->length < e->base) return -75;            /* overflow */
    }
    return 0;
}
