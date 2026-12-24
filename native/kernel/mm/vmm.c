/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/vmm.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"
#include "../include/arch.h"
#include "../include/log.h"
#include "../include/heap.h"

#define PTE_P    (1ULL << 0)
#define PTE_W    (1ULL << 1)
#define PTE_U    (1ULL << 2)
#define PTE_PWT  (1ULL << 3)
#define PTE_PCD  (1ULL << 4)
#define PTE_PS   (1ULL << 7)
#define PTE_OWN  (1ULL << 9)             /* software bit: frame owned by the mapping (freed on unmap) */
#define PTE_NX   (1ULL << 63)
#define PTE_ADDR 0x000FFFFFFFFFF000ULL

static void *identity_p2v(paddr_t pa) { return (void *)(uintptr_t)pa; }
void *(*vmm_p2v)(paddr_t) = identity_p2v;
void vmm_set_p2v(void *(*fn)(paddr_t)) { vmm_p2v = fn ? fn : identity_p2v; }

static address_space_t kernel_as;
static uint64_t *tbl(paddr_t pa) { return (uint64_t *)vmm_p2v(pa); }

static uint64_t perm_to_flags(unsigned p) {
    uint64_t f = PTE_P;
    if (p & VM_WRITE) f |= PTE_W;
    if (p & VM_USER) f |= PTE_U;
    if (!(p & VM_EXEC)) f |= PTE_NX;
    if (p & VM_UNCACHED) f |= PTE_PCD | PTE_PWT;
    return f;
}
static unsigned flags_to_perm(uint64_t f) {
    unsigned p = VM_READ;
    if (f & PTE_W) p |= VM_WRITE;
    if (!(f & PTE_NX)) p |= VM_EXEC;
    if (f & PTE_U) p |= VM_USER;
    if (f & PTE_PCD) p |= VM_UNCACHED;
    return p;
}

static int canonical(uint64_t va) { return va < (1ULL << 47) || va >= 0xFFFF800000000000ULL; }

/* Validates [va, va+len) for the given perms and address space. */
static int check_range(address_space_t *as, uint64_t va, uint64_t len, unsigned perms) {
    if (!as || !len || !IS_ALIGNED(va, PAGE_SIZE) || !IS_ALIGNED(len, PAGE_SIZE)) return -EINVAL;
    uint64_t end = va + len;
    if (end < va) return -EOVERFLOW;
    if (!canonical(va) || !canonical(end - 1)) return -EINVAL;
    if ((va < (1ULL << 47)) != ((end - 1) < (1ULL << 47))) return -EINVAL;      /* straddles the hole */
    if ((perms & VM_WRITE) && (perms & VM_EXEC)) return -EACCES;                /* W^X */
    if (!(perms & (VM_READ | VM_EXEC))) return -EINVAL;
    if (perms & VM_USER) {
        if (!as->is_user || va < USER_BASE || end > USER_TOP) return -EACCES;
    } else {
        if (as->is_user) return -EACCES;                                        /* no kernel mappings in user spaces */
        if (va < USER_BASE ? end > USER_BASE : va < 0xFFFF800000000000ULL) return -EACCES;
    }
    return 0;
}

static paddr_t new_table(void) { return pmm_alloc_page(PMM_ZERO); }

/* Return the leaf entry for va (PT entry, or PD entry for a 2 MiB page). */
static uint64_t *walk(address_space_t *as, uint64_t va, int create, int user, int *huge) {
    uint64_t *t = tbl(as->pml4);
    unsigned idx[4] = { (va >> 39) & 511, (va >> 30) & 511, (va >> 21) & 511, (va >> 12) & 511 };
    if (huge) *huge = 0;
    for (int lvl = 0; lvl < 3; lvl++) {
        uint64_t *e = &t[idx[lvl]];
        if (!(*e & PTE_P)) {
            if (!create) return NULL;
            paddr_t n = new_table();
            if (!n) return NULL;
            *e = n | PTE_P | PTE_W | (user ? PTE_U : 0);
        } else if (lvl == 2 && (*e & PTE_PS)) {
            if (huge) *huge = 1;
            return e;
        }
        t = tbl(*e & PTE_ADDR);
    }
    return &t[idx[3]];
}

static int map_one(address_space_t *as, uint64_t va, paddr_t pa, unsigned perms, int owned) {
    int huge;
    uint64_t *e = walk(as, va, 1, (perms & VM_USER) != 0, &huge);
    if (!e || huge) return e ? -EEXIST : -ENOMEM;
    if (*e & PTE_P) return -EEXIST;
    *e = (pa & PTE_ADDR) | perm_to_flags(perms) | (owned ? PTE_OWN : 0);
    arch_invlpg(va);
    return 0;
}

static void unmap_one(address_space_t *as, uint64_t va) {
    int huge;
    uint64_t *e = walk(as, va, 0, 0, &huge);
    if (!e || huge || !(*e & PTE_P)) return;
    uint64_t old = *e;
    *e = 0;
    arch_invlpg(va);
    if (old & PTE_OWN) pmm_free_page(old & PTE_ADDR);
}

static int map_range(address_space_t *as, uint64_t va, paddr_t pa, uint64_t len, unsigned perms, int alloc) {
    int r = check_range(as, va, len, perms);
    if (r) return r;
    if (!alloc && (!IS_ALIGNED(pa, PAGE_SIZE) || pa + len < pa)) return -EINVAL;
    uint64_t done = 0;
    for (; done < len; done += PAGE_SIZE) {
        paddr_t frame = pa + done;
        if (alloc) { frame = pmm_alloc_page(PMM_ZERO); if (!frame) { r = -ENOMEM; break; } }
        r = map_one(as, va + done, frame, perms, alloc);
        if (r) { if (alloc) pmm_free_page(frame); break; }
    }
    if (r) { for (uint64_t u = 0; u < done; u += PAGE_SIZE) unmap_one(as, va + u); return r; }   /* all-or-nothing */
    return 0;
}

int vmm_map(address_space_t *as, uintptr_t va, paddr_t pa, size_t length, unsigned perms) {
    return map_range(as, va, pa, length, perms, 0);
}
int vmm_map_alloc(address_space_t *as, uintptr_t va, size_t length, unsigned perms) {
    return map_range(as, va, 0, length, perms, 1);
}

int vmm_unmap(address_space_t *as, uintptr_t va, size_t length) {
    int r = check_range(as, va, length, as && as->is_user ? (VM_READ | VM_USER) : VM_READ);
    if (r) return r;
    for (uint64_t o = 0; o < length; o += PAGE_SIZE) unmap_one(as, va + o);
    return 0;
}

int vmm_protect(address_space_t *as, uintptr_t va, size_t length, unsigned perms) {
    int r = check_range(as, va, length, perms);
    if (r) return r;
    for (uint64_t o = 0; o < length; o += PAGE_SIZE) {          /* pass 1: everything must be a mapped 4 KiB page */
        int huge; uint64_t *e = walk(as, va + o, 0, 0, &huge);
        if (!e || huge || !(*e & PTE_P)) return -ENOENT;
    }
    for (uint64_t o = 0; o < length; o += PAGE_SIZE) {
        uint64_t *e = walk(as, va + o, 0, 0, NULL);
        *e = (*e & (PTE_ADDR | PTE_OWN)) | perm_to_flags(perms);
        arch_invlpg(va + o);
    }
    return 0;
}

int vmm_translate(address_space_t *as, uintptr_t va, paddr_t *pa, unsigned *perms) {
    if (!as || !canonical(va)) return -EINVAL;
    uint64_t *t = tbl(as->pml4);
    unsigned idx[4] = { (va >> 39) & 511, (va >> 30) & 511, (va >> 21) & 511, (va >> 12) & 511 };
    uint64_t user = PTE_U, write = PTE_W, nx = 0, e = 0;
    for (int lvl = 0; lvl < 4; lvl++) {
        e = t[idx[lvl]];
        if (!(e & PTE_P)) return -ENOENT;
        user &= e; write &= e; nx |= e & PTE_NX;
        if (lvl == 2 && (e & PTE_PS)) {
            if (pa) *pa = (e & PTE_ADDR & ~(HUGE_SIZE - 1)) | (va & (HUGE_SIZE - 1));
            if (perms) *perms = flags_to_perm((e & ~(PTE_U | PTE_W | PTE_NX)) | user | write | nx);
            return 0;
        }
        if (lvl < 3) t = tbl(e & PTE_ADDR);
    }
    if (pa) *pa = (e & PTE_ADDR) | (va & (PAGE_SIZE - 1));
    if (perms) *perms = flags_to_perm((e & ~(PTE_U | PTE_W | PTE_NX)) | user | write | nx);
    return 0;
}

void vmm_activate(address_space_t *as) { arch_load_cr3(as->pml4); }
address_space_t *vmm_kernel_space(void) { return &kernel_as; }

/* ---- kernel space ---- */
static int in_range(uint64_t a, uint64_t lo, uint64_t hi) { return a >= lo && a < hi; }

int vmm_init(const kernel_layout_t *l) {
    if (!l || l->phys_limit == 0 || l->phys_limit > PMM_MAX_PHYS) return -EINVAL;
    if (!IS_ALIGNED(l->text_start, PAGE_SIZE) || l->data_end > HUGE_SIZE || l->text_start >= l->text_end ||
        l->text_end > l->rodata_start || l->rodata_end > l->data_start || l->data_start > l->data_end)
        return -EINVAL;
    paddr_t pml4 = new_table(), pdpt = new_table(), pt0 = new_table(), kstk = new_table();
    if (!pml4 || !pdpt || !pt0 || !kstk) return -ENOMEM;
    tbl(pml4)[0] = pdpt | PTE_P | PTE_W;
    tbl(pml4)[384] = kstk | PTE_P | PTE_W;                       /* pre-populated so user spaces share it */
    uint64_t gib = ALIGN_UP(l->phys_limit, GiB) >> 30;
    for (uint64_t g = 0; g < gib; g++) {
        paddr_t pd = new_table();
        if (!pd) return -ENOMEM;
        tbl(pdpt)[g] = pd | PTE_P | PTE_W;
        for (unsigned i = 0; i < 512; i++) {
            uint64_t base = g * GiB + (uint64_t)i * HUGE_SIZE;
            if (base >= l->phys_limit) break;
            uint64_t f = PTE_P | PTE_W | PTE_PS | PTE_NX;
            if (base >= l->low_mmio_base) f |= PTE_PCD | PTE_PWT;
            tbl(pd)[i] = (g == 0 && i == 0) ? (pt0 | PTE_P | PTE_W) : (base | f);
        }
    }
    for (unsigned i = 1; i < 512; i++) {                          /* first 2 MiB with 4 KiB granularity, page 0 unmapped */
        uint64_t a = (uint64_t)i * PAGE_SIZE, f = PTE_P | PTE_W | PTE_NX;
        if (in_range(a, l->text_start, l->text_end)) f = PTE_P;                   /* R-X */
        else if (in_range(a, l->rodata_start, l->rodata_end)) f = PTE_P | PTE_NX; /* R-- */
        else if (in_range(a, 0xA0000, 0xC0000)) f |= PTE_PCD | PTE_PWT;           /* VGA */
        tbl(pt0)[i] = a | f;
    }
    kernel_as.pml4 = pml4; kernel_as.is_user = 0;
    vmm_activate(&kernel_as);
    return 0;
}

/* ---- user spaces ---- */
address_space_t *vmm_create_user_space(void) {
    address_space_t *as = kmalloc(sizeof *as);
    if (!as) return NULL;
    paddr_t p = new_table();
    if (!p) { kfree(as); return NULL; }
    as->pml4 = p; as->is_user = 1;
    uint64_t *u = tbl(p), *k = tbl(kernel_as.pml4);
    u[0] = k[0];
    for (unsigned i = 256; i < 512; i++) u[i] = k[i];
    return as;
}

static void free_tables(paddr_t table, int level) {          /* level 3 = PDPT ... 1 = PT; frees owned leaf frames */
    uint64_t *t = tbl(table);
    for (unsigned i = 0; i < 512; i++) {
        uint64_t e = t[i];
        if (!(e & PTE_P)) continue;
        if (level == 1) { if (e & PTE_OWN) pmm_free_page(e & PTE_ADDR); }
        else free_tables(e & PTE_ADDR, level - 1);
    }
    pmm_free_page(table);
}

void vmm_destroy_space(address_space_t *as) {
    if (!as || !as->is_user) return;
    uint64_t *t = tbl(as->pml4);
    for (unsigned i = 1; i < 256; i++) if (t[i] & PTE_P) free_tables(t[i] & PTE_ADDR, 3);
    pmm_free_page(as->pml4);
    kfree(as);
}

/* ---- user memory access ---- */
static int user_page(address_space_t *as, uint64_t va, int write, paddr_t *pa) {
    unsigned p;
    if (vmm_translate(as, va, pa, &p) || !(p & VM_USER) || (write && !(p & VM_WRITE))) return -EFAULT;
    return 0;
}

int user_range_ok(address_space_t *as, uintptr_t uva, size_t len, int write) {
    if (!as || !as->is_user) return -EFAULT;
    if (!len) return 0;
    uint64_t end = (uint64_t)uva + len;
    if (end < uva || uva < USER_BASE || end > USER_TOP) return -EFAULT;
    for (uint64_t p = ALIGN_DOWN(uva, PAGE_SIZE); p < end; p += PAGE_SIZE) {
        paddr_t pa;
        if (user_page(as, p, write, &pa)) return -EFAULT;
    }
    return 0;
}

int copy_from_user(address_space_t *as, void *dst, uintptr_t usrc, size_t len) {
    int r = user_range_ok(as, usrc, len, 0);
    if (r) return r;
    uint8_t *d = dst;
    while (len) {
        paddr_t pa; user_page(as, usrc, 0, &pa);
        size_t n = PAGE_SIZE - (usrc & (PAGE_SIZE - 1)); if (n > len) n = len;
        memcpy(d, (uint8_t *)vmm_p2v(pa & ~(paddr_t)(PAGE_SIZE - 1)) + (usrc & (PAGE_SIZE - 1)), n);
        d += n; usrc += n; len -= n;
    }
    return 0;
}

int copy_to_user(address_space_t *as, uintptr_t udst, const void *src, size_t len) {
    int r = user_range_ok(as, udst, len, 1);
    if (r) return r;
    const uint8_t *s = src;
    while (len) {
        paddr_t pa; user_page(as, udst, 1, &pa);
        size_t n = PAGE_SIZE - (udst & (PAGE_SIZE - 1)); if (n > len) n = len;
        memcpy((uint8_t *)vmm_p2v(pa & ~(paddr_t)(PAGE_SIZE - 1)) + (udst & (PAGE_SIZE - 1)), s, n);
        s += n; udst += n; len -= n;
    }
    return 0;
}

int copy_str_from_user(address_space_t *as, char *dst, uintptr_t usrc, size_t max) {
    if (!max) return -EINVAL;
    for (size_t i = 0; i < max; i++) {
        char c;
        int r = copy_from_user(as, &c, usrc + i, 1);
        if (r) return r;
        dst[i] = c;
        if (!c) return (int)i + 1;
    }
    dst[max - 1] = 0;
    return -ERANGE;
}
