/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include <stdio.h>
#include <stdlib.h>
#include <setjmp.h>
#include <stdarg.h>
#include "../../include/types.h"
#include "../../include/log.h"
#include "../../include/kerrno.h"

static int t_fail, t_pass;
static jmp_buf t_panic_jb;
static int t_panic_armed;
static char t_panic_msg[256];
volatile uint64_t g_ticks;

#define CHECK(c) do { if (c) t_pass++; else { t_fail++; printf("  FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)
#define CHECK_EQ(a, b) do { long long _a = (long long)(a), _b = (long long)(b); \
    if (_a == _b) t_pass++; else { t_fail++; printf("  FAIL %s:%d: %s == %s (%lld vs %lld)\n", __FILE__, __LINE__, #a, #b, _a, _b); } } while (0)

void kpanic(const char *fmt, ...) {
    va_list ap; va_start(ap, fmt); kvsnprintf(t_panic_msg, sizeof t_panic_msg, fmt, ap); va_end(ap);
    if (t_panic_armed) longjmp(t_panic_jb, 1);
    printf("UNEXPECTED PANIC: %s\n", t_panic_msg); exit(2);
}
/* run stmt expecting kpanic */
#define EXPECT_PANIC(stmt) do { t_panic_armed = 1; if (setjmp(t_panic_jb) == 0) { stmt; t_fail++; \
    printf("  FAIL %s:%d: expected panic\n", __FILE__, __LINE__); } else t_pass++; t_panic_armed = 0; } while (0)

#define RUN(fn) do { printf("%s\n", #fn); fn(); } while (0)
#define FINISH() do { printf("%d passed, %d failed\n", t_pass, t_fail); return t_fail ? 1 : 0; } while (0)

/* Fake physical memory: a host arena that stands in for RAM at ARENA_BASE. */
#define ARENA_BASE  0x1000000ULL
static uint8_t *arena; static size_t arena_size;
static void *arena_p2v(paddr_t pa) { return arena + (pa - ARENA_BASE); }
