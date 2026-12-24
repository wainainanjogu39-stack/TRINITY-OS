/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* TRINITY syscall ABI v1 - shared by kernel and userland. Calling convention (int 0x80):
 *   rax = number, args in rdi, rsi, rdx, r10, r8, r9; result in rax (negative = -errno). */
#pragma once
#define TRINITY_ABI_VERSION 1
#define SYS_EXIT        1     /* exit(code) */
#define SYS_WRITE       2     /* write(fd, buf, len): fd 1/2 = console (needs CAP_CONSOLE) */
#define SYS_YIELD       3
#define SYS_GETPID      4
#define SYS_CLOCK_MS    5     /* milliseconds since boot */
#define SYS_SLEEP_MS    6
#define SYS_ABI_VERSION 7
#define SYS_NUM_MAX     8     /* numbers >= this return -ENOSYS */
