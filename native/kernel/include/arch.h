/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Architecture hooks. Real x86-64 inline asm in the kernel build; no-op stubs for host unit tests. */
#pragma once
#include "types.h"

#ifdef TRINITY_HOST_TEST
static inline void     outb(uint16_t p, uint8_t v) { (void)p; (void)v; }
static inline uint8_t  inb(uint16_t p) { (void)p; return 0; }
static inline void     outl(uint16_t p, uint32_t v) { (void)p; (void)v; }
static inline uint32_t inl(uint16_t p) { (void)p; return 0; }
static inline void     arch_invlpg(uint64_t va) { (void)va; }
static inline void     arch_load_cr3(uint64_t pa) { (void)pa; }
static inline uint64_t arch_irq_save(void) { return 0; }
static inline void     arch_irq_restore(uint64_t f) { (void)f; }
static inline void     arch_halt(void) {}
static inline void     arch_irq_enable(void) {}
static inline void     arch_irq_disable(void) {}
static inline uint64_t arch_read_cr2(void) { return 0; }
#else
static inline void outb(uint16_t p, uint8_t v) { __asm__ volatile("outb %0,%1" : : "a"(v), "Nd"(p)); }
static inline uint8_t inb(uint16_t p) { uint8_t v; __asm__ volatile("inb %1,%0" : "=a"(v) : "Nd"(p)); return v; }
static inline void outl(uint16_t p, uint32_t v) { __asm__ volatile("outl %0,%1" : : "a"(v), "Nd"(p)); }
static inline uint32_t inl(uint16_t p) { uint32_t v; __asm__ volatile("inl %1,%0" : "=a"(v) : "Nd"(p)); return v; }
static inline void arch_invlpg(uint64_t va) { __asm__ volatile("invlpg (%0)" : : "r"(va) : "memory"); }
static inline void arch_load_cr3(uint64_t pa) { __asm__ volatile("mov %0,%%cr3" : : "r"(pa) : "memory"); }
static inline uint64_t arch_irq_save(void) {
    uint64_t f; __asm__ volatile("pushfq; pop %0; cli" : "=r"(f) : : "memory"); return f;
}
static inline void arch_irq_restore(uint64_t f) { if (f & 0x200) __asm__ volatile("sti" : : : "memory"); }
static inline void arch_halt(void) { __asm__ volatile("hlt"); }
static inline void arch_irq_enable(void) { __asm__ volatile("sti" : : : "memory"); }
static inline void arch_irq_disable(void) { __asm__ volatile("cli" : : : "memory"); }
static inline uint64_t arch_read_cr2(void) { uint64_t v; __asm__ volatile("mov %%cr2,%0" : "=r"(v)); return v; }
#endif
