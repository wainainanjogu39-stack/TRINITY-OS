/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* Driver framework: drivers register ops + match rules; devices are bound with probe -> start. */
#pragma once
#include "types.h"
struct device;
struct driver_ops {
    int  (*probe)(struct device *);
    int  (*start)(struct device *);
    void (*stop)(struct device *);
    int  (*read)(struct device *, void *buf, size_t len);
    int  (*write)(struct device *, const void *buf, size_t len);
};
#define MATCH_ANY 0xFFFFu
typedef struct { uint16_t vendor, device; uint16_t cls, subcls; } driver_match_t;     /* MATCH_ANY = wildcard */
struct device {
    char name[24];
    uint16_t vendor, device, cls, subcls;
    const struct driver_ops *drv;
    const char *drv_name;
    void *priv;
    int state;                                     /* 0 unbound, 1 bound+started, 2 probe failed */
};
int  driver_register(const char *name, const struct driver_ops *ops);                 /* no match rules: bind explicitly */
int  driver_register_match(const char *name, const struct driver_ops *ops, const driver_match_t *m, size_t nm);
int  device_bind(struct device *dev, const char *driver_name);
void device_unbind(struct device *dev);
int  device_autobind(struct device *dev);                                             /* first matching driver; -ENODEV if none */
size_t driver_count(void);
