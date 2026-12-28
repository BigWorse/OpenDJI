/* swd_main.c -- SWD bit-bang host for the XIAO nRF52840 (Seeed).
 *
 * Purpose: dump the goggles' nRF52810 RAM / FICR through SWD so we can read
 * the GFSK seed (id7 at 0x20000041, slot key at 0x20004048, conninfo, ...).
 *
 * Wiring (XIAO nRF52840 -> goggles nRF52810):
 *   D1  (P0.03) = SWCLK  -> nRF52810 SWDCLK (ball 25)
 *   D2  (P0.28) = SWDIO  -> nRF52810 SWDIO  (ball 26)
 *   GND         = GND    -> GND
 *   (optionally VDD 3V3 -> target VDD for level reference; SWDIO has pull-up)
 *
 * Output: UART TX = D6 (P1.11), 1 Mbaud.  Prints:
 *   - DP IDCODE, CTRL/STAT
 *   - AP CSW readback
 *   - FICR DEVICEID (0x10000100) and a RAM dump 0x20000000..0x20000400
 *     plus the interesting slots (id7/id8/slot keys/conninfo).
 *
 * Commands on UART RX (optional, single bytes):
 *   'd' -> dump again
 *   'r' -> reboot target (SYSRESETREQ via AIRCR)
 *
 * No CMSIS/SDK; reuses hw_nrf52840.c only for UART + clock + delay.
 */

#include <stdint.h>
#include <stdbool.h>
#include "hw.h"
#include "nrf52840.h"

/* ---- pins ---- */
#define SWCLK_PIN   3u    /* D1 = P0.03 */
#define SWDIO_PIN   28u   /* D2 = P0.28 */

static inline void clk_set(int v)  { if (v) GPIO_OUTSET = (1u << SWCLK_PIN); else GPIO_OUTCLR = (1u << SWCLK_PIN); }
static inline void io_set(int v)   { if (v) GPIO_OUTSET = (1u << SWDIO_PIN); else GPIO_OUTCLR = (1u << SWDIO_PIN); }
static inline int  io_get(void)    { return (int)((GPIO_IN >> SWDIO_PIN) & 1u); }
static inline void io_dir(int out) { GPIO_PIN_CNF(SWDIO_PIN) = out ? 3u : 0xCu; } /* 3=out, C=in pullup */

static void dly(void) { hw_delay_us(1); }

/* ---- bit banging ---- */
static void wbit(int b)
{
    io_set(b);
    dly();
    clk_set(1); dly();
    clk_set(0); dly();
}

static int rbit(void)
{
    io_dir(0);
    dly();
    clk_set(1); dly();
    int v = io_get();
    clk_set(0); dly();
    return v;
}

static void line_reset(void)
{
    io_dir(1);
    io_set(1);
    for (int i = 0; i < 60; i++) { clk_set(1); dly(); clk_set(0); dly(); }
    io_set(0);
    dly(); dly();
}

static void jtag_to_swd(void)
{
    io_dir(1);
    for (int i = 0; i < 16; i++) wbit((0xE79E >> i) & 1);
    line_reset();
}

/* request: 1 start, APnDP, RnW, A2, A3, parity, 0, 1 park */
static int swd_xfer(int ap, int rnw, int a2, int a3, uint32_t *data)
{
    int par = ap ^ rnw ^ a2 ^ a3;
    int req = 1 | (ap << 1) | (rnw << 2) | (a2 << 3) | (a3 << 4) | (par << 5) | (1 << 7);
    int ack;

    io_dir(1);
    for (int i = 0; i < 8; i++) wbit((req >> i) & 1);

    /* turnaround */
    io_dir(0);
    clk_set(1); dly(); clk_set(0); dly();

    ack = 0;
    for (int i = 0; i < 3; i++) ack |= rbit() << i;

    if (ack != 1) {
        /* not OK: release line, idle, report */
        io_dir(1); io_set(1);
        for (int i = 0; i < 6; i++) { clk_set(1); dly(); clk_set(0); dly(); }
        return -(ack == 2 ? 2 : (ack == 4 ? 4 : 1));
    }

    if (rnw) {
        uint32_t v = 0;
        int p = 0;
        for (int i = 0; i < 32; i++) { int b = rbit(); v |= (uint32_t)b << i; p ^= b; }
        int rp = rbit();
        /* turnaround + idle */
        clk_set(1); dly(); clk_set(0); dly();
        io_dir(1); io_set(1);
        for (int i = 0; i < 2; i++) { clk_set(1); dly(); clk_set(0); dly(); }
        *data = v;
        return (rp != p) ? 0x100 : 0;
    } else {
        /* turnaround, then host drives 32 data + parity */
        clk_set(1); dly(); clk_set(0); dly();
        io_dir(1);
        uint32_t v = *data;
        int p = 0;
        for (int i = 0; i < 32; i++) { int b = (v >> i) & 1; p ^= b; wbit(b); }
        wbit(p);
        wbit(1); wbit(1);
        return 0;
    }
}

/* ---- printing helpers ---- */
static void put(const char *s)
{
    uint32_t n = 0;
    while (s[n]) n++;
    hw_uart_send_blocking((const uint8_t *)s, n);
}

static void put_hex32(uint32_t v)
{
    static const char hx[] = "0123456789abcdef";
    char b[11];
    b[0] = '0'; b[1] = 'x';
    for (int i = 0; i < 8; i++) b[2 + i] = hx[(v >> (28 - 4 * i)) & 0xF];
    b[10] = 0;
    put(b);
}

static void put_dec(uint32_t v)
{
    char b[12];
    int i = 11;
    b[i] = 0;
    if (v == 0) { b[--i] = '0'; }
    while (v) { b[--i] = (char)('0' + (v % 10)); v /= 10; }
    put(&b[i]);
}

/* ---- DP/AP access ---- */
static int dp_read(int a2, int a3, uint32_t *v)  { return swd_xfer(0, 1, a2, a3, v); }
static int dp_write(int a2, int a3, uint32_t v)  { return swd_xfer(0, 0, a2, a3, &v); }
static int ap_read(int a2, int a3, uint32_t *v)  { return swd_xfer(1, 1, a2, a3, v); }
static int ap_write(int a2, int a3, uint32_t v)  { return swd_xfer(1, 0, a2, a3, &v); }
#define DP_CTRLSTAT  1, 1
#define DP_SELECT    2, 0
#define DP_RDBUFF    3, 1
#define AP_CSW       0, 0
#define AP_TAR       0, 1
#define AP_DRW       3, 1

static int ap_mem_read(uint32_t addr, uint32_t *out)
{
    uint32_t dummy = 0, v = 0;
    int rc;
    if ((rc = ap_write(AP_TAR, addr)) != 0) return rc;
    if ((rc = ap_read(AP_DRW, &dummy)) != 0) return rc;
    if ((rc = dp_read(DP_RDBUFF, &v)) != 0) return rc;
    *out = v;
    return 0;
}

static int ap_mem_write(uint32_t addr, uint32_t val)
{
    int rc;
    if ((rc = ap_write(AP_TAR, addr)) != 0) return rc;
    if ((rc = ap_write(AP_DRW, val)) != 0) return rc;
    return 0;
}

static int swd_connect(void)
{
    uint32_t v = 0;
    int rc;

    line_reset();
    jtag_to_swd();

    rc = dp_read(0, 0, &v);       /* DPIDR */
    put("DPIDR rc="); put_dec((uint32_t)(rc & 0xFF)); put(" v="); put_hex32(v); put("\r\n");
    if (rc != 0) return rc;

    rc = dp_write(DP_CTRLSTAT, 0x50000000u);
    put("CTRLSTAT wr rc="); put_dec((uint32_t)(rc & 0xFF)); put("\r\n");

    rc = dp_read(DP_CTRLSTAT, &v);
    put("CTRLSTAT rd rc="); put_dec((uint32_t)(rc & 0xFF)); put(" v="); put_hex32(v); put("\r\n");

    rc = dp_write(DP_SELECT, 0);
    put("SELECT rc="); put_dec((uint32_t)(rc & 0xFF)); put("\r\n");

    rc = ap_write(AP_CSW, 0x23000052u);
    put("CSW wr rc="); put_dec((uint32_t)(rc & 0xFF)); put("\r\n");

    rc = ap_read(AP_CSW, &v);
    put("CSW rd rc="); put_dec((uint32_t)(rc & 0xFF)); put(" v="); put_hex32(v); put("\r\n");

    return 0;
}

static void dump_mem(uint32_t base, uint32_t nwords)
{
    put("--- dump "); put_hex32(base); put(" ---\r\n");
    for (uint32_t i = 0; i < nwords; i++) {
        uint32_t addr = base + i * 4u;
        uint32_t v = 0;
        int rc = ap_mem_read(addr, &v);
        put_hex32(addr); put(": ");
        if (rc == 0) put_hex32(v); else { put("ERR "); put_dec((uint32_t)(rc & 0xFF)); }
        put(((i & 3u) == 3u) ? "\r\n" : "  ");
        if ((i & 3u) == 3u) hw_uart_flush_blocking();
    }
    put("\r\n");
}

int main(void)
{
    static radio_cfg_t cfg;
    cfg.n_ch = 1; cfg.ch[0] = 2; cfg.mode = 1; cfg.whitening = 0x40;
    cfg.crc_cfg = 2; cfg.fmt = 1; cfg.statlen = 61; cfg.maxlen = 252;
    cfg.dwell_us = 1500; cfg.base0 = 0x7703d857u; cfg.base1 = 0;
    cfg.prefix0 = 0x23C343E7u; cfg.prefix1 = 0x13E363A5u; cfg.rxaddresses = 1;

    hw_init(&cfg);

    /* SWD pins */
    GPIO_OUTCLR = (1u << SWCLK_PIN) | (1u << SWDIO_PIN);
    GPIO_DIRSET = (1u << SWCLK_PIN);
    GPIO_PIN_CNF(SWCLK_PIN) = 3u;
    GPIO_PIN_CNF(SWDIO_PIN) = 3u;
    GPIO_OUTSET = (1u << SWDIO_PIN);

    put("\r\n=== XIAO SWD probe ===\r\n");
    put("SWCLK=D1(P0.03) SWDIO=D2(P0.28) UART=D6 1M\r\n");

    for (int attempt = 0; attempt < 3; attempt++) {
        put("--- connect try "); put_dec((uint32_t)attempt); put(" ---\r\n");
        if (swd_connect() == 0) break;
    }

    {
        uint32_t v = 0;
        int rc = ap_mem_read(0x10000100u, &v);
        put("FICR DEVICEID rc="); put_dec((uint32_t)(rc & 0xFF)); put(" v="); put_hex32(v); put("\r\n");
        if (rc == 0) {
            rc = ap_mem_read(0x20000000u, &v);
            put("RAM[0x20000000] rc="); put_dec((uint32_t)(rc & 0xFF)); put(" v="); put_hex32(v); put("\r\n");
        }
    }

    put("ready. 'd'=dump, 'r'=reset target\r\n");
    for (;;) {
        int c = hw_uart_read_byte();
        if (c == 'd') {
            dump_mem(0x20000000u, 0x100);   /* 0x20000000..0x20000400 */
            dump_mem(0x20004000u, 0x40);    /* conninfo / slot keys */
            dump_mem(0x20004900u, 0x40);    /* ring / buffers */
        } else if (c == 'r') {
            uint32_t v = 0;
            put("reset target...\r\n");
            ap_mem_write(0xE000ED0Cu, 0x05FA0004u);   /* AIRCR SYSRESETREQ */
            (void)v;
            put("done\r\n");
        }
        hw_uart_poll();
    }
    return 0;
}
