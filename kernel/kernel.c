/* TRINITY Kernel 0.1: screen, interrupts, timer, keyboard and a tiny shell. */
#include <stdint.h>

static volatile uint16_t *const vga = (uint16_t *)0xB8000;
static int cur;
static volatile uint64_t ticks;
static volatile char key;

static void outb(uint16_t p, uint8_t v) { __asm__ volatile("outb %0,%1" : : "a"(v), "Nd"(p)); }
static uint8_t inb(uint16_t p) { uint8_t v; __asm__ volatile("inb %1,%0" : "=a"(v) : "Nd"(p)); return v; }

static void putc(char c) {
    if (c == '\n') cur += 80 - cur % 80;
    else if (c == '\b') vga[--cur] = 0x0B20;
    else vga[cur++] = 0x0B00 | (uint8_t)c;
    if (cur >= 2000) {
        for (int i = 0; i < 1920; i++) vga[i] = vga[i + 80];
        for (int i = 1920; i < 2000; i++) vga[i] = 0x0B20;
        cur = 1920;
    }
}
static void print(const char *s) { while (*s) putc(*s++); }
static void num(uint64_t n) { if (n > 9) num(n / 10); putc('0' + n % 10); }
static void clear(void) { for (int i = 0; i < 2000; i++) vga[i] = 0x0B20; cur = 0; }
static int eq(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }

/* ---- interrupts ---- */
struct frame;
static struct gate { uint16_t lo, sel; uint8_t ist, type; uint16_t mid; uint32_t hi, zero; } idt[256];

__attribute__((interrupt)) static void fault(struct frame *f) {
    (void)f; print("\nTRINITY Kernel panic: CPU exception. Halted.");
    for (;;) __asm__ volatile("cli; hlt");
}
__attribute__((interrupt)) static void timer(struct frame *f) { (void)f; ticks++; outb(0x20, 0x20); }
__attribute__((interrupt)) static void keyboard(struct frame *f) {
    static const char map[58] = "\0\0331234567890-=\b\tqwertyuiop[]\n\0asdfghjkl;'`\0\\zxcvbnm,./\0*\0 ";
    (void)f; uint8_t s = inb(0x60);
    if (s < 58 && map[s]) key = map[s];
    outb(0x20, 0x20);
}
static void gate(int n, void (*h)(struct frame *)) {
    uint64_t a = (uint64_t)h;
    idt[n] = (struct gate){ a, 8, 0, 0x8E, a >> 16, a >> 32, 0 };
}
static void interrupts(void) {
    for (int i = 0; i < 32; i++) gate(i, fault);
    gate(32, timer); gate(33, keyboard);
    struct { uint16_t len; uint64_t base; } __attribute__((packed)) r = { sizeof idt - 1, (uint64_t)idt };
    outb(0x20, 0x11); outb(0xA0, 0x11); outb(0x21, 32); outb(0xA1, 40);   /* remap PIC */
    outb(0x21, 4); outb(0xA1, 2); outb(0x21, 1); outb(0xA1, 1);
    outb(0x21, 0xFC); outb(0xA1, 0xFF);                                   /* timer + keyboard */
    outb(0x43, 0x36); outb(0x40, 11932 & 0xFF); outb(0x40, 11932 >> 8);   /* 100 Hz */
    __asm__ volatile("lidt %0; sti" : : "m"(r));
}

void kmain(uint32_t *info) {
    char line[64]; int n = 0;
    clear(); interrupts();
    print("TRINITY Kernel 0.1 (x86-64)\nType help.\n> ");
    for (;;) {
        __asm__ volatile("hlt");
        char c = key; key = 0;
        if (!c) continue;
        if (c == '\b') { if (n) n--, putc(c); }
        else if (c != '\n') { if (n < 63 && c >= ' ') line[n++] = c, putc(c); }
        else {
            line[n] = 0; n = 0; putc('\n');
            if (eq(line, "help")) print("help mem uptime clear reboot\n");
            else if (eq(line, "mem")) { num((info[2] + 1024) / 1024); print(" MiB reported\n"); }
            else if (eq(line, "uptime")) { num(ticks / 100); print(" s\n"); }
            else if (eq(line, "clear")) clear();
            else if (eq(line, "reboot")) outb(0x64, 0xFE);
            else if (*line) print("unknown command\n");
            print("> ");
        }
    }
}
