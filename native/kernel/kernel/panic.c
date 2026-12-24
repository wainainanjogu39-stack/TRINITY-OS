/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/trap.h"
#include "../include/arch.h"
#include "../include/log.h"
#include "../include/kstring.h"

static volatile int panicking;

void qemu_exit(int pass) { outb(0xF4, pass ? 0x10 : 0x11); }       /* isa-debug-exit: status 33 = pass, 35 = fail */

static void out(const char *s) { serial_write(s, strlen(s)); console_write_vga(s, strlen(s)); }

static NORETURN void halt_forever(void) {
#ifdef KSELFTEST
    qemu_exit(0);
#endif
    for (;;) { arch_irq_disable(); arch_halt(); }
}

static void begin(void) {
    arch_irq_disable();
    if (panicking) halt_forever();                           /* panic inside panic: stop, never recurse */
    panicking = 1;
    out("\n*** TRINITY KERNEL PANIC ***\n");
}
static void tail(void) {
    static char tailbuf[1024];
    out("--- recent log ---\n");
    size_t n = log_ring_read(tailbuf, sizeof tailbuf);
    serial_write(tailbuf, n);
#ifdef KSELFTEST
    out("TRINITY-SELFTEST: FAIL (kernel panic)\n");
#endif
    out("System halted.\n");
    halt_forever();
}

void kpanic(const char *fmt, ...) {
    begin();
    char b[200]; va_list ap; va_start(ap, fmt); kvsnprintf(b, sizeof b, fmt, ap); va_end(ap);
    out(b); out("\n");
    tail();
    for (;;) ;
}

void kpanic_frame(const struct trap_frame *f) {
    begin();
    out("unhandled CPU exception in kernel mode\n");
    panic_dump_frame(f);
    tail();
}
