/*
 * diag_main.c -- minimal UART diagnostics for the XIAO nRF52840 bring-up.
 *
 * Bypasses all sniffer logic (no interrupts, no ring, no DMA queueing):
 *   - configures P1.11 (header D6) as UARTE0 TX  (PSEL.TXD = 0x2B, 1 Mbaud)
 *   - sends "DIAG-HELLO-0123456789\r\n" in a blocking loop
 *   - blinks the green LED (P0.30) once per transmission
 *   - at boot: quick 3-blink of green LED to identify this build
 *
 * If a terminal on the FTDI (1 Mbaud) shows the text, the hardware path
 * (pin, wiring, FTDI) is good and the bug is in the sniffer's UART code.
 * If not, the problem is wiring/pin or the UART peripheral setup itself.
 */
#include <stdint.h>
#include "nrf52840.h"
#include "board.h"

#define LED_GREEN  30u   /* P0.30, active low (common anode) */
#define LED_RED    26u   /* P0.26 */
#define LED_BLUE   6u    /* P0.06 */

static const char k_msg[] = "DIAG-HELLO-0123456789\r\n";

static void delay_loop(volatile uint32_t n)
{
    while (n--) {
        nrf_nop();
    }
}

static void led_on(uint32_t pin)  { GPIO_OUTCLR = (1u << pin); }
static void led_off(uint32_t pin) { GPIO_OUTSET = (1u << pin); }

int main(void)
{
    uint32_t i;

    /* 32 MHz clock for the UARTE */
    CLOCK_EVENTS_HFCLKSTARTED = 0;
    CLOCK_TASKS_HFCLKSTART = 1;
    for (i = 0; i < 1000000u && !CLOCK_EVENTS_HFCLKSTARTED; i++) {
        nrf_nop();
    }

    /* LEDs: outputs, off */
    GPIO_OUTSET = (1u << LED_GREEN) | (1u << LED_RED) | (1u << LED_BLUE);
    GPIO_PIN_CNF(LED_GREEN) = GPIO_CNF_OUTPUT;
    GPIO_PIN_CNF(LED_RED)   = GPIO_CNF_OUTPUT;
    GPIO_PIN_CNF(LED_BLUE)  = GPIO_CNF_OUTPUT;
    GPIO_DIRSET = (1u << LED_GREEN) | (1u << LED_RED) | (1u << LED_BLUE);

    /* UARTE0 TX on P1.11 = header D6 */
    GPIO1_PIN_CNF(11u) = GPIO_CNF_OUTPUT;
    GPIO1_OUTSET = (1u << 11);

    U0_ENABLE = 0;
    U0_PSEL_TXD = (1u << 5) | 11u;     /* P1.11 */
    U0_PSEL_RXD = 0xFFFFFFFFu;
    U0_PSEL_RTS = 0xFFFFFFFFu;
    U0_PSEL_CTS = 0xFFFFFFFFu;
    U0_BAUDRATE = 0x10000000u;         /* 1 Mbaud */
    U0_ENABLE = 8u;

    for (;;) {
        /* boot marker: 3 quick green blinks (only first pass) */
        static uint8_t first = 1;
        if (first) {
            for (i = 0; i < 3u; i++) {
                led_on(LED_GREEN);
                delay_loop(400000u);
                led_off(LED_GREEN);
                delay_loop(400000u);
            }
            first = 0;
        }

        /* blocking transmit */
        U0_EVENTS_ENDTX = 0;
        U0_TXD_PTR = (uint32_t)(uintptr_t)k_msg;
        U0_TXD_MAXCNT = (uint32_t)(sizeof(k_msg) - 1u);
        U0_TASKS_STARTTX = 1;
        for (i = 0; i < 4000000u && !U0_EVENTS_ENDTX; i++) {
            nrf_nop();
        }
        U0_EVENTS_ENDTX = 0;
        U0_TASKS_STOPTX = 1;

        led_on(LED_GREEN);             /* green on while sending */
        delay_loop(600000u);
        led_off(LED_GREEN);
        delay_loop(6000000u);
    }
}
