/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#include "../include/net.h"
#include "../include/kstring.h"
#include "../include/kerrno.h"

#define ETH_HLEN 14u
#define ETH_ARP  0x0806u
#define ETH_IP   0x0800u
static uint16_t rd16(const uint8_t *p) { return (uint16_t)((p[0] << 8) | p[1]); }
static uint32_t rd32(const uint8_t *p) { return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }
static void wr16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static void wr32(uint8_t *p, uint32_t v) { p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v; }
static const uint8_t BCAST[6] = { 255, 255, 255, 255, 255, 255 };

uint16_t net_checksum(const void *data, size_t len, uint32_t seed) {
    const uint8_t *p = data; uint64_t sum = seed;
    while (len > 1) { sum += (uint32_t)((p[0] << 8) | p[1]); p += 2; len -= 2; }
    if (len) sum += (uint32_t)(p[0] << 8);
    while (sum >> 16) sum = (sum & 0xFFFF) + (sum >> 16);
    return (uint16_t)~sum;
}
static uint32_t pseudo(uint32_t src, uint32_t dst, uint8_t proto, uint16_t len) {
    return (src >> 16) + (src & 0xFFFF) + (dst >> 16) + (dst & 0xFFFF) + proto + len;
}

void net_init(net_t *n, const uint8_t mac[6], uint32_t ip, uint32_t mask, uint32_t gw, int (*tx)(void *, const uint8_t *, size_t), void *ctx) {
    memset(n, 0, sizeof *n); memcpy(n->mac, mac, 6); n->ip = ip; n->mask = mask; n->gw = gw; n->tx = tx; n->tx_ctx = ctx; n->icmp_echo_enabled = 1;
}

static void eth_hdr(uint8_t *f, const uint8_t *dst, const uint8_t *src, uint16_t type) { memcpy(f, dst, 6); memcpy(f + 6, src, 6); wr16(f + 12, type); }
static int send_frame(net_t *n, const uint8_t *f, size_t len) { n->stat.tx++; return n->tx ? n->tx(n->tx_ctx, f, len) : -EIO; }

/* ---------------------------------------------------------------- ARP */
static void arp_learn(net_t *n, uint32_t ip, const uint8_t mac[6]) {
    if (ip == 0 || ip == 0xFFFFFFFFu || ((ip ^ n->ip) & n->mask) || ip == n->ip) return;         /* only same-subnet unicast hosts; never ourselves */
    if (!memcmp(mac, BCAST, 6) || (mac[0] & 1)) return;                                            /* never learn group MACs */
    for (uint32_t i = 0; i < NET_ARP_SLOTS; i++) if (n->arp[i].valid && n->arp[i].ip == ip) { memcpy(n->arp[i].mac, mac, 6); return; }
    uint32_t s = n->arp_next++ % NET_ARP_SLOTS;                                                    /* bounded cache, round-robin eviction */
    n->arp[s].ip = ip; memcpy(n->arp[s].mac, mac, 6); n->arp[s].valid = 1; n->stat.arp_learned++;
}
static const uint8_t *arp_lookup(net_t *n, uint32_t ip) { for (uint32_t i = 0; i < NET_ARP_SLOTS; i++) if (n->arp[i].valid && n->arp[i].ip == ip) return n->arp[i].mac; return NULL; }
static int arp_send(net_t *n, uint16_t op, const uint8_t *dmac, uint32_t tip, const uint8_t *tmac) {
    uint8_t f[ETH_HLEN + 28]; eth_hdr(f, op == 1 ? BCAST : dmac, n->mac, ETH_ARP);
    uint8_t *a = f + ETH_HLEN; wr16(a, 1); wr16(a + 2, ETH_IP); a[4] = 6; a[5] = 4; wr16(a + 6, op);
    memcpy(a + 8, n->mac, 6); wr32(a + 14, n->ip); memcpy(a + 18, tmac, 6); wr32(a + 24, tip);
    return send_frame(n, f, sizeof f);
}
static int handle_arp(net_t *n, const uint8_t *f, size_t len) {
    if (len < ETH_HLEN + 28) { n->stat.bad_len++; return -EINVAL; }
    const uint8_t *a = f + ETH_HLEN;
    if (rd16(a) != 1 || rd16(a + 2) != ETH_IP || a[4] != 6 || a[5] != 4) { n->stat.bad_hdr++; return -EINVAL; }
    uint16_t op = rd16(a + 6); uint32_t sip = rd32(a + 14), tip = rd32(a + 24);
    if (op != 1 && op != 2) { n->stat.bad_hdr++; return -EINVAL; }
    if (memcmp(a + 8, f + 6, 6)) { n->stat.bad_hdr++; return -EINVAL; }                            /* ARP sender MAC must equal the Ethernet source */
    if (op == 2 && memcmp(f, n->mac, 6)) { n->stat.not_for_us++; return -EINVAL; }                  /* unsolicited broadcast replies are not trusted */
    arp_learn(n, sip, a + 8);
    if (op == 1 && tip == n->ip && sip != n->ip) return arp_send(n, 2, a + 8, sip, a + 8);
    return 0;
}

/* ---------------------------------------------------------------- IPv4 transmit */
static int ip_send(net_t *n, uint32_t dst, uint8_t proto, const uint8_t *payload, size_t plen) {
    if (plen > NET_MTU - 20) return -EMSGSIZE;
    uint32_t hop = ((dst ^ n->ip) & n->mask) ? n->gw : dst;
    const uint8_t *mac = arp_lookup(n, hop);
    if (!mac) { if (!hop) return -EHOSTUNREACH; arp_send(n, 1, BCAST, hop, (const uint8_t[6]){0}); return -EAGAIN; }
    uint8_t f[ETH_HLEN + NET_MTU]; eth_hdr(f, mac, n->mac, ETH_IP);
    uint8_t *ip = f + ETH_HLEN; ip[0] = 0x45; ip[1] = 0; wr16(ip + 2, (uint16_t)(20 + plen)); wr16(ip + 4, n->ip_id++); wr16(ip + 6, 0x4000);
    ip[8] = 64; ip[9] = proto; wr16(ip + 10, 0); wr32(ip + 12, n->ip); wr32(ip + 16, dst);
    wr16(ip + 10, net_checksum(ip, 20, 0)); memcpy(ip + 20, payload, plen);
    return send_frame(n, f, ETH_HLEN + 20 + plen);
}

int net_udp_send(net_t *n, uint32_t dst_ip, uint16_t dst_port, uint16_t src_port, const void *data, size_t len) {
    if (len > NET_MTU - 28) return -EMSGSIZE;
    uint8_t u[NET_MTU]; wr16(u, src_port); wr16(u + 2, dst_port); wr16(u + 4, (uint16_t)(8 + len)); wr16(u + 6, 0);
    memcpy(u + 8, data, len);
    uint16_t c = net_checksum(u, 8 + len, pseudo(n->ip, dst_ip, 17, (uint16_t)(8 + len)));
    wr16(u + 6, c ? c : 0xFFFF);
    return ip_send(n, dst_ip, 17, u, 8 + len);
}
int net_udp_bind(net_t *n, uint16_t port, net_udp_fn fn, void *ctx) {
    if (!port || !fn) return -EINVAL;
    for (uint32_t i = 0; i < NET_UDP_PORTS; i++) if (n->udp[i].fn && n->udp[i].port == port) return -EEXIST;
    for (uint32_t i = 0; i < NET_UDP_PORTS; i++) if (!n->udp[i].fn) { n->udp[i].port = port; n->udp[i].fn = fn; n->udp[i].ctx = ctx; return 0; }
    return -ENOSPC;
}

/* ---------------------------------------------------------------- IPv4 receive */
static int icmp_unreach(net_t *n, uint32_t dst, const uint8_t *ip, size_t iplen) {
    uint8_t m[8 + 28]; size_t quote = iplen < 28 ? iplen : 28;
    memset(m, 0, 8); m[0] = 3; m[1] = 3; memcpy(m + 8, ip, quote);
    wr16(m + 2, net_checksum(m, 8 + quote, 0));
    return ip_send(n, dst, 1, m, 8 + quote);
}
static int handle_ip(net_t *n, const uint8_t *f, size_t len) {
    if (len < ETH_HLEN + 20) { n->stat.bad_len++; return -EINVAL; }
    const uint8_t *ip = f + ETH_HLEN; size_t avail = len - ETH_HLEN;
    unsigned ihl = (unsigned)(ip[0] & 15) * 4;
    if ((ip[0] >> 4) != 4 || ihl < 20) { n->stat.bad_hdr++; return -EINVAL; }
    size_t total = rd16(ip + 2);
    if (total < ihl || total > avail) { n->stat.bad_len++; return -EINVAL; }                       /* trust neither header nor frame length */
    if (net_checksum(ip, ihl, 0) != 0) { n->stat.bad_cksum++; return -EINVAL; }
    uint32_t src = rd32(ip + 12), dst = rd32(ip + 16);
    if (rd16(ip + 6) & 0x3FFF) { n->stat.fragments++; return -ENOSYS; }                            /* fragments: unsupported, dropped */
    if (ip[8] == 0) { n->stat.bad_hdr++; return -EINVAL; }
    if (src == 0 || src == 0xFFFFFFFFu || (src >> 28) == 0xE || src == n->ip || (src >> 24) == 127) { n->stat.bad_hdr++; return -EINVAL; }   /* spoof guards */
    int bcast = dst == 0xFFFFFFFFu || dst == (n->ip | ~n->mask);
    if (dst != n->ip && !bcast) { n->stat.not_for_us++; return -EINVAL; }
    const uint8_t *pl = ip + ihl; size_t pll = total - ihl;
    if (ip[9] == 1) {                                                                              /* ICMP */
        if (pll < 8 || net_checksum(pl, pll, 0) != 0) { n->stat.bad_cksum++; return -EINVAL; }
        if (pl[0] != 8 || pl[1] != 0 || bcast) { n->stat.unsupported++; return -ENOSYS; }          /* echo request only; never answer broadcasts (smurf) */
        if (!n->icmp_echo_enabled) { n->stat.unsupported++; return -EPERM; }
        if (n->now_ms - n->echo_window_start >= 1000) { n->echo_window_start = n->now_ms; n->echo_in_window = 0; }
        if (++n->echo_in_window > NET_ECHO_BURST) { n->stat.rate_limited++; return -EBUSY; }
        if (pll > NET_MTU - 20) return -EMSGSIZE;
        uint8_t r[NET_MTU]; memcpy(r, pl, pll); r[0] = 0; wr16(r + 2, 0); wr16(r + 2, net_checksum(r, pll, 0));
        arp_learn(n, src, f + 6);
        n->stat.delivered++;
        return ip_send(n, src, 1, r, pll);
    }
    if (ip[9] == 17) {                                                                             /* UDP */
        if (pll < 8) { n->stat.bad_len++; return -EINVAL; }
        size_t ulen = rd16(pl + 4);
        if (ulen < 8 || ulen > pll) { n->stat.bad_len++; return -EINVAL; }
        if (rd16(pl + 6) && net_checksum(pl, ulen, pseudo(src, dst, 17, (uint16_t)ulen)) != 0) { n->stat.bad_cksum++; return -EINVAL; }
        uint16_t dport = rd16(pl + 2);
        for (uint32_t i = 0; i < NET_UDP_PORTS; i++)
            if (n->udp[i].fn && n->udp[i].port == dport) { arp_learn(n, src, f + 6); n->stat.delivered++; n->udp[i].fn(n->udp[i].ctx, src, rd16(pl), pl + 8, ulen - 8); return 0; }
        n->stat.udp_unbound++;                                                                     /* default deny: no listener */
        if (!bcast) { arp_learn(n, src, f + 6); icmp_unreach(n, src, ip, ihl + 8 < total ? ihl + 8 : total); }
        return -ENOENT;
    }
    n->stat.unsupported++;                                                                         /* TCP and everything else: not implemented */
    return -ENOSYS;
}

int net_input(net_t *n, const uint8_t *f, size_t len) {
    n->stat.rx++;
    if (!f || len < ETH_HLEN || len > ETH_HLEN + NET_MTU + 4) { n->stat.bad_len++; return -EINVAL; }
    if (memcmp(f, n->mac, 6) && memcmp(f, BCAST, 6)) { n->stat.not_for_us++; return -EINVAL; }      /* no promiscuous mode, no group MACs */
    uint16_t t = rd16(f + 12);
    if (t == ETH_ARP) return handle_arp(n, f, len);
    if (t == ETH_IP) return handle_ip(n, f, len);
    n->stat.unsupported++;
    return -ENOSYS;
}
