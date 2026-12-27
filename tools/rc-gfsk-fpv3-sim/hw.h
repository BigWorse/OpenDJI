/* hw.h -- hardware abstraction used by sniffer_main.c.
 *
 * Two implementations exist:
 *   hw_nrf52840.c  -- real target (RADIO + TIMER0 + UARTE0 + GPIO)
 *   sim/hw_sim.c   -- host simulator used by `make -C sim` to exercise the
 *                     state machine and the record encoder on a PC
 *
 * Keeping the seam here is what makes the firmware testable without a board.
 */
#ifndef HW_H
#define HW_H

#include <stdint.h>
#include <stdbool.h>

#include "board.h"

/* event bits returned by hw_events_take() */
#define HW_EV_END       0x01u   /* RADIO EVENTS_END  (a packet finished) */
#define HW_EV_DISABLED  0x02u   /* RADIO EVENTS_DISABLED                */
#define HW_EV_DWELL     0x04u   /* TIMER0 compare: time to hop          */
#define HW_EV_CRC_ERR   0x08u   /* RADIO EVENTS_CRCERROR was seen       */

typedef struct {
    uint8_t  n_ch;
    uint8_t  ch[8];        /* FREQUENCY register values = MHz - 2400     */
    uint8_t  mode;         /* 0 = NRF_1Mbit, 1 = NRF_2Mbit, 2 = 250kbit  */
    uint8_t  whitening;    /* DATAWHITEIV                                */
    uint8_t  crc_cfg;      /* 0 = off, 1 = CRC8, 2 = CRC16-CCITT         */
    uint8_t  fmt;          /* packet format variant, see sniffer_main.c  */
    uint8_t  statlen;      /* payload length for the fixed-length formats*/
    uint16_t maxlen;       /* PCNF1.MAXLEN                               */
    uint16_t dwell_us;     /* dwell per channel                          */
    uint32_t base0, base1, prefix0, prefix1;
    uint8_t  rxaddresses;  /* bitmask of enabled logical pipes (0xFF)    */
} radio_cfg_t;

typedef struct {
    uint16_t plen;         /* payload bytes copied into `payload`        */
    uint8_t  length_byte;  /* the on-air LENGTH field (0 if none)        */
    uint16_t crc_rx;       /* the 2 CRC bytes the RADIO stored in RAM    */
    uint8_t  s1;           /* the S1 header byte (s_rx_buf[1] for PCNF-B)*/
    int8_t   rssi;         /* -(RSSISAMPLE) dBm                          */
    bool     crc_ok;
} rx_info_t;

/* ---- lifecycle ---- */
void hw_init(const radio_cfg_t *cfg);      /* clocks, gpio, radio, uart */
void hw_radio_apply(const radio_cfg_t *cfg);
void hw_radio_set_freq(uint8_t freq);
void hw_radio_set_whitening(uint8_t iv);

/* ---- receive ---- */
void     hw_radio_rx_start(void);
void     hw_radio_stop(void);              /* -> STATE_DISABLED, blocking */
bool     hw_radio_disabled(void);
bool     hw_radio_busy(void);              /* address seen, packet arriving */
uint32_t hw_events_take(void);
uint32_t hw_addr_events(void);             /* EVENTS_ADDRESS count (cumulative)   */
uint32_t hw_crc_errors(void);              /* EVENTS_CRCERROR count (cumulative)  */
uint16_t hw_rx_snapshot(uint8_t *out, uint16_t cap);  /* raw packet-RAM image (even on CRC error) */
bool     hw_radio_read(uint8_t *buf, uint16_t cap, rx_info_t *out,
                       uint8_t payload_off, uint8_t len_off, bool has_len);

/* ---- transmit (for probing the pairing state / forged frames) ---- */
bool     hw_radio_tx(const uint8_t *payload, uint16_t plen, uint8_t s1);

/* ---- time ---- */
uint32_t hw_time_us(void);
void     hw_timer_arm(uint32_t us_from_now);

/* ---- radio diagnostics ---- */
uint32_t hw_radio_state(void);     /* RADIO.STATE: 0=disabled 1=RXRU 2=RXIDLE 3=RX */
uint32_t hw_radio_reg(int which);  /* 0=SHORTS 1=PCNF0 2=PCNF1 3=FREQUENCY */
void     hw_rssi_start(void);      /* trigger one RSSI sample (radio must be in RX) */
bool     hw_rssi_take(uint8_t *raw); /* true if a sample is ready; raw = -dBm */

/* ---- uart ---- */
void hw_uart_write(const uint8_t *data, uint32_t len);  /* queued, never blocks */
void hw_uart_poll(void);
void hw_uart_send_blocking(const uint8_t *data, uint32_t len); /* data MUST be in RAM */
void hw_uart_flush_blocking(void);         /* drain the TX ring, blocking */
int  hw_uart_read_byte(void);              /* -1 when the fifo is empty */

/* ---- misc ---- */
void hw_led_set(uint8_t mask);             /* bit0..2 -> LED1..3 */
void hw_delay_us(uint32_t us);

#endif /* HW_H */
