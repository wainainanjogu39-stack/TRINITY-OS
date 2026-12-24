/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* TFS: TRINITY's first writable filesystem. Small, simple, crash-safe (write-ahead journal) and checkable (fsck).
 * 512-byte blocks, 64-byte inodes (12 direct + 1 indirect => max file 71680 bytes), 32-byte directory entries, names <= 27 bytes.
 * Bring-up filesystem: no permissions/timestamps/hard links/symlinks yet (see docs/STATUS.md). Atomicity: every metadata
 * operation is one journal transaction; a data write is atomic per chunk of at most TFS_CHUNK bytes. Assumes the block
 * device writes a single 512-byte block atomically (true for sector-atomic disks; torn sectors are caught by CRC). */
#pragma once
#include "types.h"
#define TFS_BS        512u
#define TFS_MAGIC     0x31534654u               /* "TFS1" */
#define TFS_VERSION   1u
#define TFS_NDIRECT   12u
#define TFS_NIND      (TFS_BS / 4u)
#define TFS_MAXFILE   ((TFS_NDIRECT + TFS_NIND) * TFS_BS)
#define TFS_NAMEMAX   27u
#define TFS_TXMAX     24u
#define TFS_CHUNK     (4u * TFS_BS)
#define TFS_MAXBLOCKS 65536u
#define TFS_MAXDEPTH  8u
#define TFS_ROOT      1u
#define TFS_MODE_FILE 1u
#define TFS_MODE_DIR  2u

typedef struct {
    void *ctx;
    int (*read)(void *ctx, uint32_t lba, void *buf);            /* 0 or negative errno; buf is TFS_BS bytes */
    int (*write)(void *ctx, uint32_t lba, const void *buf);
    uint32_t nblocks;
} tfs_dev_t;

typedef struct { uint32_t magic, version, nblocks, ninodes, jstart, bmap_start, bmap_blocks, itab_start, itab_blocks, data_start, crc; } tfs_sb_t;

typedef struct {
    tfs_dev_t dev; tfs_sb_t sb;
    struct { uint32_t blk[TFS_TXMAX]; uint8_t buf[TFS_TXMAX][TFS_BS]; uint32_t n; } tx;
    uint32_t journal_seq, replayed;
} tfs_t;

typedef struct { uint32_t ino, mode, size; } tfs_stat_t;
typedef struct { uint32_t errors, inodes, files, dirs, blocks_used, leaked, missing, repaired; } tfs_fsck_t;

int  tfs_mkfs(const tfs_dev_t *dev, uint32_t ninodes);
int  tfs_mount(tfs_t *fs, const tfs_dev_t *dev);                 /* replays a committed journal, validates the superblock */
int  tfs_create(tfs_t *fs, const char *path, uint32_t mode);     /* TFS_MODE_FILE or TFS_MODE_DIR */
long tfs_write(tfs_t *fs, const char *path, uint32_t off, const void *buf, uint32_t len);   /* off <= size (no sparse files) */
long tfs_read(tfs_t *fs, const char *path, uint32_t off, void *buf, uint32_t len);
int  tfs_unlink(tfs_t *fs, const char *path);                    /* files and EMPTY directories */
int  tfs_rename(tfs_t *fs, const char *from, const char *to);    /* target must not exist; a directory cannot move into itself */
int  tfs_stat(tfs_t *fs, const char *path, tfs_stat_t *st);
int  tfs_readdir(tfs_t *fs, const char *path, uint32_t index, char *name, size_t max, uint32_t *mode);   /* 0 ok, -ENOENT at end */
int  tfs_fsck(tfs_t *fs, int repair, tfs_fsck_t *out);           /* returns number of unrepaired problems */
