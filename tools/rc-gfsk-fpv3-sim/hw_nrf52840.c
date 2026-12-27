/* hw_nrf52840.c -- nRF52840 hardware implementation (no SDK, no SoftDevice).
 *
 * RADIO   : private GFSK receive, DJI register values
 * TIMER0  : 1 MHz free running tick + dwell compare
 * UARTE0  : EasyDMA TX (records) / RX (commands) on the PCA10056 VCOM
 * GPIO    : status LEDs
 */
#include "hw.h"
#include "nrf52840.h"

#include "string_min.h"
#include "usb_cdc.h"

/* ------------------------------------------------------------------ */
/* state                                                              */
/* ------------------------------------------------------------------ */
static volatile uint32_t s_events;
static volatile int8_t   s_rssi;          /* captured in the RADIO ISR */
static uint8_t           s_cfg_mode;
static uint8_t           s_cfg_crc_cfg;
static uint8_t           s_cfg_maxlen;
static volatile uint32_t s_addr_ev;       /* EVENTS_ADDRESS count */
static volatile uint32_t s_crc_err_ev;    /* EVENTS_CRCERROR count */

static uint8_t  s_rx_buf[RADIO_BUF_SIZE] __attribute__((aligned(4)));

/* uart tx: ring + one EasyDMA staging buffer */
#define TX_RING_SIZE 8192u
static uint8_t           s_tx_ring[TX_RING_SIZE];
static volatile uint16_t s_tx_head, s_tx_tail;
static uint8_t           s_tx_stage[128] __attribute__((aligned(4)));
static volatile bool     s_tx_busy;
static uint32_t          s_tx_start_us;
static volatile bool     s_tx_stop_req;

static uint8_t  s_rx_byte;
static uint8_t  s_cmd_fifo[64];
static volatile uint8_t s_cmd_head, s_cmd_tail;

/* ------------------------------------------------------------------ */
/* interrupt handlers                                                 */
/* ------------------------------------------------------------------ */
void RADIO_IRQHandler(void)
{
    if (R_EVENTS_ADDRESS) {
        R_EVENTS_ADDRESS = 0;
        s_addr_ev++;              /* address matched: rate + address are right */
    }
    if (R_EVENTS_END) {
        R_EVENTS_END = 0;
        s_rssi = (int8_t)(-(int32_t)R_RSSISAMPLE);
        s_events |= HW_EV_END;
    }
    if (R_EVENTS_CRCERROR) {
        R_EVENTS_CRCERROR = 0;
        s_crc_err_ev++;           /* got through the address, CRC failed */
        s_events |= HW_EV_CRC_ERR;
    }
    if (R_EVENTS_DISABLED) {
        R_EVENTS_DISABLED = 0;
        s_events |= HW_EV_DISABLED;
    }
}

void TIMER0_IRQHandler(void)
{
    if (T0_EVENTS_COMPARE(0)) {
        T0_EVENTS_COMPARE(0) = 0;
        s_events |= HW_EV_DWELL;
    }
}

void UARTE0_UART0_IRQHandler(void)
{
    if (U0_EVENTS_ENDRX) {
        U0_EVENTS_ENDRX = 0;
        uint8_t next = (uint8_t)((s_cmd_head + 1u) % sizeof(s_cmd_fifo));
        if (next != s_cmd_tail) {
            s_cmd_fifo[s_cmd_head] = s_rx_byte;
            s_cmd_head = next;
        }
        /* re-arm the 1-byte reception */
        U0_RXD_PTR = (uint32_t)(uintptr_t)&s_rx_byte;
        U0_RXD_MAXCNT = 1;
        U0_TASKS_STARTRX = 1;
    }
    if (U0_EVENTS_ENDTX) {
        U0_EVENTS_ENDTX = 0;
        s_tx_stop_req = true;
    }
    if (U0_EVENTS_TXSTOPPED) {
        U0_EVENTS_TXSTOPPED = 0;
        s_tx_busy = false;
        s_tx_stop_req = false;
    }
    if (U0_EVENTS_ERROR) {
        U0_EVENTS_ERROR = 0;
    }
}

/* ------------------------------------------------------------------ */
/* init                                                               */
/* ------------------------------------------------------------------ */
static void clock_init(void)
{
    CLOCK_EVENTS_HFCLKSTARTED = 0;
    CLOCK_TASKS_HFCLKSTART = 1;
    for (uint32_t i = 0; i < 1000000u && !CLOCK_EVENTS_HFCLKSTARTED; i++) {
        nrf_nop();
    }
}

static void gpio_init(void)
{
    /* LEDs: output, active low, start off */
    const uint8_t leds[3] = {BOARD_LED_RX, BOARD_LED_PAIR, BOARD_LED_SCAN};
    GPIO_OUTSET = (1u << BOARD_LED_RX) | (1u << BOARD_LED_PAIR) | (1u << BOARD_LED_SCAN);
    for (int i = 0; i < 3; i++) {
        GPIO_PIN_CNF(leds[i]) = 3u;      /* DIR=output, input disconnected */
    }
    GPIO_DIRSET = (1u << BOARD_LED_RX) | (1u << BOARD_LED_PAIR) | (1u << BOARD_LED_SCAN);
}

static void timer_init(void)
{
    T0_TASKS_STOP = 1;
    T0_TASKS_CLEAR = 1;
    T0_MODE = TIMER_MODE_TIMER;
    T0_BITMODE = TIMER_BITMODE_32BIT;
    T0_PRESCALER = 4;                    /* 16 MHz / 16 = 1 MHz tick */
    T0_EVENTS_COMPARE(0) = 0;
    T0_INTENSET = 1u << 16;              /* COMPARE0 */
    nvic_enable_irq(IRQ_TIMER0);
    T0_TASKS_START = 1;
}

static void uart_init(void)
{
    /* PS 6.34.8 Table 135: configure the UARTE pins in the GPIO peripheral
     * before enabling the peripheral (TXD output, value 1; RXD input). */
    {
        uint32_t tx_port = (BOARD_UART_TXD_PIN >> 5) & 1u;
        uint32_t tx_pin  = BOARD_UART_TXD_PIN & 0x1Fu;

        if (tx_port) {
            GPIO1_PIN_CNF(tx_pin) = GPIO_CNF_OUTPUT;
            GPIO1_OUTSET = 1u << tx_pin;
        } else {
            GPIO_PIN_CNF(tx_pin) = GPIO_CNF_OUTPUT;
            GPIO_OUTSET = 1u << tx_pin;
        }
    }
#if BOARD_UART_HAS_RX
    {
        uint32_t rx_port = (BOARD_UART_RXD_PIN >> 5) & 1u;
        uint32_t rx_pin  = BOARD_UART_RXD_PIN & 0x1Fu;

        if (rx_port) {
            GPIO1_PIN_CNF(rx_pin) = GPIO_CNF_INPUT_PULLUP;
        } else {
            GPIO_PIN_CNF(rx_pin) = GPIO_CNF_INPUT_PULLUP;
        }
    }
#endif

    U0_ENABLE = UARTE_ENABLE_OFF;
    U0_PSEL_TXD = BOARD_UART_TXD_PIN;
#if BOARD_UART_HAS_RX
    U0_PSEL_RXD = BOARD_UART_RXD_PIN;
#else
    U0_PSEL_RXD = UARTE_PSEL_DISCONNECT;
#endif
    U0_PSEL_RTS = UARTE_PSEL_DISCONNECT;
    U0_PSEL_CTS = UARTE_PSEL_DISCONNECT;
    U0_BAUDRATE = BOARD_UART_BAUD;
    U0_ENABLE = UARTE_ENABLE_ON;
    U0_EVENTS_ENDRX = 0;
    U0_EVENTS_ENDTX = 0;
    U0_EVENTS_TXSTOPPED = 0;
    U0_EVENTS_ERROR = 0;
    U0_ERRORSRC = 0xF;                   /* clear latched errors */
    /* TX is polled in hw_uart_poll() (see there); no UARTE interrupt is used.
     * The UARTE0_UART0_IRQHandler is still linked but never enabled. */
    U0_INTENCLR = 0xFFFFFFFFu;
    /* keep interrupts off for this peripheral */
    nvic_disable_irq(IRQ_UARTE0);
#if BOARD_UART_HAS_RX
    U0_INTENSET = (1u << 4);            /* ENDRX only (unused in this build) */
    nvic_enable_irq(IRQ_UARTE0);
    U0_RXD_PTR = (uint32_t)(uintptr_t)&s_rx_byte;
    U0_RXD_MAXCNT = 1;
    U0_TASKS_STARTRX = 1;
#endif
}

/* ------------------------------------------------------------------ */
/* radio                                                              */
/* ------------------------------------------------------------------ */
void hw_radio_apply(const radio_cfg_t *cfg)
{
    s_cfg_mode = cfg->mode;
    s_cfg_crc_cfg = cfg->crc_cfg;
    s_cfg_maxlen = (uint8_t)cfg->maxlen;

    R_TASKS_DISABLE = 1;
    for (uint32_t i = 0; i < 10000u && R_STATE != RADIO_STATE_DISABLED; i++) {
        nrf_nop();
    }

    /* addresses: exactly the DJI nRF52810 values (8 logical pipes) */
    R_BASE0 = cfg->base0;
    R_BASE1 = cfg->base1;
    R_PREFIX0 = cfg->prefix0;
    R_PREFIX1 = cfg->prefix1;
    R_TXADDRESS = 0;
    R_RXADDRESSES = cfg->rxaddresses;

    /* packet control: the two DJI variants, see board.h / nrf-sniffer.md 1.3.
     *   f0..f3 -> variant B: LEN(8) + S1(5), PCNF0=0x00050008, whitening ON
     *             (the data link; this is the default format)
     *   f4/f5  -> variant A: S0(1B) + S1(1bit), no LEN, PCNF0=0x00010100,
     *             STATLEN bytes, whitening OFF (the control/pairing frame)
     * NOTE: an earlier revision had this inverted for fmt=1, so the default
     * configuration ran the control-frame format (no whitening) and could not
     * receive the data frames at all. */
    if (cfg->fmt >= 4u) {
        R_PCNF0 = DJI_PCNF0_CTRL;
        R_PCNF1 = ((uint32_t)cfg->statlen << 8) | ((DJI_ADDR_LEN - 1u) << 16) | (1u << 24);
    } else {
        R_PCNF0 = DJI_PCNF0_DATA;
        R_PCNF1 = DJI_PCNF1_DATA;
        if (cfg->whitening == 0xFFu) {
            /* diagnostic: data format with whitening OFF (PCNF1.WHITEEN = bit 25) */
            R_PCNF1 &= ~(1u << 25);
        }
    }
    /* keep MAXLEN configurable (fmt 0 always uses 252 like the DJI link) */
    R_PCNF1 = (R_PCNF1 & ~0xFFu) | (uint32_t)s_cfg_maxlen;

    /* CRC: verbatim DJI (CRCCNF = len | 0x100) */
    if (cfg->crc_cfg == 2u) {
        R_CRCCNF = CRCCNF_LEN(2) | CRCCNF_SKIPADDR(1);
        R_CRCPOLY = DJI_CRCPOLY_CRC16;
        R_CRCINIT = DJI_CRCINIT_CRC16;
    } else if (cfg->crc_cfg == 1u) {
        R_CRCCNF = CRCCNF_LEN(1) | CRCCNF_SKIPADDR(1);
        R_CRCPOLY = DJI_CRCPOLY_CRC8;
        R_CRCINIT = DJI_CRCINIT_CRC8;
    } else {
        R_CRCCNF = CRCCNF_LEN(0) | CRCCNF_SKIPADDR(1);
        R_CRCPOLY = 0;
        R_CRCINIT = 0;
    }

    R_MODE = cfg->mode;
    R_DATAWHITEIV = cfg->whitening & 0x7Fu;   /* bit6 is hardwired to 1 */
    R_TXPOWER = 0;                            /* RX only */

    /* SHORTS: READY -> START (hardware shortcut; START is only accepted in
     * RXIDLE, so the ramp-up must be waited for - see hw_radio_rx_start).
     * One packet per RXEN; software re-arms (keeps hopping under control). */
    R_SHORTS = (1u << RADIO_SHORTS_READY_START_SHIFT);
    R_INTENSET = (1u << RADIO_INT_END_SHIFT) | (1u << RADIO_INT_DISABLED_SHIFT)
               | (1u << RADIO_INT_ADDRESS_SHIFT)
               | (1u << RADIO_INT_CRCERROR_SHIFT);
    /* The RADIO interrupt must be enabled in the NVIC too: without this the
     * handler never runs, HW_EV_END is never set and received packets are
     * never processed (pkts_ok / pkts_crcerr stay 0 no matter the PHY). */
    nvic_enable_irq(IRQ_RADIO);

    R_EVENTS_END = 0;
    R_EVENTS_DISABLED = 0;
    R_EVENTS_CRCERROR = 0;
    R_EVENTS_ADDRESS = 0;
    R_PACKETPTR = (uint32_t)(uintptr_t)s_rx_buf;
}

void hw_radio_set_freq(uint8_t freq)
{
    uint32_t pm = nrf_irq_save();
    if (R_STATE != RADIO_STATE_DISABLED) {
        R_TASKS_DISABLE = 1;
        for (uint32_t i = 0; i < 10000u && R_STATE != RADIO_STATE_DISABLED; i++) {
            nrf_nop();
        }
        R_EVENTS_DISABLED = 0;
    }
    R_FREQUENCY = freq;
    nrf_irq_restore(pm);
}

void hw_radio_set_whitening(uint8_t iv)
{
    uint32_t pm = nrf_irq_save();
    if (R_STATE != RADIO_STATE_DISABLED) {
        R_TASKS_DISABLE = 1;
        for (uint32_t i = 0; i < 10000u && R_STATE != RADIO_STATE_DISABLED; i++) {
            nrf_nop();
        }
        R_EVENTS_DISABLED = 0;
    }
    R_DATAWHITEIV = iv & 0x7Fu;
    R_PACKETPTR = (uint32_t)(uintptr_t)s_rx_buf;
    nrf_irq_restore(pm);
}

void hw_radio_rx_start(void)
{
    R_EVENTS_READY = 0;
    R_EVENTS_END = 0;
    R_EVENTS_CRCERROR = 0;
    R_EVENTS_ADDRESS = 0;
    R_PACKETPTR = (uint32_t)(uintptr_t)s_rx_buf;
    /* PS 6.20: START may only be triggered once the radio is in RXIDLE, i.e.
     * after the READY event.  SHORTS.READY_START (set in hw_radio_apply) makes
     * the hardware fire START as soon as the ramp-up completes, so triggering
     * RXEN here is enough.  If the radio is already in RXIDLE (re-arm after a
     * packet) START can be triggered directly. */
    {
        uint32_t st = R_STATE;
        if (st == RADIO_STATE_RXIDLE) {
            R_TASKS_START = 1;
        } else if (st == RADIO_STATE_DISABLED) {
            R_TASKS_RXEN = 1;      /* RXRU -> (READY) -> START automatically */
        }
    }
}

void hw_radio_stop(void)
{
    if (R_STATE != RADIO_STATE_DISABLED) {
        R_TASKS_DISABLE = 1;
        for (uint32_t i = 0; i < 20000u && R_STATE != RADIO_STATE_DISABLED; i++) {
            nrf_nop();
        }
    }
    R_EVENTS_DISABLED = 0;
    s_events &= ~HW_EV_DISABLED;
}

bool hw_radio_disabled(void)
{
    return R_STATE == RADIO_STATE_DISABLED;
}

uint32_t hw_radio_state(void)
{
    return R_STATE;
}

uint32_t hw_radio_reg(int which)
{
    switch (which) {
    case 0: return R_SHORTS;
    case 1: return R_PCNF0;
    case 2: return R_PCNF1;
    case 3: return R_FREQUENCY;
    default: return 0;
    }
}

void hw_rssi_start(void)
{
    R_EVENTS_RSSIEND = 0;
    R_TASKS_RSSISTART = 1;     /* one single RSSI sample */
}

bool hw_rssi_take(uint8_t *raw)
{
    if (!R_EVENTS_RSSIEND) {
        return false;
    }
    R_EVENTS_RSSIEND = 0;
    *raw = (uint8_t)(R_RSSISAMPLE & 0x7Fu);
    return true;
}

bool hw_radio_busy(void)
{
    /* a packet is being received right now if ADDRESS fired and END has not */
    return R_EVENTS_ADDRESS && !R_EVENTS_END;
}

uint32_t hw_events_take(void)
{
    uint32_t pm = nrf_irq_save();
    uint32_t ev = s_events;
    s_events = 0;
    nrf_irq_restore(pm);
    return ev;
}

uint32_t hw_addr_events(void)
{
    return s_addr_ev;
}

uint32_t hw_crc_errors(void)
{
    return s_crc_err_ev;
}

bool hw_radio_read(uint8_t *payload, uint16_t cap, rx_info_t *out,
                   uint8_t payload_off, uint8_t len_off, bool has_len)
{
    uint16_t plen = 0;

    out->crc_ok = (R_CRCSTATUS & 1u) != 0;
    out->rssi = s_rssi;
    out->length_byte = 0;
    out->crc_rx = 0;
    out->s1 = (uint8_t)(s_rx_buf[1] & 0x1Fu);

    if (has_len) {
        out->length_byte = s_rx_buf[len_off];
        plen = out->length_byte;
        if (plen > s_cfg_maxlen) {
            return false;                       /* bogus length -> drop */
        }
    } else {
        plen = (uint16_t)cap;                   /* caller knows STATLEN */
    }
    if (plen > cap) {
        plen = cap;
    }

    uint32_t crc_off = (uint32_t)payload_off + plen;
    if (crc_off + 2u <= sizeof(s_rx_buf)) {
        out->crc_rx = (uint16_t)s_rx_buf[crc_off] | ((uint16_t)s_rx_buf[crc_off + 1u] << 8);
    }
    memcpy(payload, &s_rx_buf[payload_off], plen);
    out->plen = plen;
    return true;
}

/* Copy the raw packet-RAM image (even when the CRC failed) for diagnostics. */
uint16_t hw_rx_snapshot(uint8_t *out, uint16_t cap)
{
    uint16_t n = (cap < (uint16_t)sizeof(s_rx_buf)) ? cap : (uint16_t)sizeof(s_rx_buf);
    memcpy(out, s_rx_buf, n);
    return n;
}

/* ------------------------------------------------------------------ */
/* transmit (for probing the pairing state / forged AB-auth frames)   */
/* ------------------------------------------------------------------ */
/* Packet RAM layout for PCNF-B (LEN8 + S1 5-bit): [LEN][S1][payload][CRC].
 * The caller passes only the payload; S1 is a 5-bit header field that the
 * sniffer currently does not record, so it is a parameter (default 0). */
static uint8_t s_tx_pkt[RADIO_BUF_SIZE] __attribute__((aligned(4)));

bool hw_radio_tx(const uint8_t *payload, uint16_t plen, uint8_t s1)
{
    uint32_t pm;
    bool ok;

    if (plen > 250u) {
        return false;
    }
    pm = nrf_irq_save();

    /* stop whatever the RX state machine is doing */
    if (R_STATE != RADIO_STATE_DISABLED) {
        R_TASKS_DISABLE = 1;
        for (uint32_t i = 0; i < 20000u && R_STATE != RADIO_STATE_DISABLED; i++) {
            nrf_nop();
        }
    }
    R_EVENTS_DISABLED = 0;
    R_EVENTS_READY = 0;
    R_EVENTS_END = 0;
    R_EVENTS_ADDRESS = 0;
    R_EVENTS_CRCERROR = 0;

    s_tx_pkt[0] = (uint8_t)plen;
    s_tx_pkt[1] = s1 & 0x1Fu;
    for (uint16_t i = 0; i < plen; i++) {
        s_tx_pkt[2u + i] = payload[i];
    }
    R_PACKETPTR = (uint32_t)(uintptr_t)s_tx_pkt;
    R_TXADDRESS = 0;

    R_TASKS_TXEN = 1;
    for (uint32_t i = 0; i < 200000u && !R_EVENTS_READY; i++) {
        nrf_nop();
    }
    /* SHORTS READY_START triggers START automatically on READY */
    for (uint32_t i = 0; i < 200000u && !R_EVENTS_END; i++) {
        nrf_nop();
    }
    ok = (R_EVENTS_END != 0);

    R_TASKS_DISABLE = 1;
    for (uint32_t i = 0; i < 20000u && R_STATE != RADIO_STATE_DISABLED; i++) {
        nrf_nop();
    }
    R_EVENTS_DISABLED = 0;
    R_EVENTS_READY = 0;
    R_EVENTS_END = 0;
    R_EVENTS_ADDRESS = 0;
    R_EVENTS_CRCERROR = 0;
    s_events = 0;

    /* re-arm RX so the next packet is captured */
    R_PACKETPTR = (uint32_t)(uintptr_t)s_rx_buf;
    R_EVENTS_READY = 0;
    R_EVENTS_END = 0;
    R_EVENTS_CRCERROR = 0;
    R_EVENTS_ADDRESS = 0;
    R_TASKS_RXEN = 1;
    nrf_irq_restore(pm);
    return ok;
}

/* ------------------------------------------------------------------ */
/* time                                                               */
/* ------------------------------------------------------------------ */
uint32_t hw_time_us(void)
{
    /* NOTE: the trigger must be a WRITE (tasks are triggered by writing 1).
     * A bare `T0_TASKS_CAPTURE(1);` compiled to a useless volatile read, so
     * CC[1] stayed 0 forever and every timing check in the firmware broke. */
    T0_TASKS_CAPTURE(1) = 1u;   /* snapshot the counter into CC1 */
    nrf_nop();
    nrf_nop();
    return T0_CC(1);
}

void hw_timer_arm(uint32_t us_from_now)
{
    uint32_t now = hw_time_us();
    T0_CC(0) = now + us_from_now;      /* 32-bit wrap-safe compare */
}

void hw_delay_us(uint32_t us)
{
    uint32_t start = hw_time_us();
    while ((uint32_t)(hw_time_us() - start) < us) {
        nrf_nop();
    }
}

void hw_led_set(uint8_t mask)
{
    /* The LEDs are active low (common anode: pin low = lit), so "on" means
     * OUTCLR and "off" means OUTSET.  (An earlier revision had these two
     * swapped - it was never observed on hardware.) */
    uint32_t on = 0, off = 0;
    if (mask & 1u) on |= 1u << BOARD_LED_RX; else off |= 1u << BOARD_LED_RX;
    if (mask & 2u) on |= 1u << BOARD_LED_PAIR; else off |= 1u << BOARD_LED_PAIR;
    if (mask & 4u) on |= 1u << BOARD_LED_SCAN; else off |= 1u << BOARD_LED_SCAN;
    GPIO_OUTCLR = on;
    GPIO_OUTSET = off;
}

/* ------------------------------------------------------------------ */
/* uart                                                               */
/* ------------------------------------------------------------------ */
void hw_uart_write(const uint8_t *data, uint32_t len)
{
    usb_cdc_write(data, len);          /* parallel USB CDC-ACM channel */
    for (uint32_t i = 0; i < len; i++) {
        uint16_t next = (uint16_t)((s_tx_head + 1u) % TX_RING_SIZE);
        if (next == s_tx_tail) {
            return;                        /* ring full: drop the tail */
        }
        s_tx_ring[s_tx_head] = data[i];
        s_tx_head = next;
    }
}

void hw_uart_poll(void)
{
    usb_cdc_poll();                     /* service USB CDC (VBUS/EP0/bulk) */
    /* Polled EasyDMA transmit (no UARTE interrupt): the diag build proved this
     * path works.  A chunk is started, and when ENDTX is latched the next
     * call starts the following chunk. */
    if (s_tx_busy) {
        if (!U0_EVENTS_ENDTX) {
            if ((int32_t)(hw_time_us() - s_tx_start_us) > 30000) { s_tx_busy = false; }  /* stuck chunk: drop it */
            return;
        }
        U0_EVENTS_ENDTX = 0;
        s_tx_busy = false;
        return;
    }
    if (s_tx_tail == s_tx_head) {
        return;
    }
    uint16_t n = 0;
    uint16_t t = s_tx_tail;
    while (t != s_tx_head && n < sizeof(s_tx_stage)) {
        s_tx_stage[n++] = s_tx_ring[t];
        t = (uint16_t)((t + 1u) % TX_RING_SIZE);
    }
    s_tx_tail = t;
    s_tx_busy = true;
    s_tx_start_us = hw_time_us();
    s_tx_stop_req = false;
    U0_EVENTS_ENDTX = 0;
    U0_EVENTS_TXSTOPPED = 0;
    U0_TXD_PTR = (uint32_t)(uintptr_t)s_tx_stage;
    U0_TXD_MAXCNT = n;
    U0_TASKS_STARTTX = 1;
}

/* Blocking transmit: `data` must live in RAM (EasyDMA cannot read flash).
 * Only for the boot probes, when nothing else is using the UARTE. */
void hw_uart_send_blocking(const uint8_t *data, uint32_t len)
{
    U0_EVENTS_ENDTX = 0;
    U0_TXD_PTR = (uint32_t)(uintptr_t)data;
    U0_TXD_MAXCNT = len;
    U0_TASKS_STARTTX = 1;
    for (uint32_t i = 0; i < 4000000u && !U0_EVENTS_ENDTX; i++) {
        nrf_nop();
    }
    U0_EVENTS_ENDTX = 0;
}

void hw_uart_flush_blocking(void)
{
    while (s_tx_tail != s_tx_head) {
        uint16_t n = 0;
        uint16_t t = s_tx_tail;
        while (t != s_tx_head && n < sizeof(s_tx_stage)) {
            s_tx_stage[n++] = s_tx_ring[t];
            t = (uint16_t)((t + 1u) % TX_RING_SIZE);
        }
        s_tx_tail = t;
        U0_EVENTS_ENDTX = 0;
        U0_TXD_PTR = (uint32_t)(uintptr_t)s_tx_stage;
        U0_TXD_MAXCNT = n;
        U0_TASKS_STARTTX = 1;
        for (uint32_t i = 0; i < 4000000u && !U0_EVENTS_ENDTX; i++) {
            nrf_nop();
        }
        U0_EVENTS_ENDTX = 0;
    }
    s_tx_busy = false;
}

int hw_uart_read_byte(void)
{
    if (s_cmd_tail == s_cmd_head) {
        return -1;
    }
    uint8_t b = s_cmd_fifo[s_cmd_tail];
    s_cmd_tail = (uint8_t)((s_cmd_tail + 1u) % sizeof(s_cmd_fifo));
    return b;
}

/* ------------------------------------------------------------------ */
/* top level                                                          */
/* ------------------------------------------------------------------ */
void hw_init(const radio_cfg_t *cfg)
{
    static char k_u1[] = "U1:uart-ok\r\n";
    clock_init();
    gpio_init();
    uart_init();
    usb_cdc_init();
    /* probe sent BEFORE TIMER0 / RADIO are touched (split test) */
    hw_uart_send_blocking((const uint8_t *)k_u1, sizeof(k_u1) - 1u);
    timer_init();
    hw_radio_apply(cfg);
}
