/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/tfs.h"
#include "../include/kstring.h"
#include "../include/kerrno.h"
#include "../include/gpt.h"        /* crc32 */

#define JMAGIC 0x4C4E524Au
typedef struct { uint16_t mode, nlink; uint32_t size, direct[TFS_NDIRECT], indirect; uint8_t pad[4]; } inode_t;      /* 64 bytes */
typedef struct { uint32_t ino; char name[28]; } dirent_t;                                                          /* 32 bytes */
typedef struct { uint32_t magic, seq, n, dest[TFS_TXMAX], payload_crc, hcrc; } jhdr_t;
_Static_assert(sizeof(inode_t) == 64, "inode size");
_Static_assert(sizeof(dirent_t) == 32, "dirent size");
_Static_assert(sizeof(jhdr_t) <= TFS_BS, "journal header size");
#define JLEN (1u + TFS_TXMAX)

/* ---------------------------------------------------------------- transactions */
static int dev_read(tfs_t *fs, uint32_t b, void *buf) { return b >= fs->dev.nblocks ? -EIO : fs->dev.read(fs->dev.ctx, b, buf); }
static int dev_write(tfs_t *fs, uint32_t b, const void *buf) { return b >= fs->dev.nblocks ? -EIO : fs->dev.write(fs->dev.ctx, b, buf); }
static int tx_find(tfs_t *fs, uint32_t b) { for (uint32_t i = 0; i < fs->tx.n; i++) if (fs->tx.blk[i] == b) return (int)i; return -1; }
static int rd(tfs_t *fs, uint32_t b, void *buf) { int i = tx_find(fs, b); if (i >= 0) { memcpy(buf, fs->tx.buf[i], TFS_BS); return 0; } return dev_read(fs, b, buf); }
static uint8_t *mod(tfs_t *fs, uint32_t b) {
    int i = tx_find(fs, b);
    if (i < 0) {
        if (fs->tx.n >= TFS_TXMAX) return NULL;
        i = (int)fs->tx.n++; fs->tx.blk[i] = b;
        if (dev_read(fs, b, fs->tx.buf[i])) { fs->tx.n--; return NULL; }
    }
    return fs->tx.buf[i];
}
static void tx_abort(tfs_t *fs) { fs->tx.n = 0; }

static int tx_commit(tfs_t *fs) {
    if (!fs->tx.n) return 0;
    jhdr_t h; uint8_t blk[TFS_BS]; uint32_t pc = 0;
    memset(&h, 0, sizeof h); h.magic = JMAGIC; h.seq = ++fs->journal_seq; h.n = fs->tx.n;
    for (uint32_t i = 0; i < fs->tx.n; i++) {
        h.dest[i] = fs->tx.blk[i];
        pc = pc * 31u + crc32(fs->tx.buf[i], TFS_BS);
        if (dev_write(fs, fs->sb.jstart + 1 + i, fs->tx.buf[i])) { tx_abort(fs); return -EIO; }
    }
    h.payload_crc = pc; h.hcrc = crc32(&h, offsetof(jhdr_t, hcrc));
    memset(blk, 0, sizeof blk); memcpy(blk, &h, sizeof h);
    if (dev_write(fs, fs->sb.jstart, blk)) { tx_abort(fs); return -EIO; }              /* COMMIT POINT */
    for (uint32_t i = 0; i < fs->tx.n; i++) if (dev_write(fs, fs->tx.blk[i], fs->tx.buf[i])) { tx_abort(fs); return -EIO; }   /* journal replays it */
    memset(blk, 0, sizeof blk);
    int r = dev_write(fs, fs->sb.jstart, blk);                                       /* retire the journal entry */
    tx_abort(fs);
    return r ? -EIO : 0;
}

static int journal_replay(tfs_t *fs) {
    uint8_t blk[TFS_BS]; jhdr_t h;
    if (dev_read(fs, fs->sb.jstart, blk)) return -EIO;
    memcpy(&h, blk, sizeof h);
    if (h.magic != JMAGIC) return 0;
    if (h.hcrc != crc32(&h, offsetof(jhdr_t, hcrc)) || h.n == 0 || h.n > TFS_TXMAX) goto retire;       /* torn/garbage header: nothing committed */
    uint32_t pc = 0;
    for (uint32_t i = 0; i < h.n; i++) {
        if (h.dest[i] >= fs->sb.nblocks || h.dest[i] < 1) goto retire;                              /* never replay onto the superblock/out of range */
        if (dev_read(fs, fs->sb.jstart + 1 + i, blk)) return -EIO;
        pc = pc * 31u + crc32(blk, TFS_BS);
    }
    if (pc != h.payload_crc) goto retire;
    for (uint32_t i = 0; i < h.n; i++) {
        if (dev_read(fs, fs->sb.jstart + 1 + i, blk) || dev_write(fs, h.dest[i], blk)) return -EIO;
    }
    fs->replayed++; fs->journal_seq = h.seq;
retire:
    memset(blk, 0, sizeof blk);
    return dev_write(fs, fs->sb.jstart, blk) ? -EIO : 0;
}

/* ---------------------------------------------------------------- mkfs / mount */
static uint32_t sb_crc(const tfs_sb_t *s) { return crc32(s, offsetof(tfs_sb_t, crc)); }

int tfs_mkfs(const tfs_dev_t *dev, uint32_t ninodes) {
    if (!dev || dev->nblocks < 64 || dev->nblocks > TFS_MAXBLOCKS || ninodes < 8 || ninodes > 4096) return -EINVAL;
    tfs_sb_t s; memset(&s, 0, sizeof s);
    s.magic = TFS_MAGIC; s.version = TFS_VERSION; s.nblocks = dev->nblocks; s.ninodes = ninodes;
    s.jstart = 1; s.bmap_start = s.jstart + JLEN; s.bmap_blocks = (dev->nblocks + TFS_BS * 8 - 1) / (TFS_BS * 8);
    s.itab_start = s.bmap_start + s.bmap_blocks; s.itab_blocks = (ninodes + 8 - 1) / 8; s.data_start = s.itab_start + s.itab_blocks;
    if (s.data_start + 4 >= dev->nblocks) return -ENOSPC;
    s.crc = sb_crc(&s);
    uint8_t z[TFS_BS]; memset(z, 0, sizeof z);
    for (uint32_t b = 1; b < s.data_start; b++) if (dev->write(dev->ctx, b, z)) return -EIO;
    for (uint32_t b = 0; b < s.data_start; b++) {                       /* mark metadata blocks used */
        uint32_t bb = s.bmap_start + b / (TFS_BS * 8); uint8_t m[TFS_BS];
        if (dev->read(dev->ctx, bb, m)) return -EIO;
        m[(b / 8) % TFS_BS] |= (uint8_t)(1u << (b % 8));
        if (dev->write(dev->ctx, bb, m)) return -EIO;
    }
    uint8_t it[TFS_BS]; memset(it, 0, sizeof it);
    inode_t root; memset(&root, 0, sizeof root); root.mode = TFS_MODE_DIR; root.nlink = 1;
    memcpy(it + (TFS_ROOT % 8) * sizeof(inode_t), &root, sizeof root);
    if (dev->write(dev->ctx, s.itab_start + TFS_ROOT / 8, it)) return -EIO;
    uint8_t sbb[TFS_BS]; memset(sbb, 0, sizeof sbb); memcpy(sbb, &s, sizeof s);
    return dev->write(dev->ctx, 0, sbb) ? -EIO : 0;                     /* superblock last: a half-made fs never mounts */
}

int tfs_mount(tfs_t *fs, const tfs_dev_t *dev) {
    uint8_t b[TFS_BS];
    memset(fs, 0, sizeof *fs); fs->dev = *dev;
    if (dev->read(dev->ctx, 0, b)) return -EIO;
    memcpy(&fs->sb, b, sizeof fs->sb);
    const tfs_sb_t *s = &fs->sb;
    if (s->magic != TFS_MAGIC || s->version != TFS_VERSION || s->crc != sb_crc(s)) return -EINVAL;
    if (s->nblocks != dev->nblocks || s->nblocks > TFS_MAXBLOCKS || s->ninodes < 8 || s->ninodes > 4096) return -EINVAL;
    if (s->jstart != 1 || s->bmap_start != s->jstart + JLEN || s->itab_start != s->bmap_start + s->bmap_blocks ||
        s->data_start != s->itab_start + s->itab_blocks || s->data_start >= s->nblocks) return -EINVAL;
    return journal_replay(fs);
}

/* ---------------------------------------------------------------- inodes, bitmap, block map */
static int iread(tfs_t *fs, uint32_t ino, inode_t *out) {
    if (ino == 0 || ino >= fs->sb.ninodes) return -EINVAL;
    uint8_t b[TFS_BS]; int r = rd(fs, fs->sb.itab_start + ino / 8, b);
    if (r) return r;
    memcpy(out, b + (ino % 8) * sizeof(inode_t), sizeof *out);
    return 0;
}
static int iwrite(tfs_t *fs, uint32_t ino, const inode_t *in) {
    uint8_t *b = mod(fs, fs->sb.itab_start + ino / 8);
    if (!b) return -ENOSPC;
    memcpy(b + (ino % 8) * sizeof(inode_t), in, sizeof *in);
    return 0;
}
static int ialloc(tfs_t *fs, uint32_t mode, uint32_t *out) {
    for (uint32_t i = 2; i < fs->sb.ninodes; i++) {
        inode_t n; int r = iread(fs, i, &n);
        if (r) return r;
        if (n.mode == 0) { memset(&n, 0, sizeof n); n.mode = (uint16_t)mode; n.nlink = 1; *out = i; return iwrite(fs, i, &n); }
    }
    return -ENOSPC;
}
static int balloc(tfs_t *fs, uint32_t *out) {
    for (uint32_t b = fs->sb.data_start; b < fs->sb.nblocks; b++) {
        uint8_t m[TFS_BS]; uint32_t bb = fs->sb.bmap_start + b / (TFS_BS * 8);
        int r = rd(fs, bb, m);
        if (r) return r;
        if (m[(b / 8) % TFS_BS] & (1u << (b % 8))) continue;
        uint8_t *w = mod(fs, bb);
        if (!w) return -ENOSPC;
        w[(b / 8) % TFS_BS] |= (uint8_t)(1u << (b % 8));
        uint8_t *z = mod(fs, b);                                                 /* new blocks start zeroed */
        if (!z) return -ENOSPC;
        memset(z, 0, TFS_BS);
        *out = b; return 0;
    }
    return -ENOSPC;
}
static int bfree(tfs_t *fs, uint32_t b) {
    if (b < fs->sb.data_start || b >= fs->sb.nblocks) return -EIO;              /* corrupt pointer: never free metadata */
    uint8_t *w = mod(fs, fs->sb.bmap_start + b / (TFS_BS * 8));
    if (!w) return -ENOSPC;
    w[(b / 8) % TFS_BS] &= (uint8_t)~(1u << (b % 8));
    return 0;
}

/* logical block idx of an inode -> physical block (0 = hole). alloc=1 allocates (and may update *in). */
static long bmap(tfs_t *fs, inode_t *in, uint32_t idx, int alloc) {
    if (idx < TFS_NDIRECT) {
        if (!in->direct[idx] && alloc) { uint32_t b; int r = balloc(fs, &b); if (r) return r; in->direct[idx] = b; }
        return in->direct[idx];
    }
    idx -= TFS_NDIRECT;
    if (idx >= TFS_NIND) return -EFBIG;
    if (!in->indirect) {
        if (!alloc) return 0;
        uint32_t b; int r = balloc(fs, &b); if (r) return r; in->indirect = b;
    }
    if (!alloc) {                                                  /* read-only lookup must not dirty the transaction */
        uint8_t rb[TFS_BS]; int r = rd(fs, in->indirect, rb);
        if (r) return r;
        return ((const uint32_t *)(const void *)rb)[idx];
    }
    uint8_t *ib = mod(fs, in->indirect);
    if (!ib) return -ENOSPC;
    uint32_t *p = (uint32_t *)(void *)ib;
    if (!p[idx]) {
        uint32_t b; int r = balloc(fs, &b); if (r) return r;
        ib = mod(fs, in->indirect); p = (uint32_t *)(void *)ib; p[idx] = b;
    }
    return p[idx];
}
static int itrunc_free(tfs_t *fs, inode_t *in) {
    for (uint32_t i = 0; i < TFS_NDIRECT; i++) if (in->direct[i]) { int r = bfree(fs, in->direct[i]); if (r) return r; in->direct[i] = 0; }
    if (in->indirect) {
        uint8_t ib[TFS_BS]; int r = rd(fs, in->indirect, ib);
        if (r) return r;
        const uint32_t *p = (const uint32_t *)(const void *)ib;
        for (uint32_t i = 0; i < TFS_NIND; i++) if (p[i]) { r = bfree(fs, p[i]); if (r) return r; }
        r = bfree(fs, in->indirect); if (r) return r;
        in->indirect = 0;
    }
    in->size = 0;
    return 0;
}

/* ---------------------------------------------------------------- directories and paths */
static int name_ok(const char *n) {
    size_t l = strlen(n);
    if (l == 0 || l > TFS_NAMEMAX) return 0;
    if (!strcmp(n, ".") || !strcmp(n, "..")) return 0;
    for (size_t i = 0; i < l; i++) if ((unsigned char)n[i] < 0x20 || n[i] == '/') return 0;
    return 1;
}
typedef struct { char c[TFS_MAXDEPTH][TFS_NAMEMAX + 1]; uint32_t n; } path_t;
static int split(const char *p, path_t *out) {
    out->n = 0;
    if (!p || p[0] != '/') return -EINVAL;
    while (*p) {
        while (*p == '/') p++;
        if (!*p) break;
        size_t l = 0; while (p[l] && p[l] != '/') l++;
        if (l > TFS_NAMEMAX) return -ENAMETOOLONG;
        if (out->n >= TFS_MAXDEPTH) return -EINVAL;
        memcpy(out->c[out->n], p, l); out->c[out->n][l] = 0;
        if (!name_ok(out->c[out->n])) return -EINVAL;
        out->n++; p += l;
    }
    return 0;
}
static int dir_find(tfs_t *fs, const inode_t *d, const char *name, uint32_t *ino, uint32_t *blk, uint32_t *slot) {
    for (uint32_t bi = 0; bi * TFS_BS < d->size; bi++) {
        inode_t t = *d; long pb = bmap(fs, &t, bi, 0);
        if (pb < 0) return (int)pb;
        if (!pb) continue;
        uint8_t b[TFS_BS]; int r = rd(fs, (uint32_t)pb, b);
        if (r) return r;
        const dirent_t *e = (const dirent_t *)(const void *)b;
        for (uint32_t i = 0; i < TFS_BS / sizeof(dirent_t); i++)
            if (e[i].ino && !strncmp(e[i].name, name, 28)) { if (ino) *ino = e[i].ino; if (blk) *blk = (uint32_t)pb; if (slot) *slot = i; return 0; }
    }
    return -ENOENT;
}
static int walk(tfs_t *fs, const path_t *p, uint32_t upto, uint32_t *ino) {          /* resolve the first `upto` components */
    uint32_t cur = TFS_ROOT;
    for (uint32_t i = 0; i < upto; i++) {
        inode_t d; int r = iread(fs, cur, &d);
        if (r) return r;
        if (d.mode != TFS_MODE_DIR) return -ENOTDIR;
        r = dir_find(fs, &d, p->c[i], &cur, NULL, NULL);
        if (r) return r;
    }
    *ino = cur; return 0;
}
static int dir_add(tfs_t *fs, uint32_t dino, const char *name, uint32_t ino) {
    inode_t d; int r = iread(fs, dino, &d);
    if (r) return r;
    for (uint32_t bi = 0; bi * TFS_BS <= d.size; bi++) {                         /* includes one block past the end = grow */
        int grow = bi * TFS_BS >= d.size;
        long pb = bmap(fs, &d, bi, grow);
        if (pb < 0) return (int)pb;
        if (!pb) continue;
        uint8_t *b = mod(fs, (uint32_t)pb);
        if (!b) return -ENOSPC;
        dirent_t *e = (dirent_t *)(void *)b;
        for (uint32_t i = 0; i < TFS_BS / sizeof(dirent_t); i++)
            if (!e[i].ino) {
                e[i].ino = ino; memset(e[i].name, 0, 28); memcpy(e[i].name, name, strlen(name));
                if (grow) d.size = (bi + 1) * TFS_BS;
                return iwrite(fs, dino, &d);
            }
    }
    return -ENOSPC;
}
static int dir_remove(tfs_t *fs, uint32_t dino, const char *name) {
    inode_t d; int r = iread(fs, dino, &d);
    if (r) return r;
    uint32_t blk, slot;
    r = dir_find(fs, &d, name, NULL, &blk, &slot);
    if (r) return r;
    uint8_t *b = mod(fs, blk);
    if (!b) return -ENOSPC;
    memset(b + slot * sizeof(dirent_t), 0, sizeof(dirent_t));
    return 0;
}
static int dir_empty(tfs_t *fs, const inode_t *d) {
    for (uint32_t bi = 0; bi * TFS_BS < d->size; bi++) {
        inode_t t = *d; long pb = bmap(fs, &t, bi, 0);
        if (pb < 0) return (int)pb;
        if (!pb) continue;
        uint8_t b[TFS_BS]; int r = rd(fs, (uint32_t)pb, b);
        if (r) return r;
        const dirent_t *e = (const dirent_t *)(const void *)b;
        for (uint32_t i = 0; i < TFS_BS / sizeof(dirent_t); i++) if (e[i].ino) return 0;
    }
    return 1;
}
#define FINISH(r) do { int _r = (r); if (_r) { tx_abort(fs); return _r; } return tx_commit(fs); } while (0)

int tfs_create(tfs_t *fs, const char *path, uint32_t mode) {
    path_t p; int r = split(path, &p);
    if (r) return r;
    if (!p.n || (mode != TFS_MODE_FILE && mode != TFS_MODE_DIR)) return -EINVAL;
    tx_abort(fs);
    uint32_t parent; r = walk(fs, &p, p.n - 1, &parent);
    if (r) return r;
    inode_t pd; r = iread(fs, parent, &pd);
    if (r) return r;
    if (pd.mode != TFS_MODE_DIR) return -ENOTDIR;
    if (!dir_find(fs, &pd, p.c[p.n - 1], NULL, NULL, NULL)) return -EEXIST;
    uint32_t ino; r = ialloc(fs, mode, &ino);
    if (!r) r = dir_add(fs, parent, p.c[p.n - 1], ino);
    FINISH(r);
}

static int lookup(tfs_t *fs, const char *path, uint32_t *ino, inode_t *in) {
    path_t p; int r = split(path, &p);
    if (r) return r;
    r = walk(fs, &p, p.n, ino);
    return r ? r : iread(fs, *ino, in);
}

long tfs_write(tfs_t *fs, const char *path, uint32_t off, const void *buf, uint32_t len) {
    uint32_t ino; inode_t in; tx_abort(fs);
    int r = lookup(fs, path, &ino, &in);
    if (r) return r;
    if (in.mode != TFS_MODE_FILE) return -EISDIR;
    if (off > in.size) return -EINVAL;
    if ((uint64_t)off + len > TFS_MAXFILE) return -EFBIG;
    const uint8_t *src = buf; uint32_t done = 0;
    while (done < len) {
        uint32_t chunk = len - done > TFS_CHUNK ? TFS_CHUNK : len - done;
        tx_abort(fs);
        r = iread(fs, ino, &in);
        if (r) return done ? (long)done : r;
        uint32_t pos = off + done, end = pos + chunk;
        while (pos < end && !r) {
            uint32_t bi = pos / TFS_BS, bo = pos % TFS_BS, n = TFS_BS - bo;
            if (n > end - pos) n = end - pos;
            long pb = bmap(fs, &in, bi, 1);
            if (pb < 0) { r = (int)pb; break; }
            uint8_t *b = mod(fs, (uint32_t)pb);
            if (!b) { r = -ENOSPC; break; }
            memcpy(b + bo, src + (pos - off), n); pos += n;
        }
        if (!r) { if (end > in.size) in.size = end; r = iwrite(fs, ino, &in); }
        if (r) { tx_abort(fs); return done ? (long)done : r; }
        r = tx_commit(fs);
        if (r) return done ? (long)done : r;
        done += chunk;
    }
    return (long)done;
}

long tfs_read(tfs_t *fs, const char *path, uint32_t off, void *buf, uint32_t len) {
    uint32_t ino; inode_t in; tx_abort(fs);
    int r = lookup(fs, path, &ino, &in);
    if (r) return r;
    if (in.mode != TFS_MODE_FILE) return -EISDIR;
    if (off >= in.size) return 0;
    if (len > in.size - off) len = in.size - off;
    uint8_t *dst = buf; uint32_t done = 0;
    while (done < len) {
        uint32_t pos = off + done, bo = pos % TFS_BS, n = TFS_BS - bo;
        if (n > len - done) n = len - done;
        long pb = bmap(fs, &in, pos / TFS_BS, 0);
        if (pb < 0) return pb;
        if (!pb) memset(dst + done, 0, n);
        else { uint8_t b[TFS_BS]; r = rd(fs, (uint32_t)pb, b); if (r) return r; memcpy(dst + done, b + bo, n); }
        done += n;
    }
    return (long)done;
}

int tfs_unlink(tfs_t *fs, const char *path) {
    path_t p; int r = split(path, &p);
    if (r) return r;
    if (!p.n) return -EINVAL;
    tx_abort(fs);
    uint32_t parent, ino; inode_t in;
    r = walk(fs, &p, p.n - 1, &parent);
    if (r) return r;
    inode_t pd; r = iread(fs, parent, &pd);
    if (r) return r;
    if (pd.mode != TFS_MODE_DIR) return -ENOTDIR;
    r = dir_find(fs, &pd, p.c[p.n - 1], &ino, NULL, NULL);
    if (r) return r;
    r = iread(fs, ino, &in);
    if (r) return r;
    if (in.mode == TFS_MODE_DIR && dir_empty(fs, &in) != 1) return -ENOTEMPTY;
    r = dir_remove(fs, parent, p.c[p.n - 1]);
    if (!r) r = itrunc_free(fs, &in);
    if (!r) { memset(&in, 0, sizeof in); r = iwrite(fs, ino, &in); }
    FINISH(r);
}

int tfs_rename(tfs_t *fs, const char *from, const char *to) {
    path_t a, b; int r = split(from, &a);
    if (r) return r;
    if ((r = split(to, &b))) return r;
    if (!a.n || !b.n) return -EINVAL;
    tx_abort(fs);
    uint32_t pa, pb, ino; inode_t pda, pdb, in;
    if ((r = walk(fs, &a, a.n - 1, &pa)) || (r = walk(fs, &b, b.n - 1, &pb))) return r;
    if ((r = iread(fs, pa, &pda)) || (r = iread(fs, pb, &pdb))) return r;
    if (pda.mode != TFS_MODE_DIR || pdb.mode != TFS_MODE_DIR) return -ENOTDIR;
    if ((r = dir_find(fs, &pda, a.c[a.n - 1], &ino, NULL, NULL))) return r;
    if ((r = iread(fs, ino, &in))) return r;
    if (in.mode == TFS_MODE_DIR) {                                           /* moving a directory into itself or below would orphan it */
        uint32_t k = 0; while (k < a.n && k < b.n && !strcmp(a.c[k], b.c[k])) k++;
        if (k == a.n) return -EINVAL;
    }
    if (!dir_find(fs, &pdb, b.c[b.n - 1], NULL, NULL, NULL)) return -EEXIST;
    r = dir_add(fs, pb, b.c[b.n - 1], ino);
    if (!r) r = dir_remove(fs, pa, a.c[a.n - 1]);
    FINISH(r);
}

int tfs_stat(tfs_t *fs, const char *path, tfs_stat_t *st) {
    uint32_t ino; inode_t in; tx_abort(fs);
    int r = lookup(fs, path, &ino, &in);
    if (r) return r;
    st->ino = ino; st->mode = in.mode; st->size = in.size;
    return 0;
}

int tfs_readdir(tfs_t *fs, const char *path, uint32_t index, char *name, size_t max, uint32_t *mode) {
    uint32_t ino; inode_t d; tx_abort(fs);
    int r = lookup(fs, path, &ino, &d);
    if (r) return r;
    if (d.mode != TFS_MODE_DIR) return -ENOTDIR;
    uint32_t seen = 0;
    for (uint32_t bi = 0; bi * TFS_BS < d.size; bi++) {
        long pb = bmap(fs, &d, bi, 0);
        if (pb < 0) return (int)pb;
        if (!pb) continue;
        uint8_t b[TFS_BS]; r = rd(fs, (uint32_t)pb, b);
        if (r) return r;
        const dirent_t *e = (const dirent_t *)(const void *)b;
        for (uint32_t i = 0; i < TFS_BS / sizeof(dirent_t); i++) {
            if (!e[i].ino) continue;
            if (seen++ == index) {
                inode_t c; if (iread(fs, e[i].ino, &c)) return -EIO;
                size_t l = 0; while (l < 28 && e[i].name[l]) l++;
                if (l + 1 > max) return -ERANGE;
                memcpy(name, e[i].name, l); name[l] = 0; if (mode) *mode = c.mode;
                return 0;
            }
        }
    }
    return -ENOENT;
}

/* ---------------------------------------------------------------- fsck */
static uint8_t f_ref[TFS_MAXBLOCKS / 8], f_seen[4096 / 8];
static int bit(const uint8_t *m, uint32_t i) { return (m[i / 8] >> (i % 8)) & 1; }
static void setbit(uint8_t *m, uint32_t i) { m[i / 8] |= (uint8_t)(1u << (i % 8)); }

static int f_block(tfs_t *fs, uint32_t b, tfs_fsck_t *o) {             /* claim a block for an inode; 0 if fine */
    if (b < fs->sb.data_start || b >= fs->sb.nblocks) { o->errors++; return -1; }
    if (bit(f_ref, b)) { o->errors++; return -1; }                      /* claimed twice */
    setbit(f_ref, b); o->blocks_used++;
    return 0;
}

static void f_inode(tfs_t *fs, uint32_t ino, uint32_t depth, tfs_fsck_t *o) {
    inode_t in;
    if (ino == 0 || ino >= fs->sb.ninodes || depth > 2 * TFS_MAXDEPTH) { o->errors++; return; }
    if (bit(f_seen, ino)) { o->errors++; return; }                      /* referenced twice or a cycle */
    setbit(f_seen, ino); o->inodes++;
    if (iread(fs, ino, &in)) { o->errors++; return; }
    if ((in.mode != TFS_MODE_FILE && in.mode != TFS_MODE_DIR) || in.nlink != 1 || in.size > TFS_MAXFILE) { o->errors++; return; }
    uint32_t need = (in.size + TFS_BS - 1) / TFS_BS;
    for (uint32_t i = 0; i < TFS_NDIRECT; i++) if (in.direct[i]) f_block(fs, in.direct[i], o);
    if (in.indirect && !f_block(fs, in.indirect, o)) {
        uint8_t ib[TFS_BS];
        if (rd(fs, in.indirect, ib)) { o->errors++; return; }
        const uint32_t *p = (const uint32_t *)(const void *)ib;
        for (uint32_t i = 0; i < TFS_NIND; i++) if (p[i]) f_block(fs, p[i], o);
    }
    for (uint32_t i = 0; i < need; i++) { inode_t t = in; long pb = bmap(fs, &t, i, 0); if (pb <= 0) { o->errors++; break; } }
    if (in.mode == TFS_MODE_FILE) { o->files++; return; }
    o->dirs++;
    for (uint32_t bi = 0; bi < need; bi++) {
        inode_t t = in; long pb = bmap(fs, &t, bi, 0);
        uint8_t b[TFS_BS];
        if (pb <= 0 || rd(fs, (uint32_t)pb, b)) return;
        const dirent_t *e = (const dirent_t *)(const void *)b;
        for (uint32_t i = 0; i < TFS_BS / sizeof(dirent_t); i++) {
            if (!e[i].ino) continue;
            char nm[29]; memcpy(nm, e[i].name, 28); nm[28] = 0;
            if (!name_ok(nm)) { o->errors++; continue; }
            f_inode(fs, e[i].ino, depth + 1, o);
        }
    }
}

int tfs_fsck(tfs_t *fs, int repair, tfs_fsck_t *out) {
    tfs_fsck_t o; memset(&o, 0, sizeof o); tx_abort(fs);
    memset(f_ref, 0, sizeof f_ref); memset(f_seen, 0, sizeof f_seen);
    for (uint32_t b = 0; b < fs->sb.data_start; b++) setbit(f_ref, b);
    f_inode(fs, TFS_ROOT, 0, &o);
    uint32_t orphans = 0;
    for (uint32_t i = 2; i < fs->sb.ninodes; i++) {
        inode_t in;
        if (iread(fs, i, &in)) { o.errors++; continue; }
        if (in.mode && !bit(f_seen, i)) {                                  /* allocated but unreachable */
            orphans++;
            if (repair) { memset(&in, 0, sizeof in); uint8_t *w = mod(fs, fs->sb.itab_start + i / 8); if (w) memcpy(w + (i % 8) * 64, &in, 64); }
        }
    }
    if (repair && fs->tx.n) { tx_commit(fs); o.repaired += orphans; orphans = 0; }
    tx_abort(fs);
    o.errors += orphans;
    for (uint32_t bb = 0; bb < fs->sb.bmap_blocks; bb++) {
        uint8_t m[TFS_BS]; int dirty = 0;
        if (rd(fs, fs->sb.bmap_start + bb, m)) { o.errors++; continue; }
        for (uint32_t k = 0; k < TFS_BS * 8; k++) {
            uint32_t b = bb * TFS_BS * 8 + k;
            int used = b < fs->sb.nblocks ? (m[k / 8] >> (k % 8)) & 1 : 0, ref = b < fs->sb.nblocks ? bit(f_ref, b) : 0;
            if (b >= fs->sb.nblocks) { if ((m[k / 8] >> (k % 8)) & 1) { o.errors++; } continue; }
            if (used == ref) continue;
            if (used) o.leaked++; else o.missing++;
            if (repair) { if (ref) m[k / 8] |= (uint8_t)(1u << (k % 8)); else m[k / 8] &= (uint8_t)~(1u << (k % 8)); dirty = 1; o.repaired++; }
        }
        if (dirty && dev_write(fs, fs->sb.bmap_start + bb, m)) o.errors++;
    }
    uint32_t unrepaired = o.errors + (repair ? 0 : o.leaked + o.missing);
    *out = o;
    return (int)unrepaired;
}
