/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "types.h"
typedef struct { int ok; uint8_t revision; uint32_t lapic_addr; int cpus, ioapics; uint32_t ioapic_addr[8]; char oem[7]; } acpi_info_t;
void acpi_set_mapper(const void *(*map)(uint64_t phys));          /* default identity */
const void *acpi_find_rsdp(void);                                 /* scans EBDA + BIOS ROM area */
int  acpi_parse(const void *rsdp, acpi_info_t *out);              /* validates every checksum and length */
