/*
 * RC-N3 mobile bridge HID report contract (portable C header).
 *
 * Mirrors tools/controllers/rcn3_mobile/hid_mapper.py.  This is a protocol
 * header only: it contains no BLE/USB stacks and no hardware code.
 *
 * 17-byte input report, little-endian, report ID 0x01:
 *
 *   offset  size  field
 *   0       1     report_id = RCN3_HID_REPORT_ID (0x01)
 *   1       12    axes[6] int16 LE: lx, ly, rx, ry, aux1, aux2
 *                 range -32767..32767, 0 = neutral/center
 *   13      2     buttons bitmask uint16 LE
 *   15      1     mode: 0=S, 1=N, 2=C, 3=unknown/unmapped
 *   16      1     flags: bit0 axes valid, bit1 axes timeout/neutral,
 *                       bit2 buttons valid, bit3 buttons timeout/neutral,
 *                       bit4 axes unmapped, bit5 buttons unmapped
 *
 * Safety: the receiver (ESP32/Android) must independently force neutral
 * sticks/cleared buttons after RCN3_HID_WATCHDOG_MS without a fresh report.
 * The Python mapper uses the same default (250 ms).
 */
#ifndef RCN3_HID_PROTOCOL_H
#define RCN3_HID_PROTOCOL_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define RCN3_HID_REPORT_ID        0x01u
#define RCN3_HID_REPORT_SIZE      17u
#define RCN3_HID_AXIS_COUNT       6u
#define RCN3_HID_WATCHDOG_MS      250u

#define RCN3_HID_AXIS_LX          0u
#define RCN3_HID_AXIS_LY          1u
#define RCN3_HID_AXIS_RX          2u
#define RCN3_HID_AXIS_RY          3u
#define RCN3_HID_AXIS_AUX1        4u
#define RCN3_HID_AXIS_AUX2        5u

#define RCN3_HID_AXIS_MIN         (-32767)
#define RCN3_HID_AXIS_MAX         32767

#define RCN3_HID_MODE_S           0u
#define RCN3_HID_MODE_N           1u
#define RCN3_HID_MODE_C           2u
#define RCN3_HID_MODE_UNKNOWN     3u

#define RCN3_HID_FLAG_AXES_VALID     0x01u
#define RCN3_HID_FLAG_AXES_TIMEOUT   0x02u
#define RCN3_HID_FLAG_BUTTONS_VALID  0x04u
#define RCN3_HID_FLAG_BUTTONS_TIMEOUT 0x08u
#define RCN3_HID_FLAG_AXES_UNMAPPED  0x10u
#define RCN3_HID_FLAG_BUTTONS_UNMAPPED 0x20u

#define RCN3_HID_BTN_FN           (1u << 0)
#define RCN3_HID_BTN_PHOTO_VIDEO  (1u << 1)
#define RCN3_HID_BTN_SHUTTER      (1u << 2)
#define RCN3_HID_BTN_PAUSE        (1u << 3)

/* Public-claim RC-N3 idle/range defaults; roles/direction unverified live. */
#define RCN3_HID_CAL_MIN          364
#define RCN3_HID_CAL_CENTER       1024
#define RCN3_HID_CAL_MAX          1684

typedef struct {
    int16_t  axes[RCN3_HID_AXIS_COUNT];
    uint16_t buttons;
    uint8_t  mode;
    uint8_t  flags;
} rcn3_hid_report_t;

/**
 * Map a raw u16-like value in [min, max] to [-32767, +32767].
 * Requires 0 <= min < center < max <= 65535.  Integer rounding matches the
 * Python AxisCalibration.normalize implementation.
 */
static inline int16_t rcn3_hid_axis_from_raw(int raw, int min, int center,
                                              int max, int invert)
{
    int32_t value;
    if (!(0 <= min && min < center && center < max && max <= 0xFFFF)) {
        return 0;
    }
    if (raw < min) {
        raw = min;
    } else if (raw > max) {
        raw = max;
    }
    if (raw >= center) {
        int32_t denom = max - center;
        int64_t num = (int64_t)(raw - center) * RCN3_HID_AXIS_MAX;
        value = (int32_t)((num + denom / 2) / denom);
    } else {
        int32_t denom = center - min;
        int64_t num = (int64_t)(center - raw) * RCN3_HID_AXIS_MAX;
        value = -(int32_t)((num + denom / 2) / denom);
    }
    if (value > RCN3_HID_AXIS_MAX) {
        value = RCN3_HID_AXIS_MAX;
    } else if (value < RCN3_HID_AXIS_MIN) {
        value = RCN3_HID_AXIS_MIN;
    }
    if (invert) {
        value = -value;
    }
    return (int16_t)value;
}

/* Fill a safe neutral report; caller may OR additional flags. */
static inline void rcn3_hid_make_neutral(rcn3_hid_report_t *r, uint8_t flags)
{
    unsigned i;
    for (i = 0; i < RCN3_HID_AXIS_COUNT; ++i) {
        r->axes[i] = 0;
    }
    r->buttons = 0;
    r->mode = RCN3_HID_MODE_UNKNOWN;
    r->flags = (uint8_t)(flags | RCN3_HID_FLAG_AXES_TIMEOUT
                                | RCN3_HID_FLAG_BUTTONS_TIMEOUT);
}

/* Serialize explicitly to little-endian wire bytes (no struct padding). */
static inline void rcn3_hid_pack(const rcn3_hid_report_t *r,
                                 uint8_t out[RCN3_HID_REPORT_SIZE])
{
    unsigned i;
    uint16_t u;
    out[0] = RCN3_HID_REPORT_ID;
    for (i = 0; i < RCN3_HID_AXIS_COUNT; ++i) {
        u = (uint16_t)r->axes[i];
        out[1u + 2u * i] = (uint8_t)(u & 0xFFu);
        out[2u + 2u * i] = (uint8_t)(u >> 8);
    }
    out[13] = (uint8_t)(r->buttons & 0xFFu);
    out[14] = (uint8_t)(r->buttons >> 8);
    out[15] = r->mode;
    out[16] = r->flags;
}

/* Parse 17 little-endian wire bytes; returns 0 on success, -1 on bad ID/size. */
static inline int rcn3_hid_unpack(const uint8_t *in, size_t len,
                                  rcn3_hid_report_t *r)
{
    unsigned i;
    uint16_t u;
    if (len != RCN3_HID_REPORT_SIZE || in[0] != RCN3_HID_REPORT_ID) {
        return -1;
    }
    for (i = 0; i < RCN3_HID_AXIS_COUNT; ++i) {
        u = (uint16_t)((uint16_t)in[1u + 2u * i]
                       | ((uint16_t)in[2u + 2u * i] << 8));
        r->axes[i] = (int16_t)u;
    }
    r->buttons = (uint16_t)((uint16_t)in[13] | ((uint16_t)in[14] << 8));
    r->mode = in[15];
    r->flags = in[16];
    return 0;
}

#if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
_Static_assert(RCN3_HID_REPORT_SIZE == 17u, "unexpected report size");
#endif

#ifdef __cplusplus
}
#endif

#endif /* RCN3_HID_PROTOCOL_H */
