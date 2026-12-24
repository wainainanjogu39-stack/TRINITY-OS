/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Kernel entry (loaded at 0x10000 by the BIOS stage, protected mode, %ebx = boot_info pointer).
 * Builds an early 4 GiB identity map (2 MiB pages), enables NX, enters long mode, calls kmain(boot_info). */
.section .text.entry, "ax"
.code32
.global _start
_start:
    cli
    cld
    mov %ebx, %esi                     /* keep boot_info across the BSS clear */
    mov $__bss_start, %edi
    mov $__bss_end, %ecx
    sub %edi, %ecx
    xor %eax, %eax
    rep stosb
    mov $boot_stack_top, %esp
    mov %esi, %edi
    movl $pdpt + 3, pml4
    movl $pd0 + 3, pdpt
    movl $pd0 + 0x1003, pdpt + 8
    movl $pd0 + 0x2003, pdpt + 16
    movl $pd0 + 0x3003, pdpt + 24
    xor %ecx, %ecx
1:  mov %ecx, %eax
    shl $21, %eax
    or $0x83, %eax                     /* present | write | 2 MiB */
    mov %eax, pd0(,%ecx,8)
    inc %ecx
    cmp $2048, %ecx
    jne 1b
    mov $pml4, %eax
    mov %eax, %cr3
    mov %cr4, %eax
    or $0x20, %eax                     /* PAE */
    mov %eax, %cr4
    mov $0xC0000080, %ecx
    rdmsr
    or $0x900, %eax                    /* LME | NXE */
    wrmsr
    mov %cr0, %eax
    or $0x80010001, %eax               /* PG | WP | PE */
    mov %eax, %cr0
    lgdt gdtr
    ljmp $8, $long_mode
.code64
long_mode:
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    xor %eax, %eax
    mov %ax, %fs
    mov %ax, %gs
    mov $boot_stack_top, %rsp
    xor %ebp, %ebp
    mov %edi, %edi
    call kmain
2:  cli
    hlt
    jmp 2b
.section .rodata
.align 8
gdt:  .quad 0, 0x00AF9A000000FFFF, 0x00CF92000000FFFF
gdtr: .word . - gdt - 1
      .long gdt
.section .bss
.align 4096
pml4: .skip 4096
pdpt: .skip 4096
pd0:  .skip 16384
.align 16
.global boot_stack_bottom
boot_stack_bottom: .skip 32768
boot_stack_top:

.section .note.GNU-stack,"",@progbits
