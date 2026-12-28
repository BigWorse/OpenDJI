/*
 * fastscan_main.c -- fast RSSI time-series scan 2408..2440 MHz (RC Pro 2.4G hopper), round32-era tool.
 *
 * Sweeps FREQUENCY 0..83 (= 2400..2483 MHz, 1 MHz step), takes one RSSI
 * sample per channel and prints the per-channel maximum once per sweep:
 *
 *     S=5f 5f 60 ... 5e\n         (84 hex values, channel 0..83)
 *
 * RSSISAMPLE is the signal strength in -dBm (0x5f ~ -95 dBm noise floor,
 * 0x20 ~ -32 dBm strong signal).
 *
 * Purpose: prove whether the receiver sees ANY 2.4 GHz energy at all
 * (WiFi APs, the DJI RC, ...) and on which frequencies.
 */
#include <stdint.h>
#include "nrf52840.h"
#include "board.h"

#define SCAN_LO 8u   /* 2408..2440: RC Pro 2.4G activity zone */
#define SCAN_HI 40u

static uint8_t s_buf[64] __attribute__((aligned(4)));
static uint8_t s_max[84];
static char    s_tx[300];

static void delay_loop(volatile uint32_t n)
{
    while (n--) {
        nrf_nop();
    }
}

static void uart_send(const char *p, uint32_t n)
{
    if (n > sizeof(s_tx)) {
        n = (uint32_t)sizeof(s_tx);
    }
    for (uint32_t i = 0; i < n; i++) {
        s_tx[i] = p[i];
    }
    U0_EVENTS_ENDTX = 0;
    U0_TXD_PTR = (uint32_t)(uintptr_t)s_tx;
    U0_TXD_MAXCNT = n;
    U0_TASKS_STARTTX = 1;
    for (uint32_t i = 0; i < 4000000u && !U0_EVENTS_ENDTX; i++) {
        nrf_nop();
    }
    U0_EVENTS_ENDTX = 0;
}

static void uart_init(void)
{
    /* P1.11 = D6 = UART TX (same setup that is proven on this board) */
    GPIO1_PIN_CNF(11u) = 3u;
    GPIO1_OUTSET = 1u << 11;
    U0_ENABLE = 0;
    U0_PSEL_TXD = (1u << 5) | 11u;
    U0_PSEL_RXD = 0xFFFFFFFFu;
    U0_PSEL_RTS = 0xFFFFFFFFu;
    U0_PSEL_CTS = 0xFFFFFFFFu;
    U0_BAUDRATE = 0x10000000u;      /* 1 Mbaud */
    U0_ENABLE = 8u;
    U0_EVENTS_ENDTX = 0;
    U0_EVENTS_TXSTOPPED = 0;
    U0_EVENTS_ERROR = 0;
    U0_INTENCLR = 0xFFFFFFFFu;
}

int main(void)
{
    static const char k_hdr[] = "FASTSCAN 2408-2440MHz\r\n";
    static const char k_hex[] = "0123456789abcdef";
    uint32_t i;

    CLOCK_EVENTS_HFCLKSTARTED = 0;
    CLOCK_TASKS_HFCLKSTART = 1;
    for (i = 0; i < 1000000u && !CLOCK_EVENTS_HFCLKSTARTED; i++) {
        nrf_nop();
    }

    GPIO_OUTSET = (1u << 30) | (1u << 26) | (1u << 6);
    GPIO_PIN_CNF(30) = 3u;
    GPIO_PIN_CNF(26) = 3u;
    GPIO_PIN_CNF(6) = 3u;
    GPIO_DIRSET = (1u << 30) | (1u << 26) | (1u << 6);

    uart_init();
    uart_send(k_hdr, (uint32_t)(sizeof(k_hdr) - 1u));

    /* radio: same PHY as the sniffer, then pure RSSI scanning */
    R_TASKS_DISABLE = 1;
    for (i = 0; i < 10000u && R_STATE != 0u; i++) {
        nrf_nop();
    }
    R_MODE = 0u;                     /* 1 Mbit */
    R_SHORTS = 0x1u;                 /* READY -> START */
    R_PCNF0 = 0x00050008u;
    R_PCNF1 = 0x020400FCu;
    R_CRCCNF = 0x102u;
    R_CRCPOLY = 0x11021u;
    R_CRCINIT = 0xFFFFu;
    R_BASE0 = 0xE7E7E7E7u;
    R_BASE1 = 0x43434343u;
    R_PREFIX0 = 0x23C343E7u;
    R_PREFIX1 = 0x13E363A3u;
    R_RXADDRESSES = 0xFFu;
    R_DATAWHITEIV = 2u;
    R_PACKETPTR = (uint32_t)(uintptr_t)s_buf;
    R_INTENSET = 0u;
    R_EVENTS_READY = 0;
    R_EVENTS_RSSIEND = 0;

    for (;;) {
        for (uint32_t f = SCAN_LO; f <= SCAN_HI; f++) {
            uint32_t v;

            R_TASKS_DISABLE = 1;
            for (i = 0; i < 10000u && R_STATE != 0u; i++) {
                nrf_nop();
            }
            R_EVENTS_READY = 0;
            R_EVENTS_RSSIEND = 0;
            R_FREQUENCY = f;
            R_TASKS_RXEN = 1;
            for (i = 0; i < 20000u && !R_EVENTS_READY; i++) {
                nrf_nop();
            }
            R_EVENTS_READY = 0;
            delay_loop(1500u);       /* short settle (was 15000) */
            R_TASKS_RSSISTART = 1;
            for (i = 0; i < 20000u && !R_EVENTS_RSSIEND; i++) {
                nrf_nop();
            }
            R_EVENTS_RSSIEND = 0;
            v = R_RSSISAMPLE & 0x7Fu;
            s_max[f] = (uint8_t)v;   /* latest sample (not max) */
        }

        /* print: "S=xx xx ... xx\n" (84 values) */
        {
            uint32_t p = 0;
            s_tx[p++] = 'S';
            s_tx[p++] = '=';
            for (uint32_t f = SCAN_LO; f <= SCAN_HI; f++) {
                uint8_t v = s_max[f];
                s_tx[p++] = k_hex[v >> 4];
                s_tx[p++] = k_hex[v & 0xFu];
            }
            s_tx[p++] = '\n';
            uart_send(s_tx, p);
        }

        /* heartbeat: toggle blue LED once per sweep */
        if (GPIO_OUT & (1u << 6)) {
            GPIO_OUTCLR = 1u << 6;
        } else {
            GPIO_OUTSET = 1u << 6;
        }
    }
}
