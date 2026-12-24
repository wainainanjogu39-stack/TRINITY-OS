/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
.code64
.section .text
/* void arch_context_switch(uint64_t *old_sp [rdi], uint64_t new_sp rsi) */
.global arch_context_switch
arch_context_switch:
    push %rbp
    push %rbx
    push %r12
    push %r13
    push %r14
    push %r15
    mov %rsp, (%rdi)
    mov %rsi, %rsp
    pop %r15
    pop %r14
    pop %r13
    pop %r12
    pop %rbx
    pop %rbp
    ret

/* First code run by a new thread: r12 = entry, r13 = arg (see arch_thread_prepare). */
.global thread_trampoline
thread_trampoline:
    sti
    mov %r13, %rdi
    call *%r12
    call thread_exit

/* void arch_enter_user(uint64_t rip [rdi], uint64_t rsp [rsi]): drop to ring 3 via iretq. */
.global arch_enter_user
arch_enter_user:
    cli
    pushq $0x1B                        /* SS  = user data | RPL3 */
    pushq %rsi                         /* RSP */
    pushq $0x202                       /* RFLAGS: IF set */
    pushq $0x23                        /* CS  = user code | RPL3 */
    pushq %rdi                         /* RIP */
    xor %eax, %eax
    xor %ebx, %ebx
    xor %ecx, %ecx
    xor %edx, %edx
    xor %esi, %esi
    xor %edi, %edi
    xor %ebp, %ebp
    xor %r8d, %r8d
    xor %r9d, %r9d
    xor %r10d, %r10d
    xor %r11d, %r11d
    xor %r12d, %r12d
    xor %r13d, %r13d
    xor %r14d, %r14d
    xor %r15d, %r15d
    iretq

.section .note.GNU-stack,"",@progbits
