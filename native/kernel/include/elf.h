/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "types.h"
#include "vmm.h"
/* Loads a statically linked ELF64 x86-64 ET_EXEC image into a fresh user address space.
 * Rejects malformed headers, segments outside user space, W+X segments and overlapping segments. */
int elf_load(address_space_t *as, const void *img, size_t len, uint64_t *entry);
