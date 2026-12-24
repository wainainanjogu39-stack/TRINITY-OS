/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/vfs.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"

static int hex8(const uint8_t *p, uint32_t *out) {
    uint32_t v = 0;
    for (int i = 0; i < 8; i++) {
        uint8_t c = p[i]; uint32_t d;
        if (c >= '0' && c <= '9') d = c - '0'; else if (c >= 'a' && c <= 'f') d = c - 'a' + 10;
        else if (c >= 'A' && c <= 'F') d = c - 'A' + 10; else return -1;
        v = v << 4 | d;
    }
    *out = v; return 0;
}

int cpio_next(const uint8_t *buf, size_t len, size_t *off, cpio_entry_t *e) {
    size_t o = *off;
    if (o > len || len - o < 110) return o == len ? 0 : -EINVAL;
    if (memcmp(buf + o, "070701", 6)) return -EINVAL;
    uint32_t mode, fsize, nsize;
    if (hex8(buf + o + 14, &mode) || hex8(buf + o + 54, &fsize) || hex8(buf + o + 94, &nsize)) return -EINVAL;
    if (nsize == 0 || nsize > 4096) return -EINVAL;
    uint64_t name_off = o + 110, name_end = name_off + nsize;
    if (name_end > len || buf[name_end - 1] != 0) return -EINVAL;
    uint64_t data_off = ALIGN_UP(name_end, 4), data_end = data_off + fsize;
    if (data_off > len || data_end < data_off || data_end > len) return -EINVAL;
    if (!strcmp((const char *)buf + name_off, "TRAILER!!!")) { *off = len; return 0; }
    e->name = (const char *)buf + name_off; e->namelen = nsize - 1; e->mode = mode;
    e->data = buf + data_off; e->size = fsize;
    uint64_t next = ALIGN_UP(data_end, 4);
    *off = next > len ? len : next;
    return 1;
}
