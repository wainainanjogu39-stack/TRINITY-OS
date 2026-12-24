/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/elf.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"
#include "../include/log.h"

typedef struct PACKED { uint8_t ident[16]; uint16_t type, machine; uint32_t version; uint64_t entry, phoff, shoff;
                        uint32_t flags; uint16_t ehsize, phentsize, phnum, shentsize, shnum, shstrndx; } ehdr_t;
typedef struct PACKED { uint32_t type, flags; uint64_t offset, vaddr, paddr, filesz, memsz, align; } phdr_t;
#define PT_LOAD 1
#define PF_X 1
#define PF_W 2
#define PF_R 4
#define MAX_PH 16

int elf_load(address_space_t *as, const void *img, size_t len, uint64_t *entry) {
    const uint8_t *b = img;
    if (!as || !as->is_user || !img || len < sizeof(ehdr_t)) return -ENOEXEC;
    ehdr_t eh; memcpy(&eh, b, sizeof eh);
    if (memcmp(eh.ident, "\177ELF", 4) || eh.ident[4] != 2 || eh.ident[5] != 1 || eh.ident[6] != 1) return -ENOEXEC;
    if (eh.type != 2 || eh.machine != 62 || eh.version != 1) return -ENOEXEC;           /* ET_EXEC, x86-64 */
    if (eh.phentsize != sizeof(phdr_t) || eh.phnum == 0 || eh.phnum > MAX_PH) return -ENOEXEC;
    uint64_t pe = eh.phoff + (uint64_t)eh.phnum * sizeof(phdr_t);
    if (eh.phoff > len || pe < eh.phoff || pe > len) return -ENOEXEC;
    int entry_ok = 0, nload = 0, err = 0;
    uint64_t mapped_lo[MAX_PH], mapped_hi[MAX_PH];
    for (int i = 0; i < eh.phnum; i++) {
        phdr_t ph; memcpy(&ph, b + eh.phoff + (uint64_t)i * sizeof ph, sizeof ph);
        if (ph.type != PT_LOAD) continue;
        if (ph.memsz == 0) continue;
        if (ph.filesz > ph.memsz) { err = -ENOEXEC; goto fail; }
        uint64_t fend = ph.offset + ph.filesz, vend = ph.vaddr + ph.memsz;
        if (fend < ph.offset || fend > len || vend < ph.vaddr) { err = -ENOEXEC; goto fail; }
        if (ph.vaddr < USER_BASE || vend > USER_TOP) { err = -ENOEXEC; goto fail; }
        if ((ph.flags & PF_W) && (ph.flags & PF_X)) { err = -ENOEXEC; goto fail; }      /* W^X */
        uint64_t lo = ALIGN_DOWN(ph.vaddr, PAGE_SIZE), hi = ALIGN_UP(vend, PAGE_SIZE);
        for (int k = 0; k < nload; k++) if (lo < mapped_hi[k] && hi > mapped_lo[k]) { err = -ENOEXEC; goto fail; }
        mapped_lo[nload] = lo; mapped_hi[nload] = hi; nload++;
        unsigned final = VM_USER | VM_READ | ((ph.flags & PF_W) ? VM_WRITE : 0) | ((ph.flags & PF_X) ? VM_EXEC : 0);
        err = vmm_map_alloc(as, lo, hi - lo, VM_USER | VM_READ | VM_WRITE);              /* writable while loading */
        if (err) goto fail;
        if (ph.filesz && (err = copy_to_user(as, ph.vaddr, b + ph.offset, ph.filesz))) goto fail;
        if (final != (VM_USER | VM_READ | VM_WRITE) && (err = vmm_protect(as, lo, hi - lo, final))) goto fail;
        if ((ph.flags & PF_X) && eh.entry >= ph.vaddr && eh.entry < vend) entry_ok = 1;
    }
    if (!nload || !entry_ok) { err = -ENOEXEC; goto fail; }
    *entry = eh.entry;
    return 0;
fail:
    for (int k = 0; k < nload; k++) vmm_unmap(as, mapped_lo[k], mapped_hi[k] - mapped_lo[k]);
    return err;
}
