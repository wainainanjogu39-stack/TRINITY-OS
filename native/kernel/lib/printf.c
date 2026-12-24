/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Minimal freestanding printf engine: %c %s %d %i %u %x %X %p %% with l/ll/z, width and 0/- flags. */
#include "../include/log.h"
#include "../include/kstring.h"

static void emit(char *buf, size_t n, size_t *pos, char c) { if (*pos + 1 < n) buf[*pos] = c; (*pos)++; }

static void put_num(char *buf, size_t n, size_t *pos, uint64_t v, int base, int upper, int neg, int width, int zero, int left) {
    char tmp[24]; int len = 0;
    const char *dig = upper ? "0123456789ABCDEF" : "0123456789abcdef";
    do { tmp[len++] = dig[v % base]; v /= base; } while (v);
    int total = len + (neg ? 1 : 0);
    if (!left && !zero) for (int i = total; i < width; i++) emit(buf, n, pos, ' ');
    if (neg) emit(buf, n, pos, '-');
    if (!left && zero) for (int i = total; i < width; i++) emit(buf, n, pos, '0');
    while (len) emit(buf, n, pos, tmp[--len]);
    if (left) for (int i = total; i < width; i++) emit(buf, n, pos, ' ');
}

int kvsnprintf(char *buf, size_t n, const char *fmt, va_list ap) {
    size_t pos = 0;
    for (; *fmt; fmt++) {
        if (*fmt != '%') { emit(buf, n, &pos, *fmt); continue; }
        fmt++;
        int zero = 0, left = 0, width = 0, lng = 0;
        for (;; fmt++) { if (*fmt == '0') zero = 1; else if (*fmt == '-') left = 1; else break; }
        while (*fmt >= '0' && *fmt <= '9') width = width * 10 + (*fmt++ - '0');
        while (*fmt == 'l' || *fmt == 'z') { lng++; fmt++; }
        switch (*fmt) {
        case 'c': emit(buf, n, &pos, (char)va_arg(ap, int)); break;
        case 's': {
            const char *s = va_arg(ap, const char *); if (!s) s = "(null)";
            size_t l = strlen(s);
            if (!left) for (size_t i = l; i < (size_t)width; i++) emit(buf, n, &pos, ' ');
            for (size_t i = 0; i < l; i++) emit(buf, n, &pos, s[i]);
            if (left) for (size_t i = l; i < (size_t)width; i++) emit(buf, n, &pos, ' ');
            break; }
        case 'd': case 'i': {
            int64_t v = lng ? va_arg(ap, int64_t) : va_arg(ap, int);
            put_num(buf, n, &pos, v < 0 ? (uint64_t)0 - (uint64_t)v : (uint64_t)v, 10, 0, v < 0, width, zero, left); break; }
        case 'u': put_num(buf, n, &pos, lng ? va_arg(ap, uint64_t) : va_arg(ap, unsigned), 10, 0, 0, width, zero, left); break;
        case 'x': case 'X': put_num(buf, n, &pos, lng ? va_arg(ap, uint64_t) : va_arg(ap, unsigned), 16, *fmt == 'X', 0, width, zero, left); break;
        case 'p': emit(buf, n, &pos, '0'); emit(buf, n, &pos, 'x');
                  put_num(buf, n, &pos, (uint64_t)(uintptr_t)va_arg(ap, void *), 16, 0, 0, 16, 1, 0); break;
        case '%': emit(buf, n, &pos, '%'); break;
        case 0: fmt--; break;
        default: emit(buf, n, &pos, '%'); emit(buf, n, &pos, *fmt); break;
        }
    }
    if (n) buf[pos < n ? pos : n - 1] = 0;
    return (int)pos;
}

int ksnprintf(char *buf, size_t n, const char *fmt, ...) {
    va_list ap; va_start(ap, fmt);
    int r = kvsnprintf(buf, n, fmt, ap);
    va_end(ap);
    return r;
}
