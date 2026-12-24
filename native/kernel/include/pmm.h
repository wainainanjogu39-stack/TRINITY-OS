/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Physical memory manager: bitmap page allocator over the firmware memory map. */
#pragma once
#include "types.h"
#include "../boot/protocol.h"

#define PMM_MAX_PHYS   (4ULL * GiB)                  /* identity-mapped range managed today */
#define PMM_MAX_PAGES  (PMM_MAX_PHYS >> PAGE_SHIFT)
#define PMM_ZERO       1u                            /* flag: return a zeroed page */

typedef struct { paddr_t base; uint64_t length; } pmm_range_t;
typedef struct { paddr_t base; size_t pages; } page_run_t;

/* Marks every page used, frees USABLE map regions (shrunk inward to page boundaries, clipped to
 * PMM_MAX_PHYS), then re-reserves page 0, the legacy first MiB and every range in `reserved`. */
int     pmm_init(const boot_mmap_entry_t *map, size_t n, const pmm_range_t *reserved, size_t nres);
paddr_t pmm_alloc_page(unsigned flags);               /* 0 on failure (page 0 is never handed out) */
paddr_t pmm_alloc_contig(size_t pages, unsigned flags);
int     pmm_free_page(paddr_t page);                  /* 0, -EINVAL (bad/unaligned/range), -EBUSY (double free) */
int     pmm_free_contig(paddr_t page, size_t pages);
size_t  pmm_free_pages(void);
size_t  pmm_total_pages(void);
int     pmm_is_free(paddr_t page);
