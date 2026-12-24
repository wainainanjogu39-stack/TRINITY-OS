/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/trap.h"
#include "../include/arch.h"
#include "../include/pmm.h"
#include "../include/vmm.h"
#include "../include/heap.h"
#include "../include/sched.h"
#include "../include/vfs.h"
#include "../include/kbd.h"
#include "../include/pci.h"
#include "../include/acpi.h"
#include "../include/log.h"
#include "../include/capability.h"
#include "../include/kstring.h"
#include "../boot/protocol.h"

extern char __kernel_start[], __kernel_end[], __text_start[], __text_end[], __rodata_start[], __rodata_end[], __data_start[], __bss_end[];
extern const unsigned char initramfs_data[]; extern const unsigned long initramfs_size;
pci_dev_t g_pci[32]; int g_npci;
_Static_assert(offsetof(boot_info_t, mmap) == 80, "boot_info layout is shared with boot/mbr.S");

static void log_sink(const char *s, size_t n) { console_write(s, n); }
static void kbd_irq_handler(void) { kbd_irq(); }

static void idle_loop(void) {
    for (;;) { sched_reap(); arch_irq_enable(); arch_halt(); }
}

void kmain(const boot_info_t *bi) {
    serial_init(); console_clear();
    log_set_sink(log_sink); log_set_level(LOG_INFO);
    kinfo("TRINITY native kernel 0.2 (x86-64) booting");
    int r = boot_info_validate(bi);
    if (r) kpanic("invalid boot info (%d): refusing to guess the memory map", r);
    arch_init();                                                         /* IDT first so early faults print a dump */

    pmm_range_t rsv[] = { { (paddr_t)__kernel_start, (uint64_t)(__kernel_end - __kernel_start) }, { BOOT_INFO_ADDR, sizeof(boot_info_t) } };
    pmm_init(bi->mmap, bi->mmap_count, rsv, 2);
    kinfo("memory: %lu MiB usable (%lu pages)", (unsigned long)pmm_free_pages() >> 8, (unsigned long)pmm_free_pages());
    if (pmm_free_pages() < 2048) kpanic("need at least 8 MiB of usable RAM above 1 MiB");

    /* Must run before vmm_init: the search reads the BIOS data area (0x40E) in page 0, which vmm_init unmaps. */
    const void *rsdp = acpi_find_rsdp();

    kernel_layout_t lay = { (uint64_t)__text_start, (uint64_t)__text_end, (uint64_t)__rodata_start, (uint64_t)__rodata_end,
                            (uint64_t)__data_start, (uint64_t)__bss_end, 0xC0000000ULL, PMM_MAX_PHYS };
    if ((r = vmm_init(&lay))) kpanic("vmm_init failed (%d)", r);
    paddr_t hp = pmm_alloc_contig(512, PMM_ZERO);                       /* 2 MiB kernel heap */
    if (!hp || heap_init((void *)hp, 512 * PAGE_SIZE)) kpanic("cannot create kernel heap");
    kinfo("kernel page tables active (W^X enforced), heap 2 MiB");

    acpi_info_t ai;
    if (rsdp && acpi_parse(rsdp, &ai) == 0) kinfo("acpi: rev %u, %d CPU(s), %d IOAPIC(s), LAPIC at %x", ai.revision, ai.cpus, ai.ioapics, ai.lapic_addr);
    else kwarn("acpi: no valid tables (running in legacy PIC mode)");
    g_npci = pci_enumerate(g_pci, 32);
    kinfo("pci: %d device(s)", g_npci);

    sched_init();
    kbd_init(); irq_register(1, kbd_irq_handler);
    { extern void (*syscall_console_write)(const char *, size_t); syscall_console_write = console_write; }
    r = vfs_mount_initramfs(initramfs_data, initramfs_size);
    if (r < 0) kpanic("initramfs corrupt (%d)", r); else kinfo("initramfs: %d entries", r);

#ifdef KSELFTEST
    thread_create("selftest", selftest_thread, 0, 1, 0);
#else
    { vfs_node_t nd; int err;
      if (vfs_lookup("/bin/init", &nd) == 0) process_spawn("init", nd.data, nd.size, CAP_INIT, &err);
      thread_create("kshell", kshell_thread, 0, 2, 0); }
#endif
    kinfo("boot complete; entering scheduler");
    idle_loop();
}
