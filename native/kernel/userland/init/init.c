/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "trinity.h"
static int fails;
static void expect(const char *what, i64 got, i64 want) { if (got != want) { fails++; say("init: FAIL "); say(what); say("\n"); } }
__attribute__((force_align_arg_pointer)) void _start(void) {
    say("init: hello from ring 3\n");
    expect("getpid", sc(4, 0, 0, 0) > 0, 1);
    expect("null pointer write", sc(2, 1, 0x1000, 4), -14);
    expect("kernel pointer write", sc(2, 1, 0xFFFFFFFF80000000UL, 4), -14);
    expect("bad fd", sc(2, 9, (u64)"x", 1), -9);
    expect("unknown syscall", sc(999, 0, 0, 0), -38);
    expect("abi version", sc(7, 0, 0, 0), 1);
    i64 t0 = sc(5, 0, 0, 0); sc(6, 50, 0, 0); i64 t1 = sc(5, 0, 0, 0);
    expect("sleep >= 40ms", t1 - t0 >= 40, 1);
    sc(3, 0, 0, 0);
    say(fails ? "init: checks FAILED\n" : "init: all checks passed\n");
    exit_(fails);
}
