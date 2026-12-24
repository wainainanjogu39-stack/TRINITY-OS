/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* TRINITY BIOS boot sector: loads the kernel (LBA 1..) to 0x10000 in 64-sector chunks, collects the E820 memory
 * map into a boot_info_t at 0x600 (see protocol.h), enters protected mode and jumps to the kernel with %ebx=boot_info.
 * Assemble with -DSECTORS=<kernel sectors>. UEFI is the planned primary path; this is the testable bring-up path. */
.code16
.global mbr
mbr:
    cli
    xor %ax, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    mov $0x7C00, %sp
    sti
    cld
    mov %dl, drive
    mov $0x600, %di                 /* zero boot_info (header 80 + 64*24 entries = 1616 bytes) */
    mov $808, %cx
    rep stosw
    mov $SECTORS, %bx
load_loop:
    test %bx, %bx
    jz loaded
    mov %bx, %cx
    cmp $64, %cx
    jbe 1f
    mov $64, %cx
1:  mov %cx, dap_count
    mov $dap, %si
    mov drive, %dl
    mov $0x42, %ah
    int $0x13
    jc fail
    sub %cx, %bx
    mov %cx, %ax
    shl $5, %ax                     /* 512 bytes = 32 paragraphs per sector */
    add %ax, dap_seg
    add %cx, dap_lba
    adcw $0, dap_lba + 2
    jmp load_loop
loaded:
    mov $3, %ax
    int $0x10                       /* 80x25 text mode */
    mov $0x680, %di                 /* first mmap entry: 0x600 + 80 */
    xor %ebx, %ebx
    xor %bp, %bp
e820:
    mov $0xE820, %eax
    mov $24, %ecx
    mov $0x534D4150, %edx
    movl $1, 20(%di)
    int $0x15
    jc e820_done
    cmp $0x534D4150, %eax
    jne e820_done
    jcxz e820_next
    mov 8(%di), %eax
    or 12(%di), %eax
    jz e820_next                    /* skip zero-length entries */
    inc %bp
    add $24, %di
e820_next:
    cmp $64, %bp
    jae e820_done
    test %ebx, %ebx
    jnz e820
e820_done:
    test %bp, %bp
    jz fail
    movl $0x42303031, 0x600         /* magic "TRNYB001" low dword */
    movl $0x54524E59, 0x604
    movl $1, 0x608                  /* version */
    mov %bp, 0x610                  /* mmap_count */
    movzbl drive, %eax
    mov %eax, 0x614                 /* boot_drive */
    cli
    in $0x92, %al                   /* fast A20 */
    or $2, %al
    and $0xFE, %al
    out %al, $0x92
    lgdt gdtr
    mov %cr0, %eax
    or $1, %al
    mov %eax, %cr0
    ljmp $8, $pm
fail:
    mov $0x0E45, %ax
    int $0x10                       /* print 'E' */
1:  hlt
    jmp 1b
.code32
pm:
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    mov $0x600, %ebx
    mov $0x10000, %eax
    jmp *%eax
.align 8
gdt:  .quad 0, 0x00CF9A000000FFFF, 0x00CF92000000FFFF
gdtr: .word . - gdt - 1
      .long gdt
drive: .byte 0
.align 4
dap:        .byte 16, 0
dap_count:  .word 0
dap_off:    .word 0
dap_seg:    .word 0x1000
dap_lba:    .quad 1
.org 446
      .byte 0x80, 0, 2, 0, 0x7F, 0xFE, 0xFF, 0xFF
      .long 1, 2047
.org 510
      .word 0xAA55
