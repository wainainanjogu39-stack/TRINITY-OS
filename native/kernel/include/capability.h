/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Capability bits held by a process. A syscall needing a right fails with -EPERM (and is audited). */
#pragma once
#include "types.h"
#define CAP_CONSOLE   (1u << 0)     /* write to the system console */
#define CAP_SPAWN     (1u << 1)     /* create processes (reserved) */
#define CAP_DEVICE    (1u << 2)     /* talk to devices (reserved) */
#define CAP_ADMIN     (1u << 3)
#define CAP_TIME      (1u << 4)
#define CAP_DEFAULT_USER  (CAP_TIME)
#define CAP_INIT          (CAP_CONSOLE | CAP_SPAWN | CAP_TIME)

struct process;
int cap_check(const struct process *p, uint32_t cap, const char *what);   /* 0 or -EPERM (audited) */
uint64_t cap_denials(void);
