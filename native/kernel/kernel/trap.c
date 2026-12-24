/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Per-vector exception handling, IRQ dispatch and the int 0x80 syscall gate. */
#include "../include/trap.h"
#include "../include/arch.h"
#include "../include/sched.h"
#include "../include/syscall.h"
#include "../include/log.h"
#include "../include/kstring.h"

void arch_irq_dispatch(int irq);

static const char *const exc_name[32] = {
    "#DE divide error", "#DB debug", "NMI", "#BP breakpoint", "#OF overflow", "#BR bound range", "#UD invalid opcode",
    "#NM device not available", "#DF double fault", "coprocessor overrun", "#TS invalid TSS", "#NP segment not present",
    "#SS stack fault", "#GP general protection", "#PF page fault", "reserved", "#MF x87 fault", "#AC alignment check",
    "#MC machine check", "#XM SIMD fault", "#VE virtualization", "#CP control protection", "reserved", "reserved",
    "reserved", "reserved", "reserved", "reserved", "#HV hypervisor", "#VC VMM communication", "#SX security", "reserved" };

void panic_dump_frame(const struct trap_frame *f) {
    uint64_t cr3; __asm__ volatile("mov %%cr3,%0" : "=r"(cr3));
    char b[200];
    ksnprintf(b, sizeof b, "vector %lu (%s) error %lx  cs %lx rflags %lx\n", f->vector, f->vector < 32 ? exc_name[f->vector] : "?", f->error, f->cs, f->rflags);
    serial_write(b, strlen(b)); console_write_vga(b, strlen(b));
    ksnprintf(b, sizeof b, "rip %016lx rsp %016lx cr2 %016lx cr3 %016lx\n", f->rip, f->rsp, arch_read_cr2(), cr3);
    serial_write(b, strlen(b)); console_write_vga(b, strlen(b));
    ksnprintf(b, sizeof b, "rax %016lx rbx %016lx rcx %016lx rdx %016lx\nrsi %016lx rdi %016lx rbp %016lx\n", f->rax, f->rbx, f->rcx, f->rdx, f->rsi, f->rdi, f->rbp);
    serial_write(b, strlen(b)); console_write_vga(b, strlen(b));
    if (f->vector == 14) {
        ksnprintf(b, sizeof b, "page fault: %s %s %s%s%s\n", (f->error & 1) ? "protection" : "not-present", (f->error & 2) ? "write" : "read",
                  (f->error & 4) ? "from-user" : "from-kernel", (f->error & 8) ? " reserved-bit" : "", (f->error & 16) ? " instruction-fetch" : "");
        serial_write(b, strlen(b)); console_write_vga(b, strlen(b));
    }
}

static void exception(struct trap_frame *f) {
    if ((f->cs & 3) == 3) {                                  /* fault in user mode: terminate the process, keep running */
        klog(LOG_WARN, "user fault %s at rip=%lx err=%lx cr2=%lx", exc_name[f->vector], f->rip, f->error, arch_read_cr2());
        arch_irq_enable();
        process_kill_current((int)f->vector);
    }
    arch_irq_disable();
    extern void kpanic_frame(const struct trap_frame *f);
    kpanic_frame(f);
}

void trap_dispatch(struct trap_frame *f) {
    if (f->vector < 32) exception(f);
    else if (f->vector < 48) { arch_irq_dispatch((int)f->vector - 32); if (sched_need_resched()) schedule(); }
    else if (f->vector == 0x80) {
        process_t *p = sched_current_process();
        f->rax = (uint64_t)syscall_dispatch(p, f->rax, f->rdi, f->rsi, f->rdx, f->r10, f->r8, f->r9);
        if (sched_need_resched()) schedule();
    } else klog(LOG_WARN, "unexpected vector %lu", f->vector);
}
