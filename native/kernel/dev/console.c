/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* VGA text console (80x25) mirrored to serial. Framebuffer console is a later milestone. */
#include "../include/arch.h"
void serial_write(const char *s, size_t n);
static volatile uint16_t *const vga = (uint16_t *)0xB8000;
static int cur;
#define ATTR 0x0B00

void console_clear(void) { for (int i = 0; i < 2000; i++) vga[i] = ATTR | ' '; cur = 0; }
static void scroll(void) {
    for (int i = 0; i < 1920; i++) vga[i] = vga[i + 80];
    for (int i = 1920; i < 2000; i++) vga[i] = ATTR | ' ';
    cur = 1920;
}
static void putc_vga(char c) {
    if (c == '\n') cur += 80 - cur % 80;
    else if (c == '\r') cur -= cur % 80;
    else if (c == '\b') { if (cur) vga[--cur] = ATTR | ' '; }
    else if (c == '\t') cur += 8 - cur % 8;
    else vga[cur++] = ATTR | (uint8_t)c;
    if (cur >= 2000) scroll();
}
void console_write_vga(const char *s, size_t n) {
    for (size_t i = 0; i < n; i++) putc_vga(s[i]);
    outb(0x3D4, 14); outb(0x3D5, (uint8_t)(cur >> 8)); outb(0x3D4, 15); outb(0x3D5, (uint8_t)cur);
}
void console_write(const char *s, size_t n) { console_write_vga(s, n); serial_write(s, n); }
