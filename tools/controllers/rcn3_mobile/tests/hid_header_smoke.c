/* Offline smoke test for rcn3_hid_protocol.h (no hardware/BLE stacks). */
#include "../rcn3_hid_protocol.h"
#include <stdio.h>
#include <string.h>

int main(void)
{
    rcn3_hid_report_t r;
    rcn3_hid_report_t back;
    uint8_t buf[RCN3_HID_REPORT_SIZE];

    rcn3_hid_make_neutral(&r, 0);
    if (r.axes[0] != 0 || r.buttons != 0 ||
        r.flags != (RCN3_HID_FLAG_AXES_TIMEOUT | RCN3_HID_FLAG_BUTTONS_TIMEOUT)) {
        fprintf(stderr, "neutral report mismatch\n");
        return 1;
    }

    if (rcn3_hid_axis_from_raw(1024, 364, 1024, 1684, 0) != 0 ||
        rcn3_hid_axis_from_raw(1684, 364, 1024, 1684, 0) != 32767 ||
        rcn3_hid_axis_from_raw(364, 364, 1024, 1684, 0) != -32767 ||
        rcn3_hid_axis_from_raw(1684, 364, 1024, 1684, 1) != -32767 ||
        rcn3_hid_axis_from_raw(99999, 364, 1024, 1684, 0) != 32767) {
        fprintf(stderr, "axis normalization mismatch\n");
        return 1;
    }

    r.axes[RCN3_HID_AXIS_LX] = rcn3_hid_axis_from_raw(1684, 364, 1024, 1684, 0);
    r.axes[RCN3_HID_AXIS_LY] = rcn3_hid_axis_from_raw(364, 364, 1024, 1684, 0);
    r.axes[RCN3_HID_AXIS_RX] = 100;
    r.axes[RCN3_HID_AXIS_RY] = -100;
    r.axes[RCN3_HID_AXIS_AUX1] = 1;
    r.axes[RCN3_HID_AXIS_AUX2] = -1;
    r.buttons = RCN3_HID_BTN_FN | RCN3_HID_BTN_PAUSE;
    r.mode = RCN3_HID_MODE_N;
    r.flags = RCN3_HID_FLAG_AXES_VALID | RCN3_HID_FLAG_BUTTONS_VALID;

    rcn3_hid_pack(&r, buf);
    if (buf[0] != RCN3_HID_REPORT_ID || buf[15] != RCN3_HID_MODE_N ||
        buf[16] != r.flags || buf[13] != (uint8_t)(r.buttons & 0xFF) ||
        buf[14] != (uint8_t)(r.buttons >> 8)) {
        fprintf(stderr, "packed header bytes mismatch\n");
        return 1;
    }
    /* lx = 32767 -> ff 7f, ly = -32767 -> 01 80 (two's complement). */
    if (buf[1] != 0xFF || buf[2] != 0x7F || buf[3] != 0x01 || buf[4] != 0x80) {
        fprintf(stderr, "packed LE axis bytes mismatch: %02x %02x %02x %02x\n",
                buf[1], buf[2], buf[3], buf[4]);
        return 1;
    }

    memset(&back, 0, sizeof(back));
    if (rcn3_hid_unpack(buf, sizeof(buf), &back) != 0 ||
        memcmp(&r, &back, sizeof(r)) != 0) {
        fprintf(stderr, "unpack roundtrip mismatch\n");
        return 1;
    }
    if (rcn3_hid_unpack(buf, sizeof(buf) - 1, &back) == 0) {
        fprintf(stderr, "short report accepted\n");
        return 1;
    }

    puts("C header smoke: OK");
    return 0;
}
