/* TRINITY boot sector (BIOS): load kernel to 0x10000, enter 32-bit mode, jump to it. */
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
    mov $dap, %si
    mov $0x42, %ah          /* extended disk read; DL = boot drive from BIOS */
    int $0x13
    jc fail
    mov $3, %ax             /* 80x25 text mode */
    int $0x10
    mov $0xE801, %ax        /* memory size */
    int $0x15
    movzwl %ax, %eax
    movzwl %bx, %ebx
    shl $6, %ebx
    add %ebx, %eax
    movl %eax, 0x508        /* info[2] = KiB above 1 MiB */
    cli
    in $0x92, %al           /* enable A20 */
    or $2, %al
    and $0xFE, %al
    out %al, $0x92
    lgdt gdtr
    mov %cr0, %eax
    or $1, %al
    mov %eax, %cr0
    ljmp $8, $pm
fail:
    mov $0x0E45, %ax        /* print E */
    int $0x10
1:  hlt
    jmp 1b
.code32
pm:
    mov $0x10, %ax
    mov %ax, %ds
    mov %ax, %es
    mov %ax, %ss
    mov $0x500, %ebx
    mov $0x10000, %eax
    jmp *%eax
.align 8
gdt:  .quad 0, 0x00CF9A000000FFFF, 0x00CF92000000FFFF
gdtr: .word . - gdt - 1
      .long gdt
dap:  .byte 16, 0
      .word SECTORS, 0, 0x1000
      .quad 1
.org 446
      .byte 0x80, 0, 2, 0, 0x7F, 0xFE, 0xFF, 0xFF    /* one bootable partition */
      .long 1, 2047
.org 510
      .word 0xAA55
