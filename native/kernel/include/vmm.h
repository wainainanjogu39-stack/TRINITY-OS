/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Virtual memory manager: 4-level x86-64 page tables, per-process address spaces, W^X policy. */
#pragma once
#include "types.h"
#include "pmm.h"

#define VM_READ     1u
#define VM_WRITE    2u
#define VM_EXEC     4u
#define VM_USER     8u
#define VM_UNCACHED 16u

/* Address-space layout (documented ABI):
 *   PML4[0]        kernel identity map of physical RAM/MMIO below 4 GiB (supervisor only)
 *   PML4[1..255]   user space, VM_USER mappings only:  USER_BASE .. USER_TOP
 *   PML4[384]      kernel dynamic region (thread stacks with guard pages): KSTACK_BASE..
 */
#define USER_BASE    (1ULL << 39)
#define USER_TOP     0x00007FFFFFFFF000ULL
#define USER_STACK_TOP  0x00007FFFFFFF0000ULL
#define KSTACK_BASE  0xFFFFC00000000000ULL
#define KSTACK_TOP   0xFFFFC08000000000ULL

typedef struct address_space { paddr_t pml4; int is_user; } address_space_t;

/* Layout of the kernel image, so the final kernel page tables can enforce W^X. */
typedef struct {
    uint64_t text_start, text_end, rodata_start, rodata_end, data_start, data_end;   /* page aligned */
    uint64_t low_mmio_base;                                                          /* first UC 2 MiB region (e.g. 0xC0000000) */
    uint64_t phys_limit;                                                             /* map [0, phys_limit) */
} kernel_layout_t;

extern void *(*vmm_p2v)(paddr_t);                     /* physical -> accessible pointer (identity in kernel) */
void  vmm_set_p2v(void *(*fn)(paddr_t));

int   vmm_init(const kernel_layout_t *l);              /* builds + (in kernel) activates the final kernel tables */
address_space_t *vmm_kernel_space(void);
address_space_t *vmm_create_user_space(void);
void  vmm_destroy_space(address_space_t *as);          /* frees tables and owned frames of a user space */

int   vmm_map(address_space_t *as, uintptr_t va, paddr_t pa, size_t length, unsigned perms);
int   vmm_map_alloc(address_space_t *as, uintptr_t va, size_t length, unsigned perms);   /* fresh zeroed frames, owned */
int   vmm_unmap(address_space_t *as, uintptr_t va, size_t length);
int   vmm_protect(address_space_t *as, uintptr_t va, size_t length, unsigned perms);
int   vmm_translate(address_space_t *as, uintptr_t va, paddr_t *pa, unsigned *perms);
void  vmm_activate(address_space_t *as);

/* Safe user-memory access: walks the page tables, never faults. */
int   user_range_ok(address_space_t *as, uintptr_t uva, size_t len, int write);
int   copy_from_user(address_space_t *as, void *dst, uintptr_t usrc, size_t len);
int   copy_to_user(address_space_t *as, uintptr_t udst, const void *src, size_t len);
int   copy_str_from_user(address_space_t *as, char *dst, uintptr_t usrc, size_t max);   /* length incl NUL, or -errno */
