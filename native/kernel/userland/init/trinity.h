/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Minimal user-mode syscall wrappers (ABI v1, int 0x80). */
#pragma once
typedef unsigned long u64; typedef long i64;
static inline i64 sc(u64 n, u64 a, u64 b, u64 c) {
    i64 r; __asm__ volatile("int $0x80" : "=a"(r) : "a"(n), "D"(a), "S"(b), "d"(c) : "memory", "rcx", "r11"); return r;
}
static inline void say(const char *s) { u64 n = 0; while (s[n]) n++; sc(2, 1, (u64)s, n); }
static inline void exit_(int c) { for (;;) sc(1, (u64)c, 0, 0); }
