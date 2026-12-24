/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#define TRINITY_HOST_TEST 1
#include "testlib.h"
#include "../../include/net.h"
#include <string.h>

#define IP(a, b, c, d) (((uint32_t)(a) << 24) | ((b) << 16) | ((c) << 8) | (d))
static const uint8_t MA[6] = { 2, 0, 0, 0, 0, 0xA }, MB[6] = { 2, 0, 0, 0, 0, 0xB }, BC[6] = { 255, 255, 255, 255, 255, 255 };
typedef struct { uint8_t f[16][1600]; size_t len[16]; int n; } wire_t;
static int tx(void *c, const uint8_t *f, size_t len) { wire_t *w = c; if (w->n >= 16) return -EIO; memcpy(w->f[w->n], f, len); w->len[w->n++] = len; return 0; }
static void w16(uint8_t *p, unsigned v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void w32(uint8_t *p, uint32_t v) { w16(p, v >> 16); w16(p + 2, v & 0xFFFF); }

/* build helpers for hostile frames */
static size_t eth(uint8_t *f, const uint8_t *dst, const uint8_t *src, unsigned type) { memcpy(f, dst, 6); memcpy(f + 6, src, 6); w16(f + 12, type); return 14; }
static size_t ipv4(uint8_t *f, const uint8_t *dmac, const uint8_t *smac, uint32_t src, uint32_t dst, int proto, const uint8_t *pl, size_t plen) {
    size_t o = eth(f, dmac, smac, 0x0800); uint8_t *ip = f + o; ip[0] = 0x45; ip[1] = 0; w16(ip + 2, (unsigned)(20 + plen)); w16(ip + 4, 1); w16(ip + 6, 0x4000);
    ip[8] = 64; ip[9] = (uint8_t)proto; w16(ip + 10, 0); w32(ip + 12, src); w32(ip + 16, dst); w16(ip + 10, net_checksum(ip, 20, 0));
    memcpy(ip + 20, pl, plen); return o + 20 + plen;
}
static size_t icmp_echo(uint8_t *f, const uint8_t *dmac, const uint8_t *smac, uint32_t src, uint32_t dst, size_t datalen) {
    uint8_t m[200]; memset(m, 0, sizeof m); m[0] = 8; w16(m + 4, 0x1234); w16(m + 6, 1); for (size_t i = 0; i < datalen; i++) m[8 + i] = (uint8_t)i;
    w16(m + 2, net_checksum(m, 8 + datalen, 0)); return ipv4(f, dmac, smac, src, dst, 1, m, 8 + datalen);
}
static size_t arp_frame(uint8_t *f, unsigned op, const uint8_t *smac, uint32_t sip, const uint8_t *tmac, uint32_t tip, const uint8_t *ethsrc) {
    size_t o = eth(f, op == 1 ? BC : tmac, ethsrc, 0x0806); uint8_t *a = f + o; w16(a, 1); w16(a + 2, 0x0800); a[4] = 6; a[5] = 4; w16(a + 6, op);
    memcpy(a + 8, smac, 6); w32(a + 14, sip); memcpy(a + 18, tmac, 6); w32(a + 24, tip); return o + 28;
}
static net_t mkn(const uint8_t *mac, uint32_t ip, wire_t *w) { net_t n; net_init(&n, mac, ip, 0xFFFFFF00u, IP(10, 0, 0, 1), tx, w); return n; }

static void test_checksum(void) {
    uint8_t h[] = { 0x45, 0x00, 0x00, 0x73, 0x00, 0x00, 0x40, 0x00, 0x40, 0x11, 0x00, 0x00, 0xc0, 0xa8, 0x00, 0x01, 0xc0, 0xa8, 0x00, 0xc7 };   /* RFC 1071 style sample */
    CHECK_EQ(net_checksum(h, 20, 0), 0xb861);
    w16(h + 10, 0xb861); CHECK_EQ(net_checksum(h, 20, 0), 0);
    CHECK_EQ(net_checksum("\x01", 1, 0), 0xFEFF);                                                  /* odd length */
    uint8_t big[65534]; memset(big, 0xFF, sizeof big); CHECK_EQ(net_checksum(big, sizeof big, 0), 0);   /* no overflow */
}
static void test_arp(void) {
    wire_t w = { 0 }; net_t n = mkn(MA, IP(10, 0, 0, 5), &w); uint8_t f[100];
    size_t l = arp_frame(f, 1, MB, IP(10, 0, 0, 9), (uint8_t[6]){0}, IP(10, 0, 0, 5), MB);
    CHECK_EQ(net_input(&n, f, l), 0); CHECK_EQ(w.n, 1); CHECK(!memcmp(w.f[0], MB, 6)); CHECK_EQ(w.f[0][21], 2);        /* reply, unicast */
    CHECK_EQ(n.stat.arp_learned, 1);
    w.n = 0; l = arp_frame(f, 1, MB, IP(10, 0, 0, 9), (uint8_t[6]){0}, IP(10, 0, 0, 77), MB);
    CHECK_EQ(net_input(&n, f, l), 0); CHECK_EQ(w.n, 0);                                           /* not our address: silent */
    l = arp_frame(f, 1, MB, IP(10, 0, 0, 9), (uint8_t[6]){0}, IP(10, 0, 0, 5), MA);                /* sender MAC != Ethernet source: spoof */
    CHECK(net_input(&n, f, l) < 0);
    l = arp_frame(f, 2, MB, IP(10, 0, 0, 20), BC, IP(10, 0, 0, 5), MB); CHECK(net_input(&n, f, l) < 0);   /* broadcast "reply" untrusted */
    l = arp_frame(f, 1, MB, IP(192, 168, 1, 1), (uint8_t[6]){0}, IP(10, 0, 0, 5), MB); w.n = 0; net_input(&n, f, l);
    CHECK_EQ(n.stat.arp_learned, 1);                                                               /* off-subnet sender never cached */
    for (int i = 0; i < 40; i++) { uint8_t m[6] = { 2, 0, 0, 0, 1, (uint8_t)i }; l = arp_frame(f, 1, m, IP(10, 0, 0, 100 + i), (uint8_t[6]){0}, IP(10, 0, 0, 5), m); net_input(&n, f, l); }
    CHECK(n.stat.arp_learned >= 8); int valid = 0; for (int i = 0; i < 8; i++) valid += n.arp[i].valid; CHECK_EQ(valid, 8);   /* cache stays bounded */
    f[0] = 0; l = arp_frame(f, 1, MB, IP(10, 0, 0, 9), (uint8_t[6]){0}, IP(10, 0, 0, 5), MB); f[14 + 4] = 7; CHECK(net_input(&n, f, l) < 0);   /* bad hlen */
    CHECK(net_input(&n, f, 20) < 0);                                                               /* truncated */
}
static void test_icmp_policy(void) {
    wire_t w = { 0 }; net_t n = mkn(MA, IP(10, 0, 0, 5), &w); uint8_t f[300]; n.now_ms = 5000;
    uint8_t a[100]; size_t l = arp_frame(a, 2, MB, IP(10, 0, 0, 9), MA, IP(10, 0, 0, 5), MB); net_input(&n, a, l);
    l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 32);
    CHECK_EQ(net_input(&n, f, l), 0); CHECK_EQ(w.n, 1);
    const uint8_t *ip = w.f[0] + 14; CHECK_EQ(ip[9], 1); CHECK_EQ(ip[20], 0);                       /* echo reply */
    CHECK_EQ(net_checksum(ip, 20, 0), 0); CHECK_EQ(net_checksum(ip + 20, w.len[0] - 34, 0), 0); CHECK(!memcmp(ip + 28, f + 14 + 28, 32));
    w.n = 0; l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 255), 8); CHECK(net_input(&n, f, l) < 0); CHECK_EQ(w.n, 0);   /* smurf: no reply to broadcast */
    l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), 0xFFFFFFFFu, 8); CHECK(net_input(&n, f, l) < 0); CHECK_EQ(w.n, 0);
    l = icmp_echo(f, MA, MB, IP(10, 0, 0, 5), IP(10, 0, 0, 5), 8); CHECK(net_input(&n, f, l) < 0);                              /* source == us */
    l = icmp_echo(f, MA, MB, IP(127, 0, 0, 1), IP(10, 0, 0, 5), 8); CHECK(net_input(&n, f, l) < 0);                              /* loopback source on the wire */
    l = icmp_echo(f, MA, MB, IP(224, 0, 0, 1), IP(10, 0, 0, 5), 8); CHECK(net_input(&n, f, l) < 0);                              /* multicast source */
    l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 77), 8); CHECK(net_input(&n, f, l) < 0);                              /* not our address */
    l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 8); f[14 + 20 + 2] ^= 1; CHECK(net_input(&n, f, l) < 0);          /* bad ICMP checksum */
    w.n = 0; int replied = 0, limited = 0;
    for (int i = 0; i < 60; i++) { wire_t t = { 0 }; n.tx_ctx = &t; l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 8); int r = net_input(&n, f, l); replied += r == 0; limited += r == -EBUSY; n.tx_ctx = &w; }
    CHECK(replied <= (int)NET_ECHO_BURST && limited > 0);                                           /* flood is rate limited */
    n.now_ms += 1500; w.n = 0; l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 8); CHECK_EQ(net_input(&n, f, l), 0);   /* window resets */
    n.icmp_echo_enabled = 0; l = icmp_echo(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 8); n.now_ms += 5000; CHECK(net_input(&n, f, l) < 0);   /* policy switch */
}
static void test_ip_hostile(void) {
    wire_t w = { 0 }; net_t n = mkn(MA, IP(10, 0, 0, 5), &w); uint8_t f[400]; uint8_t m[8] = { 8, 0, 0, 0, 0, 0, 0, 0 }; w16(m + 2, net_checksum(m, 8, 0));
    size_t l = ipv4(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 1, m, 8); CHECK_EQ(net_input(&n, f, l), 0);
    uint8_t g[400];
    memcpy(g, f, l); g[14] = 0x65; CHECK(net_input(&n, g, l) < 0);                                  /* version 6 */
    memcpy(g, f, l); g[14] = 0x44; CHECK(net_input(&n, g, l) < 0);                                  /* IHL 4 */
    memcpy(g, f, l); w16(g + 16, 9999); CHECK(net_input(&n, g, l) < 0);                             /* total length beyond frame */
    memcpy(g, f, l); w16(g + 16, 10); CHECK(net_input(&n, g, l) < 0);                               /* total length below header */
    memcpy(g, f, l); g[14 + 8] = 0; CHECK(net_input(&n, g, l) < 0);                                  /* TTL 0 (also checksum) */
    memcpy(g, f, l); w16(g + 20, 0x2000); CHECK(net_input(&n, g, l) < 0);                           /* fragment (MF) */
    memcpy(g, f, l); w16(g + 20, 0x0008); CHECK(net_input(&n, g, l) < 0);                           /* fragment offset */
    memcpy(g, f, l); g[14 + 10] ^= 0xFF; CHECK(net_input(&n, g, l) < 0);                            /* header checksum */
    memcpy(g, f, l); g[14] = 0x4F; CHECK(net_input(&n, g, l) < 0);                                   /* IHL 60 > total */
    CHECK(net_input(&n, f, 14 + 19) < 0); CHECK(net_input(&n, f, 13) < 0); CHECK(net_input(&n, NULL, 100) < 0);
    CHECK(net_input(&n, f, 14 + 1500 + 100) < 0);                                                    /* oversize frame */
    memcpy(g, f, l); memcpy(g, MB, 6); CHECK(net_input(&n, g, l) < 0);                              /* not addressed to us */
    memcpy(g, f, l); w16(g + 12, 0x86DD); CHECK(net_input(&n, g, l) < 0);                           /* IPv6 unsupported */
    uint8_t tcp[20] = { 0 }; l = ipv4(f, MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 6, tcp, 20); CHECK_EQ(net_input(&n, f, l), -ENOSYS);   /* TCP not implemented */
}
static int got; static uint8_t gotb[64]; static uint32_t gotsrc; static uint16_t gotport;
static void on_udp(void *c, uint32_t s, uint16_t p, const uint8_t *d, size_t len) { (void)c; got++; gotsrc = s; gotport = p; memcpy(gotb, d, len < 64 ? len : 64); }
static size_t udp_frame(uint8_t *f, uint32_t src, uint32_t dst, unsigned sp, unsigned dp, const char *data, int cksum) {
    uint8_t u[100]; size_t dl = strlen(data); w16(u, sp); w16(u + 2, dp); w16(u + 4, (unsigned)(8 + dl)); w16(u + 6, 0); memcpy(u + 8, data, dl);
    if (cksum) { uint32_t ps = (src >> 16) + (src & 0xFFFF) + (dst >> 16) + (dst & 0xFFFF) + 17 + (unsigned)(8 + dl); w16(u + 6, net_checksum(u, 8 + dl, ps)); }
    return ipv4(f, MA, MB, src, dst, 17, u, 8 + dl);
}
static void test_udp(void) {
    wire_t w = { 0 }; net_t n = mkn(MA, IP(10, 0, 0, 5), &w); uint8_t f[300]; got = 0;
    CHECK_EQ(net_udp_bind(&n, 5353, on_udp, NULL), 0); CHECK_EQ(net_udp_bind(&n, 5353, on_udp, NULL), -EEXIST); CHECK_EQ(net_udp_bind(&n, 0, on_udp, NULL), -EINVAL);
    for (int i = 1; i < 8; i++) net_udp_bind(&n, (uint16_t)(6000 + i), on_udp, NULL); CHECK_EQ(net_udp_bind(&n, 7000, on_udp, NULL), -ENOSPC);
    size_t l = udp_frame(f, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 4000, 5353, "ping", 1);
    CHECK_EQ(net_input(&n, f, l), 0); CHECK_EQ(got, 1); CHECK(!strncmp((char *)gotb, "ping", 4)); CHECK_EQ(gotsrc, IP(10, 0, 0, 9)); CHECK_EQ(gotport, 4000);
    l = udp_frame(f, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 4000, 5353, "nocksum", 0); CHECK_EQ(net_input(&n, f, l), 0); CHECK_EQ(got, 2);   /* checksum 0 = none (legal for IPv4) */
    l = udp_frame(f, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 4000, 5353, "bad", 1); f[14 + 20 + 8] ^= 1; CHECK(net_input(&n, f, l) < 0); CHECK_EQ(got, 2);
    l = udp_frame(f, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 4000, 5353, "short", 1); w16(f + 14 + 20 + 4, 7); CHECK(net_input(&n, f, l) < 0);       /* UDP len < 8 */
    l = udp_frame(f, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 4000, 5353, "long", 1); w16(f + 14 + 20 + 4, 500); CHECK(net_input(&n, f, l) < 0);       /* UDP len > IP payload */
    w.n = 0; l = udp_frame(f, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 4000, 9999, "closed", 1);
    CHECK(net_input(&n, f, l) < 0); CHECK_EQ(n.stat.udp_unbound, 1); CHECK_EQ(w.n, 1); CHECK_EQ(w.f[0][14 + 20], 3); CHECK_EQ(w.f[0][14 + 21], 3);   /* default deny + ICMP port unreachable */
    w.n = 0; l = udp_frame(f, IP(10, 0, 0, 9), IP(10, 0, 0, 255), 4000, 9999, "bcast", 1); net_input(&n, f, l); CHECK_EQ(w.n, 0);                 /* no unreachable for broadcast */
}
/* two stacks on a virtual wire: ARP resolution, UDP delivery, echo */
typedef struct { net_t *peer; } link_t;
static int link_tx(void *c, const uint8_t *f, size_t len) { link_t *l = c; return net_input(l->peer, f, len) < 0 ? 0 : 0; }
static void test_virtual_nic_pair(void) {
    net_t a, b; link_t la = { &b }, lb = { &a };
    net_init(&a, MA, IP(10, 0, 0, 1) + 1, 0xFFFFFF00u, IP(10, 0, 0, 1), link_tx, &la); net_init(&b, MB, IP(10, 0, 0, 3), 0xFFFFFF00u, IP(10, 0, 0, 1), link_tx, &lb);
    got = 0; net_udp_bind(&b, 7777, on_udp, NULL);
    CHECK_EQ(net_udp_send(&a, IP(10, 0, 0, 3), 7777, 1234, "hello", 5), -EAGAIN);                  /* first send triggers ARP */
    CHECK_EQ(net_udp_send(&a, IP(10, 0, 0, 3), 7777, 1234, "hello", 5), 0);                        /* resolved */
    CHECK_EQ(got, 1); CHECK(!strncmp((char *)gotb, "hello", 5)); CHECK_EQ(gotsrc, IP(10, 0, 0, 2)); CHECK_EQ(gotport, 1234);
    CHECK_EQ(net_udp_send(&a, IP(10, 0, 0, 3), 7777, 1, NULL, 2000), -EMSGSIZE);
    CHECK_EQ(net_udp_send(&a, IP(8, 8, 8, 8), 53, 1, "x", 1), -EAGAIN);                            /* off-subnet goes via the gateway (unresolved here) */
    net_t c; net_init(&c, MA, IP(10, 0, 0, 9), 0xFFFFFF00u, 0, link_tx, &la);
    CHECK_EQ(net_udp_send(&c, IP(8, 8, 8, 8), 53, 1, "x", 1), -EHOSTUNREACH);                       /* no gateway configured */
}

static uint32_t rng = 0xC0FFEE;
static uint32_t rnd(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }
static void test_fuzz(void) {
    wire_t w = { 0 }; net_t n = mkn(MA, IP(10, 0, 0, 5), &w); net_udp_bind(&n, 5353, on_udp, NULL); uint8_t f[1700], g[1700];
    size_t seeds[4], sl[4]; uint8_t sd[4][400];
    sl[0] = icmp_echo(sd[0], MA, MB, IP(10, 0, 0, 9), IP(10, 0, 0, 5), 32); sl[1] = udp_frame(sd[1], IP(10, 0, 0, 9), IP(10, 0, 0, 5), 1, 5353, "fuzzdata", 1);
    sl[2] = arp_frame(sd[2], 1, MB, IP(10, 0, 0, 9), (uint8_t[6]){0}, IP(10, 0, 0, 5), MB); sl[3] = udp_frame(sd[3], IP(10, 0, 0, 9), IP(10, 0, 0, 5), 1, 9, "zzzz", 0); (void)seeds;
    long accepted = 0;
    for (int i = 0; i < 200000; i++) {
        w.n = 0; size_t l;
        if (i % 3 == 0) { l = rnd() % 1700; for (size_t k = 0; k < l; k++) f[k] = (uint8_t)rnd(); if (l >= 6 && rnd() % 2) memcpy(f, MA, 6); }      /* pure noise, sometimes addressed to us */
        else { int s = (int)(rnd() % 4); l = sl[s]; memcpy(f, sd[s], l); int flips = 1 + (int)(rnd() % 4); for (int k = 0; k < flips; k++) f[rnd() % l] ^= (uint8_t)(1u << (rnd() % 8)); if (rnd() % 5 == 0) l = rnd() % (l + 1); }
        memcpy(g, f, l); n.now_ms += rnd() % 50;
        if (net_input(&n, g, l) == 0) accepted++;
        for (int k = 0; k < w.n; k++) CHECK(w.len[k] <= 14 + NET_MTU);                              /* never emit an oversize frame */
    }
    CHECK(accepted > 1000); CHECK(n.stat.rx == 200000);                                              /* ran to completion under ASan/UBSan */
}
int main(void) {
    RUN(test_checksum); RUN(test_arp); RUN(test_icmp_policy); RUN(test_ip_hostile); RUN(test_udp); RUN(test_virtual_nic_pair); RUN(test_fuzz);
    FINISH();
}
