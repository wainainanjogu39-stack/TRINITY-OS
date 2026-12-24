/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/sched.h"
#include "../include/heap.h"
#include "../include/elf.h"
#include "../include/kstring.h"
#include "../include/kerrno.h"
#include "../include/log.h"
#include "../include/arch.h"
#include "../include/capability.h"

#define USER_STACK_PAGES 4
static process_t *proc_head;
static uint32_t next_pid = 1;
static struct { uint32_t pid; int code; } exits[32];
static unsigned exit_n;

static void user_main(void *arg) {
    process_t *p = arg;
    arch_enter_user(p->user_entry, p->user_sp);
}

process_t *process_spawn(const char *name, const void *elf, size_t len, uint32_t caps, int *err) {
    int e = 0;
    process_t *p = kzalloc(sizeof *p);
    if (!p) { if (err) *err = -ENOMEM; return NULL; }
    strncpy(p->name, name, sizeof p->name - 1);
    p->caps = caps;
    p->as = vmm_create_user_space();
    if (!p->as) { e = -ENOMEM; goto fail; }
    if ((e = elf_load(p->as, elf, len, &p->user_entry))) goto fail;
    if ((e = vmm_map_alloc(p->as, USER_STACK_TOP - USER_STACK_PAGES * PAGE_SIZE, USER_STACK_PAGES * PAGE_SIZE,
                           VM_READ | VM_WRITE | VM_USER))) goto fail;
    p->user_sp = USER_STACK_TOP - 16;
    uint64_t fl = arch_irq_save();
    p->pid = next_pid++;
    p->next = proc_head; proc_head = p;
    arch_irq_restore(fl);
    if (!thread_create(name, user_main, p, 1, p)) {
        e = -ENOMEM;
        fl = arch_irq_save();
        for (process_t **pp = &proc_head; *pp; pp = &(*pp)->next) if (*pp == p) { *pp = p->next; break; }
        arch_irq_restore(fl);
        goto fail;
    }
    if (err) *err = 0;
    klog(LOG_INFO, "process %u '%s' created (entry %lx, caps %x)", p->pid, p->name, (unsigned long)p->user_entry, p->caps);
    return p;
fail:
    if (p->as) vmm_destroy_space(p->as);
    kfree(p);
    if (err) *err = e;
    return NULL;
}

void process_exit_current(int code) {
    process_t *p = sched_current_process();
    if (!p) kpanic("process_exit_current from a kernel thread");
    p->exit_code = code;
    p->zombie = 1;
    thread_exit();
}

void process_kill_current(int reason) {
    process_t *p = sched_current_process();
    klog(LOG_WARN, "process %u '%s' killed (reason 0x%x)", p ? p->pid : 0, p ? p->name : "?", reason);
    process_exit_current(0x100 | (reason & 0xFF));
}

/* Called by the scheduler after a thread is torn down. */
void process_thread_reaped(thread_t *t) {
    process_t *p = t->proc;
    if (!p || p->main != t) return;
    klog(LOG_INFO, "process %u '%s' exited with code %d", p->pid, p->name, p->exit_code);
    exits[exit_n++ % 32].pid = p->pid; exits[(exit_n - 1) % 32].code = p->exit_code;
    for (process_t **pp = &proc_head; *pp; pp = &(*pp)->next) if (*pp == p) { *pp = p->next; break; }
    vmm_destroy_space(p->as);
    kfree(p);
}

int process_exit_status(uint32_t pid, int *code) {
    uint64_t fl = arch_irq_save();
    unsigned n = exit_n < 32 ? exit_n : 32;
    for (unsigned i = 0; i < n; i++) if (exits[i].pid == pid) { if (code) *code = exits[i].code; arch_irq_restore(fl); return 1; }
    arch_irq_restore(fl);
    return 0;
}

process_t *process_find(uint32_t pid) {
    for (process_t *p = proc_head; p; p = p->next) if (p->pid == pid) return p;
    return NULL;
}
void process_for_each(void (*fn)(process_t *, void *), void *ctx) {
    for (process_t *p = proc_head; p; p = p->next) fn(p, ctx);
}
