/*
 * Cross-language probe for rcn3_hid_protocol.h.
 *
 * Modes (offline only, no hardware):
 *   probe constants
 *   probe pack <lx> <ly> <rx> <ry> <aux1> <aux2> <buttons> <mode> <flags>
 *   probe unpack <32-hex-chars>
 *   probe axis <raw> <min> <center> <max> <invert> <deadzone>
 */
#include "../rcn3_hid_protocol.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int hexval(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

int main(int argc, char **argv)
{
    if (argc >= 2 && strcmp(argv[1], "constants") == 0) {
        printf("REPORT_ID=%#x\n", (unsigned)RCN3_HID_REPORT_ID);
        printf("REPORT_SIZE=%u\n", (unsigned)RCN3_HID_REPORT_SIZE);
        printf("AXIS_COUNT=%u\n", (unsigned)RCN3_HID_AXIS_COUNT);
        printf("WATCHDOG_MS=%u\n", (unsigned)RCN3_HID_WATCHDOG_MS);
        printf("AXIS_LX=%u\n", (unsigned)RCN3_HID_AXIS_LX);
        printf("AXIS_LY=%u\n", (unsigned)RCN3_HID_AXIS_LY);
        printf("AXIS_RX=%u\n", (unsigned)RCN3_HID_AXIS_RX);
        printf("AXIS_RY=%u\n", (unsigned)RCN3_HID_AXIS_RY);
        printf("AXIS_AUX1=%u\n", (unsigned)RCN3_HID_AXIS_AUX1);
        printf("AXIS_AUX2=%u\n", (unsigned)RCN3_HID_AXIS_AUX2);
        printf("AXIS_MIN=%d\n", (int)RCN3_HID_AXIS_MIN);
        printf("AXIS_MAX=%d\n", (int)RCN3_HID_AXIS_MAX);
        printf("MODE_S=%u\n", (unsigned)RCN3_HID_MODE_S);
        printf("MODE_N=%u\n", (unsigned)RCN3_HID_MODE_N);
        printf("MODE_C=%u\n", (unsigned)RCN3_HID_MODE_C);
        printf("MODE_UNKNOWN=%u\n", (unsigned)RCN3_HID_MODE_UNKNOWN);
        printf("FLAG_AXES_VALID=%u\n", (unsigned)RCN3_HID_FLAG_AXES_VALID);
        printf("FLAG_AXES_TIMEOUT=%u\n", (unsigned)RCN3_HID_FLAG_AXES_TIMEOUT);
        printf("FLAG_BUTTONS_VALID=%u\n", (unsigned)RCN3_HID_FLAG_BUTTONS_VALID);
        printf("FLAG_BUTTONS_TIMEOUT=%u\n", (unsigned)RCN3_HID_FLAG_BUTTONS_TIMEOUT);
        printf("FLAG_AXES_UNMAPPED=%u\n", (unsigned)RCN3_HID_FLAG_AXES_UNMAPPED);
        printf("FLAG_BUTTONS_UNMAPPED=%u\n", (unsigned)RCN3_HID_FLAG_BUTTONS_UNMAPPED);
        printf("FLAG_AXES_UNVERIFIED=%u\n", (unsigned)RCN3_HID_FLAG_AXES_UNVERIFIED);
        printf("FLAG_BUTTONS_UNVERIFIED=%u\n", (unsigned)RCN3_HID_FLAG_BUTTONS_UNVERIFIED);
        printf("BTN_FN=%u\n", (unsigned)RCN3_HID_BTN_FN);
        printf("BTN_PHOTO_VIDEO=%u\n", (unsigned)RCN3_HID_BTN_PHOTO_VIDEO);
        printf("BTN_SHUTTER=%u\n", (unsigned)RCN3_HID_BTN_SHUTTER);
        printf("BTN_PAUSE=%u\n", (unsigned)RCN3_HID_BTN_PAUSE);
        printf("CAL_MIN=%d\n", (int)RCN3_HID_CAL_MIN);
        printf("CAL_CENTER=%d\n", (int)RCN3_HID_CAL_CENTER);
        printf("CAL_MAX=%d\n", (int)RCN3_HID_CAL_MAX);
        return 0;
    }
    if (argc == 11 && strcmp(argv[1], "pack") == 0) {
        rcn3_hid_report_t r;
        uint8_t buf[RCN3_HID_REPORT_SIZE];
        unsigned i;
        r.axes[0] = (int16_t)atoi(argv[2]);
        r.axes[1] = (int16_t)atoi(argv[3]);
        r.axes[2] = (int16_t)atoi(argv[4]);
        r.axes[3] = (int16_t)atoi(argv[5]);
        r.axes[4] = (int16_t)atoi(argv[6]);
        r.axes[5] = (int16_t)atoi(argv[7]);
        r.buttons = (uint16_t)strtoul(argv[8], NULL, 0);
        r.mode = (uint8_t)atoi(argv[9]);
        r.flags = (uint8_t)atoi(argv[10]);
        rcn3_hid_pack(&r, buf);
        for (i = 0; i < RCN3_HID_REPORT_SIZE; ++i) {
            printf("%02x", (unsigned)buf[i]);
        }
        printf("\n");
        return 0;
    }
    if (argc == 3 && strcmp(argv[1], "unpack") == 0 &&
        strlen(argv[2]) == RCN3_HID_REPORT_SIZE * 2u) {
        uint8_t buf[RCN3_HID_REPORT_SIZE];
        rcn3_hid_report_t r;
        uint8_t repack[RCN3_HID_REPORT_SIZE];
        unsigned i;
        char out[RCN3_HID_REPORT_SIZE * 2u + 1u];
        for (i = 0; i < RCN3_HID_REPORT_SIZE; ++i) {
            int hi = hexval(argv[2][2u * i]);
            int lo = hexval(argv[2][2u * i + 1u]);
            if (hi < 0 || lo < 0) return 2;
            buf[i] = (uint8_t)((hi << 4) | lo);
        }
        if (rcn3_hid_unpack(buf, sizeof(buf), &r) != 0) {
            return 1;
        }
        rcn3_hid_pack(&r, repack);
        for (i = 0; i < RCN3_HID_REPORT_SIZE; ++i) {
            sprintf(out + 2u * i, "%02x", (unsigned)repack[i]);
        }
        out[RCN3_HID_REPORT_SIZE * 2u] = '\0';
        puts(out);
        return 0;
    }
    if (argc == 8 && strcmp(argv[1], "axis") == 0) {
        int raw = atoi(argv[2]);
        int mn = atoi(argv[3]);
        int ctr = atoi(argv[4]);
        int mx = atoi(argv[5]);
        int inv = atoi(argv[6]);
        double dz = strtod(argv[7], NULL);
        printf("%d\n", (int)rcn3_hid_axis_from_raw_ext(raw, mn, ctr, mx, inv, dz));
        return 0;
    }
    fprintf(stderr, "bad arguments\n");
    return 2;
}
