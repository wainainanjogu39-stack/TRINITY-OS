/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Threads, processes, scheduler and wait queues. Single CPU today; the design keeps all state
 * behind these APIs so per-CPU run queues can be added for SMP. */
#pragma once
#include "types.h"
#include "vmm.h"

#define NPRIO        4                /* 0 = highest. Idle runs only when all queues are empty. */
#define TIME_SLICE   5                /* ticks (10 ms each) */
#define KSTACK_PAGES 4
#define MAX_THREADS  200

typedef enum { T_READY, T_RUNNING, T_BLOCKED, T_SLEEPING, T_ZOMBIE } thread_state_t;
struct process;

typedef struct thread {
    uint32_t tid;
    char name[16];
    thread_state_t state;
    uint8_t prio;
    uint64_t ksp;                      /* saved kernel stack pointer */
    uint64_t kstack_top;
    int kslot;                         /* kernel stack slot, -1 for the boot thread */
    struct process *proc;              /* NULL for kernel threads */
    uint64_t wake_tick;
    int slice;
    void (*entry)(void *);
    void *arg;
    struct thread *qnext, *all_next, *wq_next;
} thread_t;

typedef struct process {
    uint32_t pid;
    char name[16];
    address_space_t *as;
    uint32_t caps;                     /* capability bitmask, see capability.h */
    int zombie;
    int exit_code;
    uint64_t user_entry, user_sp;
    thread_t *main;
    struct process *next;
} process_t;

typedef struct { thread_t *head; } waitq_t;

/* arch hooks (asm or host stubs) */
void     arch_context_switch(uint64_t *old_sp, uint64_t new_sp);
uint64_t arch_thread_prepare(uint64_t stack_top, void (*entry)(void *), void *arg);
void     arch_set_kernel_stack(uint64_t top);
void     arch_enter_user(uint64_t rip, uint64_t rsp) NORETURN;

extern volatile uint64_t g_ticks;

void       sched_init(void);                                    /* adopts the running context as the idle thread */
thread_t  *thread_create(const char *name, void (*entry)(void *), void *arg, int prio, process_t *p);
thread_t  *sched_current(void);
process_t *sched_current_process(void);
thread_t  *sched_pick_next(void);                               /* pure policy: highest-priority ready thread or idle */
void       schedule(void);                                      /* call with interrupts disabled */
void       sched_yield(void);
void       sched_tick(void);                                    /* from the timer IRQ: wakeups + time slice accounting */
int        sched_need_resched(void);
void       sched_sleep_ticks(uint64_t n);
void       sched_wake(thread_t *t);
void       sched_reap(void);                                    /* free exited threads (idle loop calls this) */
void       thread_exit(void) NORETURN;
size_t     sched_thread_count(void);
void       sched_for_each(void (*fn)(thread_t *, void *), void *ctx);

void waitq_init(waitq_t *q);
void waitq_wait_unless(waitq_t *q, int (*ready)(void *), void *ctx);   /* race-free sleep until ready() */
void waitq_wake_one(waitq_t *q);
void waitq_wake_all(waitq_t *q);

/* processes */
process_t *process_spawn(const char *name, const void *elf, size_t len, uint32_t caps, int *err);
void       process_exit_current(int code) NORETURN;
void       process_kill_current(int reason) NORETURN;           /* used by fault handlers */
process_t *process_find(uint32_t pid);
void       process_for_each(void (*fn)(process_t *, void *), void *ctx);
int        process_exit_status(uint32_t pid, int *code);        /* 1 if pid exited (last 32 exits remembered) */
