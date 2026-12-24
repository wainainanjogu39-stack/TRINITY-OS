/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/heap.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"
#include "../include/log.h"
#include "../include/arch.h"

#define MAGIC_USED 0xA110C8EDu
#define MAGIC_FREE 0xF4EEB10Cu
#define REDZONE    0xDEADBEEFCAFEF00DULL

typedef struct blk {
    uint32_t magic, pad;
    size_t size;                 /* payload bytes (multiple of 16), excludes header and trailing redzone */
    struct blk *next, *prev;     /* address-ordered list of ALL blocks */
    uint64_t pad2;
} __attribute__((aligned(16))) blk_t;  /* 48 bytes: keeps payload 16-aligned */

#define HDR      sizeof(blk_t)
#define RZ       sizeof(uint64_t)

static blk_t *first;
static uint8_t *heap_lo, *heap_hi;
static size_t used_bytes;

static inline uint64_t *redzone(blk_t *b) { return (uint64_t *)((uint8_t *)b + HDR + b->size - RZ); }

int heap_init(void *base, size_t size) {
    uintptr_t a = ALIGN_UP((uintptr_t)base, 16);
    size -= a - (uintptr_t)base;
    size &= ~(size_t)15;
    if (size < HDR + 64) return -EINVAL;
    heap_lo = (uint8_t *)a; heap_hi = heap_lo + size;
    first = (blk_t *)a;
    first->magic = MAGIC_FREE; first->size = size - HDR; first->next = first->prev = NULL;
    used_bytes = 0;
    return 0;
}

void *kmalloc(size_t n) {
    if (!n || n > (size_t)(heap_hi - heap_lo)) return NULL;
    size_t need = ALIGN_UP(n + RZ, 16);
    uint64_t fl = arch_irq_save();
    for (blk_t *b = first; b; b = b->next) {
        if (b->magic != MAGIC_FREE && b->magic != MAGIC_USED) kpanic("heap corruption at %p", (void *)b);
        if (b->magic != MAGIC_FREE || b->size < need) continue;
        if (b->size >= need + HDR + 32) {                           /* split */
            blk_t *r = (blk_t *)((uint8_t *)b + HDR + need);
            r->magic = MAGIC_FREE; r->size = b->size - need - HDR;
            r->next = b->next; r->prev = b;
            if (b->next) b->next->prev = r;
            b->next = r; b->size = need;
        }
        b->magic = MAGIC_USED;
        *redzone(b) = REDZONE;
        used_bytes += b->size;
        arch_irq_restore(fl);
        return (uint8_t *)b + HDR;
    }
    arch_irq_restore(fl);
    return NULL;
}

void *kzalloc(size_t n) { void *p = kmalloc(n); if (p) memset(p, 0, n); return p; }

int kfree_checked(void *p) {
    if (!p) return 0;
    uint8_t *u = p;
    if (u < heap_lo + HDR || u >= heap_hi || ((uintptr_t)u & 15)) return -EINVAL;
    blk_t *b = (blk_t *)(u - HDR);
    if (b->magic != MAGIC_USED) return -EINVAL;                   /* double free or wild pointer */
    if (*redzone(b) != REDZONE) return -EFAULT;                   /* buffer overflow */
    uint64_t fl = arch_irq_save();
    used_bytes -= b->size;
    b->magic = MAGIC_FREE;
    if (b->next && b->next->magic == MAGIC_FREE) {                /* coalesce forward */
        b->size += HDR + b->next->size;
        b->next = b->next->next;
        if (b->next) b->next->prev = b;
    }
    if (b->prev && b->prev->magic == MAGIC_FREE) {                /* coalesce backward */
        b->prev->size += HDR + b->size;
        b->prev->next = b->next;
        if (b->next) b->next->prev = b->prev;
    }
    arch_irq_restore(fl);
    return 0;
}

void kfree(void *p) {
    int r = kfree_checked(p);
    if (r == -EINVAL) kpanic("kfree: invalid or double free %p", p);
    if (r == -EFAULT) kpanic("kfree: heap buffer overflow detected on %p", p);
}

size_t heap_used_bytes(void) { return used_bytes; }
size_t heap_free_bytes(void) {
    size_t f = 0;
    for (blk_t *b = first; b; b = b->next) if (b->magic == MAGIC_FREE) f += b->size;
    return f;
}

int heap_check(void) {
    uint8_t *expect = heap_lo;
    for (blk_t *b = first; b; b = b->next) {
        if ((uint8_t *)b != expect) return -EFAULT;
        if (b->magic == MAGIC_USED) { if (*redzone(b) != REDZONE) return -EFAULT; }
        else if (b->magic != MAGIC_FREE) return -EFAULT;
        if (b->next && b->next->prev != b) return -EFAULT;
        expect = (uint8_t *)b + HDR + b->size;
    }
    return expect == heap_hi ? 0 : -EFAULT;
}
