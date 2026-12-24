/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/capability.h"
#include "../include/sched.h"
#include "../include/log.h"
#include "../include/kerrno.h"

static uint64_t denials;
int cap_check(const process_t *p, uint32_t cap, const char *what) {
    if (p && (p->caps & cap) == cap) return 0;
    denials++;
    klog(LOG_AUDIT, "DENY pid=%u op=%s needs cap 0x%x (has 0x%x)", p ? p->pid : 0, what, cap, p ? p->caps : 0);
    return -EPERM;
}
uint64_t cap_denials(void) { return denials; }
