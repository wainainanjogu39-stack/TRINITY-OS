/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "trinity.h"
__attribute__((force_align_arg_pointer)) void _start(void) {
    say("crash: dereferencing NULL, the kernel must survive\n");
    *(volatile int *)0 = 1;
    exit_(0);
}
