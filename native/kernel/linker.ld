ENTRY(_start)
SECTIONS {
  . = 0x10000;
  __kernel_start = .;
  .text : ALIGN(4096) { __text_start = .; *(.text.entry) *(.text*) . = ALIGN(4096); __text_end = .; }
  .rodata : ALIGN(4096) { __rodata_start = .; *(.rodata*) . = ALIGN(4096); __rodata_end = .; }
  .data : ALIGN(4096) { __data_start = .; *(.data*) }
  .bss : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4096); __bss_end = .; }
  __kernel_end = .;
  ASSERT(__kernel_end <= 0x9F000, "kernel image (incl. bss) must fit below the EBDA at 640 KiB")
  /DISCARD/ : { *(.eh_frame*) *(.note*) *(.comment) }
}
