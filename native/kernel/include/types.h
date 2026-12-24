/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* TRINITY native kernel - basic types and helpers (freestanding-safe). */
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

typedef uint64_t paddr_t;

#define PAGE_SIZE   4096UL
#define PAGE_SHIFT  12
#define HUGE_SIZE   (2UL * 1024 * 1024)
#define KiB         1024UL
#define MiB         (1024UL * KiB)
#define GiB         (1024UL * MiB)

#define ALIGN_UP(x, a)    ((((uint64_t)(x)) + ((uint64_t)(a) - 1)) & ~((uint64_t)(a) - 1))
#define ALIGN_DOWN(x, a)  (((uint64_t)(x)) & ~((uint64_t)(a) - 1))
#define IS_ALIGNED(x, a)  ((((uint64_t)(x)) & ((uint64_t)(a) - 1)) == 0)
#define ARRAY_LEN(a)      (sizeof(a) / sizeof((a)[0]))
#define NORETURN          __attribute__((noreturn))
#define PACKED            __attribute__((packed))
#define UNUSED            __attribute__((unused))
