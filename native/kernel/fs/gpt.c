/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/gpt.h"
#include "../include/heap.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"

#define MAX_ENTRIES 128
static uint32_t rd32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static uint64_t rd64(const uint8_t *p) { return rd32(p) | (uint64_t)rd32(p + 4) << 32; }

int gpt_parse(blk_read_fn rd, void *ctx, uint64_t disk_sectors, gpt_part_t *out, int max) {
    uint8_t h[512];
    if (!rd || disk_sectors < 34) return -EINVAL;
    int r = rd(ctx, 1, 1, h);
    if (r) return r < 0 ? r : -EIO;
    if (memcmp(h, "EFI PART", 8) || rd32(h + 8) != 0x00010000u) return -EINVAL;
    uint32_t hsz = rd32(h + 12), hcrc = rd32(h + 16);
    if (hsz < 92 || hsz > 512) return -EINVAL;
    memset(h + 16, 0, 4);
    if (crc32(h, hsz) != hcrc) return -EINVAL;                                  /* corrupt header */
    if (rd64(h + 24) != 1) return -EINVAL;
    uint64_t first_use = rd64(h + 40), last_use = rd64(h + 48), arr = rd64(h + 72);
    uint32_t nent = rd32(h + 80), esz = rd32(h + 84), acrc = rd32(h + 88);
    if (first_use > last_use || last_use >= disk_sectors) return -EINVAL;
    if (nent == 0 || nent > MAX_ENTRIES || esz < 128 || esz > 512 || (esz & 7)) return -EINVAL;
    uint64_t bytes = (uint64_t)nent * esz, secs = (bytes + 511) / 512;
    if (arr < 2 || arr + secs > first_use) return -EINVAL;
    uint8_t *buf = kmalloc((size_t)secs * 512);
    if (!buf) return -ENOMEM;
    r = rd(ctx, arr, (uint32_t)secs, buf);
    if (r) { kfree(buf); return r < 0 ? r : -EIO; }
    if (crc32(buf, (size_t)bytes) != acrc) { kfree(buf); return -EINVAL; }      /* corrupt array */
    int n = 0;
    for (uint32_t i = 0; i < nent; i++) {
        const uint8_t *e = buf + (size_t)i * esz;
        int used = 0; for (int k = 0; k < 16; k++) if (e[k]) used = 1;
        if (!used) continue;
        uint64_t f = rd64(e + 32), l = rd64(e + 40);
        if (f > l || f < first_use || l > last_use) { kfree(buf); return -EINVAL; }
        for (int k = 0; k < n; k++) if (f <= out[k].last_lba && l >= out[k].first_lba) { kfree(buf); return -EINVAL; }   /* overlap */
        if (n >= max) { kfree(buf); return -ENOSPC; }
        gpt_part_t *p = &out[n++];
        memcpy(p->type_guid, e, 16); memcpy(p->guid, e + 16, 16);
        p->first_lba = f; p->last_lba = l; p->attrs = rd64(e + 48);
        int c = 0;
        for (int k = 0; k < 36; k++) { uint16_t u = e[56 + 2 * k] | e[57 + 2 * k] << 8; if (!u) break; p->name[c++] = u < 128 ? (char)u : '?'; }
        p->name[c] = 0;
    }
    kfree(buf);
    return n;
}
