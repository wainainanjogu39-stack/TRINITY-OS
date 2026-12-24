/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Preemptive priority round-robin scheduler (single CPU) and thread lifecycle. */
#include "../include/sched.h"
#include "../include/heap.h"
#include "../include/kstring.h"
#include "../include/kerrno.h"
#include "../include/log.h"
#include "../include/arch.h"

static thread_t *current, *idle, *all_head, *dead_head;
static thread_t *rq_head[NPRIO], *rq_tail[NPRIO];
static uint32_t next_tid = 1;
static size_t nthreads;
static int need_resched;
static address_space_t *active_as;
static uint8_t slot_used[MAX_THREADS];

void process_thread_reaped(thread_t *t);                 /* process.c */

thread_t *sched_current(void) { return current; }
process_t *sched_current_process(void) { return current ? current->proc : NULL; }
int sched_need_resched(void) { return need_resched; }
size_t sched_thread_count(void) { return nthreads; }

static void rq_push(thread_t *t) {
    t->qnext = NULL;
    if (rq_tail[t->prio]) rq_tail[t->prio]->qnext = t; else rq_head[t->prio] = t;
    rq_tail[t->prio] = t;
}
static thread_t *rq_pop(int prio) {
    thread_t *t = rq_head[prio];
    if (!t) return NULL;
    rq_head[prio] = t->qnext;
    if (!rq_head[prio]) rq_tail[prio] = NULL;
    t->qnext = NULL;
    return t;
}

static void make_ready(thread_t *t) {
    t->state = T_READY;
    rq_push(t);
    if (current && t->prio < current->prio) need_resched = 1;      /* a more important thread became runnable */
}

void sched_init(void) {
    idle = kzalloc(sizeof *idle);
    if (!idle) kpanic("sched_init: out of memory");
    strncpy(idle->name, "idle", sizeof idle->name - 1);
    idle->state = T_RUNNING; idle->prio = NPRIO; idle->kslot = -1; idle->tid = 0;
    current = idle; all_head = idle; nthreads = 1;
    active_as = vmm_kernel_space();
}

#define SLOT_PAGES (KSTACK_PAGES + 1)                       /* 1 guard page (never mapped) + stack */
static int slot_alloc(void) {
    for (int i = 0; i < MAX_THREADS; i++) if (!slot_used[i]) { slot_used[i] = 1; return i; }
    return -1;
}
static uint64_t slot_base(int s) { return KSTACK_BASE + (uint64_t)s * SLOT_PAGES * PAGE_SIZE; }

thread_t *thread_create(const char *name, void (*entry)(void *), void *arg, int prio, process_t *p) {
    if (prio < 0 || prio >= NPRIO || !entry) return NULL;
    thread_t *t = kzalloc(sizeof *t);
    if (!t) return NULL;
    int s = slot_alloc();
    if (s < 0) { kfree(t); return NULL; }
    uint64_t base = slot_base(s);
    if (vmm_map_alloc(vmm_kernel_space(), base + PAGE_SIZE, KSTACK_PAGES * PAGE_SIZE, VM_READ | VM_WRITE)) {
        slot_used[s] = 0; kfree(t); return NULL;
    }
    t->kslot = s;
    t->kstack_top = base + SLOT_PAGES * PAGE_SIZE;
    strncpy(t->name, name, sizeof t->name - 1);
    t->prio = (uint8_t)prio; t->proc = p; t->entry = entry; t->arg = arg;
    t->ksp = arch_thread_prepare(t->kstack_top, entry, arg);
    uint64_t fl = arch_irq_save();
    t->tid = next_tid++;
    t->all_next = all_head; all_head = t; nthreads++;
    if (p && !p->main) p->main = t;
    make_ready(t);
    arch_irq_restore(fl);
    return t;
}

thread_t *sched_pick_next(void) {
    for (int p = 0; p < NPRIO; p++) { thread_t *t = rq_pop(p); if (t) return t; }
    return idle;
}

/* Free zombie threads other than the running one. Safe from any thread context with IRQs off. */
static void reap_dead(void) {
    thread_t **pp = &dead_head;
    while (*pp) {
        thread_t *t = *pp;
        if (t == current) { pp = &t->qnext; continue; }
        *pp = t->qnext;
        for (thread_t **a = &all_head; *a; a = &(*a)->all_next) if (*a == t) { *a = t->all_next; break; }
        nthreads--;
        uint64_t base = slot_base(t->kslot);
        vmm_unmap(vmm_kernel_space(), base + PAGE_SIZE, KSTACK_PAGES * PAGE_SIZE);
        slot_used[t->kslot] = 0;
        process_thread_reaped(t);
        kfree(t);
    }
}
void sched_reap(void) { uint64_t fl = arch_irq_save(); reap_dead(); arch_irq_restore(fl); }

void schedule(void) {
    thread_t *prev = current;
    if (prev->state == T_RUNNING && prev != idle) make_ready(prev);
    need_resched = 0;
    thread_t *next = sched_pick_next();
    if (next == prev) { prev->state = T_RUNNING; prev->slice = TIME_SLICE; return; }
    next->state = T_RUNNING; next->slice = TIME_SLICE;
    current = next;
    address_space_t *want = (next->proc && next->proc->as) ? next->proc->as : vmm_kernel_space();
    if (want != active_as) { vmm_activate(want); active_as = want; }
    if (next->kstack_top) arch_set_kernel_stack(next->kstack_top);
    arch_context_switch(&prev->ksp, next->ksp);
    reap_dead();                                           /* runs on the resumed thread's stack */
}

void sched_yield(void) { uint64_t fl = arch_irq_save(); schedule(); arch_irq_restore(fl); }

void sched_tick(void) {
    for (thread_t *t = all_head; t; t = t->all_next)
        if (t->state == T_SLEEPING && t->wake_tick <= g_ticks) make_ready(t);
    if (current && current != idle && --current->slice <= 0) need_resched = 1;
}

void sched_sleep_ticks(uint64_t n) {
    uint64_t fl = arch_irq_save();
    current->wake_tick = g_ticks + (n ? n : 1);
    current->state = T_SLEEPING;
    schedule();
    arch_irq_restore(fl);
}

void sched_wake(thread_t *t) {
    uint64_t fl = arch_irq_save();
    if (t->state == T_BLOCKED || t->state == T_SLEEPING) make_ready(t);
    arch_irq_restore(fl);
}

void thread_exit(void) {
    arch_irq_disable();
    current->state = T_ZOMBIE;
    current->qnext = dead_head; dead_head = current;
    schedule();
    kpanic("thread_exit: zombie thread %u was scheduled again", current->tid);
}

void sched_for_each(void (*fn)(thread_t *, void *), void *ctx) {
    for (thread_t *t = all_head; t; t = t->all_next) fn(t, ctx);
}

/* ---- wait queues ---- */
void waitq_init(waitq_t *q) { q->head = NULL; }

void waitq_wait_unless(waitq_t *q, int (*ready)(void *), void *ctx) {
    uint64_t fl = arch_irq_save();
    while (!ready(ctx)) {
        thread_t *t = current;
        t->wq_next = NULL;
        thread_t **pp = &q->head; while (*pp) pp = &(*pp)->wq_next; *pp = t;      /* FIFO */
        t->state = T_BLOCKED;
        schedule();
    }
    arch_irq_restore(fl);
}

void waitq_wake_one(waitq_t *q) {
    uint64_t fl = arch_irq_save();
    thread_t *t = q->head;
    if (t) { q->head = t->wq_next; t->wq_next = NULL; if (t->state == T_BLOCKED) make_ready(t); }
    arch_irq_restore(fl);
}
void waitq_wake_all(waitq_t *q) { while (q->head) waitq_wake_one(q); }
