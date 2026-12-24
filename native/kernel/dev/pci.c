/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/pci.h"
#include "../include/arch.h"

static uint32_t port_read32(uint8_t bus, uint8_t dev, uint8_t fn, uint8_t off) {
    outl(0xCF8, 0x80000000u | (uint32_t)bus << 16 | (uint32_t)dev << 11 | (uint32_t)fn << 8 | (off & 0xFC));
    return inl(0xCFC);
}
static const pci_ops_t default_ops = { port_read32 };
static const pci_ops_t *ops = &default_ops;
void pci_set_ops(const pci_ops_t *o) { ops = o ? o : &default_ops; }

int pci_enumerate(pci_dev_t *out, int max) {
    int n = 0;
    for (int bus = 0; bus < 256; bus++)
        for (int dev = 0; dev < 32; dev++) {
            uint32_t id0 = ops->read32(bus, dev, 0, 0);
            if ((id0 & 0xFFFF) == 0xFFFF) continue;
            uint8_t hdr0 = (ops->read32(bus, dev, 0, 0x0C) >> 16) & 0xFF;
            for (int fn = 0; fn < ((hdr0 & 0x80) ? 8 : 1); fn++) {
                uint32_t id = ops->read32(bus, dev, fn, 0);
                if ((id & 0xFFFF) == 0xFFFF) continue;
                if (n >= max) return n;
                pci_dev_t *d = &out[n++];
                uint32_t cls = ops->read32(bus, dev, fn, 8), h = ops->read32(bus, dev, fn, 0x0C);
                d->bus = bus; d->dev = dev; d->fn = fn;
                d->vendor = id & 0xFFFF; d->device = id >> 16;
                d->cls = cls >> 24; d->subcls = cls >> 16; d->prog_if = cls >> 8;
                d->header = (h >> 16) & 0x7F;
                for (int i = 0; i < 6; i++) d->bar[i] = d->header == 0 ? ops->read32(bus, dev, fn, 0x10 + 4 * i) : 0;
                d->irq = d->header == 0 ? ops->read32(bus, dev, fn, 0x3C) & 0xFF : 0;
            }
        }
    return n;
}

const char *pci_class_name(uint8_t c) {
    static const char *const n[] = { "legacy", "storage", "network", "display", "multimedia", "memory", "bridge", "comm",
                                     "system", "input", "dock", "processor", "serial-bus", "wireless" };
    return c < sizeof n / sizeof *n ? n[c] : "other";
}
