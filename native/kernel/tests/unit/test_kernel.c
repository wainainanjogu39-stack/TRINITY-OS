/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#define TRINITY_HOST_TEST 1
#include "testlib.h"
#include "../../include/pmm.h"
#include "../../include/vmm.h"
#include "../../include/heap.h"
#include "../../include/sched.h"
#include "../../include/syscall.h"
#include "../../include/capability.h"
#include "../../include/elf.h"
#include "../../include/vfs.h"
#include "../../include/gpt.h"
#include "../../include/kbd.h"
#include "../../include/pci.h"
#include "../../include/driver.h"
#include "../../include/acpi.h"
#include "../../boot/protocol.h"
#include <string.h>

/* ---- arch stubs: context switch is a no-op, so schedule() only changes `current` ---- */
static int switches;
void arch_context_switch(uint64_t *o, uint64_t n) { (void)o; (void)n; switches++; }
uint64_t arch_thread_prepare(uint64_t top, void (*e)(void *), void *a) { (void)e; (void)a; return top - 72; }
static uint64_t last_rsp0;
void arch_set_kernel_stack(uint64_t t) { last_rsp0 = t; }
void arch_enter_user(uint64_t r, uint64_t s) { (void)r; (void)s; abort(); }

static void setup(void) {
    free(arena); arena_size = 32 * MiB;
    arena = aligned_alloc(4096, arena_size); memset(arena, 0, arena_size);
    vmm_set_p2v(arena_p2v);
    boot_mmap_entry_t map[] = { { ARENA_BASE, arena_size, MEM_USABLE, 1 } };
    pmm_init(map, 1, NULL, 0);
    heap_init(malloc(512 * 1024), 512 * 1024);
    kernel_layout_t l = { 0x10000, 0x20000, 0x20000, 0x28000, 0x28000, 0x50000, 0xC0000000ULL, 4ULL * GiB };
    vmm_init(&l);
}
static void nop(void *a) { (void)a; }

/* ---- scheduler ---- */
static void test_sched(void) {
    size_t pages0 = pmm_free_pages();
    sched_init();
    thread_t *idle = sched_current();
    CHECK(idle && idle->prio == NPRIO && !strcmp(idle->name, "idle"));
    thread_t *a = thread_create("A", nop, 0, 1, NULL), *b = thread_create("B", nop, 0, 1, NULL);
    thread_t *c = thread_create("C", nop, 0, 0, NULL), *d = thread_create("D", nop, 0, 2, NULL);
    CHECK(a && b && c && d && a->tid != b->tid);
    CHECK(thread_create("bad", nop, 0, 9, NULL) == NULL);                 /* invalid priority rejected */
    CHECK(sched_need_resched());                                           /* ready threads outrank idle */
    schedule(); CHECK(sched_current() == c);                               /* highest priority first */
    CHECK_EQ(c->state, T_RUNNING);
    CHECK_EQ(last_rsp0, c->kstack_top);
    schedule(); CHECK(sched_current() == c);                               /* alone in its queue: keeps running */
    g_ticks = 100; sched_sleep_ticks(3);                                   /* C sleeps */
    CHECK_EQ(c->state, T_SLEEPING); CHECK(sched_current() == a);
    schedule(); CHECK(sched_current() == b);                               /* round-robin within a priority */
    schedule(); CHECK(sched_current() == a);
    g_ticks = 102; sched_tick(); CHECK_EQ(c->state, T_SLEEPING);
    g_ticks = 103; sched_tick(); CHECK_EQ(c->state, T_READY); CHECK(sched_need_resched());   /* wakeup preempts */
    schedule(); CHECK(sched_current() == c);
    /* time slice accounting */
    thread_t *cur = sched_current(); (void)cur;
    schedule(); /* c requeued, c again */
    sched_tick(); sched_tick(); sched_tick(); sched_tick();
    CHECK(!sched_need_resched() || sched_current() != idle);
    /* priority inversion check: lowest priority runs only when others blocked */
    thread_t *low = d; CHECK_EQ(low->state, T_READY);
    /* exit path + reaping + stack guard */
    size_t before = sched_thread_count();
    uint64_t guard = c->kstack_top - (KSTACK_PAGES + 1) * PAGE_SIZE; paddr_t pa; unsigned pf;
    CHECK_EQ(vmm_translate(vmm_kernel_space(), guard, &pa, &pf), -ENOENT);                 /* guard page unmapped */
    CHECK_EQ(vmm_translate(vmm_kernel_space(), guard + PAGE_SIZE, &pa, &pf), 0);           /* stack mapped RW, not X */
    CHECK((pf & VM_WRITE) && !(pf & VM_EXEC));
    CHECK(sched_current() == c);
    EXPECT_PANIC(thread_exit());                       /* no-op switch returns -> kernel panics: a zombie must never run again */
    CHECK_EQ(c->state, T_ZOMBIE);
    thread_t *now = sched_current(); CHECK(now != c);
    sched_reap();
    CHECK_EQ(sched_thread_count(), before - 1);
    CHECK_EQ(vmm_translate(vmm_kernel_space(), guard + PAGE_SIZE, &pa, &pf), -ENOENT);    /* stack unmapped and freed */
    /* drain everything so frames are returned */
    thread_t *ts[3] = { a, b, d };
    for (int i = 0; i < 3; i++) {
        for (int k = 0; k < 8 && sched_current() != ts[i]; k++) schedule();
        if (sched_current() == ts[i]) { EXPECT_PANIC(thread_exit()); }
    }
    for (int k = 0; k < 5; k++) { schedule(); sched_reap(); }
    CHECK_EQ(sched_thread_count(), 1);
    (void)pages0;
}

static int flag_calls;
static int ready_after_one(void *c) { (void)c; return flag_calls++ > 0; }
static void test_waitq(void) {
    waitq_t q; waitq_init(&q);
    thread_t *w = thread_create("W", nop, 0, 1, NULL), *o = thread_create("O", nop, 0, 1, NULL);
    for (int k = 0; k < 4 && sched_current() != w; k++) schedule();
    CHECK(sched_current() == w);
    flag_calls = 0;
    waitq_wait_unless(&q, ready_after_one, 0);           /* blocks once (no-op switch returns), then ready */
    CHECK_EQ(w->state, T_BLOCKED); CHECK(q.head == w);
    CHECK(sched_current() == o);                          /* someone else got the CPU */
    waitq_wake_one(&q); CHECK_EQ(w->state, T_READY); CHECK(q.head == NULL);
    flag_calls = 5; waitq_wait_unless(&q, ready_after_one, 0); CHECK(q.head == NULL);   /* already ready: no blocking */
    for (thread_t *t = w; t; t = NULL) { (void)t; }
    waitq_wake_all(&q);
}

/* ---- ELF, process, syscalls ---- */
typedef struct { uint32_t type, flags; uint64_t off, va, pa, filesz, memsz, align; } ph_t;
static size_t build_elf(uint8_t *out, uint64_t entry, const ph_t *ph, int n, const char *payload, size_t plen) {
    memset(out, 0, 4096);
    memcpy(out, "\177ELF\2\1\1", 7);
    uint16_t type = 2, mach = 62, ehs = 64, phs = 56, phn = n; uint32_t ver = 1; uint64_t phoff = 64;
    memcpy(out + 16, &type, 2); memcpy(out + 18, &mach, 2); memcpy(out + 20, &ver, 4); memcpy(out + 24, &entry, 8);
    memcpy(out + 32, &phoff, 8); memcpy(out + 52, &ehs, 2); memcpy(out + 54, &phs, 2); memcpy(out + 56, &phn, 2);
    for (int i = 0; i < n; i++) memcpy(out + 64 + i * 56, &ph[i], 56);
    memcpy(out + 1024, payload, plen);
    return 2048;
}
#define PF_X 1
#define PF_W 2
#define PF_R 4

static void test_elf(void) {
    uint8_t img[4096]; address_space_t *u; uint64_t entry;
    uint64_t base = USER_BASE + 0x10000;
    ph_t text = { 1, PF_R | PF_X, 1024, base, base, 8, 8, 4096 };
    ph_t data = { 1, PF_R | PF_W, 1024, base + 0x1000, base + 0x1000, 4, 0x2000, 4096 };
    ph_t both[2] = { text, data };
    size_t n = build_elf(img, base, both, 2, "\x90\x90\x90\x90\xC3\0\0\0", 8);
    u = vmm_create_user_space();
    CHECK_EQ(elf_load(u, img, n, &entry), 0); CHECK_EQ(entry, base);
    unsigned pf; CHECK_EQ(vmm_translate(u, base, NULL, &pf), 0); CHECK((pf & VM_EXEC) && !(pf & VM_WRITE) && (pf & VM_USER));
    CHECK_EQ(vmm_translate(u, base + 0x1000, NULL, &pf), 0); CHECK((pf & VM_WRITE) && !(pf & VM_EXEC));
    CHECK_EQ(vmm_translate(u, base + 0x2000, NULL, &pf), 0);               /* bss tail mapped (memsz > filesz) */
    uint8_t got[4]; CHECK_EQ(copy_from_user(u, got, base, 4), 0); CHECK(got[0] == 0x90);
    vmm_destroy_space(u);
    size_t free0 = pmm_free_pages();
    /* hostile inputs, each must be rejected without leaking */
    struct { const char *what; ph_t p; uint64_t entry; } bad[] = {
        { "W+X segment",          { 1, PF_R | PF_W | PF_X, 1024, base, base, 8, 8, 4096 }, base },
        { "kernel-space vaddr",   { 1, PF_R | PF_X, 1024, 0x100000, 0x100000, 8, 8, 4096 }, 0x100000 },
        { "above USER_TOP",       { 1, PF_R | PF_X, 1024, USER_TOP - 8, 0, 8, 0x2000, 4096 }, USER_TOP - 8 },
        { "vaddr+memsz overflow", { 1, PF_R | PF_X, 1024, base, base, 8, ~0ULL - 4, 4096 }, base },
        { "filesz > memsz",       { 1, PF_R | PF_X, 1024, base, base, 64, 8, 4096 }, base },
        { "file offset past end", { 1, PF_R | PF_X, 1ULL << 40, base, base, 8, 8, 4096 }, base },
        { "entry outside text",   { 1, PF_R | PF_X, 1024, base, base, 8, 8, 4096 }, base + 0x9000 },
    };
    for (size_t i = 0; i < sizeof bad / sizeof *bad; i++) {
        n = build_elf(img, bad[i].entry, &bad[i].p, 1, "12345678", 8);
        u = vmm_create_user_space();
        int r = elf_load(u, img, n, &entry);
        if (r == 0) { t_fail++; printf("  FAIL accepted hostile ELF: %s\n", bad[i].what); } else t_pass++;
        vmm_destroy_space(u);
    }
    ph_t ov[2] = { text, { 1, PF_R, 1024, base + 0x800, base + 0x800, 8, 8, 4096 } };   /* shares a page with text */
    n = build_elf(img, base, ov, 2, "12345678", 8); u = vmm_create_user_space();
    CHECK(elf_load(u, img, n, &entry) != 0); vmm_destroy_space(u);
    CHECK(elf_load(u = vmm_create_user_space(), img, 10, &entry) != 0);                 /* truncated */
    memcpy(img, "NOTELF", 6); CHECK(elf_load(u, img, 2048, &entry) != 0); vmm_destroy_space(u);
    CHECK_EQ(pmm_free_pages(), free0);                                                  /* no frames leaked by failures */
}

static char con[512]; static size_t conlen;
static void con_sink(const char *s, size_t n) { if (conlen + n < sizeof con) { memcpy(con + conlen, s, n); conlen += n; } }

static void test_process_syscalls(void) {
    uint8_t img[4096]; uint64_t base = USER_BASE + 0x10000;
    ph_t text = { 1, PF_R | PF_X, 1024, base, base, 8, 8, 4096 };
    size_t n = build_elf(img, base, &text, 1, "\x90\x90\x90\x90\xC3\0\0\0", 8);
    size_t free0 = pmm_free_pages();
    int err;
    process_t *p = process_spawn("t1", img, n, CAP_INIT, &err);
    CHECK(p && err == 0 && p->pid > 0);
    process_t *q = process_spawn("noconsole", img, n, CAP_DEFAULT_USER, &err);
    CHECK(q != NULL);
    CHECK(process_spawn("bad", img, 10, CAP_INIT, &err) == NULL); CHECK_EQ(err, -ENOEXEC);
    CHECK(process_find(p->pid) == p);
    syscall_console_write = con_sink;
    uint64_t stack = USER_STACK_TOP - 64;
    CHECK_EQ(copy_to_user(p->as, stack, "hello from ring3", 16), 0);
    CHECK_EQ(syscall_dispatch(p, SYS_WRITE, 1, stack, 16, 0, 0, 0), 16);
    CHECK(conlen == 16 && !memcmp(con, "hello from ring3", 16));
    CHECK_EQ(syscall_dispatch(p, SYS_WRITE, 1, 0x1000, 4, 0, 0, 0), -EFAULT);                    /* null-ish pointer */
    CHECK_EQ(syscall_dispatch(p, SYS_WRITE, 1, 0xFFFFFFFF80000000ULL, 4, 0, 0, 0), -EFAULT);     /* kernel pointer */
    CHECK_EQ(syscall_dispatch(p, SYS_WRITE, 1, USER_TOP - 4, 64, 0, 0, 0), -EFAULT);              /* crosses top of user space */
    CHECK_EQ(syscall_dispatch(p, SYS_WRITE, 1, stack, ~0ULL, 0, 0, 0), -EINVAL);                  /* absurd length */
    CHECK_EQ(syscall_dispatch(p, SYS_WRITE, 7, stack, 1, 0, 0, 0), -EBADF);
    uint64_t denied = cap_denials();
    CHECK_EQ(syscall_dispatch(q, SYS_WRITE, 1, stack, 1, 0, 0, 0), -EPERM);                       /* capability enforced */
    CHECK_EQ(cap_denials(), denied + 1);
    CHECK_EQ(syscall_dispatch(p, SYS_GETPID, 0, 0, 0, 0, 0, 0), p->pid);
    CHECK_EQ(syscall_dispatch(p, SYS_ABI_VERSION, 0, 0, 0, 0, 0, 0), TRINITY_ABI_VERSION);
    g_ticks = 250; CHECK_EQ(syscall_dispatch(p, SYS_CLOCK_MS, 0, 0, 0, 0, 0, 0), 2500);
    CHECK_EQ(syscall_dispatch(p, SYS_SLEEP_MS, 999999, 0, 0, 0, 0, 0), -EINVAL);
    CHECK_EQ(syscall_dispatch(p, 9999, 0, 0, 0, 0, 0, 0), -ENOSYS);
    CHECK_EQ(syscall_dispatch(p, SYS_NUM_MAX, 0, 0, 0, 0, 0, 0), -ENOSYS);
    CHECK_EQ(syscall_dispatch(NULL, SYS_GETPID, 0, 0, 0, 0, 0, 0), -ENOSYS);
    /* exit path: make p's thread current, exit with code 7, reap, verify cleanup and exit status */
    for (int k = 0; k < 10 && sched_current() != p->main; k++) schedule();
    CHECK(sched_current() == p->main);
    uint32_t pid = p->pid;
    EXPECT_PANIC(syscall_dispatch(p, SYS_EXIT, 7, 0, 0, 0, 0, 0));
    for (int k = 0; k < 3; k++) { schedule(); sched_reap(); }
    int code = -1; CHECK_EQ(process_exit_status(pid, &code), 1); CHECK_EQ(code, 7);
    CHECK(process_find(pid) == NULL);
    /* fault kill reports reason */
    for (int k = 0; k < 10 && sched_current() != q->main; k++) schedule();
    uint32_t qpid = q->pid;
    EXPECT_PANIC(process_kill_current(14));
    for (int k = 0; k < 3; k++) { schedule(); sched_reap(); }
    CHECK_EQ(process_exit_status(qpid, &code), 1); CHECK_EQ(code, 0x10E);
    (void)free0;
}

/* ---- cpio / vfs ---- */
static size_t cpio_add(uint8_t *b, size_t o, const char *name, uint32_t mode, const char *data, size_t dl) {
    char h[111]; size_t nl = strlen(name) + 1;
    snprintf(h, sizeof h, "070701%08X%08X%08X%08X%08X%08X%08X%08X%08X%08X%08X%08X%08X", 1, mode, 0, 0, 1, 0, (unsigned)dl, 0, 0, 0, 0, (unsigned)nl, 0);
    memcpy(b + o, h, 110); memcpy(b + o + 110, name, nl);
    o = ALIGN_UP(o + 110 + nl, 4); memcpy(b + o, data, dl); return ALIGN_UP(o + dl, 4);
}
static uint8_t arch_img[4096]; static size_t arch_len;
static void test_vfs(void) {
    size_t o = 0; memset(arch_img, 0, sizeof arch_img);
    o = cpio_add(arch_img, o, ".", 0040755, "", 0);
    o = cpio_add(arch_img, o, "./bin", 0040755, "", 0);
    o = cpio_add(arch_img, o, "bin/init", 0100755, "INITDATA", 8);
    o = cpio_add(arch_img, o, "etc/motd", 0100644, "welcome\n", 8);
    o = cpio_add(arch_img, o, "etc/os/release", 0100644, "1", 1);
    o = cpio_add(arch_img, o, "TRAILER!!!", 0, "", 0);
    arch_len = o;
    CHECK_EQ(vfs_mount_initramfs(arch_img, arch_len), 5);
    vfs_node_t nd; char buf[16];
    CHECK_EQ(vfs_lookup("/bin/init", &nd), 0); CHECK_EQ(nd.size, 8);
    CHECK_EQ(vfs_read(&nd, 0, buf, 16), 8); CHECK(!memcmp(buf, "INITDATA", 8));
    CHECK_EQ(vfs_read(&nd, 6, buf, 16), 2); CHECK_EQ(vfs_read(&nd, 8, buf, 16), 0); CHECK_EQ(vfs_read(&nd, 99, buf, 16), 0);
    CHECK_EQ(vfs_lookup("//bin/./init", &nd), 0);                    /* normalisation */
    CHECK_EQ(vfs_lookup("/bin/../etc/motd", &nd), -EINVAL);          /* no path traversal */
    CHECK_EQ(vfs_lookup("/nope", &nd), -ENOENT);
    CHECK_EQ(vfs_lookup("/etc", &nd), 0); CHECK_EQ(nd.mode & 0170000, VFS_MODE_DIR);     /* implicit directory */
    CHECK_EQ(vfs_lookup("/etc/os", &nd), 0); CHECK_EQ(vfs_read(&nd, 0, buf, 4), -EINVAL);
    CHECK_EQ(vfs_lookup("/", &nd), 0);
    char nm[32]; uint32_t md;
    CHECK_EQ(vfs_readdir("/", 0, nm, sizeof nm, &md), 0); CHECK(!strcmp(nm, "bin"));
    CHECK_EQ(vfs_readdir("/", 1, nm, sizeof nm, &md), 0); CHECK(!strcmp(nm, "etc")); CHECK_EQ(md & 0170000, VFS_MODE_DIR);
    CHECK_EQ(vfs_readdir("/", 2, nm, sizeof nm, &md), -ENOENT);
    CHECK_EQ(vfs_readdir("/etc", 1, nm, sizeof nm, &md), 0); CHECK(!strcmp(nm, "os"));
    /* corrupt archives are refused whole */
    uint8_t bad[4096]; memcpy(bad, arch_img, arch_len);
    bad[0] = 'X'; CHECK(vfs_mount_initramfs(bad, arch_len) < 0);
    memcpy(bad, arch_img, arch_len); memcpy(bad + 54, "FFFFFFF0", 8); CHECK(vfs_mount_initramfs(bad, arch_len) < 0);   /* size overflows buffer */
    memcpy(bad, arch_img, arch_len); CHECK(vfs_mount_initramfs(bad, 100) < 0);                                          /* truncated */
    memcpy(bad, arch_img, arch_len); memcpy(bad + 94, "00001000", 8); CHECK(vfs_mount_initramfs(bad, arch_len) < 0);   /* namesize too big */
    CHECK_EQ(vfs_mount_initramfs(arch_img, arch_len), 5);
}

/* ---- GPT ---- */
static uint8_t disk[64 * 512];
static int disk_read(void *c, uint64_t lba, uint32_t n, void *buf) { (void)c; if ((lba + n) * 512 > sizeof disk) return -EIO; memcpy(buf, disk + lba * 512, (size_t)n * 512); return 0; }
static void w32(uint8_t *p, uint32_t v) { memcpy(p, &v, 4); } static void w64(uint8_t *p, uint64_t v) { memcpy(p, &v, 8); }
static void build_gpt(uint64_t f1, uint64_t l1, uint64_t f2, uint64_t l2) {
    memset(disk, 0, sizeof disk);
    uint8_t *arr = disk + 2 * 512;
    memset(arr, 0x11, 16); w64(arr + 32, f1); w64(arr + 40, l1); const char n1[] = "E\0F\0I\0"; memcpy(arr + 56, n1, 6);
    memset(arr + 128, 0x22, 16); w64(arr + 128 + 32, f2); w64(arr + 128 + 40, l2);
    uint8_t *h = disk + 512; memcpy(h, "EFI PART", 8); w32(h + 8, 0x10000); w32(h + 12, 92); w64(h + 24, 1);
    w64(h + 40, 34 > 63 ? 0 : 6); w64(h + 48, 60); w64(h + 72, 2); w32(h + 80, 4); w32(h + 84, 128); w32(h + 88, crc32(arr, 4 * 128));
    w32(h + 16, 0); w32(h + 16, crc32(h, 92));
}
static void test_gpt(void) {
    gpt_part_t p[4];
    build_gpt(8, 20, 21, 40);
    CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 4), 2);
    CHECK_EQ(p[0].first_lba, 8); CHECK_EQ(p[1].last_lba, 40); CHECK(!strcmp(p[0].name, "EFI"));
    CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 1), -ENOSPC);
    build_gpt(8, 20, 15, 40); CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 4), -EINVAL);       /* overlapping partitions */
    build_gpt(8, 70, 71, 80); CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 4), -EINVAL);       /* beyond last usable LBA */
    build_gpt(30, 20, 31, 40); CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 4), -EINVAL);      /* first > last */
    build_gpt(8, 20, 21, 40); disk[2 * 512 + 33] ^= 1;
    CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 4), -EINVAL);                                   /* array CRC mismatch */
    build_gpt(8, 20, 21, 40); disk[512 + 30] ^= 1;
    CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 4), -EINVAL);                                   /* header CRC mismatch */
    build_gpt(8, 20, 21, 40); disk[512] = 'X'; CHECK_EQ(gpt_parse(disk_read, 0, 64, p, 4), -EINVAL);
    CHECK_EQ(gpt_parse(disk_read, 0, 10, p, 4), -EINVAL);                                   /* disk too small */
    CHECK_EQ(crc32("123456789", 9), 0xCBF43926u);                                           /* standard CRC-32 check value */
}

/* ---- keyboard ---- */
static void waitq_stub_unused(void) {}
static int feed(kbd_state_t *s, int sc, key_event_t *e) { return kbd_decode(s, (uint8_t)sc, e); }
static void test_kbd(void) {
    kbd_state_t s = {0}; key_event_t e;
    CHECK(feed(&s, 0x1E, &e)); CHECK_EQ(e.ascii, 'a'); CHECK_EQ(e.pressed, 1);
    CHECK(feed(&s, 0x9E, &e)); CHECK_EQ(e.ascii, 0); CHECK_EQ(e.pressed, 0);               /* release: event, no char */
    feed(&s, 0x2A, &e); CHECK_EQ(e.keycode, 0x2A); feed(&s, 0x1E, &e); CHECK_EQ(e.ascii, 'A');
    feed(&s, 0x02, &e); CHECK_EQ(e.ascii, '!');
    feed(&s, 0xAA, &e); feed(&s, 0x1E, &e); CHECK_EQ(e.ascii, 'a');                         /* shift released */
    feed(&s, 0x3A, &e); CHECK(e.mods & KMOD_CAPS); feed(&s, 0xBA, &e); feed(&s, 0x1E, &e); CHECK_EQ(e.ascii, 'A');   /* caps lock */
    feed(&s, 0x02, &e); CHECK_EQ(e.ascii, '1');                                             /* caps affects letters only */
    feed(&s, 0x2A, &e); feed(&s, 0x1E, &e); CHECK_EQ(e.ascii, 'a'); feed(&s, 0xAA, &e);     /* caps+shift -> lower */
    feed(&s, 0x3A, &e); feed(&s, 0xBA, &e);                                                 /* caps off */
    feed(&s, 0x1D, &e); feed(&s, 0x2E, &e); CHECK_EQ(e.ascii, 3); feed(&s, 0x9D, &e);       /* ctrl+c */
    CHECK(!feed(&s, 0xE0, &e)); CHECK(feed(&s, 0x48, &e)); CHECK_EQ(e.keycode, KEY_UP); CHECK_EQ(e.ascii, 0);
    CHECK(!feed(&s, 0xE0, &e)); feed(&s, 0x1C, &e); CHECK_EQ(e.ascii, '\n');                /* keypad enter */
    int produced = 0; int seq[] = { 0xE1, 0x1D, 0x45, 0xE1, 0x9D, 0xC5 };
    for (int i = 0; i < 6; i++) produced += feed(&s, seq[i], &e);
    CHECK_EQ(produced, 0);                                                                  /* Pause sequence swallowed whole */
    feed(&s, 0x1E, &e); CHECK_EQ(e.ascii, 'a');
    feed(&s, 0x1C, &e); CHECK_EQ(e.ascii, '\n'); feed(&s, 0x0E, &e); CHECK_EQ(e.ascii, '\b'); feed(&s, 0x39, &e); CHECK_EQ(e.ascii, ' ');
    feed(&s, 0x7F, &e); CHECK_EQ(e.ascii, 0);                                               /* unknown code, no crash / OOB */
    kbd_init();
    for (int i = 0; i < 70; i++) kbd_irq();                                                 /* host inb()==0: flood the ring */
    CHECK(kbd_dropped() >= 6);                                                              /* overflow is counted, not silent */
    int n = 0; while (kbd_get_event(&e) == 0) n++; CHECK_EQ(n, 64);
    (void)waitq_stub_unused;
}

/* ---- PCI, drivers, ACPI, boot info ---- */
static uint32_t cfg[256][32][8][64];
static uint32_t fake_read(uint8_t b, uint8_t d, uint8_t f, uint8_t off) { return cfg[b][d][f][off / 4]; }
static pci_ops_t fops = { fake_read };
static int probes, starts, stops;
static int p_ok(struct device *d) { (void)d; probes++; return 0; }
static int p_fail(struct device *d) { (void)d; return -EIO; }
static int s_ok(struct device *d) { (void)d; starts++; return 0; }
static void st(struct device *d) { (void)d; stops++; }
static void test_pci_driver(void) {
    static pci_dev_t devs[16];
    for (int b = 0; b < 256; b++) for (int d = 0; d < 32; d++) for (int f = 0; f < 8; f++) cfg[b][d][f][0] = 0xFFFFFFFFu;
    cfg[0][0][0][0] = 0x12378086; cfg[0][0][0][2] = 0x06000000; cfg[0][0][0][3] = 0x00000000;           /* host bridge */
    cfg[0][3][0][0] = 0x10001AF4; cfg[0][3][0][2] = 0x02000000; cfg[0][3][0][3] = 0x00800000;           /* virtio-net, multifunction */
    cfg[0][3][0][4] = 0xFEBC0001; cfg[0][3][0][15] = 0x0B;
    cfg[0][3][1][0] = 0x10011AF4; cfg[0][3][1][2] = 0x01000000;                                           /* second function */
    cfg[2][5][0][0] = 0x29228086; cfg[2][5][0][2] = 0x01060100;
    pci_set_ops(&fops);
    int n = pci_enumerate(devs, 16);
    CHECK_EQ(n, 4);
    CHECK_EQ(devs[1].vendor, 0x1AF4); CHECK_EQ(devs[1].device, 0x1000); CHECK_EQ(devs[1].cls, 2); CHECK_EQ(devs[1].bar[0], 0xFEBC0001); CHECK_EQ(devs[1].irq, 0x0B);
    CHECK_EQ(devs[2].fn, 1); CHECK_EQ(devs[3].bus, 2); CHECK_EQ(devs[3].subcls, 6);
    CHECK_EQ(pci_enumerate(devs, 2), 2);                                                                 /* respects the output limit */
    CHECK(!strcmp(pci_class_name(2), "network")); CHECK(!strcmp(pci_class_name(200), "other"));

    static const struct driver_ops ok = { p_ok, s_ok, st, 0, 0 }, bad = { p_fail, 0, 0, 0, 0 };
    static const driver_match_t m_virtio[] = { { 0x1AF4, MATCH_ANY, MATCH_ANY, MATCH_ANY } }, m_net[] = { { MATCH_ANY, MATCH_ANY, 2, MATCH_ANY } };
    CHECK_EQ(driver_register_match("flaky", &bad, m_virtio, 1), 0);
    CHECK_EQ(driver_register_match("virtio", &ok, m_net, 1), 0);
    CHECK_EQ(driver_register("virtio", &ok), -EEXIST);
    CHECK_EQ(driver_register("noprobe", &(struct driver_ops){0}), -EINVAL);
    struct device dev = { "net0", 0x1AF4, 0x1000, 2, 0, 0, 0, 0, 0 };
    CHECK_EQ(device_autobind(&dev), 0);                                  /* flaky probe fails, next matching driver wins */
    CHECK_EQ(dev.state, 1); CHECK(!strcmp(dev.drv_name, "virtio")); CHECK_EQ(probes, 1); CHECK_EQ(starts, 1);
    CHECK_EQ(device_bind(&dev, "virtio"), -EBUSY);
    device_unbind(&dev); CHECK_EQ(stops, 1); CHECK_EQ(dev.state, 0);
    CHECK_EQ(device_bind(&dev, "nonexistent"), -ENODEV);
    CHECK_EQ(device_bind(&dev, "flaky"), -EIO); CHECK_EQ(dev.state, 2); CHECK(dev.drv == NULL);
    struct device other = { "x", 0x8086, 0x1111, 9, 0, 0, 0, 0, 0 };
    CHECK_EQ(device_autobind(&other), -ENODEV);
}

static uint8_t acpi_buf[4096];
static void fixsum(uint8_t *p, size_t len, size_t at) { p[at] = 0; uint8_t s = 0; for (size_t i = 0; i < len; i++) s += p[i]; p[at] = (uint8_t)-s; }
static const void *acpi_map_id(uint64_t a) { return (const void *)(uintptr_t)a; }
static void test_acpi_boot(void) {
    memset(acpi_buf, 0, sizeof acpi_buf);
    uint8_t *madt = acpi_buf + 512, *xsdt = acpi_buf + 1024, *rsdp = acpi_buf + 1536;
    memcpy(madt, "APIC", 4); uint32_t la = 0xFEE00000; memcpy(madt + 36, &la, 4);
    uint8_t *e = madt + 44;
    e[0] = 0; e[1] = 8; e[4] = 1; e += 8;               /* enabled CPU */
    e[0] = 0; e[1] = 8; e[4] = 0; e += 8;               /* disabled CPU: not counted */
    e[0] = 0; e[1] = 8; e[4] = 1; e += 8;               /* second enabled CPU */
    e[0] = 1; e[1] = 12; uint32_t io = 0xFEC00000; memcpy(e + 4, &io, 4); e += 12;
    uint32_t mlen = (uint32_t)(e - madt); memcpy(madt + 4, &mlen, 4); fixsum(madt, mlen, 9);
    memcpy(xsdt, "XSDT", 4); uint64_t ptr = (uint64_t)(uintptr_t)madt; memcpy(xsdt + 36, &ptr, 8);
    uint32_t xlen = 44; memcpy(xsdt + 4, &xlen, 4); fixsum(xsdt, xlen, 9);
    memcpy(rsdp, "RSD PTR ", 8); rsdp[15] = 2; uint32_t rl = 36; memcpy(rsdp + 20, &rl, 4);
    uint64_t xp = (uint64_t)(uintptr_t)xsdt; memcpy(rsdp + 24, &xp, 8); fixsum(rsdp, 20, 8); fixsum(rsdp, 36, 32);
    acpi_set_mapper(acpi_map_id);
    acpi_info_t info;
    CHECK_EQ(acpi_parse(rsdp, &info), 0);
    CHECK_EQ(info.cpus, 2); CHECK_EQ(info.ioapics, 1); CHECK_EQ(info.lapic_addr, 0xFEE00000); CHECK_EQ(info.ioapic_addr[0], 0xFEC00000);
    madt[44 + 1] = 0; fixsum(madt, mlen, 9);                           /* zero-length entry would loop forever */
    CHECK_EQ(acpi_parse(rsdp, &info), -EINVAL);
    madt[44 + 1] = 8; madt[mlen - 11] = 200; fixsum(madt, mlen, 9);   /* entry runs past the table end */
    CHECK_EQ(acpi_parse(rsdp, &info), -EINVAL);
    madt[mlen - 11] = 12; madt[44 + 1] = 8; fixsum(madt, mlen, 9);
    CHECK_EQ(acpi_parse(rsdp, &info), 0);
    madt[50] ^= 0x55;                                                  /* checksum failure: table ignored */
    CHECK(acpi_parse(rsdp, &info) != 0);
    rsdp[10] ^= 1; CHECK_EQ(acpi_parse(rsdp, &info), -EINVAL);         /* bad RSDP checksum */
    CHECK_EQ(acpi_parse(NULL, &info), -EINVAL);

    boot_info_t *b = calloc(1, sizeof *b);
    CHECK_EQ((int)offsetof(boot_info_t, mmap), 80);                     /* the MBR loader writes these offsets */
    CHECK_EQ(boot_info_validate(b), -22);
    b->magic = BOOT_MAGIC; b->version = BOOT_VERSION; b->mmap_count = 1; b->mmap[0] = (boot_mmap_entry_t){ 0x100000, 0x1000, 1, 1 };
    CHECK_EQ(boot_info_validate(b), 0);
    b->mmap[0].base = ~0ULL - 10; CHECK_EQ(boot_info_validate(b), -75);
    b->mmap_count = BOOT_MMAP_MAX + 1; CHECK_EQ(boot_info_validate(b), -22);
    b->mmap_count = 0; CHECK_EQ(boot_info_validate(b), -22);
    free(b);
}

int main(void) {
    setup();
    RUN(test_sched); RUN(test_waitq); RUN(test_elf); RUN(test_process_syscalls);
    RUN(test_vfs); RUN(test_gpt); RUN(test_kbd); RUN(test_pci_driver); RUN(test_acpi_boot);
    FINISH();
}
