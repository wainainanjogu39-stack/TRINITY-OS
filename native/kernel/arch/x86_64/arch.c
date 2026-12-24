/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* x86-64 CPU setup: GDT + TSS, IDT, legacy PIC, PIT timer. (APIC/SMP are a later milestone; PIC mode is
 * kept as the bring-up path for legacy emulators as the blueprint requires.) */
#include "../../include/trap.h"
#include "../../include/arch.h"
#include "../../include/sched.h"
#include "../../include/kstring.h"
#include "../../include/log.h"

volatile uint64_t g_ticks;

struct PACKED tss { uint32_t r0; uint64_t rsp0, rsp1, rsp2, r1; uint64_t ist[7]; uint64_t r2; uint16_t r3, iomap; };
struct PACKED gate { uint16_t lo, sel; uint8_t ist, type; uint16_t mid; uint32_t hi, zero; };
struct PACKED dtr { uint16_t limit; uint64_t base; };

static uint64_t gdt[7] __attribute__((aligned(16)));
static struct tss tss;
static struct gate idt[256] __attribute__((aligned(16)));
static uint8_t df_stack[8192] __attribute__((aligned(16)));
static void (*irq_handlers[16])(void);

static void set_gate(int n, uint64_t h, int ist, int dpl) {
    idt[n] = (struct gate){ h & 0xFFFF, 0x08, (uint8_t)ist, (uint8_t)(0x8E | (dpl << 5)), (h >> 16) & 0xFFFF, h >> 32, 0 };
}

void arch_set_kernel_stack(uint64_t top) { tss.rsp0 = top; }

uint64_t arch_thread_prepare(uint64_t top, void (*entry)(void *), void *arg) {
    extern void thread_trampoline(void);
    uint64_t *sp = (uint64_t *)(top - 72);
    for (int i = 0; i < 9; i++) sp[i] = 0;
    sp[2] = (uint64_t)arg;                      /* r13 */
    sp[3] = (uint64_t)entry;                    /* r12 */
    sp[6] = (uint64_t)thread_trampoline;        /* return address of arch_context_switch */
    return (uint64_t)sp;
}

void irq_register(int irq, void (*fn)(void)) {
    if (irq < 0 || irq > 15) return;
    irq_handlers[irq] = fn;
    if (irq < 8) outb(0x21, inb(0x21) & ~(1 << irq)); else { outb(0xA1, inb(0xA1) & ~(1 << (irq - 8))); outb(0x21, inb(0x21) & ~4); }
}

static void timer_irq(void) { g_ticks++; sched_tick(); }

void arch_init(void) {
    gdt[0] = 0;
    gdt[1] = 0x00AF9A000000FFFFULL;             /* 0x08 kernel code */
    gdt[2] = 0x00CF92000000FFFFULL;             /* 0x10 kernel data */
    gdt[3] = 0x00CFF2000000FFFFULL;             /* 0x18 user data  (selector 0x1B) */
    gdt[4] = 0x00AFFA000000FFFFULL;             /* 0x20 user code  (selector 0x23) */
    memset(&tss, 0, sizeof tss);
    tss.iomap = sizeof tss;                     /* no I/O permission bitmap: user port I/O always faults */
    tss.ist[0] = (uint64_t)df_stack + sizeof df_stack;
    uint64_t base = (uint64_t)&tss, limit = sizeof tss - 1;
    gdt[5] = (limit & 0xFFFF) | (base & 0xFFFFFF) << 16 | 0x89ULL << 40 | ((limit >> 16) & 0xF) << 48 | ((base >> 24) & 0xFF) << 56;
    gdt[6] = base >> 32;
    struct dtr g = { sizeof gdt - 1, (uint64_t)gdt };
    __asm__ volatile("lgdt %0\n\t"
                     "pushq $0x08\n\t"
                     "lea 1f(%%rip), %%rax\n\t"
                     "pushq %%rax\n\t"
                     "lretq\n"
                     "1:\n\t"
                     "mov $0x10, %%ax\n\t"
                     "mov %%ax, %%ds\n\t"
                     "mov %%ax, %%es\n\t"
                     "mov %%ax, %%ss\n\t"
                     "mov $0x28, %%ax\n\t"
                     "ltr %%ax"
                     : : "m"(g) : "rax", "memory");

    for (int i = 0; i < 48; i++) set_gate(i, isr_stub_table[i], i == 8 ? 1 : 0, 0);
    set_gate(0x80, (uint64_t)isr_stub_0x80, 0, 3);                 /* syscall gate: callable from ring 3 */
    struct dtr r = { sizeof idt - 1, (uint64_t)idt };
    __asm__ volatile("lidt %0" : : "m"(r));

    outb(0x20, 0x11); outb(0xA0, 0x11); outb(0x21, 32); outb(0xA1, 40);       /* remap PIC to vectors 32-47 */
    outb(0x21, 4); outb(0xA1, 2); outb(0x21, 1); outb(0xA1, 1);
    outb(0x21, 0xFF); outb(0xA1, 0xFF);                                        /* all masked until a handler registers */
    outb(0x43, 0x36); outb(0x40, 11932 & 0xFF); outb(0x40, 11932 >> 8);        /* PIT: 100 Hz */
    irq_register(0, timer_irq);
}

void arch_irq_dispatch(int irq) {
    uint8_t isr = 0;
    if (irq == 7 || irq == 15) {                                                /* spurious IRQ detection */
        outb(irq == 7 ? 0x20 : 0xA0, 0x0B); isr = inb(irq == 7 ? 0x20 : 0xA0);
        if (!(isr & 0x80)) { if (irq == 15) outb(0x20, 0x20); return; }
    }
    if (irq_handlers[irq]) irq_handlers[irq]();
    if (irq >= 8) outb(0xA0, 0x20);
    outb(0x20, 0x20);
}
