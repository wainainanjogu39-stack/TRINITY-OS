/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "types.h"
typedef struct { uint8_t bus, dev, fn, cls, subcls, prog_if, header; uint16_t vendor, device; uint32_t bar[6]; uint8_t irq; } pci_dev_t;
typedef struct { uint32_t (*read32)(uint8_t bus, uint8_t dev, uint8_t fn, uint8_t off); } pci_ops_t;
void pci_set_ops(const pci_ops_t *ops);                 /* default = x86 port 0xCF8/0xCFC */
int  pci_enumerate(pci_dev_t *out, int max);            /* bus-scan; returns count found */
const char *pci_class_name(uint8_t cls);
