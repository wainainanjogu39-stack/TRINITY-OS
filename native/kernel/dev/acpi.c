/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/acpi.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"

typedef struct PACKED { char sig[4]; uint32_t len; uint8_t rev, cksum; char oem[6], tid[8]; uint32_t orev, cid, crev; } sdt_t;
typedef struct PACKED { char sig[8]; uint8_t cksum; char oem[6]; uint8_t rev; uint32_t rsdt; uint32_t len; uint64_t xsdt; uint8_t xcksum; uint8_t res[3]; } rsdp_t;

static const void *identity(uint64_t p) { return (const void *)(uintptr_t)p; }
static const void *(*mapper)(uint64_t) = identity;
void acpi_set_mapper(const void *(*m)(uint64_t)) { mapper = m ? m : identity; }

static int sum_ok(const void *p, size_t n) { uint8_t s = 0; for (size_t i = 0; i < n; i++) s += ((const uint8_t *)p)[i]; return s == 0; }

const void *acpi_find_rsdp(void) {
    uintptr_t bda = 0x40E; __asm__("" : "+r"(bda)); uint16_t seg = *(const volatile uint16_t *)bda;     /* BIOS data area: EBDA segment */
    const uint8_t *ebda = (const uint8_t *)(uintptr_t)((uint32_t)seg << 4);
    const uint8_t *areas[2] = { ebda, (const uint8_t *)0xE0000 };
    size_t lens[2] = { 1024, 0x20000 };
    for (int a = 0; a < 2; a++) {
        if ((uintptr_t)areas[a] < 0x1000) continue;
        for (size_t o = 0; o + sizeof(rsdp_t) <= lens[a]; o += 16)
            if (!memcmp(areas[a] + o, "RSD PTR ", 8) && sum_ok(areas[a] + o, 20)) return areas[a] + o;
    }
    return NULL;
}

static const sdt_t *sdt_ok(uint64_t phys) {
    const sdt_t *h = mapper(phys);
    if (!h || h->len < sizeof(sdt_t) || h->len > 1u << 20) return NULL;
    return sum_ok(h, h->len) ? h : NULL;
}

int acpi_parse(const void *rsdp_p, acpi_info_t *out) {
    memset(out, 0, sizeof *out);
    const rsdp_t *r = rsdp_p;
    if (!r || memcmp(r->sig, "RSD PTR ", 8) || !sum_ok(r, 20)) return -EINVAL;
    out->revision = r->rev;
    memcpy(out->oem, r->oem, 6);
    int wide = r->rev >= 2;
    if (wide && (r->len < sizeof(rsdp_t) || r->len > 4096 || !sum_ok(r, r->len))) return -EINVAL;
    uint64_t root = wide && r->xsdt ? r->xsdt : r->rsdt;
    const sdt_t *rs = sdt_ok(root);
    if (!rs || memcmp(rs->sig, wide && r->xsdt ? "XSDT" : "RSDT", 4)) return -EINVAL;
    size_t esz = (wide && r->xsdt) ? 8 : 4, n = (rs->len - sizeof(sdt_t)) / esz;
    if (n > 256) return -EINVAL;
    const uint8_t *ent = (const uint8_t *)rs + sizeof(sdt_t);
    for (size_t i = 0; i < n; i++) {
        uint64_t a = 0; memcpy(&a, ent + i * esz, esz);
        const sdt_t *t = sdt_ok(a);
        if (!t || memcmp(t->sig, "APIC", 4)) continue;
        if (t->len < 44) return -EINVAL;
        uint32_t la; memcpy(&la, (const uint8_t *)t + 36, 4); out->lapic_addr = la;
        for (uint32_t o = 44; o < t->len; ) {
            const uint8_t *e = (const uint8_t *)t + o;
            if (t->len - o < 2 || e[1] < 2 || o + e[1] > t->len) return -EINVAL;      /* truncated/zero-length entry */
            if (e[0] == 0 && e[1] >= 8) { uint32_t fl; memcpy(&fl, e + 4, 4); if (fl & 3) out->cpus++; }
            else if (e[0] == 1 && e[1] >= 12) { if (out->ioapics < 8) memcpy(&out->ioapic_addr[out->ioapics], e + 4, 4); out->ioapics++; }
            else if (e[0] == 5 && e[1] >= 12) { uint64_t v; memcpy(&v, e + 4, 8); if (v < 0x100000000ULL) out->lapic_addr = (uint32_t)v; }
            o += e[1];
        }
        out->ok = 1;
    }
    return out->ok ? 0 : -ENOENT;
}
