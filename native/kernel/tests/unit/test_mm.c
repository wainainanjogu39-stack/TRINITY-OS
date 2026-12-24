/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#define TRINITY_HOST_TEST 1
#include "testlib.h"
#include "../../include/pmm.h"
#include "../../include/vmm.h"
#include "../../include/heap.h"
#include "../../include/ring.h"
#include "../../include/kstring.h"
#include <string.h>

static void setup(size_t mb) {
    free(arena);
    arena_size = mb * MiB;
    arena = aligned_alloc(4096, arena_size); memset(arena, 0xAB, arena_size);   /* dirty: PMM_ZERO must clean */
    vmm_set_p2v(arena_p2v);
    boot_mmap_entry_t map[] = {
        { 0, 0x9F000, MEM_USABLE, 1 }, { 0x9F000, 0x61000, MEM_RESERVED, 1 },
        { ARENA_BASE + 5, arena_size - 10, MEM_USABLE, 1 },                      /* unaligned edges shrink inward */
        { 0xFFFFFFFFFFFFF000ULL, 0x2000, MEM_USABLE, 1 },                        /* overflowing entry ignored */
    };
    pmm_range_t rs[] = { { ARENA_BASE + 0x10000, 3 * PAGE_SIZE + 1 } };         /* reserved range rounds outward */
    CHECK_EQ(pmm_init(map, 4, rs, 1), 0);
}

static void test_pmm(void) {
    setup(8);
    size_t total = pmm_total_pages();
    CHECK(total > 0 && total <= 8 * 256);
    CHECK_EQ(total, 8 * 256 - 1 - 1 - 4);                       /* unaligned head+tail page lost, 4 reserved pages */
    CHECK(!pmm_is_free(0)); CHECK(!pmm_is_free(0x9000));        /* first MiB never allocatable */
    CHECK(!pmm_is_free(ARENA_BASE + 0x10000)); CHECK(!pmm_is_free(ARENA_BASE + 0x13000));
    CHECK(pmm_is_free(ARENA_BASE + 0x14000));
    paddr_t a = pmm_alloc_page(PMM_ZERO), b = pmm_alloc_page(0);
    CHECK(a >= ARENA_BASE && b >= ARENA_BASE && a != b);
    CHECK(IS_ALIGNED(a, PAGE_SIZE));
    int zero = 1; for (int i = 0; i < 4096; i++) if (arena[a - ARENA_BASE + i]) zero = 0;
    CHECK(zero);
    CHECK_EQ(pmm_free_pages(), total - 2);
    CHECK_EQ(pmm_free_page(a), 0);
    CHECK_EQ(pmm_free_page(a), -EBUSY);                         /* double free detected, state unchanged */
    CHECK_EQ(pmm_free_pages(), total - 1);
    CHECK_EQ(pmm_free_page(a + 1), -EINVAL);                    /* unaligned */
    CHECK_EQ(pmm_free_page(0), -EINVAL);
    CHECK_EQ(pmm_free_page(ARENA_BASE + 0x10000), -EINVAL);     /* reserved memory must not enter the pool */
    CHECK_EQ(pmm_free_page(8ULL << 30), -EINVAL);               /* out of range */
    paddr_t run = pmm_alloc_contig(16, 0);
    CHECK(run != 0);
    for (int i = 0; i < 16; i++) CHECK(!pmm_is_free(run + i * PAGE_SIZE));
    CHECK_EQ(pmm_free_contig(run, 16), 0);
    CHECK_EQ(pmm_free_pages(), total - 1);
    CHECK_EQ(pmm_alloc_contig(total + 1, 0), 0);                /* impossible request */
    /* exhaustion: allocate everything, then nothing is left and frees restore the count */
    size_t n = 0; paddr_t *all = malloc(sizeof(paddr_t) * total);
    while ((all[n] = pmm_alloc_page(0))) n++;
    CHECK_EQ(pmm_free_pages(), 0); CHECK_EQ(n, total - 1 + 0 > 0 ? pmm_total_pages() - 1 : 0);
    for (size_t i = 0; i < n; i++) pmm_free_page(all[i]);
    CHECK_EQ(pmm_free_pages(), total - 1);                      /* 'b' still held */
    free(all);
}

static const kernel_layout_t LAYOUT = { 0x10000, 0x20000, 0x20000, 0x28000, 0x28000, 0x50000, 0xC0000000ULL, 4ULL * GiB };

static void test_heap(void) {
    static uint8_t mem[256 * 1024];
    CHECK_EQ(heap_init(mem + 3, sizeof mem - 3), 0);
    void *a = kmalloc(100), *b = kmalloc(200), *c = kzalloc(64);
    CHECK(a && b && c && ((uintptr_t)a & 15) == 0 && ((uintptr_t)b & 15) == 0);
    CHECK(a != b && c != b);
    for (int i = 0; i < 64; i++) CHECK(((uint8_t *)c)[i] == 0);
    CHECK_EQ(heap_check(), 0);
    CHECK_EQ(kfree_checked(b), 0);
    CHECK_EQ(kfree_checked(b), -EINVAL);                        /* double free */
    CHECK_EQ(kfree_checked((uint8_t *)a + 16), -EINVAL);        /* interior pointer */
    memset(a, 0x41, 108);                                       /* overflow by a few bytes -> redzone smashed */
    CHECK_EQ(kfree_checked(a), -EFAULT);
    EXPECT_PANIC(kfree(a));
    CHECK(heap_check() != 0);                                   /* corruption is detected by the walker */
    memset(a, 0, 100); /* repair redzone area for the remaining checks */
    heap_init(mem, sizeof mem);
    CHECK_EQ(heap_free_bytes() > 250000, 1);
    void *p[100];
    for (int i = 0; i < 100; i++) p[i] = kmalloc(1 + i * 7);
    for (int i = 0; i < 100; i += 2) CHECK_EQ(kfree_checked(p[i]), 0);
    for (int i = 1; i < 100; i += 2) CHECK_EQ(kfree_checked(p[i]), 0);
    CHECK_EQ(heap_check(), 0);
    CHECK_EQ(heap_used_bytes(), 0);
    CHECK(heap_free_bytes() > 250000);                              /* fully coalesced back to one block */
    CHECK(kmalloc(0) == NULL); CHECK(kmalloc(1u << 30) == NULL);
}

static void test_vmm(void) {
    setup(16);
    heap_init(malloc(256 * 1024), 256 * 1024);
    CHECK_EQ(vmm_init(&LAYOUT), 0);
    address_space_t *k = vmm_kernel_space();
    paddr_t pa; unsigned pf;
    CHECK_EQ(vmm_translate(k, 0x0, &pa, &pf), -ENOENT);          /* NULL page is unmapped */
    CHECK_EQ(vmm_translate(k, 0x10123, &pa, &pf), 0);
    CHECK_EQ(pa, 0x10123); CHECK(pf & VM_EXEC); CHECK(!(pf & VM_WRITE));     /* text: R-X */
    CHECK_EQ(vmm_translate(k, 0x21000, &pa, &pf), 0); CHECK(!(pf & VM_EXEC) && !(pf & VM_WRITE));   /* rodata: R-- */
    CHECK_EQ(vmm_translate(k, 0x30000, &pa, &pf), 0); CHECK((pf & VM_WRITE) && !(pf & VM_EXEC));    /* data: RW- */
    CHECK_EQ(vmm_translate(k, 0xB8000, &pa, &pf), 0); CHECK(pf & VM_UNCACHED);                      /* VGA UC */
    CHECK_EQ(vmm_translate(k, 0x40000000 + 0x1234, &pa, &pf), 0); CHECK_EQ(pa, 0x40001234);        /* 2 MiB page */
    CHECK(!(pf & VM_EXEC) && (pf & VM_WRITE) && !(pf & VM_UNCACHED));
    CHECK_EQ(vmm_translate(k, 0xFEE00000, &pa, &pf), 0); CHECK(pf & VM_UNCACHED);                  /* MMIO window */
    CHECK_EQ(vmm_translate(k, 0x123456789000ULL, &pa, &pf), -ENOENT);
    CHECK_EQ(vmm_translate(k, 0x0000800000000000ULL, &pa, &pf), -EINVAL);                         /* non-canonical */

    size_t before = pmm_free_pages();
    address_space_t *u = vmm_create_user_space();
    CHECK(u && u->is_user);
    uintptr_t base = USER_BASE + 0x400000;
    CHECK_EQ(vmm_map_alloc(u, base, 3 * PAGE_SIZE, VM_READ | VM_WRITE | VM_USER), 0);
    CHECK_EQ(vmm_map_alloc(u, base, PAGE_SIZE, VM_READ | VM_USER), -EEXIST);                      /* no silent remap */
    CHECK_EQ(vmm_map_alloc(u, base + 0x10000, PAGE_SIZE, VM_WRITE | VM_EXEC | VM_USER), -EACCES); /* W^X */
    CHECK_EQ(vmm_map_alloc(u, 0x1000, PAGE_SIZE, VM_READ | VM_USER), -EACCES);                    /* user perm below USER_BASE */
    CHECK_EQ(vmm_map_alloc(u, base + 1, PAGE_SIZE, VM_READ | VM_USER), -EINVAL);                  /* unaligned */
    CHECK_EQ(vmm_map_alloc(u, USER_TOP - PAGE_SIZE, 2 * PAGE_SIZE, VM_READ | VM_USER), -EACCES);  /* beyond USER_TOP */
    CHECK_EQ(vmm_map_alloc(u, ~0ULL - 0xFFF, 2 * PAGE_SIZE, VM_READ | VM_USER), -EOVERFLOW);
    CHECK_EQ(vmm_map_alloc(u, base + 0x20000, PAGE_SIZE, VM_READ), -EACCES);                      /* kernel mapping in user AS */
    char msg[] = "hello user";
    CHECK_EQ(copy_to_user(u, base + PAGE_SIZE - 4, msg, sizeof msg), 0);                          /* crosses a page boundary */
    char back[32] = {0};
    CHECK_EQ(copy_from_user(u, back, base + PAGE_SIZE - 4, sizeof msg), 0);
    CHECK(strcmp(back, "hello user") == 0);
    CHECK_EQ(copy_from_user(u, back, base + 3 * PAGE_SIZE - 2, 4), -EFAULT);                      /* runs off the mapping */
    CHECK_EQ(copy_from_user(u, back, 0xFFFF800000001000ULL, 4), -EFAULT);                         /* kernel pointer from user */
    CHECK_EQ(copy_from_user(u, back, 0x10000, 4), -EFAULT);                                        /* kernel identity range */
    CHECK_EQ(copy_from_user(u, back, ~0ULL - 1, 8), -EFAULT);                                      /* wraparound */
    CHECK_EQ(copy_from_user(u, back, base, 0), 0);
    CHECK_EQ(vmm_protect(u, base, PAGE_SIZE, VM_READ | VM_USER), 0);                              /* drop write */
    CHECK_EQ(copy_to_user(u, base, "x", 1), -EFAULT);
    CHECK_EQ(vmm_protect(u, base, 4 * PAGE_SIZE, VM_READ | VM_USER), -ENOENT);                    /* hole: nothing changes */
    CHECK_EQ(copy_from_user(u, back, base, 1), 0);
    CHECK_EQ(vmm_protect(u, base, PAGE_SIZE, VM_READ | VM_WRITE | VM_EXEC | VM_USER), -EACCES);
    char path[8] = "ab"; CHECK_EQ(copy_to_user(u, base + PAGE_SIZE, path, 3), 0);
    CHECK_EQ(copy_str_from_user(u, back, base + PAGE_SIZE, 16), 3);
    CHECK_EQ(copy_str_from_user(u, back, base + PAGE_SIZE + 7, 2), 1);                            /* empty string */
    CHECK_EQ(copy_str_from_user(u, back, base + PAGE_SIZE + 3, 2), -ERANGE);                      /* no NUL within max */
    CHECK_EQ(vmm_unmap(u, base, PAGE_SIZE), 0);
    CHECK_EQ(vmm_translate(u, base, &pa, &pf), -ENOENT);
    CHECK_EQ(vmm_unmap(u, base, PAGE_SIZE), 0);                                                    /* idempotent */
    vmm_destroy_space(u);
    CHECK_EQ(pmm_free_pages(), before);                                                           /* nothing leaked */

    /* kernel stack region: guard page left unmapped */
    uintptr_t ks = KSTACK_BASE + 0x10000;
    CHECK_EQ(vmm_map_alloc(k, ks + PAGE_SIZE, 4 * PAGE_SIZE, VM_READ | VM_WRITE), 0);
    CHECK_EQ(vmm_translate(k, ks, &pa, &pf), -ENOENT);
    CHECK_EQ(vmm_translate(k, ks + PAGE_SIZE, &pa, &pf), 0);
    /* user space shares kernel stack region through the shared PML4 entry */
    address_space_t *u2 = vmm_create_user_space();
    CHECK_EQ(vmm_translate(u2, ks + PAGE_SIZE, &pa, &pf), 0);
    CHECK(!(pf & VM_USER));
    vmm_destroy_space(u2);
    CHECK_EQ(vmm_unmap(k, ks + PAGE_SIZE, 4 * PAGE_SIZE), 0);
    /* out-of-memory during map rolls back completely */
    address_space_t *u3 = vmm_create_user_space();
    size_t free_now = pmm_free_pages();
    paddr_t *hog = malloc(sizeof(paddr_t) * free_now); size_t nh = 0;
    while (pmm_free_pages() > 3) hog[nh++] = pmm_alloc_page(0);
    CHECK_EQ(vmm_map_alloc(u3, base, 64 * PAGE_SIZE, VM_READ | VM_USER), -ENOMEM);
    CHECK_EQ(vmm_translate(u3, base, &pa, &pf), -ENOENT);
    for (size_t i = 0; i < nh; i++) pmm_free_page(hog[i]);
    free(hog);
    vmm_destroy_space(u3);
}

static void test_ring_printf(void) {
    ring_t r; uint32_t store[4], v;
    CHECK_EQ(ring_init(&r, store, 4, 4), 0);
    CHECK_EQ(ring_init(&r, store, 4, 3), -22);                  /* capacity must be a power of two */
    for (uint32_t i = 0; i < 4; i++) CHECK_EQ(ring_push(&r, &i), 0);
    v = 99; CHECK_EQ(ring_push(&r, &v), -1); CHECK_EQ((int)r.dropped, 1);     /* overflow counted, not silent */
    CHECK_EQ(ring_pop(&r, &v), 0); CHECK_EQ(v, 0);
    ring_push_overwrite(&r, &(uint32_t){7}); ring_push_overwrite(&r, &(uint32_t){8});
    CHECK_EQ(ring_pop(&r, &v), 0); CHECK_EQ(v, 2);              /* oldest (0,1) were discarded */
    r.head = 0xFFFFFFFE; r.tail = 0xFFFFFFFE;                   /* free-running counters wrap safely */
    for (uint32_t i = 0; i < 4; i++) ring_push(&r, &i);
    CHECK_EQ((int)ring_count(&r), 4); ring_pop(&r, &v); CHECK_EQ(v, 0);

    char b[96];
    ksnprintf(b, sizeof b, "%d|%5d|%-5d|%05d|%u|%x|%08X|%s|%c|%%", -42, 42, 42, 42, 4000000000u, 255, 0xBEEF, "hi", 'z');
    CHECK(strcmp(b, "-42|   42|42   |00042|4000000000|ff|0000BEEF|hi|z|%") == 0);
    ksnprintf(b, sizeof b, "%lx %lu %ld %p", 0x1122334455667788UL, 18446744073709551615UL, -9000000000L, (void *)0x1000);
    CHECK(strcmp(b, "1122334455667788 18446744073709551615 -9000000000 0x0000000000001000") == 0);
    int n = ksnprintf(b, 8, "%s", "truncated-string");
    CHECK_EQ(n, 16); CHECK(strcmp(b, "truncat") == 0);          /* truncates safely, reports needed length */
    { const char *np = NULL; ksnprintf(b, sizeof b, "%s", np); } CHECK(strcmp(b, "(null)") == 0);
    log_ring_reset(); log_set_level(LOG_DEBUG);
    for (int i = 0; i < 400; i++) klog(LOG_INFO, "line number %d of the log ring overflow test", i);
    static char out[20000]; size_t got = log_ring_read(out, sizeof out);
    CHECK(got > 0 && got < 16385); CHECK(log_ring_dropped() > 0);
    CHECK(strstr(out, "line number 399 ") != NULL); CHECK(strstr(out, "line number 0 ") == NULL);   /* newest kept */
}

int main(void) { RUN(test_pmm); RUN(test_heap); RUN(test_vmm); RUN(test_ring_printf); FINISH(); }
