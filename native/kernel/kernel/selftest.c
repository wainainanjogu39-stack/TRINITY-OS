/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Boot-time self test for QEMU CI: runs the user programs, checks isolation and leaks, prints a verdict on serial
 * and exits QEMU through isa-debug-exit. */
#include "../include/trap.h"
#include "../include/sched.h"
#include "../include/pmm.h"
#include "../include/heap.h"
#include "../include/vfs.h"
#include "../include/capability.h"
#include "../include/log.h"

static int fails;
#define T(c, msg) do { if (c) klog(LOG_INFO, "selftest ok: %s", msg); else { fails++; klog(LOG_ERROR, "selftest FAIL: %s", msg); } } while (0)

static int run_prog(const char *path, uint32_t caps, int *code) {
    vfs_node_t nd; int err;
    if (vfs_lookup(path, &nd)) return -1;
    process_t *p = process_spawn(path, nd.data, nd.size, caps, &err);
    if (!p) return -2;
    uint32_t pid = p->pid;
    for (int i = 0; i < 500; i++) { if (process_exit_status(pid, code)) return 0; sched_sleep_ticks(2); }
    return -3;
}

void selftest_thread(void *arg) {
    (void)arg;
    size_t pages0 = pmm_free_pages(), heap0 = heap_used_bytes();
    int code = -99;
    T(run_prog("/bin/init", CAP_INIT, &code) == 0 && code == 0, "init ran in ring 3 and passed its syscall/pointer checks");
    code = -99;
    T(run_prog("/bin/crash", CAP_DEFAULT_USER, &code) == 0 && code == 0x10E, "NULL dereference killed only the process (#PF)");
    code = -99;
    T(run_prog("/bin/init", CAP_DEFAULT_USER, &code) == 0 && code != 0, "init without CAP_CONSOLE is denied (-EPERM) and reports failure");
    T(cap_denials() > 0, "capability denial was audited");
    for (int i = 0; i < 10; i++) { sched_sleep_ticks(2); sched_reap(); }
    T(heap_check() == 0, "kernel heap consistent");
    T(pmm_free_pages() == pages0, "no physical pages leaked by process create/exit");
    T(heap_used_bytes() == heap0, "no heap leaked by process create/exit");
    console_write(fails ? "TRINITY-SELFTEST: FAIL\n" : "TRINITY-SELFTEST: PASS\n", 22);
    qemu_exit(!fails);
    for (;;) sched_sleep_ticks(100);
}
