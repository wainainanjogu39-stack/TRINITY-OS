/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/pmm.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"
#include "../include/arch.h"

static uint64_t bitmap[PMM_MAX_PAGES / 64];           /* bit set = page in use */
static uint64_t rsv[PMM_MAX_PAGES / 64];              /* bit set = never allocatable (firmware/kernel/boot) */
static size_t free_count, usable_total, hint;
extern void *(*vmm_p2v)(paddr_t);                      /* defined in vmm.c: phys->virt accessor */

static inline int  bt(size_t i) { return (bitmap[i >> 6] >> (i & 63)) & 1; }
static inline void bset(size_t i) { bitmap[i >> 6] |= 1ULL << (i & 63); }
static inline void bclr(size_t i) { bitmap[i >> 6] &= ~(1ULL << (i & 63)); }

static void mark_free(size_t i)  { if (bt(i)) { bclr(i); free_count++; } }
static void mark_used(size_t i)  { if (!bt(i)) { bset(i); free_count--; } }

static void reserve_range(paddr_t base, uint64_t len) {
    if (!len || base >= PMM_MAX_PHYS) return;
    uint64_t end = base + len; if (end < base || end > PMM_MAX_PHYS) end = PMM_MAX_PHYS;
    for (uint64_t p = ALIGN_DOWN(base, PAGE_SIZE); p < end; p += PAGE_SIZE) mark_used(p >> PAGE_SHIFT);
}

int pmm_init(const boot_mmap_entry_t *map, size_t n, const pmm_range_t *reserved, size_t nres) {
    if (!map || !n) return -EINVAL;

    for (size_t i = 0; i < ARRAY_LEN(bitmap); i++) bitmap[i] = ~0ULL;
    free_count = usable_total = hint = 0;
    for (size_t i = 0; i < n; i++) {
        if (map[i].type != MEM_USABLE || !map[i].length) continue;
        uint64_t b = map[i].base, e = b + map[i].length;
        if (e < b) continue;                                       /* overflowing entry: ignore */
        b = ALIGN_UP(b, PAGE_SIZE); e = ALIGN_DOWN(e, PAGE_SIZE);
        if (e > PMM_MAX_PHYS) e = PMM_MAX_PHYS;
        for (uint64_t p = b; p < e; p += PAGE_SIZE) mark_free(p >> PAGE_SHIFT);
    }
    reserve_range(0, MiB);                                         /* page 0, BIOS data, VGA, ROMs, kernel low image */
    for (size_t i = 0; i < nres; i++) reserve_range(reserved[i].base, reserved[i].length);
    /* usable_total counts pages that can ever be allocated (after reservations) */
    usable_total = free_count;
    for (size_t i = 0; i < ARRAY_LEN(bitmap); i++) rsv[i] = bitmap[i] & ~0ULL;   /* snapshot: everything not free now is reserved */
    return 0;
}

static int run_free(size_t start, size_t pages) {
    for (size_t i = 0; i < pages; i++) if (bt(start + i)) return 0;
    return 1;
}

paddr_t pmm_alloc_contig(size_t pages, unsigned flags) {
    if (!pages || pages > free_count) return 0;
    size_t total = PMM_MAX_PAGES;
    for (size_t scanned = 0, i = hint; scanned < total; ) {
        if (i + pages > total) { scanned += total - i; i = 0; continue; }
        if (bt(i)) { i++; scanned++; continue; }
        if (run_free(i, pages)) {
            for (size_t k = 0; k < pages; k++) mark_used(i + k);
            hint = i + pages < total ? i + pages : 0;
            paddr_t pa = (paddr_t)i << PAGE_SHIFT;
            if (flags & PMM_ZERO)
                for (size_t k = 0; k < pages; k++) memset(vmm_p2v(pa + k * PAGE_SIZE), 0, PAGE_SIZE);
            return pa;
        }
        i++; scanned++;
    }
    return 0;
}

paddr_t pmm_alloc_page(unsigned flags) { return pmm_alloc_contig(1, flags); }

int pmm_free_contig(paddr_t page, size_t pages) {
    if (!pages || !IS_ALIGNED(page, PAGE_SIZE) || page == 0) return -EINVAL;
    uint64_t end = page + (uint64_t)pages * PAGE_SIZE;
    if (end < page || end > PMM_MAX_PHYS) return -EINVAL;
    size_t first = page >> PAGE_SHIFT;
    for (size_t i = 0; i < pages; i++) {
        size_t k = first + i;
        if ((rsv[k >> 6] >> (k & 63)) & 1) return -EINVAL;                 /* reserved memory is never freed */
        if (!bt(k)) return -EBUSY;                                           /* double free: change nothing */
    }
    for (size_t i = 0; i < pages; i++) mark_free(first + i);
    if (first < hint) hint = first;
    return 0;
}
int pmm_free_page(paddr_t page) { return pmm_free_contig(page, 1); }
size_t pmm_free_pages(void) { return free_count; }
size_t pmm_total_pages(void) { return usable_total; }
int pmm_is_free(paddr_t page) { return page < PMM_MAX_PHYS && !bt(page >> PAGE_SHIFT); }
