/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Fixed-capacity ring buffer of fixed-size elements. Power-of-two capacity.
 * Overflow policy is explicit: ring_push() fails (and counts a drop) when full;
 * ring_push_overwrite() discards the oldest element. */
#pragma once
#include "types.h"
#include "kstring.h"

typedef struct {
    uint8_t *buf;
    uint32_t esize, cap, head, tail;     /* head: next write, tail: next read (free-running) */
    uint64_t dropped;
} ring_t;

static inline int ring_init(ring_t *r, void *storage, uint32_t esize, uint32_t cap) {
    if (!storage || !esize || cap < 2 || (cap & (cap - 1))) return -22;
    r->buf = storage; r->esize = esize; r->cap = cap; r->head = r->tail = 0; r->dropped = 0;
    return 0;
}
static inline uint32_t ring_count(const ring_t *r) { return r->head - r->tail; }
static inline bool ring_empty(const ring_t *r) { return r->head == r->tail; }
static inline bool ring_full(const ring_t *r) { return ring_count(r) == r->cap; }
static inline int ring_push(ring_t *r, const void *e) {
    if (ring_full(r)) { r->dropped++; return -1; }
    memcpy(r->buf + (size_t)(r->head & (r->cap - 1)) * r->esize, e, r->esize);
    r->head++;
    return 0;
}
static inline void ring_push_overwrite(ring_t *r, const void *e) {
    if (ring_full(r)) { r->tail++; r->dropped++; }
    ring_push(r, e);
}
static inline int ring_pop(ring_t *r, void *e) {
    if (ring_empty(r)) return -1;
    memcpy(e, r->buf + (size_t)(r->tail & (r->cap - 1)) * r->esize, r->esize);
    r->tail++;
    return 0;
}
