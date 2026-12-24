/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "types.h"
#include "sched.h"
#include "uapi/syscall_numbers.h"
long syscall_dispatch(process_t *p, uint64_t nr, uint64_t a0, uint64_t a1, uint64_t a2, uint64_t a3, uint64_t a4, uint64_t a5);
extern void (*syscall_console_write)(const char *s, size_t n);      /* sink for SYS_write (set by the console driver) */
