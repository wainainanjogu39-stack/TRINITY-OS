/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* PS/2 keyboard: scancode set 1 decoder (make/break, modifiers, E0 prefix) + ring-buffered events. */
#include "../include/kbd.h"
#include "../include/ring.h"
#include "../include/arch.h"

static const char norm[58]  = "\0\033" "1234567890-=\b\tqwertyuiop[]\n\0asdfghjkl;'`\0\\zxcvbnm,./\0*\0 ";
static const char shift[58] = "\0\033" "!@#$%^&*()_+\b\tQWERTYUIOP{}\n\0ASDFGHJKL:\"~\0|ZXCVBNM<>?\0*\0 ";

int kbd_decode(kbd_state_t *s, uint8_t sc, key_event_t *ev) {
    if (s->skip) { s->skip--; return 0; }
    if (sc == 0xE0) { s->e0 = 1; return 0; }
    if (sc == 0xE1) { s->skip = 5; return 0; }                    /* Pause/Break: ignore the rest of the sequence */
    int ext = s->e0; s->e0 = 0;
    int pressed = !(sc & 0x80); uint8_t code = sc & 0x7F;
    if (code == 0x2A || code == 0x36) { if (!ext) { if (pressed) s->mods |= KMOD_SHIFT; else s->mods &= ~KMOD_SHIFT; } }
    else if (code == 0x1D) { if (pressed) s->mods |= KMOD_CTRL; else s->mods &= ~KMOD_CTRL; }
    else if (code == 0x38) { if (pressed) s->mods |= KMOD_ALT; else s->mods &= ~KMOD_ALT; }
    else if (code == 0x3A && !ext && pressed) s->mods ^= KMOD_CAPS;
    ev->keycode = code | (ext ? 0x100 : 0);
    ev->pressed = (uint8_t)pressed; ev->mods = s->mods; ev->ascii = 0;
    if (pressed) {
        char c = 0;
        if (!ext && code < sizeof norm) {
            c = (s->mods & KMOD_SHIFT) ? shift[code] : norm[code];
            char base = norm[code];
            if ((s->mods & KMOD_CAPS) && base >= 'a' && base <= 'z') c = (s->mods & KMOD_SHIFT) ? base : (char)(base - 32);
            if ((s->mods & KMOD_CTRL) && base >= 'a' && base <= 'z') c = base & 0x1F;
        } else if (ext && code == 0x1C) c = '\n';
        else if (ext && code == 0x35) c = '/';
        ev->ascii = (uint8_t)c;
    }
    return 1;
}

static key_event_t ev_store[64];
static ring_t ev_ring;
static kbd_state_t state;
static waitq_t wq;

void kbd_init(void) { ring_init(&ev_ring, ev_store, sizeof(key_event_t), 64); waitq_init(&wq); state = (kbd_state_t){0}; }

void kbd_irq(void) {                                          /* called from IRQ1 with interrupts disabled */
    uint8_t sc = inb(0x60);
    key_event_t ev;
    if (kbd_decode(&state, sc, &ev)) { ring_push(&ev_ring, &ev); waitq_wake_one(&wq); }   /* full ring: drop newest, counted */
}
int kbd_get_event(key_event_t *ev) {
    uint64_t f = arch_irq_save(); int r = ring_pop(&ev_ring, ev); arch_irq_restore(f); return r;
}
static int have_event(void *c) { (void)c; return !ring_empty(&ev_ring); }
int kbd_getchar(void) {
    for (;;) {
        key_event_t ev;
        while (kbd_get_event(&ev) == 0) if (ev.pressed && ev.ascii) return ev.ascii;
        waitq_wait_unless(&wq, have_event, 0);
    }
}
uint64_t kbd_dropped(void) { return ev_ring.dropped; }
