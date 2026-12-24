/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Kernel diagnostic shell (kernel thread). A user-mode shell replaces this once userland has a libc. */
#include "../include/trap.h"
#include "../include/kbd.h"
#include "../include/sched.h"
#include "../include/pmm.h"
#include "../include/heap.h"
#include "../include/pci.h"
#include "../include/vfs.h"
#include "../include/log.h"
#include "../include/capability.h"
#include "../include/kstring.h"
#include "../include/arch.h"

extern pci_dev_t g_pci[32]; extern int g_npci;
static void out(const char *s) { console_write(s, strlen(s)); }
static void outf(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void outf(const char *fmt, ...) { char b[160]; va_list ap; va_start(ap, fmt); kvsnprintf(b, sizeof b, fmt, ap); va_end(ap); out(b); }
static void ps_t(thread_t *t, void *c) { (void)c; static const char *const st[] = { "ready", "run", "blocked", "sleep", "zombie" };
    outf("  tid %-3u %-10s prio %u %s%s\n", t->tid, t->name, t->prio, st[t->state], t->proc ? " (user)" : ""); }
static void ls(const char *p) {
    char n[48]; uint32_t m;
    for (size_t i = 0; vfs_readdir(p, i, n, sizeof n, &m) == 0; i++) outf("  %s%s\n", n, (m & 0170000) == VFS_MODE_DIR ? "/" : "");
}
static void run(const char *path) {
    vfs_node_t nd; int err;
    if (vfs_lookup(path, &nd) || (nd.mode & 0170000) == VFS_MODE_DIR) { out("not found\n"); return; }
    process_t *p = process_spawn(path, nd.data, nd.size, CAP_DEFAULT_USER | CAP_CONSOLE, &err);
    if (!p) outf("spawn failed (%d)\n", err); else outf("started pid %u\n", p->pid);
}
static void exec(char *l) {
    char *arg = l; while (*arg && *arg != ' ') arg++; if (*arg) *arg++ = 0;
    if (!strcmp(l, "help")) out("help mem uptime ps log pci ls [dir] cat <file> run <file> audit clear reboot halt\n");
    else if (!strcmp(l, "mem")) outf("free %lu KiB of %lu KiB, heap used %lu bytes\n", (unsigned long)pmm_free_pages() * 4, (unsigned long)pmm_total_pages() * 4, (unsigned long)heap_used_bytes());
    else if (!strcmp(l, "uptime")) outf("%lu s\n", (unsigned long)(g_ticks / 100));
    else if (!strcmp(l, "ps")) sched_for_each(ps_t, 0);
    else if (!strcmp(l, "log")) { static char b[4096]; size_t n = log_ring_read(b, sizeof b); console_write(b, n); }
    else if (!strcmp(l, "pci")) for (int i = 0; i < g_npci; i++) outf("  %02x:%02x.%u %04x:%04x %s\n", g_pci[i].bus, g_pci[i].dev, g_pci[i].fn, g_pci[i].vendor, g_pci[i].device, pci_class_name(g_pci[i].cls));
    else if (!strcmp(l, "ls")) ls(*arg ? arg : "/");
    else if (!strcmp(l, "cat")) { vfs_node_t nd; char b[128]; long r, o = 0;
        if (vfs_lookup(arg, &nd) || (nd.mode & 0170000) == VFS_MODE_DIR) out("cannot read\n");
        else while ((r = vfs_read(&nd, o, b, sizeof b)) > 0) { console_write(b, (size_t)r); o += r; } }
    else if (!strcmp(l, "run")) run(arg);
    else if (!strcmp(l, "audit")) outf("capability denials: %lu\n", (unsigned long)cap_denials());
    else if (!strcmp(l, "clear")) console_clear();
    else if (!strcmp(l, "reboot")) { outb(0x64, 0xFE); }
    else if (!strcmp(l, "halt")) { out("halting\n"); arch_irq_disable(); for (;;) arch_halt(); }
    else if (*l) out("unknown command (try help)\n");
}
void kshell_thread(void *arg) {
    (void)arg; char line[96]; size_t n = 0;
    out("\nTRINITY Native Kernel shell. Type help.\n> ");
    for (;;) {
        int c = kbd_getchar();
        if (c == '\b') { if (n) { n--; out("\b"); } }
        else if (c == '\n') { out("\n"); line[n] = 0; n = 0; exec(line); out("> "); }
        else if (c >= ' ' && n < sizeof line - 1) { line[n++] = (char)c; char s = (char)c; console_write(&s, 1); }
    }
}
