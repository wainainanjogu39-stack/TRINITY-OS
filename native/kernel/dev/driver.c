/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/driver.h"
#include "../include/kerrno.h"
#include "../include/kstring.h"
#include "../include/log.h"

#define MAX_DRIVERS 16
static struct { const char *name; const struct driver_ops *ops; const driver_match_t *match; size_t nmatch; } drivers[MAX_DRIVERS];
static size_t ndrivers;

size_t driver_count(void) { return ndrivers; }

int driver_register_match(const char *name, const struct driver_ops *ops, const driver_match_t *m, size_t nm) {
    if (!name || !ops || !ops->probe) return -EINVAL;
    for (size_t i = 0; i < ndrivers; i++) if (!strcmp(drivers[i].name, name)) return -EEXIST;
    if (ndrivers >= MAX_DRIVERS) return -ENOSPC;
    drivers[ndrivers].name = name; drivers[ndrivers].ops = ops; drivers[ndrivers].match = m; drivers[ndrivers].nmatch = nm;
    ndrivers++;
    return 0;
}
int driver_register(const char *name, const struct driver_ops *ops) { return driver_register_match(name, ops, NULL, 0); }

int device_bind(struct device *dev, const char *driver_name) {
    if (!dev || !driver_name) return -EINVAL;
    if (dev->state == 1) return -EBUSY;
    for (size_t i = 0; i < ndrivers; i++) {
        if (strcmp(drivers[i].name, driver_name)) continue;
        dev->drv = drivers[i].ops; dev->drv_name = drivers[i].name;
        int r = dev->drv->probe(dev);
        if (r) { dev->drv = NULL; dev->drv_name = NULL; dev->state = 2; return r; }
        if (dev->drv->start && (r = dev->drv->start(dev))) { dev->drv = NULL; dev->drv_name = NULL; dev->state = 2; return r; }
        dev->state = 1;
        return 0;
    }
    return -ENODEV;
}
void device_unbind(struct device *dev) {
    if (!dev || dev->state != 1) return;
    if (dev->drv->stop) dev->drv->stop(dev);
    dev->drv = NULL; dev->drv_name = NULL; dev->state = 0;
}
static int field_ok(uint16_t rule, uint16_t v) { return rule == MATCH_ANY || rule == v; }
int device_autobind(struct device *dev) {
    for (size_t i = 0; i < ndrivers; i++)
        for (size_t k = 0; k < drivers[i].nmatch; k++) {
            const driver_match_t *m = &drivers[i].match[k];
            if (field_ok(m->vendor, dev->vendor) && field_ok(m->device, dev->device) &&
                field_ok(m->cls, dev->cls) && field_ok(m->subcls, dev->subcls)) {
                int r = device_bind(dev, drivers[i].name);
                if (r == 0 || r == -EBUSY) return r;                 /* a failing probe lets later drivers try */
            }
        }
    return -ENODEV;
}
