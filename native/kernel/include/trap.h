/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "types.h"
struct trap_frame {
    uint64_t r15, r14, r13, r12, r11, r10, r9, r8, rbp, rdi, rsi, rdx, rcx, rbx, rax;
    uint64_t vector, error;
    uint64_t rip, cs, rflags, rsp, ss;
};
void trap_dispatch(struct trap_frame *f);
void arch_init(void);                                   /* GDT/TSS, IDT, PIC, PIT (100 Hz) */
void irq_register(int irq, void (*fn)(void));
void panic_dump_frame(const struct trap_frame *f);
extern const uint64_t isr_stub_table[48];
extern void isr_stub_0x80(void);
void serial_init(void); void serial_write(const char *, size_t); int serial_getc(void);
void console_clear(void); void console_write(const char *, size_t); void console_write_vga(const char *, size_t);
void kshell_thread(void *arg);
void selftest_thread(void *arg);
void qemu_exit(int pass);
