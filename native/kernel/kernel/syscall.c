/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/syscall.h"
#include "../include/capability.h"
#include "../include/kerrno.h"
#include "../include/log.h"

void (*syscall_console_write)(const char *, size_t);

static long sys_write(process_t *p, int fd, uint64_t ubuf, uint64_t len) {
    if (fd != 1 && fd != 2) return -EBADF;
    int r = cap_check(p, CAP_CONSOLE, "write");
    if (r) return r;
    if (len > 65536) return -EINVAL;
    uint64_t done = 0;
    char chunk[256];
    while (done < len) {
        size_t n = len - done > sizeof chunk ? sizeof chunk : (size_t)(len - done);
        r = copy_from_user(p->as, chunk, ubuf + done, n);          /* never dereference user pointers directly */
        if (r) return done ? (long)done : r;
        if (syscall_console_write) syscall_console_write(chunk, n);
        done += n;
    }
    return (long)done;
}

long syscall_dispatch(process_t *p, uint64_t nr, uint64_t a0, uint64_t a1, uint64_t a2, uint64_t a3, uint64_t a4, uint64_t a5) {
    (void)a3; (void)a4; (void)a5;
    if (!p) return -ENOSYS;
    switch (nr) {
    case SYS_EXIT:        process_exit_current((int)a0); return 0;
    case SYS_WRITE:       return sys_write(p, (int)a0, a1, a2);
    case SYS_YIELD:       sched_yield(); return 0;
    case SYS_GETPID:      return (long)p->pid;
    case SYS_CLOCK_MS: {  int r = cap_check(p, CAP_TIME, "clock"); return r ? r : (long)(g_ticks * 10); }
    case SYS_SLEEP_MS: {  if (a0 > 60000) return -EINVAL; sched_sleep_ticks((a0 + 9) / 10); return 0; }
    case SYS_ABI_VERSION: return TRINITY_ABI_VERSION;
    default:              return -ENOSYS;
    }
}
