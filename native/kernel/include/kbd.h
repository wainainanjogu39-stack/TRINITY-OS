/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#pragma once
#include "types.h"
#include "sched.h"
#define KMOD_SHIFT 1
#define KMOD_CTRL  2
#define KMOD_ALT   4
#define KMOD_CAPS  8
typedef struct { uint16_t keycode; uint8_t ascii; uint8_t mods; uint8_t pressed; } key_event_t;   /* keycode = set-1 scancode | 0x100 if extended */
typedef struct { uint8_t e0, skip, mods; } kbd_state_t;
int  kbd_decode(kbd_state_t *s, uint8_t scancode, key_event_t *ev);     /* 1 if an event was produced */
void kbd_init(void);
void kbd_irq(void);
int  kbd_get_event(key_event_t *ev);                                    /* non-blocking */
int  kbd_getchar(void);                                                 /* blocks until a character key press */
uint64_t kbd_dropped(void);
#define KEY_UP 0x148
#define KEY_DOWN 0x150
#define KEY_LEFT 0x14B
#define KEY_RIGHT 0x14D
