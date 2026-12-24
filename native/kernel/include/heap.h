/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Kernel heap: address-ordered first-fit with coalescing, integrity magics and redzones. */
#pragma once
#include "types.h"

int    heap_init(void *base, size_t size);
void  *kmalloc(size_t n);
void  *kzalloc(size_t n);
void   kfree(void *p);                       /* panics on corruption / double free */
int    kfree_checked(void *p);               /* 0, -EINVAL (not a live block), -EFAULT (redzone smashed) */
size_t heap_free_bytes(void);
size_t heap_used_bytes(void);
int    heap_check(void);                     /* walks every block; 0 if consistent, else -EFAULT */
