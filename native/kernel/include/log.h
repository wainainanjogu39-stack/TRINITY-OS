/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Structured kernel log (ring buffer + pluggable sinks) and panic/assert. */
#pragma once
#include "types.h"
#include <stdarg.h>

enum { LOG_DEBUG, LOG_INFO, LOG_WARN, LOG_ERROR, LOG_AUDIT };
#define LOG_LINE_MAX 160

int  kvsnprintf(char *buf, size_t n, const char *fmt, va_list ap);
int  ksnprintf(char *buf, size_t n, const char *fmt, ...) __attribute__((format(printf, 3, 4)));
void klog(int level, const char *fmt, ...) __attribute__((format(printf, 2, 3)));
void log_set_sink(void (*sink)(const char *s, size_t n));
void log_set_level(int min_level);
size_t log_ring_read(char *out, size_t max);        /* copies newest-first-truncated tail, NUL-terminated */
uint64_t log_ring_dropped(void);                     /* bytes overwritten since boot */
void log_ring_reset(void);

void kpanic(const char *fmt, ...) NORETURN __attribute__((format(printf, 1, 2)));
#define KASSERT(c) do { if (!(c)) kpanic("assertion failed: %s (%s:%d)", #c, __FILE__, __LINE__); } while (0)
#define kinfo(...)  klog(LOG_INFO,  __VA_ARGS__)
#define kwarn(...)  klog(LOG_WARN,  __VA_ARGS__)
#define kerr(...)   klog(LOG_ERROR, __VA_ARGS__)
