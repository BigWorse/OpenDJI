/* board.h -- board + build configuration for the nRF52840 2.4G ESB sniffer.
 *
 * Default target: nRF52840-DK (PCA10056) whose on-board J-Link exposes the
 * UART as a Virtual COM Port, so no USB stack is needed on the device.
 *
 * For a bare nRF52840 module (e.g. HolyIOT / MinewSemi / E73) wire:
 *     P0.06 (TXD) -> USB-TTL RX      P0.08 (RXD) -> USB-TTL TX      GND -> GND
 * and set BOARD_UART_HAS_RX to 0 if you only need the one-way output.
 *
 * ------------------------------------------------------------------------
 * XIAO nRF52840 profile (BOARD_XIAO_NRF52840, Seeed-compatible UF2 layout):
 *   app is linked at 0x27000 (after SoftDevice S140 7.3.0), see
 *   nrf52840_bl.ld.  Pins used here:
 *     UART TX = D6 (P1.11)   -> USB-TTL RX
 *     UART RX = D7 (P1.12)   (optional; disabled in this profile)
 *     LED_RX   = P0.30 (green)
 *     LED_PAIR = P0.26 (red)
 *     LED_SCAN = P0.06 (blue)
 *   All three LEDs are common-anode (active low), same as the DK.
 * ------------------------------------------------------------------------
 */
#ifndef BOARD_H
#define BOARD_H

/* ---------------- UART (record output + command input) ---------------- */
/* BAUDRATE register value = round(2^32 * baud / 16 MHz), which is the encoding
 * the nRF52840 PS uses for the documented rates.  Verified instance:
 * 1 Mbaud -> 0x10000000 exactly, 250 kbaud -> 0x04000000.  The PS table also
 * lists 921600 -> 0x0EBED000 and 115200 -> 0x01D7E000. */
#define BOARD_UART_BAUD_1M      0x10000000u
#define BOARD_UART_BAUD_921600  0x0EBED000u
#define BOARD_UART_BAUD_115200  0x01D7E000u

#ifndef BOARD_UART_BAUD
#define BOARD_UART_BAUD         BOARD_UART_BAUD_1M
#endif

#if defined(BOARD_XIAO_NRF52840)
/* PSEL encoding: bit5 = PORT (1 = P1), bits 4:0 = PIN, bit31 = 0 (connected) */
#define BOARD_UART_TXD_PIN      ((1u << 5) | 11u)   /* P1.11 = D6 */
#define BOARD_UART_RXD_PIN      ((1u << 5) | 12u)   /* P1.12 = D7 */
#define BOARD_UART_HAS_RX       1                   /* RX enabled: FTDI TXD -> D7 */

#define BOARD_LED_RX            30u                 /* P0.30 green */
#define BOARD_LED_PAIR          26u                 /* P0.26 red   */
#define BOARD_LED_SCAN          6u                  /* P0.06 blue  */
#else
#define BOARD_UART_TXD_PIN      6u       /* P0.06 - nRF52840-DK VCOM TX  */
#define BOARD_UART_RXD_PIN      8u       /* P0.08 - nRF52840-DK VCOM RX  */
#define BOARD_UART_HAS_RX       1

/* ---------------- LEDs (PCA10056: LED1..LED4 active low) -------------- */
#define BOARD_LED_RX            13u      /* P0.13 blip on every packet    */
#define BOARD_LED_PAIR          14u      /* P0.14 on when a pair frame hit*/
#define BOARD_LED_SCAN          15u      /* P0.15 toggles on each hop     */
#endif

#define BOARD_NUM_LEDS          3

/* ---------------- RADIO defaults (verbatim from the DJI nRF52810 fw) --- */
/* rc-phy-rev.md §2.1 / §2.3.  We deliberately reuse the DJI constants
 * instead of re-deriving the bitfields: whatever they mean, they are what the
 * DJI link uses, so the sniffer is bit-compatible by construction. */
#define DJI_PCNF0_DATA    0x00050008u    /* "long/variable" format variant */
#define DJI_PCNF0_CTRL    0x00010100u    /* S0=1B + S1=1bit, no LEN field  */
#define DJI_BASE0         0xE7E7E7E7u
#define DJI_BASE1         0x43434343u
#define DJI_PREFIX0       0x23C343E7u
#define DJI_PREFIX1       0x13E363A3u
#define DJI_ADDR_LEN      5u

/* PCNF1: MAXLEN=252, BALEN=addrlen-1=4, ENDIAN=0, WHITEEN=1 */
#define DJI_PCNF1_DATA    (0x020000FCu | ((DJI_ADDR_LEN - 1u) << 16))

/* RADIO packet RAM buffer: [header][payload up to 252][CRC 2] + slack */
#define RADIO_BUF_SIZE    (2u + 252u + 2u + 4u)

/* default dwell per channel.  853 us is one DJI TDD slot; a slightly larger
 * value costs coverage but tolerates scheduling jitter. */
#define DEFAULT_DWELL_US  1500u

#endif /* BOARD_H */
