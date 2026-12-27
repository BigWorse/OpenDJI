/* Host tests for neo2-rc-spoof pure core (Gate 0). */
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "rc_core.h"

static int feq(float a, float b)
{
    return fabsf(a - b) < 1e-5f;
}

static void test_defaults_and_axes(void)
{
    rc_config_t cfg;
    rc_config_default(&cfg);
    assert(cfg.axis_roll == RC_AXIS_X);
    assert(cfg.axis_pitch == RC_AXIS_Y);
    assert(cfg.axis_throttle == RC_AXIS_Z);
    assert(cfg.axis_yaw == RC_AXIS_RX);
    assert(cfg.axis_arm == RC_AXIS_RY);
    assert(cfg.axis_mode == RC_AXIS_RZ);
    assert(cfg.arm_threshold == 1024);

    rc_core_t c;
    rc_core_init(&c, &cfg);
    rc_state_t st;
    rc_core_update(&c, 0, &st);
    assert(feq(st.roll, 0.0f) && feq(st.pitch, 0.0f));
    assert(feq(st.throttle, 0.0f) && feq(st.yaw, 0.0f));
    assert(st.mode == RC_MODE_NORMAL);
    assert(!st.armed && !st.arm_switch);

    rc_core_set_abs(&c, RC_AXIS_X, 2048, 10);
    rc_core_set_abs(&c, RC_AXIS_Y, 0, 10);
    rc_core_set_abs(&c, RC_AXIS_Z, 1024, 10);
    rc_core_set_abs(&c, RC_AXIS_RX, 0, 10);
    rc_core_update(&c, 10, &st);
    assert(feq(st.roll, 1.0f));
    assert(feq(st.pitch, -1.0f));
    assert(feq(st.throttle, 0.5f));
    assert(feq(st.yaw, -1.0f));
}

static void test_deadband_invert(void)
{
    rc_config_t cfg;
    rc_config_default(&cfg);
    cfg.deadband = 0.05f;
    cfg.invert_pitch = 1;
    cfg.invert_throttle = 1;
    rc_core_t c;
    rc_core_init(&c, &cfg);
    rc_state_t st;
    rc_core_set_abs(&c, RC_AXIS_X, 1040, 10); /* 0.0156 < 0.05 */
    rc_core_set_abs(&c, RC_AXIS_Y, 2048, 10);
    rc_core_set_abs(&c, RC_AXIS_Z, 0, 10);
    rc_core_update(&c, 10, &st);
    assert(feq(st.roll, 0.0f));
    assert(feq(st.pitch, -1.0f));
    assert(feq(st.throttle, 1.0f));
}

static void test_mode_debounce(void)
{
    rc_config_t cfg;
    rc_config_default(&cfg);
    cfg.mode_debounce_ms = 80;
    rc_core_t c;
    rc_core_init(&c, &cfg);
    rc_state_t st;
    rc_core_set_abs(&c, RC_AXIS_RZ, 0, 0);
    rc_core_update(&c, 0, &st);
    assert(st.mode == RC_MODE_NORMAL);
    rc_core_set_abs(&c, RC_AXIS_RZ, 2048, 10);
    rc_core_update(&c, 10, &st);
    assert(st.mode == RC_MODE_NORMAL);
    rc_core_update(&c, 80, &st);
    assert(st.mode == RC_MODE_NORMAL);
    rc_core_update(&c, 90, &st);
    assert(st.mode == RC_MODE_MANUAL);
    rc_core_set_abs(&c, RC_AXIS_RZ, 1024, 100);
    rc_core_update(&c, 110, &st);
    assert(st.mode == RC_MODE_MANUAL);
    rc_core_update(&c, 190, &st);
    assert(st.mode == RC_MODE_SPORT);
}

static void test_arm_interlock_and_failsafe(void)
{
    rc_config_t cfg;
    rc_config_default(&cfg);
    cfg.failsafe_timeout_ms = 200;
    rc_core_t c;
    rc_core_init(&c, &cfg);
    rc_state_t st;
    /* throttle low, arm switch rises -> armed */
    rc_core_set_abs(&c, RC_AXIS_Z, 0, 100);
    rc_core_set_abs(&c, RC_AXIS_RY, 2048, 100);
    rc_core_update(&c, 100, &st);
    assert(st.arm_switch && st.armed && !st.failsafe);
    /* throttle high then drop arm switch -> disarm */
    rc_core_set_abs(&c, RC_AXIS_Z, 1024, 120);
    rc_core_update(&c, 120, &st);
    assert(st.armed);
    rc_core_set_abs(&c, RC_AXIS_RY, 0, 130);
    rc_core_update(&c, 130, &st);
    assert(!st.armed);
    /* re-arm while throttle high must be refused */
    rc_core_set_abs(&c, RC_AXIS_RY, 2048, 140);
    rc_core_update(&c, 140, &st);
    assert(st.arm_switch && !st.armed);
    /* evdev emits events only on change: a long event gap while the HID link
     * stays open (sticks held / idle) must NOT trip failsafe. */
    rc_core_update(&c, 5000, &st);
    assert(!st.failsafe && st.valid);
    /* explicit HID loss/unplug -> failsafe neutral, disarmed */
    rc_core_set_link(&c, 0);
    rc_core_update(&c, 5010, &st);
    assert(st.failsafe && !st.armed && !st.valid);
    assert(feq(st.roll, 0) && feq(st.throttle, 0));
    /* link restored, next feed works, kill also forces neutral */
    rc_core_set_link(&c, 1);
    rc_core_set_abs(&c, RC_AXIS_Z, 0, 5020);
    rc_core_update(&c, 5020, &st);
    assert(!st.failsafe);
    rc_core_set_kill(&c, 1);
    rc_core_update(&c, 5030, &st);
    assert(st.failsafe && !st.armed && !st.valid);
}

static void test_payload_golden(void)
{
    rc_state_t st;
    memset(&st, 0, sizeof st);
    st.mode = RC_MODE_NORMAL;
    st.throttle = 0.5f; /* center = 1024 */
    uint8_t p[13], neutral[13];
    rc_build_stick_payload(&st, p);
    /* W2 golden neutral payload. */
    const uint8_t golden_hex[13] = {
        0x00, 0x00, 0x04, 0x20, 0x00, 0x01, 0x08, 0x40,
        0x00, 0x0c, 0x00, 0x00, 0x00
    };
    memcpy(neutral, golden_hex, 13);
    for (int i = 0; i < 13; i++) {
        if (p[i] != neutral[i]) {
            fprintf(stderr, "payload mismatch at %d: got %02x want %02x\n",
                    i, p[i], neutral[i]);
            assert(0);
        }
    }
    rc_build_neutral_payload(p);
    assert(memcmp(p, neutral, 13) == 0);
    assert(rc_axis_to_11bit_centered(1.0f) == 1684);
    assert(rc_axis_to_11bit_centered(-1.0f) == 364);
    assert(rc_axis_to_11bit_throttle(0.0f) == 364);
    assert(rc_axis_to_11bit_throttle(1.0f) == 1684);
}

static uint32_t payload_channel(const uint8_t p[13], int ch)
{
    uint64_t v = 0;
    for (int i = 0; i < 8; i++) v |= (uint64_t)p[1 + i] << (8 * i);
    return (uint32_t)((v >> (11 * ch)) & 0x7ff);
}

static void test_payload_mode_and_failsafe_limits(void)
{
    /* Stick mode bits live in byte 9; RC3/rc171 uses mode 3 -> 0x0c. */
    uint8_t p[13];
    rc_state_t st;
    memset(&st, 0, sizeof st);
    st.throttle = 0.5f;
    rc_build_stick_payload(&st, p);
    assert(p[9] == 0x0c);
    assert((p[9] >> 2 & 7) == RC_STICK_MODE_RC3);

    /* Known limitation: SB N/S/M and ARM are not encoded in the 13-byte
     * payload; only the RC3 stick mode is written. */
    rc_state_t manual = st;
    manual.mode = RC_MODE_MANUAL;
    manual.arm_switch = 1;
    manual.armed = 1;
    manual.buttons = 0xffffffffu;
    uint8_t pm[13];
    rc_build_stick_payload(&manual, pm);
    assert(memcmp(p, pm, 13) == 0);

    /* Failsafe from rc_core yields centered roll/pitch/yaw and low throttle
     * (channel 2 = 364), which is distinct from the all-1024 calibration
     * neutral helper. */
    rc_config_t cfg;
    rc_config_default(&cfg);
    rc_core_t c;
    rc_core_init(&c, &cfg);
    rc_state_t fs;
    rc_core_set_abs(&c, RC_AXIS_Z, 0, 10);
    rc_core_set_abs(&c, RC_AXIS_X, 2048, 10);
    rc_core_set_link(&c, 0);
    rc_core_update(&c, 10, &fs);
    assert(fs.failsafe && !fs.armed && !fs.valid);
    rc_build_stick_payload(&fs, p);
    assert(payload_channel(p, 0) == 1024);
    assert(payload_channel(p, 1) == 1024);
    assert(payload_channel(p, 2) == 364);
    assert(payload_channel(p, 3) == 1024);
    assert(payload_channel(p, 4) == 1024);
    rc_build_neutral_payload(p);
    assert(payload_channel(p, 2) == 1024);
}

int main(void)
{
    test_defaults_and_axes();
    test_deadband_invert();
    test_mode_debounce();
    test_arm_interlock_and_failsafe();
    test_payload_golden();
    test_payload_mode_and_failsafe_limits();
    printf("test_rc_core: OK\n");
    return 0;
}
