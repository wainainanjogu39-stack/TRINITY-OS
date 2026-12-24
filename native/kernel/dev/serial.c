/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* 16550 UART on COM1: used for early log, panic output and the test harness. */
#include "../include/arch.h"
#define COM1 0x3F8
static int ready;
void serial_init(void) {
    outb(COM1 + 1, 0); outb(COM1 + 3, 0x80); outb(COM1, 1); outb(COM1 + 1, 0);       /* 115200 baud */
    outb(COM1 + 3, 3); outb(COM1 + 2, 0xC7); outb(COM1 + 4, 0x0B);
    outb(COM1 + 4, 0x1E); outb(COM1, 0xAE);                                            /* loopback self-test */
    ready = inb(COM1) == 0xAE;
    outb(COM1 + 4, 0x0F);
}
void serial_putc(char c) {
    if (!ready) return;
    for (int i = 0; i < 100000 && !(inb(COM1 + 5) & 0x20); i++) ;                      /* bounded wait: never hang the kernel */
    outb(COM1, (uint8_t)c);
}
void serial_write(const char *s, size_t n) { for (size_t i = 0; i < n; i++) { if (s[i] == '\n') serial_putc('\r'); serial_putc(s[i]); } }
int serial_getc(void) { return (ready && (inb(COM1 + 5) & 1)) ? inb(COM1) : -1; }
