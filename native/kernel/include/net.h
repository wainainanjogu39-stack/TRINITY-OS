/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
/* TRINITY network stack core: Ethernet, ARP, IPv4, ICMP echo, UDP, with a default-deny policy.
 * Pure packet logic: it talks to hardware only through the tx callback, so it is host-testable and fuzzable. There is NO NIC driver
 * yet (virtio-net is next), no TCP, no IPv6, no DHCP/DNS, no sockets API. Every parser validates lengths before reading. */
#pragma once
#include "types.h"
#define NET_MTU          1500u
#define NET_ARP_SLOTS    8u
#define NET_UDP_PORTS    8u
#define NET_ECHO_BURST   20u            /* max ICMP echo replies per 1000 ms window (anti-flood policy) */

typedef void (*net_udp_fn)(void *ctx, uint32_t src_ip, uint16_t src_port, const uint8_t *data, size_t len);
typedef struct {
    uint8_t mac[6]; uint32_t ip, mask, gw;                       /* host byte order for addresses */
    int (*tx)(void *ctx, const uint8_t *frame, size_t len); void *tx_ctx;
    uint64_t now_ms;                                             /* set by the caller before net_input */
    struct { uint32_t ip; uint8_t mac[6]; uint8_t valid; } arp[NET_ARP_SLOTS]; uint32_t arp_next;
    struct { uint16_t port; net_udp_fn fn; void *ctx; } udp[NET_UDP_PORTS];
    uint16_t ip_id; uint64_t echo_window_start; uint32_t echo_in_window; int icmp_echo_enabled;
    struct { uint32_t rx, tx, bad_len, bad_cksum, bad_hdr, not_for_us, fragments, unsupported, udp_unbound, rate_limited, arp_learned, delivered; } stat;
} net_t;

uint16_t net_checksum(const void *data, size_t len, uint32_t seed);       /* RFC 1071, returns the value to store (already complemented) */
void net_init(net_t *n, const uint8_t mac[6], uint32_t ip, uint32_t mask, uint32_t gw, int (*tx)(void *, const uint8_t *, size_t), void *ctx);
int  net_input(net_t *n, const uint8_t *frame, size_t len);               /* 0 = handled, negative = dropped (errno) */
int  net_udp_bind(net_t *n, uint16_t port, net_udp_fn fn, void *ctx);
int  net_udp_send(net_t *n, uint32_t dst_ip, uint16_t dst_port, uint16_t src_port, const void *data, size_t len);   /* -EAGAIN: ARP request sent, retry */
