/* sniffer_core.c -- hardware independent logic for the DJI 2.4G ESB sniffer.
 *
 * Shared verbatim between the nRF52840 target build and the host simulator
 * (see sim/).  Contains: on-air frame classification, the record encoder for
 * the UART protocol, and the CRCs used for diagnostics.
 *
 * No hardware register access is allowed in this file.
 */
#include "sniffer_core.h"

#include "string_min.h"

/* ------------------------------------------------------------------ */
/* CRCs                                                               */
/* ------------------------------------------------------------------ */
uint16_t core_crc16_ccitt_false(const uint8_t *data, uint32_t len, uint16_t init)
{
    uint16_t crc = init;
    for (uint32_t i = 0; i < len; i++) {
        crc ^= (uint16_t)data[i] << 8;
        for (int b = 0; b < 8; b++) {
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u)
                                  : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

uint16_t core_crc16_fast(const uint8_t *data, uint32_t len, uint16_t init)
{
    /* table-free but nibble-wise; same result as core_crc16_ccitt_false */
    static const uint16_t tab[16] = {
        0x0000, 0x1021, 0x2042, 0x3063, 0x4084, 0x50A5, 0x60C6, 0x70E7,
        0x8108, 0x9129, 0xA14A, 0xB16B, 0xC18C, 0xD1AD, 0xE1CE, 0xF1EF
    };
    uint16_t crc = init;
    for (uint32_t i = 0; i < len; i++) {
        crc = (uint16_t)((crc << 4) ^ tab[((crc >> 12) ^ (data[i] >> 4)) & 0x0F]);
        crc = (uint16_t)((crc << 4) ^ tab[((crc >> 12) ^ (data[i] & 0x0F)) & 0x0F]);
    }
    return crc;
}

/* ------------------------------------------------------------------ */
/* frame classification                                               */
/* ------------------------------------------------------------------ */
uint8_t core_classify(const uint8_t *payload, uint16_t len)
{
    uint8_t flags = 0;

    /* --- pairing (connection-info) frame -----------------------------
     * Known layout: [10 B link header][80 82 30][48 B ECB block] = 61 B.
     * The 10 B header is only a hypothesis, so accept the 3-byte sub frame
     * marker anywhere that leaves room for the 48 B block (offsets 0..13).
     */
    for (uint16_t off = 0; (uint32_t)off + 3u + 48u <= (uint32_t)len; off++) {
        if (payload[off] == 0x80 && payload[off + 1] == 0x82 && payload[off + 2] == 0x30) {
            flags |= PKT_FLAG_PAIR;
            break;
        }
    }

    /* --- challenge response frame -----------------------------------
     * Goggles RX parses it as: payload[0]=type (>>5==3), payload[1..3]=sub
     * frame header, payload[2] >> 4 == 9, payload[4..19] = 16 B response.
     * Without the 10 B header variant the sub frame header starts at 0.
     */
    if (len >= 20) {
        if ((payload[2] >> 4) == 9 || (payload[11] >> 4) == 9) {
            flags |= PKT_FLAG_RESP;
        }
    }
    return flags;
}

/* ------------------------------------------------------------------ */
/* record encoder                                                     */
/* ------------------------------------------------------------------ */
static void put_le16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)(v & 0xFF);
    p[1] = (uint8_t)(v >> 8);
}

static void put_le32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)(v & 0xFF);
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}

/*! Wrap `body` in SOF/TYPE/LEN/CRC.  Returns total record size. */
uint32_t core_wrap_record(uint8_t *out, uint8_t type, const uint8_t *body, uint16_t blen)
{
    out[0] = REC_SOF0;
    out[1] = REC_SOF1;
    out[2] = type;
    put_le16(&out[3], blen);
    if (blen) {
        memmove(&out[5], body, blen);
    }
    uint16_t crc = core_crc16_fast(&out[2], (uint32_t)blen + 3u, 0xFFFF);
    put_le16(&out[5 + blen], crc);
    return (uint32_t)blen + 7u;
}

uint32_t core_build_pkt(uint8_t *out, const pkt_meta_t *m,
                        const uint8_t *payload, uint16_t plen,
                        uint16_t max_payload)
{
    uint8_t body[REC_PKT_META + 252];
    if (plen > max_payload) {
        plen = max_payload;
    }
    body[0] = m->ch_idx;
    body[1] = m->flags;
    body[2] = (uint8_t)m->rssi;
    body[3] = m->mode;
    body[4] = m->whitening;
    body[5] = m->length_byte;
    put_le16(&body[6], m->crc_rx);
    put_le32(&body[8], m->t_us);
    if (plen) {
        memmove(&body[REC_PKT_META], payload, plen);
    }
    return core_wrap_record(out, REC_TYPE_PKT, body, (uint16_t)(REC_PKT_META + plen));
}

uint32_t core_build_stat(uint8_t *out, const stat_t *s)
{
    uint8_t body[REC_STAT_LEN];
    put_le16(&body[0], s->pkts_ok);
    put_le16(&body[2], s->pkts_crcerr);
    put_le16(&body[4], s->irq_disabled);
    put_le16(&body[6], s->hops);
    put_le16(&body[8], s->dropped);
    put_le16(&body[10], s->promoted);
    put_le32(&body[12], s->t_us);
    for (int i = 0; i < 8; i++) {
        put_le16(&body[16 + 2 * i], s->per_ch[i]);
    }
    return core_wrap_record(out, REC_TYPE_STAT, body, REC_STAT_LEN);
}

uint32_t core_build_info(uint8_t *out, const info_t *inf)
{
    uint8_t body[REC_INFO_LEN_MAX];
    uint32_t n = 0;
    body[n++] = 'D';
    body[n++] = 'J';
    body[n++] = inf->ver_major;
    body[n++] = inf->ver_minor;
    body[n++] = inf->n_ch;
    body[n++] = inf->mode;
    body[n++] = inf->whitening;
    body[n++] = inf->fmt;
    body[n++] = inf->crc_cfg;
    body[n++] = (uint8_t)inf->dwell_us_div100;
    for (int i = 0; i < 5; i++) {
        body[n++] = inf->address[i];
    }
    for (int i = 0; i < inf->n_ch; i++) {
        body[n++] = inf->ch[i];
    }
    return core_wrap_record(out, REC_TYPE_INFO, body, (uint16_t)n);
}

uint32_t core_build_text(uint8_t *out, const char *s)
{
    uint16_t n = (uint16_t)strlen(s);
    if (n > 240) {
        n = 240;
    }
    return core_wrap_record(out, REC_TYPE_TEXT, (const uint8_t *)s, n);
}

/* ------------------------------------------------------------------ */
/* channel table helpers                                              */
/* ------------------------------------------------------------------ */
uint8_t core_channel_table(uint8_t table_id, uint8_t *out, uint8_t out_max)
{
    static const uint8_t t_m3_both[]  = {2, 4, 6, 8, 68, 70, 72, 74};
    static const uint8_t t_m3_b0[]    = {2, 4, 6, 8};
    static const uint8_t t_m3_b1[]    = {68, 70, 72, 74};
    static const uint8_t t_m7_both[]  = {1, 3, 5, 7, 9, 68, 70, 72, 74};
    static const uint8_t t_wide[]     = {2, 4, 6, 8, 10, 12, 14, 68, 70, 72, 74};
    const uint8_t *src = t_m3_both;
    uint8_t n = (uint8_t)sizeof(t_m3_both);

    switch (table_id) {
    case 0: src = t_m3_both; n = (uint8_t)sizeof(t_m3_both); break;
    case 1: src = t_m3_b0;   n = (uint8_t)sizeof(t_m3_b0);   break;
    case 2: src = t_m3_b1;   n = (uint8_t)sizeof(t_m3_b1);   break;
    case 3: src = t_m7_both; n = (uint8_t)sizeof(t_m7_both); break;
    case 4: src = t_wide;    n = (uint8_t)sizeof(t_wide);    break;
    default: break;
    }
    if (n > out_max) {
        n = out_max;
    }
    for (uint8_t i = 0; i < n; i++) {
        out[i] = src[i];
    }
    return n;
}
