/* Copyright (C) 2026 John Njuguna Wainaina and TRINITY OS contributors */
/* SPDX-License-Identifier: GPL-3.0-only */
#define TRINITY_HOST_TEST 1
#include "testlib.h"
#include "../../include/tfs.h"
#include "../../include/gpt.h"
#include <string.h>

typedef struct { uint8_t *d; uint32_t n; long fail_after, writes; } disk_t;
static int d_read(void *c, uint32_t b, void *buf) { disk_t *k = c; if (b >= k->n) return -EIO; memcpy(buf, k->d + (size_t)b * TFS_BS, TFS_BS); return 0; }
static int d_write(void *c, uint32_t b, const void *buf) {
    disk_t *k = c; if (b >= k->n) return -EIO;
    if (k->fail_after >= 0 && k->writes >= k->fail_after) return -EIO;          /* power is gone: every later write fails */
    k->writes++; memcpy(k->d + (size_t)b * TFS_BS, buf, TFS_BS); return 0;
}
static disk_t mk(uint32_t n) { disk_t k = { calloc(n, TFS_BS), n, -1, 0 }; return k; }
static tfs_dev_t dev(disk_t *k) { tfs_dev_t d = { k, d_read, d_write, k->n }; return d; }
static tfs_fsck_t F;
static int fsck(tfs_t *fs) { return tfs_fsck(fs, 0, &F); }

/* digest of the whole tree: names, modes, sizes, contents */
static uint32_t tree(tfs_t *fs, const char *dir, uint32_t acc) {
    char name[40], path[128]; uint32_t mode;
    for (uint32_t i = 0; tfs_readdir(fs, dir, i, name, sizeof name, &mode) == 0; i++) {
        snprintf(path, sizeof path, "%s%s%s", dir, strcmp(dir, "/") ? "/" : "", name);
        tfs_stat_t st; tfs_stat(fs, path, &st);
        acc = acc * 131 + crc32(path, strlen(path)) + mode * 7 + st.size;
        if (mode == TFS_MODE_DIR) acc = tree(fs, path, acc);
        else { static uint8_t buf[TFS_MAXFILE]; long r = tfs_read(fs, path, 0, buf, sizeof buf); acc = acc * 31 + (r > 0 ? crc32(buf, (size_t)r) : 0); }
    }
    return acc;
}

static void test_basic(void) {
    disk_t k = mk(512); tfs_dev_t d = dev(&k); tfs_t fs;
    CHECK_EQ(tfs_mkfs(&d, 64), 0); CHECK_EQ(tfs_mount(&fs, &d), 0); CHECK_EQ(fsck(&fs), 0);
    CHECK_EQ(F.inodes, 1); CHECK_EQ(F.dirs, 1);
    CHECK_EQ(tfs_create(&fs, "/etc", TFS_MODE_DIR), 0); CHECK_EQ(tfs_create(&fs, "/etc/motd", TFS_MODE_FILE), 0);
    CHECK_EQ(tfs_write(&fs, "/etc/motd", 0, "hello trinity", 13), 13);
    char buf[64] = { 0 };
    CHECK_EQ(tfs_read(&fs, "/etc/motd", 0, buf, 64), 13); CHECK(!strcmp(buf, "hello trinity"));
    CHECK_EQ(tfs_write(&fs, "/etc/motd", 6, "TRINITY", 7), 7);                     /* overwrite in place */
    memset(buf, 0, 64); tfs_read(&fs, "/etc/motd", 0, buf, 64); CHECK(!strcmp(buf, "hello TRINITY"));
    CHECK_EQ(tfs_read(&fs, "/etc/motd", 100, buf, 8), 0);
    tfs_stat_t st; CHECK_EQ(tfs_stat(&fs, "/etc/motd", &st), 0); CHECK_EQ(st.size, 13); CHECK_EQ(st.mode, TFS_MODE_FILE);
    char nm[40]; uint32_t mo; CHECK_EQ(tfs_readdir(&fs, "/", 0, nm, sizeof nm, &mo), 0); CHECK(!strcmp(nm, "etc") && mo == TFS_MODE_DIR);
    CHECK_EQ(tfs_readdir(&fs, "/", 1, nm, sizeof nm, &mo), -ENOENT);
    CHECK_EQ(fsck(&fs), 0); CHECK_EQ(F.files, 1); CHECK_EQ(F.dirs, 2);
    tfs_t fs2; CHECK_EQ(tfs_mount(&fs2, &d), 0);                                  /* persists across remount */
    memset(buf, 0, 64); tfs_read(&fs2, "/etc/motd", 0, buf, 64); CHECK(!strcmp(buf, "hello TRINITY"));
    free(k.d);
}

static void test_errors(void) {
    disk_t k = mk(512); tfs_dev_t d = dev(&k); tfs_t fs; tfs_mkfs(&d, 64); tfs_mount(&fs, &d);
    tfs_create(&fs, "/a", TFS_MODE_DIR); tfs_create(&fs, "/a/f", TFS_MODE_FILE);
    CHECK_EQ(tfs_create(&fs, "/a", TFS_MODE_DIR), -EEXIST);
    CHECK_EQ(tfs_create(&fs, "/nope/x", TFS_MODE_FILE), -ENOENT);
    CHECK_EQ(tfs_create(&fs, "/a/f/x", TFS_MODE_FILE), -ENOTDIR);
    CHECK_EQ(tfs_create(&fs, "relative", TFS_MODE_FILE), -EINVAL);
    CHECK_EQ(tfs_create(&fs, "/a/../b", TFS_MODE_FILE), -EINVAL);
    CHECK_EQ(tfs_create(&fs, "/a/./b", TFS_MODE_FILE), -EINVAL);
    CHECK_EQ(tfs_create(&fs, "/", TFS_MODE_FILE), -EINVAL);
    CHECK_EQ(tfs_create(&fs, "/aaaaaaaaaaaaaaaaaaaaaaaaaaaa", TFS_MODE_FILE), -ENAMETOOLONG);
    CHECK_EQ(tfs_create(&fs, "/aaaaaaaaaaaaaaaaaaaaaaaaaaa", TFS_MODE_FILE), 0);       /* exactly 27 is fine */
    CHECK_EQ(tfs_create(&fs, "/x", 7), -EINVAL);
    CHECK_EQ(tfs_create(&fs, "/1/2/3/4/5/6/7/8/9", TFS_MODE_FILE), -EINVAL);               /* depth limit */
    CHECK_EQ(tfs_write(&fs, "/a", 0, "x", 1), -EISDIR); CHECK_EQ(tfs_read(&fs, "/a", 0, (char[4]){0}, 4), -EISDIR);
    CHECK_EQ(tfs_write(&fs, "/a/f", 5, "x", 1), -EINVAL);                                  /* no sparse files */
    CHECK_EQ(tfs_write(&fs, "/a/f", 0, "x", TFS_MAXFILE + 1), -EFBIG);
    CHECK_EQ(tfs_write(&fs, "/missing", 0, "x", 1), -ENOENT);
    CHECK_EQ(tfs_unlink(&fs, "/a"), -ENOTEMPTY);
    CHECK_EQ(tfs_unlink(&fs, "/missing"), -ENOENT);
    CHECK_EQ(tfs_unlink(&fs, "/"), -EINVAL);
    CHECK_EQ(tfs_rename(&fs, "/a", "/a/b"), -EINVAL);                                      /* into itself */
    tfs_create(&fs, "/a/d", TFS_MODE_DIR);
    CHECK_EQ(tfs_rename(&fs, "/a", "/a/d/z"), -EINVAL);                                    /* below itself */
    CHECK_EQ(tfs_rename(&fs, "/a/f", "/a/d"), -EEXIST);
    CHECK_EQ(tfs_rename(&fs, "/nope", "/y"), -ENOENT);
    CHECK_EQ(fsck(&fs), 0);
    free(k.d);
}

static void test_big_and_space(void) {
    disk_t k = mk(512); tfs_dev_t d = dev(&k); tfs_t fs; tfs_mkfs(&d, 64); tfs_mount(&fs, &d);
    tfs_create(&fs, "/warm", TFS_MODE_FILE); tfs_unlink(&fs, "/warm");                  /* the root directory keeps its first block */
    tfs_fsck_t base; tfs_fsck(&fs, 0, &base);
    static uint8_t w[TFS_MAXFILE], r[TFS_MAXFILE];
    for (uint32_t i = 0; i < sizeof w; i++) w[i] = (uint8_t)(i * 7 + (i >> 8));
    tfs_create(&fs, "/big", TFS_MODE_FILE);
    CHECK_EQ(tfs_write(&fs, "/big", 0, w, sizeof w), (long)sizeof w);                      /* uses the indirect block */
    CHECK_EQ(tfs_read(&fs, "/big", 0, r, sizeof r), (long)sizeof r); CHECK(!memcmp(w, r, sizeof w));
    memset(r, 0, sizeof r); CHECK_EQ(tfs_read(&fs, "/big", 1000, r, 3000), 3000); CHECK(!memcmp(r, w + 1000, 3000));
    CHECK_EQ(fsck(&fs), 0);
    CHECK_EQ(tfs_write(&fs, "/big", sizeof w, "x", 1), -EFBIG);
    CHECK_EQ(tfs_unlink(&fs, "/big"), 0); CHECK_EQ(fsck(&fs), 0); CHECK_EQ(F.blocks_used, base.blocks_used);   /* all blocks returned */
    disk_t t = mk(96); tfs_dev_t td = dev(&t); tfs_t ts; tfs_mkfs(&td, 16); tfs_mount(&ts, &td);   /* tiny disk: run it out of space */
    int n = 0, r2 = 0; char nm[16];
    for (; n < 200 && !r2; n++) { snprintf(nm, sizeof nm, "/f%d", n); r2 = tfs_create(&ts, nm, TFS_MODE_FILE); if (!r2) r2 = (int)(tfs_write(&ts, nm, 0, w, 20000) < 20000 ? -ENOSPC : 0); }
    CHECK(r2 == -ENOSPC); CHECK(n > 1);
    CHECK_EQ(fsck(&ts), 0);                                                                  /* a full disk is still consistent */
    CHECK_EQ(tfs_unlink(&ts, "/f0"), 0); CHECK_EQ(fsck(&ts), 0);
    free(k.d); free(t.d);
}

typedef void (*op_t)(tfs_t *);
static void op_create_write(tfs_t *f) { tfs_create(f, "/new", TFS_MODE_FILE); tfs_write(f, "/new", 0, "0123456789", 10); }
static void op_big_write(tfs_t *f) { static uint8_t b[3000]; memset(b, 0x5A, sizeof b); tfs_write(f, "/keep", 0, b, sizeof b); }
static void op_rename(tfs_t *f) { tfs_rename(f, "/keep", "/d/moved"); }
static void op_unlink(tfs_t *f) { tfs_unlink(f, "/keep"); }
static void op_mkdir_fill(tfs_t *f) { for (int i = 0; i < 20; i++) { char p[32]; snprintf(p, sizeof p, "/d/e%d", i); tfs_create(f, p, TFS_MODE_FILE); } }
static void op_rmdir(tfs_t *f) { tfs_unlink(f, "/d"); }

static void test_crash_atomicity(void) {
    op_t ops[] = { op_create_write, op_big_write, op_rename, op_unlink, op_mkdir_fill, op_rmdir };
    const char *names[] = { "create+write", "big write", "rename", "unlink", "dir growth", "rmdir" };
    for (size_t o = 0; o < ARRAY_LEN(ops); o++) {
        disk_t base = mk(512); tfs_dev_t bd = dev(&base); tfs_t fs; tfs_mkfs(&bd, 64); tfs_mount(&fs, &bd);
        tfs_create(&fs, "/d", TFS_MODE_DIR); tfs_create(&fs, "/keep", TFS_MODE_FILE); tfs_write(&fs, "/keep", 0, "old contents", 12);
        if (ops[o] == op_rmdir) tfs_unlink(&fs, "/keep");
        uint32_t before = tree(&fs, "/", 0);
        disk_t full = mk(512); memcpy(full.d, base.d, 512 * TFS_BS); tfs_dev_t fd = dev(&full); tfs_t ff; tfs_mount(&ff, &fd);
        ops[o](&ff); uint32_t after = tree(&ff, "/", 0), total = (uint32_t)full.writes;
        CHECK(after != before);
        int atomic = 1, clean = 1, onlyold = 0, onlynew = 0;
        for (uint32_t n = 0; n <= total; n++) {
            disk_t c = mk(512); memcpy(c.d, base.d, 512 * TFS_BS); tfs_dev_t cd = dev(&c); tfs_t cf; tfs_mount(&cf, &cd);
            c.fail_after = n; c.writes = 0; ops[o](&cf);                                   /* power cut after n writes */
            c.fail_after = -1; tfs_t rf;
            if (tfs_mount(&rf, &cd)) { atomic = 0; free(c.d); continue; }
            if (fsck(&rf)) clean = 0;
            uint32_t t = tree(&rf, "/", 0);
            if (t == before) onlyold++; else if (t == after) onlynew++;
            if (t != before && t != after && ops[o] != op_big_write && ops[o] != op_mkdir_fill && ops[o] != op_create_write) atomic = 0;   /* these are several transactions: intermediate states are valid */
            free(c.d);
        }
        printf("  crash test %-14s: %u cut points, old=%d new=%d\n", names[o], total + 1, onlyold, onlynew);
        CHECK(atomic); CHECK(clean); CHECK(onlyold > 0); CHECK(onlynew > 0);
        free(base.d); free(full.d);
    }
}

static void test_journal_tamper(void) {
    disk_t k = mk(512); tfs_dev_t d = dev(&k); tfs_t fs; tfs_mkfs(&d, 64); tfs_mount(&fs, &d);
    uint32_t before = tree(&fs, "/", 0);
    /* commit point passed but home writes did not happen -> mount must replay */
    k.fail_after = k.writes + 3 + 1 + 0; k.writes = 0;
    uint32_t trial = 0; int replayed = 0;
    for (trial = 0; trial < 40 && !replayed; trial++) {
        disk_t c = mk(512); memcpy(c.d, k.d, 512 * TFS_BS); tfs_dev_t cd = dev(&c); tfs_t cf; tfs_mount(&cf, &cd);
        c.fail_after = trial; c.writes = 0; tfs_create(&cf, "/t", TFS_MODE_FILE); c.fail_after = -1;
        tfs_t rf; tfs_mount(&rf, &cd);
        if (rf.replayed) {
            replayed = 1; CHECK(tfs_stat(&rf, "/t", &(tfs_stat_t){0}) == 0); CHECK_EQ(fsck(&rf), 0);
            /* now corrupt the same journal payload before mounting: nothing may be replayed, old state stays */
            disk_t e = mk(512); memcpy(e.d, k.d, 512 * TFS_BS); tfs_dev_t ed = dev(&e); tfs_t ef; tfs_mount(&ef, &ed);
            e.fail_after = trial; e.writes = 0; tfs_create(&ef, "/t", TFS_MODE_FILE); e.fail_after = -1;
            e.d[(size_t)(rf.sb.jstart + 1) * TFS_BS + 5] ^= 0xFF;
            tfs_t xf; CHECK_EQ(tfs_mount(&xf, &ed), 0); CHECK_EQ(xf.replayed, 0);
            CHECK_EQ(tree(&xf, "/", 0), before); CHECK_EQ(tfs_stat(&xf, "/t", &(tfs_stat_t){0}), -ENOENT);
            e.d[(size_t)(rf.sb.jstart) * TFS_BS + 9] ^= 0xFF;                               /* garbage header too */
            CHECK_EQ(tfs_mount(&xf, &ed), 0); CHECK_EQ(fsck(&xf), 0);
            free(e.d);
        }
        free(c.d);
    }
    CHECK(replayed);
    free(k.d);
}

static void test_fsck_detects(void) {
    disk_t k = mk(512); tfs_dev_t d = dev(&k); tfs_t fs; tfs_mkfs(&d, 64); tfs_mount(&fs, &d);
    tfs_create(&fs, "/f", TFS_MODE_FILE); tfs_write(&fs, "/f", 0, "abc", 3);
    CHECK_EQ(fsck(&fs), 0);
    uint32_t b = fs.sb.data_start + 100;                                                        /* leak: marked used, referenced by nobody */
    k.d[(size_t)(fs.sb.bmap_start + b / 4096) * TFS_BS + (b / 8) % TFS_BS] |= (uint8_t)(1u << (b % 8));
    CHECK(fsck(&fs) > 0); CHECK_EQ(F.leaked, 1);
    CHECK_EQ(tfs_fsck(&fs, 1, &F), 0); CHECK_EQ(fsck(&fs), 0);                                  /* repair fixes it */
    /* orphan inode (allocated, no directory entry) */
    uint8_t *it = k.d + (size_t)(fs.sb.itab_start + 5 / 8) * TFS_BS + (5 % 8) * 64; it[0] = TFS_MODE_FILE; it[2] = 1;
    CHECK(fsck(&fs) > 0); CHECK_EQ(tfs_fsck(&fs, 1, &F), 0); CHECK_EQ(fsck(&fs), 0);
    /* two inodes claim one block (structural: not auto-repaired) */
    tfs_create(&fs, "/g", TFS_MODE_FILE); tfs_write(&fs, "/g", 0, "zzz", 3);
    tfs_stat_t sf, sg; tfs_stat(&fs, "/f", &sf); tfs_stat(&fs, "/g", &sg);
    memcpy(k.d + (size_t)(fs.sb.itab_start + sg.ino / 8) * TFS_BS + (sg.ino % 8) * 64 + 8, k.d + (size_t)(fs.sb.itab_start + sf.ino / 8) * TFS_BS + (sf.ino % 8) * 64 + 8, 4);
    CHECK(tfs_fsck(&fs, 1, &F) > 0);
    free(k.d);
}

static void test_mount_rejects(void) {
    disk_t k = mk(512); tfs_dev_t d = dev(&k); tfs_t fs; tfs_mkfs(&d, 64);
    CHECK_EQ(tfs_mkfs(&d, 4), -EINVAL); { disk_t s = mk(32); tfs_dev_t sd = dev(&s); CHECK_EQ(tfs_mkfs(&sd, 64), -EINVAL); free(s.d); }
    for (int off = 0; off < 44; off++) {                                                          /* any single-byte superblock corruption is refused */
        k.d[off] ^= 0x40; CHECK_EQ(tfs_mount(&fs, &d), -EINVAL); k.d[off] ^= 0x40;
    }
    CHECK_EQ(tfs_mount(&fs, &d), 0);
    tfs_dev_t wrong = d; wrong.nblocks = 256; CHECK_EQ(tfs_mount(&fs, &wrong), -EINVAL);
    free(k.d);
}

static uint32_t rng = 0x12345678;
static uint32_t rnd(void) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng; }
static void test_fuzz_metadata(void) {
    disk_t base = mk(512); tfs_dev_t bd = dev(&base); tfs_t fs; tfs_mkfs(&bd, 64); tfs_mount(&fs, &bd);
    tfs_create(&fs, "/d", TFS_MODE_DIR); for (int i = 0; i < 10; i++) { char p[16]; snprintf(p, sizeof p, "/d/f%d", i); tfs_create(&fs, p, TFS_MODE_FILE); tfs_write(&fs, p, 0, "data data data", 14); }
    static uint8_t big[20000]; tfs_create(&fs, "/big", TFS_MODE_FILE); tfs_write(&fs, "/big", 0, big, sizeof big);
    int mounted = 0;
    for (int it = 0; it < 3000; it++) {                                                           /* corrupt metadata randomly; nothing may crash or hang */
        disk_t c = mk(512); memcpy(c.d, base.d, 512 * TFS_BS); tfs_dev_t cd = dev(&c);
        int nflip = 1 + (int)(rnd() % 6);
        for (int j = 0; j < nflip; j++) c.d[(size_t)(rnd() % fs.sb.data_start) * TFS_BS + rnd() % TFS_BS] ^= (uint8_t)(1u << (rnd() % 8));
        if (rnd() % 4 == 0) c.d[(size_t)(fs.sb.data_start + rnd() % 8) * TFS_BS + rnd() % TFS_BS] = (uint8_t)rnd();
        tfs_t m; if (tfs_mount(&m, &cd)) { free(c.d); continue; }
        mounted++;
        char nm[40]; uint32_t mo; static uint8_t buf[TFS_MAXFILE];
        for (uint32_t i = 0; i < 20 && tfs_readdir(&m, "/d", i, nm, sizeof nm, &mo) == 0; i++) { char p[80]; snprintf(p, sizeof p, "/d/%s", nm); tfs_read(&m, p, 0, buf, sizeof buf); }
        tfs_read(&m, "/big", 0, buf, sizeof buf); tfs_write(&m, "/big", 0, "zz", 2); tfs_create(&m, "/d/new", TFS_MODE_FILE);
        tfs_rename(&m, "/d/f1", "/d/g1"); tfs_unlink(&m, "/d/f2"); tfs_unlink(&m, "/big"); tfs_fsck(&m, 0, &F); tfs_fsck(&m, 1, &F);
        free(c.d);
    }
    CHECK(mounted > 100);                                                                        /* most flips hit unused/benign bytes */
    free(base.d);
}

int main(void) {
    RUN(test_basic); RUN(test_errors); RUN(test_big_and_space); RUN(test_crash_atomicity);
    RUN(test_journal_tamper); RUN(test_fsck_detects); RUN(test_mount_rejects); RUN(test_fuzz_metadata);
    FINISH();
}
