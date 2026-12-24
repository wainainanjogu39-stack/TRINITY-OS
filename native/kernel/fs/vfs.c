/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/vfs.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"

#define PATH_MAX 128
static const uint8_t *img; static size_t img_len;

/* Canonical form: no leading "/" or "./", no empty parts, no "..". Returns length or -EINVAL. */
static int canon(const char *in, size_t inlen, char *out) {
    size_t o = 0, i = 0;
    while (i < inlen && in[i]) {
        while (i < inlen && in[i] == '/') i++;
        size_t s = i;
        while (i < inlen && in[i] && in[i] != '/') i++;
        size_t l = i - s;
        if (!l || (l == 1 && in[s] == '.')) continue;
        if (l == 2 && in[s] == '.' && in[s + 1] == '.') return -EINVAL;
        if (o + l + 2 > PATH_MAX) return -EINVAL;
        if (o) out[o++] = '/';
        memcpy(out + o, in + s, l); o += l;
    }
    out[o] = 0;
    return (int)o;
}

int vfs_mount_initramfs(const void *buf, size_t len) {
    size_t off = 0; cpio_entry_t e; int r, n = 0; char p[PATH_MAX];
    while ((r = cpio_next(buf, len, &off, &e)) > 0) { if (canon(e.name, e.namelen, p) < 0) return -EINVAL; n++; }
    if (r < 0) return r;
    img = buf; img_len = len;
    return n;
}

int vfs_lookup(const char *path, vfs_node_t *out) {
    char want[PATH_MAX], have[PATH_MAX];
    int wl = canon(path, PATH_MAX, want);
    if (wl < 0 || !img) return -EINVAL;
    if (wl == 0) { out->data = NULL; out->size = 0; out->mode = VFS_MODE_DIR; return 0; }
    size_t off = 0; cpio_entry_t e; int implicit_dir = 0;
    while (cpio_next(img, img_len, &off, &e) > 0) {
        int hl = canon(e.name, e.namelen, have);
        if (hl < 0) continue;
        if (hl == wl && !strcmp(have, want)) { out->data = e.data; out->size = e.size; out->mode = e.mode; return 0; }
        if (hl > wl && !strncmp(have, want, wl) && have[wl] == '/') implicit_dir = 1;
    }
    if (implicit_dir) { out->data = NULL; out->size = 0; out->mode = VFS_MODE_DIR; return 0; }
    return -ENOENT;
}

long vfs_read(const vfs_node_t *n, size_t off, void *dst, size_t len) {
    if ((n->mode & 0170000) == VFS_MODE_DIR) return -EINVAL;
    if (off >= n->size) return 0;
    size_t c = n->size - off < len ? n->size - off : len;
    memcpy(dst, n->data + off, c);
    return (long)c;
}

int vfs_readdir(const char *dir, size_t index, char *name, size_t max, uint32_t *mode) {
    char d[PATH_MAX], have[PATH_MAX]; char seen[16][32]; size_t nseen = 0;
    int dl = canon(dir, PATH_MAX, d);
    if (dl < 0 || !img || !max) return -EINVAL;
    size_t off = 0; cpio_entry_t e;
    while (cpio_next(img, img_len, &off, &e) > 0) {
        int hl = canon(e.name, e.namelen, have);
        if (hl <= dl) continue;
        const char *rest = have;
        if (dl) { if (strncmp(have, d, dl) || have[dl] != '/') continue; rest = have + dl + 1; }
        size_t cl = 0; while (rest[cl] && rest[cl] != '/') cl++;
        if (cl >= sizeof seen[0]) continue;
        int dup = 0;
        for (size_t k = 0; k < nseen; k++) if (!strncmp(seen[k], rest, cl) && !seen[k][cl]) dup = 1;
        if (dup || nseen >= 16) continue;
        memcpy(seen[nseen], rest, cl); seen[nseen][cl] = 0;
        if (nseen++ == index) {
            if (cl + 1 > max) return -EINVAL;
            memcpy(name, rest, cl); name[cl] = 0;
            if (mode) *mode = rest[cl] ? VFS_MODE_DIR : e.mode;
            return 0;
        }
    }
    return -ENOENT;
}
