/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "types.h"
typedef int (*blk_read_fn)(void *ctx, uint64_t lba, uint32_t count, void *buf);   /* 512-byte sectors; 0 or -errno */
typedef struct { uint8_t type_guid[16], guid[16]; uint64_t first_lba, last_lba, attrs; char name[37]; } gpt_part_t;
/* Parses and validates the primary GPT (header+array CRC32, bounds). Returns partition count or -errno. */
int gpt_parse(blk_read_fn rd, void *ctx, uint64_t disk_sectors, gpt_part_t *out, int max);
uint32_t crc32(const void *data, size_t len);
