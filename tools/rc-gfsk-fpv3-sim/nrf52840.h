/* nrf52840.h -- minimal, hand-written register map for the nRF52840.
 *
 * Only the peripherals the sniffer touches are described: RADIO, TIMER0,
 * UARTE0, GPIO, CLOCK, plus the Cortex-M4 NVIC/SCB bits.  No SoftDevice, no
 * nRF5 SDK, no CMSIS: this header + startup.c + the linker script are enough
 * to build with any arm-none-eabi-gcc (or `zig cc`).
 *
 * Offsets are from the nRF52840 Product Specification v1.x.  Everything the
 * sniffer needs is named after the PS field names so it can be checked against
 * the PS one-to-one.
 */
#ifndef NRF52840_H
#define NRF52840_H

#include <stdint.h>

#ifdef SIM_BUILD
/* Host simulator: peripheral stores live in sim_regs.c. */
volatile uint32_t *sim_reg32_ptr(uintptr_t a);
volatile uint16_t *sim_reg16_ptr(uintptr_t a);
volatile uint8_t  *sim_reg8_ptr(uintptr_t a);
#define REG32(a) (*sim_reg32_ptr((uintptr_t)(a)))
#define REG16(a) (*sim_reg16_ptr((uintptr_t)(a)))
#define REG8(a)  (*sim_reg8_ptr((uintptr_t)(a)))
#else
#define REG32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define REG16(a) (*(volatile uint16_t *)(uintptr_t)(a))
#define REG8(a)  (*(volatile uint8_t  *)(uintptr_t)(a))
#endif

/* ===================================================================== */
/* Cortex-M4 core                                                        */
/* ===================================================================== */
#define SCB_VTOR          REG32(0xE000ED08u)
#define SCB_ICSR          REG32(0xE000ED04u)
#define SCB_SCR           REG32(0xE000ED10u)
#define NVIC_ISER         REG32(0xE000E100u)
#define NVIC_ICER         REG32(0xE000E180u)
#define NVIC_ISPR         REG32(0xE000E200u)
#define NVIC_ICPR         REG32(0xE000E280u)
#define NVIC_IPR_BASE     0xE000E400u
#define SCB_AIRCR         REG32(0xE000ED0Cu)

#define IRQ_RADIO         1
#define IRQ_UARTE0        2
#define IRQ_TIMER0        8

/* ===================================================================== */
/* CLOCK / POWER (base 0x40000000)                                       */
/* ===================================================================== */
#define CLOCK_BASE        0x40000000u
#define CLOCK_TASKS_HFCLKSTART  REG32(CLOCK_BASE + 0x000u)
#define CLOCK_TASKS_HFCLKSTOP   REG32(CLOCK_BASE + 0x004u)
#define CLOCK_TASKS_LFCLKSTART  REG32(CLOCK_BASE + 0x008u)
#define CLOCK_EVENTS_HFCLKSTARTED REG32(CLOCK_BASE + 0x100u)
#define CLOCK_EVENTS_LFCLKSTARTED REG32(CLOCK_BASE + 0x104u)
#define CLOCK_INTENSET          REG32(CLOCK_BASE + 0x304u)
#define POWER_DCDCEN            REG32(0x40000FA0u)

/* ===================================================================== */
/* GPIO (P0 base 0x50000000, P1 base 0x50000300)                          */
/* ===================================================================== */
#define GPIO0_BASE        0x50000000u
#define GPIO1_BASE        0x50000300u
#define GPIO_OUT        REG32(0x50000504u)
#define GPIO_OUTSET     REG32(0x50000508u)
#define GPIO_OUTCLR     REG32(0x5000050Cu)
#define GPIO_IN         REG32(0x50000510u)
#define GPIO_DIR        REG32(0x50000514u)
#define GPIO_DIRSET     REG32(0x50000518u)
#define GPIO_DIRCLR     REG32(0x5000051Cu)
#define GPIO_PIN_CNF(n) REG32(GPIO0_BASE + 0x700u + 4u * (n))
#define GPIO1_PIN_CNF(n) REG32(GPIO1_BASE + 0x700u + 4u * (n))
#define GPIO1_OUTSET    REG32(0x50000300u + 0x508u)
#define GPIO1_OUTCLR    REG32(0x50000300u + 0x50Cu)
#define GPIO1_DIRSET    REG32(0x50000300u + 0x518u)
/* PIN_CNF value: DIR=output(1), input disconnected(0) -> 0x3 */
#define GPIO_CNF_OUTPUT  3u
/* PIN_CNF value: DIR=input(0), pull-up(3) -> 0x0C */
#define GPIO_CNF_INPUT_PULLUP 0xCu

/* ===================================================================== */
/* TIMER0 (base 0x40008000)  -- 1 MHz free running tick + dwell compare   */
/* ===================================================================== */
#define TIMER0_BASE       0x40008000u
#define T0_TASKS_START    REG32(TIMER0_BASE + 0x000u)
#define T0_TASKS_STOP     REG32(TIMER0_BASE + 0x004u)
#define T0_TASKS_COUNT    REG32(TIMER0_BASE + 0x008u)
#define T0_TASKS_CLEAR    REG32(TIMER0_BASE + 0x00Cu)
#define T0_TASKS_SHUTDOWN REG32(TIMER0_BASE + 0x010u)
#define T0_TASKS_CAPTURE(n)  REG32(TIMER0_BASE + 0x040u + 4u * (n))
#define T0_EVENTS_COMPARE(n) REG32(TIMER0_BASE + 0x140u + 4u * (n))
#define T0_SHORTS         REG32(TIMER0_BASE + 0x200u)
#define T0_INTENSET       REG32(TIMER0_BASE + 0x304u)
#define T0_INTENCLR       REG32(TIMER0_BASE + 0x308u)
#define T0_MODE           REG32(TIMER0_BASE + 0x504u)
#define T0_BITMODE        REG32(TIMER0_BASE + 0x508u)
#define T0_PRESCALER      REG32(TIMER0_BASE + 0x510u)
#define T0_CC(n)          REG32(TIMER0_BASE + 0x540u + 4u * (n))

#define TIMER_MODE_TIMER      0u
#define TIMER_BITMODE_32BIT   3u
/* PRESCALER = 4 -> 16 MHz / 16 = 1 MHz tick */

/* ===================================================================== */
/* UARTE0 (base 0x40002000)  EasyDMA UART -> PCA10056 Virtual COM Port    */
/* ===================================================================== */
#define UARTE0_BASE       0x40002000u
#define U0_TASKS_STARTRX  REG32(UARTE0_BASE + 0x000u)
#define U0_TASKS_STOPRX   REG32(UARTE0_BASE + 0x004u)
#define U0_TASKS_STARTTX  REG32(UARTE0_BASE + 0x008u)
#define U0_TASKS_STOPTX   REG32(UARTE0_BASE + 0x00Cu)
#define U0_TASKS_FLUSHRX  REG32(UARTE0_BASE + 0x02Cu)
#define U0_EVENTS_CTS     REG32(UARTE0_BASE + 0x100u)
#define U0_EVENTS_NCTS    REG32(UARTE0_BASE + 0x104u)
#define U0_EVENTS_RXDRDY  REG32(UARTE0_BASE + 0x108u)
#define U0_EVENTS_ENDRX   REG32(UARTE0_BASE + 0x110u)
#define U0_EVENTS_TXDRDY  REG32(UARTE0_BASE + 0x11Cu)
#define U0_EVENTS_ENDTX   REG32(UARTE0_BASE + 0x120u)
#define U0_EVENTS_ERROR   REG32(UARTE0_BASE + 0x124u)
#define U0_EVENTS_RXTO    REG32(UARTE0_BASE + 0x144u)
#define U0_EVENTS_RXSTARTED REG32(UARTE0_BASE + 0x14Cu)
#define U0_EVENTS_TXSTARTED REG32(UARTE0_BASE + 0x150u)
#define U0_EVENTS_TXSTOPPED REG32(UARTE0_BASE + 0x158u)
#define U0_SHORTS         REG32(UARTE0_BASE + 0x200u)
#define U0_INTENSET       REG32(UARTE0_BASE + 0x304u)
#define U0_INTENCLR       REG32(UARTE0_BASE + 0x308u)
#define U0_ERRORSRC       REG32(UARTE0_BASE + 0x480u)
#define U0_ENABLE         REG32(UARTE0_BASE + 0x500u)
/* PSEL offsets per nRF52840 PS table (UARTE 6.34.9):
 *   PSEL.RTS = 0x508, PSEL.TXD = 0x50C, PSEL.CTS = 0x510, PSEL.RXD = 0x514
 * (an earlier revision of this header had TXD/RXD/RTS/CTS shifted by one
 *  register, so PSEL.TXD stayed 0xFFFFFFFF and TX was disconnected) */
#define U0_PSEL_RTS       REG32(UARTE0_BASE + 0x508u)
#define U0_PSEL_TXD       REG32(UARTE0_BASE + 0x50Cu)
#define U0_PSEL_CTS       REG32(UARTE0_BASE + 0x510u)
#define U0_PSEL_RXD       REG32(UARTE0_BASE + 0x514u)
#define U0_BAUDRATE       REG32(UARTE0_BASE + 0x524u)
#define U0_RXD_PTR        REG32(UARTE0_BASE + 0x534u)
#define U0_RXD_MAXCNT     REG32(UARTE0_BASE + 0x538u)
#define U0_RXD_AMOUNT     REG32(UARTE0_BASE + 0x53Cu)
#define U0_TXD_PTR        REG32(UARTE0_BASE + 0x544u)
#define U0_TXD_MAXCNT     REG32(UARTE0_BASE + 0x548u)
#define U0_TXD_AMOUNT     REG32(UARTE0_BASE + 0x54Cu)

#define UARTE_ENABLE_OFF     0u
#define UARTE_ENABLE_ON      8u          /* PS: ENABLE=8 for UARTE           */
#define UARTE_PSEL_DISCONNECT 0xFFFFFFFFu
#define UARTE_BAUD_115200    0x01D7E000u /* fallback: see BOARD_UART_BAUD    */
#define UARTE_BAUD_921600    0x0F000000u /* NOTE: values verified in report  */
#define UARTE_BAUD_1000000   0x0F400000u

/* ===================================================================== */
/* RADIO (base 0x40001000)                                               */
/* ===================================================================== */
#define RADIO_BASE        0x40001000u

/* tasks */
#define R_TASKS_TXEN      REG32(RADIO_BASE + 0x000u)
#define R_TASKS_RXEN      REG32(RADIO_BASE + 0x004u)
#define R_TASKS_START     REG32(RADIO_BASE + 0x008u)
#define R_TASKS_STOP      REG32(RADIO_BASE + 0x00Cu)
#define R_TASKS_DISABLE   REG32(RADIO_BASE + 0x010u)
#define R_TASKS_RSSISTART REG32(RADIO_BASE + 0x014u)
#define R_TASKS_RSSISTOP  REG32(RADIO_BASE + 0x018u)
#define R_TASKS_BCSTART   REG32(RADIO_BASE + 0x01Cu)
#define R_TASKS_BCSTOP    REG32(RADIO_BASE + 0x020u)

/* events */
#define R_EVENTS_READY    REG32(RADIO_BASE + 0x100u)
#define R_EVENTS_ADDRESS  REG32(RADIO_BASE + 0x104u)
#define R_EVENTS_PAYLOAD  REG32(RADIO_BASE + 0x108u)
#define R_EVENTS_END      REG32(RADIO_BASE + 0x10Cu)
#define R_EVENTS_DISABLED REG32(RADIO_BASE + 0x110u)
#define R_EVENTS_DEVMATCH REG32(RADIO_BASE + 0x114u)
#define R_EVENTS_DEVMISS  REG32(RADIO_BASE + 0x118u)
#define R_EVENTS_RSSIEND  REG32(RADIO_BASE + 0x11Cu)
#define R_EVENTS_BCMATCH  REG32(RADIO_BASE + 0x128u)
#define R_EVENTS_CRCOK    REG32(RADIO_BASE + 0x130u)  /* nRF52840 only      */
#define R_EVENTS_CRCERROR REG32(RADIO_BASE + 0x134u)

/* configuration */
#define R_SHORTS          REG32(RADIO_BASE + 0x200u)
#define R_INTENSET        REG32(RADIO_BASE + 0x304u)
#define R_INTENCLR        REG32(RADIO_BASE + 0x308u)
#define R_CRCSTATUS       REG32(RADIO_BASE + 0x400u)
#define R_RXMATCH         REG32(RADIO_BASE + 0x408u)
#define R_RXCRC           REG32(RADIO_BASE + 0x40Cu)
#define R_DAI             REG32(RADIO_BASE + 0x410u)
#define R_PACKETPTR       REG32(RADIO_BASE + 0x504u)
#define R_FREQUENCY       REG32(RADIO_BASE + 0x508u)
#define R_TXPOWER         REG32(RADIO_BASE + 0x50Cu)
#define R_MODE            REG32(RADIO_BASE + 0x510u)
#define R_PCNF0           REG32(RADIO_BASE + 0x514u)
#define R_PCNF1           REG32(RADIO_BASE + 0x518u)
#define R_BASE0           REG32(RADIO_BASE + 0x51Cu)
#define R_BASE1           REG32(RADIO_BASE + 0x520u)
#define R_PREFIX0         REG32(RADIO_BASE + 0x524u)
#define R_PREFIX1         REG32(RADIO_BASE + 0x528u)
#define R_TXADDRESS       REG32(RADIO_BASE + 0x52Cu)
#define R_RXADDRESSES     REG32(RADIO_BASE + 0x530u)
#define R_CRCCNF          REG32(RADIO_BASE + 0x534u)
#define R_CRCPOLY         REG32(RADIO_BASE + 0x538u)
#define R_CRCINIT         REG32(RADIO_BASE + 0x53Cu)
#define R_TIFS            REG32(RADIO_BASE + 0x544u)
#define R_RSSISAMPLE      REG32(RADIO_BASE + 0x548u)
#define R_STATE           REG32(RADIO_BASE + 0x550u)
#define R_DATAWHITEIV     REG32(RADIO_BASE + 0x554u)
#define R_MODECNF0        REG32(RADIO_BASE + 0x650u)  /* nRF52840 only     */

/* RADIO->STATE values */
/* PS 6.20.5 radio states (verified against nrf52840_bitfields.h) */
#define RADIO_STATE_DISABLED  0u
#define RADIO_STATE_RXRU      1u
#define RADIO_STATE_RXIDLE    2u
#define RADIO_STATE_RX        3u
#define RADIO_STATE_RXDISABLE 4u
#define RADIO_STATE_TXRU      9u
#define RADIO_STATE_TXIDLE    10u
#define RADIO_STATE_TX        11u
#define RADIO_STATE_TXDISABLE 12u

/* SHORTS bits */
#define RADIO_SHORTS_READY_START_SHIFT     0u
#define RADIO_SHORTS_END_DISABLE_SHIFT     1u
#define RADIO_SHORTS_DISABLED_TXEN_SHIFT   2u
#define RADIO_SHORTS_DISABLED_RXEN_SHIFT   3u
#define RADIO_SHORTS_ADDRESS_RSSISTART_SHIFT 4u
#define RADIO_SHORTS_DISABLED_RSSISTOP_SHIFT 6u

/* INTENSET / INTENCLR bits */
#define RADIO_INT_READY_SHIFT     0u
#define RADIO_INT_ADDRESS_SHIFT   1u
#define RADIO_INT_PAYLOAD_SHIFT   2u
#define RADIO_INT_END_SHIFT       3u
#define RADIO_INT_DISABLED_SHIFT  4u
#define RADIO_INT_DEVMATCH_SHIFT  5u
#define RADIO_INT_DEVMISS_SHIFT   6u
#define RADIO_INT_RSSIEND_SHIFT   7u
#define RADIO_INT_CRCERROR_SHIFT  13u   /* PS 6.20.14: CRCERROR = bit 13 */

/* MODE values */
#define RADIO_MODE_NRF_1MBIT    0u
#define RADIO_MODE_NRF_2MBIT    1u
#define RADIO_MODE_NRF_250KBIT  2u
#define RADIO_MODE_BLE_1MBIT    3u

/* PCNF0 field helpers (bit positions from the PS) */
#define PCNF0_LFLEN(v)     (((uint32_t)(v) & 0x0Fu) << 0)
#define PCNF0_S1LEN(v)     (((uint32_t)(v) & 0x0Fu) << 4)
#define PCNF0_S1INCL(v)    (((uint32_t)(v) & 0x01u) << 8)
#define PCNF0_S0LEN(v)     (((uint32_t)(v) & 0x01u) << 16)
#define PCNF0_PLEN(v)      (((uint32_t)(v) & 0x03u) << 24)

/* PCNF1 field helpers */
#define PCNF1_MAXLEN(v)    (((uint32_t)(v) & 0xFFu) << 0)
#define PCNF1_STATLEN(v)   (((uint32_t)(v) & 0xFFu) << 8)
#define PCNF1_BALEN(v)     (((uint32_t)(v) & 0x07u) << 16)
#define PCNF1_ENDIAN(v)    (((uint32_t)(v) & 0x01u) << 24)
#define PCNF1_WHITEEN(v)   (((uint32_t)(v) & 0x01u) << 25)

/* CRCCNF */
#define CRCCNF_LEN(v)      (((uint32_t)(v) & 0x03u) << 0)
#define CRCCNF_SKIPADDR(v) (((uint32_t)(v) & 0x01u) << 8)

/* The DJI nRF52810 firmware writes exactly these (rc-phy-rev.md 2.1):
 *   CRCCNF = crc_len | 0x100      (SKIPADDR=1)
 *   CRCPOLY = 0x00011021          (CRC-16/CCITT, poly 0x1021 + x^16 term)
 *   CRCINIT = 0xFFFF
 */
#define DJI_CRCPOLY_CRC16  0x00011021u
#define DJI_CRCINIT_CRC16  0x0000FFFFu
#define DJI_CRCPOLY_CRC8   0x00000107u
#define DJI_CRCINIT_CRC8   0x000000FFu

/* ===================================================================== */
/* convenience                                                           */
/* ===================================================================== */
static inline void nrf_nop(void) { __asm volatile("nop"); }
static inline void nrf_dsb(void) { __asm volatile("dsb 0xF" ::: "memory"); }
static inline void nrf_isb(void) { __asm volatile("isb 0xF" ::: "memory"); }
static inline void nrf_wfi(void) { __asm volatile("wfi"); }
static inline void nrf_cpsid(void) { __asm volatile("cpsid i" ::: "memory"); }
static inline void nrf_cpsie(void) { __asm volatile("cpsie i" ::: "memory"); }
static inline uint32_t nrf_irq_save(void)
{
    uint32_t pm = 0;
    __asm volatile("mrs %0, primask" : "=r"(pm));
    nrf_cpsid();
    return pm;
}
static inline void nrf_irq_restore(uint32_t pm)
{
    if (!(pm & 1u)) {
        nrf_cpsie();
    }
}

static inline void nvic_enable_irq(uint32_t irq)
{
    /* NVIC_ISER is an array of 32-bit registers: IRQ 0..31 in ISER[0] (0xE000E100),
     * 32..63 in ISER[1] (0xE000E104), ...  (a plain `1u << irq` breaks for irq >= 32:
     * the USBD IRQ is 39!) */
    REG32(0xE000E100u + 4u * (irq >> 5)) = 1u << (irq & 31u);
}

static inline void nvic_disable_irq(uint32_t irq)
{
    REG32(0xE000E180u + 4u * (irq >> 5)) = 1u << (irq & 31u);
}

#endif /* NRF52840_H */
