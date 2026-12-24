/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Read-only initramfs (cpio "newc") and a tiny VFS front end. */
#pragma once
#include "types.h"
typedef struct { const char *name; size_t namelen; uint32_t mode; const uint8_t *data; size_t size; } cpio_entry_t;
/* Iterate entries. *off starts at 0. Returns 1 for an entry, 0 at TRAILER or end, <0 on corruption. */
int  cpio_next(const uint8_t *buf, size_t len, size_t *off, cpio_entry_t *e);

typedef struct { const uint8_t *data; size_t size; uint32_t mode; } vfs_node_t;
#define VFS_MODE_DIR 0040000u
#define VFS_MODE_REG 0100000u
int  vfs_mount_initramfs(const void *buf, size_t len);              /* validates the whole archive */
int  vfs_lookup(const char *path, vfs_node_t *out);                 /* normalises; rejects ".." */
long vfs_read(const vfs_node_t *n, size_t off, void *dst, size_t len);
int  vfs_readdir(const char *dir, size_t index, char *name, size_t max, uint32_t *mode);   /* 0 ok, -ENOENT end */
