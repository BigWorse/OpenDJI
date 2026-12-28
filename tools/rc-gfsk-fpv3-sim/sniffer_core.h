/* sniffer_core.h -- types + declarations for the hardware independent core. */
#ifndef SNIFFER_CORE_H
#define SNIFFER_CORE_H

#include <stdint.h>
#include <stdbool.h>

#define SNIFFER_VERSION_MAJOR 1
#define SNIFFER_VERSION_MINOR 0

/* ---- UART record protocol (must match pc/sniffer_records.py) ---- */
#define REC_SOF0 0xA5u
#define REC_SOF1 0x5Au

enum {
    REC_TYPE_PKT   = 1,
    REC_TYPE_STAT  = 2,
    REC_TYPE_INFO  = 3,
    REC_TYPE_TEXT  = 4,
    REC_TYPE_EVENT = 5
};

#define REC_PKT_META 12u
#define REC_STAT_LEN 32u
#define REC_INFO_LEN_MAX 40u

/* PKT flag bits */
#define PKT_FLAG_CRC_OK     0x01u
#define PKT_FLAG_LEN_FIELD  0x02u
#define PKT_FLAG_PAIR       0x04u
#define PKT_FLAG_RESP       0x08u
#define PKT_FLAG_CRC_OFF    0x10u
#define PKT_FLAG_LEN_OVER   0x20u

typedef struct {
    uint8_t  ch_idx;
    uint8_t  flags;
    int8_t   rssi;
    uint8_t  mode;
    uint8_t  whitening;
    uint8_t  length_byte;
    uint16_t crc_rx;
    uint32_t t_us;
} pkt_meta_t;

typedef struct {
    uint16_t pkts_ok;
    uint16_t pkts_crcerr;
    uint16_t irq_disabled;
    uint16_t hops;
    uint16_t dropped;
    uint16_t promoted;
    uint32_t t_us;
    uint16_t per_ch[8];
} stat_t;

typedef struct {
    uint8_t ver_major;
    uint8_t ver_minor;
    uint8_t n_ch;
    uint8_t mode;
    uint8_t whitening;
    uint8_t fmt;
    uint8_t crc_cfg;
    uint8_t dwell_us_div100;
    uint8_t address[5];
    uint8_t ch[8];
} info_t;

uint16_t core_crc16_ccitt_false(const uint8_t *data, uint32_t len, uint16_t init);
uint16_t core_crc16_fast(const uint8_t *data, uint32_t len, uint16_t init);
uint8_t  core_classify(const uint8_t *payload, uint16_t len);
uint32_t core_wrap_record(uint8_t *out, uint8_t type, const uint8_t *body, uint16_t blen);
uint32_t core_build_pkt(uint8_t *out, const pkt_meta_t *m,
                        const uint8_t *payload, uint16_t plen, uint16_t max_payload);
uint32_t core_build_stat(uint8_t *out, const stat_t *s);
uint32_t core_build_info(uint8_t *out, const info_t *inf);
uint32_t core_build_text(uint8_t *out, const char *s);
uint8_t  core_channel_table(uint8_t table_id, uint8_t *out, uint8_t out_max);

#endif /* SNIFFER_CORE_H */
