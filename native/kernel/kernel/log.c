/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Kernel log: formatted lines -> ring buffer (always) + optional sink (serial/VGA). Interrupt safe. */
#include "../include/log.h"
#include "../include/ring.h"
#include "../include/arch.h"

#define RING_BYTES 16384
static uint8_t ring_store[RING_BYTES];
static ring_t ring;
static int ring_ready, min_level = LOG_INFO;
static void (*sink)(const char *, size_t);
extern volatile uint64_t g_ticks;                        /* timer tick counter, 0 on host */
static const char *const lvl_name[] = { "DBG", "INF", "WRN", "ERR", "AUD" };

void log_set_sink(void (*s)(const char *, size_t)) { sink = s; }
void log_set_level(int l) { min_level = l; }
void log_ring_reset(void) { ring_ready = 0; }
uint64_t log_ring_dropped(void) { return ring_ready ? ring.dropped : 0; }

static void ring_put(const char *s, size_t n) {
    if (!ring_ready) { ring_init(&ring, ring_store, 1, RING_BYTES); ring_ready = 1; }
    for (size_t i = 0; i < n; i++) ring_push_overwrite(&ring, &s[i]);
}

void klog(int level, const char *fmt, ...) {
    if (level < min_level) return;
    char line[LOG_LINE_MAX];
    uint64_t t = g_ticks;
    int h = ksnprintf(line, sizeof line, "[%5u.%02u] %s ", (unsigned)(t / 100), (unsigned)(t % 100), lvl_name[level <= LOG_AUDIT ? level : 0]);
    va_list ap; va_start(ap, fmt);
    int b = kvsnprintf(line + h, sizeof line - h - 1, fmt, ap);
    va_end(ap);
    size_t n = (size_t)h + (size_t)b; if (n > sizeof line - 2) n = sizeof line - 2;
    line[n++] = '\n';
    uint64_t fl = arch_irq_save();
    ring_put(line, n);
    if (sink) sink(line, n);
    arch_irq_restore(fl);
}

size_t log_ring_read(char *out, size_t max) {
    if (!max) return 0;
    size_t cnt = ring_ready ? ring_count(&ring) : 0, skip = cnt > max - 1 ? cnt - (max - 1) : 0, o = 0;
    for (size_t i = 0; i < cnt; i++) {
        char c = (char)ring.buf[(ring.tail + i) & (ring.cap - 1)];
        if (i >= skip) out[o++] = c;
    }
    out[o] = 0;
    return o;
}
