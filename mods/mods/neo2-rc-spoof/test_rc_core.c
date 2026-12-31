/* Host tests for neo2-rc-spoof pure core (Gate 0, no hardware). */
#include <assert.h>
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include "rc_core.h"
#include "mod_event.h"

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

    /* Candidate that reverts to the stable value must not switch. */
    rc_core_t c2;
    rc_core_init(&c2, &cfg);
    rc_core_set_abs(&c2, RC_AXIS_RZ, 2048, 10); /* candidate MANUAL at 10 */
    rc_core_update(&c2, 10, &st);
    assert(st.mode == RC_MODE_NORMAL);
    rc_core_set_abs(&c2, RC_AXIS_RZ, 0, 40);    /* back to stable NORMAL */
    rc_core_update(&c2, 40, &st);
    rc_core_update(&c2, 200, &st);
    assert(st.mode == RC_MODE_NORMAL);
}

static void test_arm_interlock_and_failsafe(void)
{
    rc_config_t cfg;
    rc_config_default(&cfg);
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
    /* link restored: arm switch is still high, so no rising edge -> stays
     * disarmed until switch goes low then high again with throttle low. */
    rc_core_set_link(&c, 1);
    rc_core_set_abs(&c, RC_AXIS_Z, 0, 5020);
    rc_core_update(&c, 5020, &st);
    assert(!st.failsafe);
    assert(!st.armed);
    rc_core_set_abs(&c, RC_AXIS_RY, 0, 5030);
    rc_core_update(&c, 5030, &st);
    assert(!st.armed);
    rc_core_set_abs(&c, RC_AXIS_RY, 2048, 5040);
    rc_core_update(&c, 5040, &st);
    assert(st.armed);
    /* kill forces neutral/disarmed */
    rc_core_set_kill(&c, 1);
    rc_core_update(&c, 5050, &st);
    assert(st.failsafe && !st.armed && !st.valid);
}

static uint32_t payload_channel(const uint8_t p[13], int ch)
{
    uint64_t v = 0;
    for (int i = 0; i < 8; i++) v |= (uint64_t)p[1 + i] << (8 * i);
    return (uint32_t)((v >> (11 * ch)) & 0x7ff);
}

static void test_payload_golden(void)
{
    rc_state_t st;
    memset(&st, 0, sizeof st);
    st.armed = 1;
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

static void test_payload_mode_and_arm_gate(void)
{
    /* Stick mode bits live in byte 9; RC3/rc171 uses mode 3 -> 0x0c. */
    uint8_t p[13], plive[13], psafe[13];
    rc_state_t st;
    memset(&st, 0, sizeof st);
    st.armed = 1;
    st.throttle = 0.5f;
    rc_build_stick_payload(&st, p);
    assert(p[9] == 0x0c);
    assert((p[9] >> 2 & 7) == RC_STICK_MODE_RC3);

    /* Known limitation: SB N/S/M and buttons are not encoded; only stick mode
     * 3 is written, so manual/normal agree when axes agree. */
    rc_state_t manual = st;
    manual.mode = RC_MODE_MANUAL;
    manual.buttons = 0xffffffffu;
    uint8_t pm[13];
    rc_build_stick_payload(&manual, pm);
    assert(memcmp(p, pm, 13) == 0);

    /* H1 safety gate: unarmed with full stick deflection/high throttle must
     * produce control-neutral (roll/pitch/yaw 1024, throttle low 364), not
     * live values. */
    rc_state_t hot;
    memset(&hot, 0, sizeof hot);
    hot.armed = 0;
    hot.roll = 1.0f;
    hot.pitch = -1.0f;
    hot.throttle = 1.0f;
    hot.yaw = 1.0f;
    rc_build_stick_payload(&hot, psafe);
    assert(payload_channel(psafe, 0) == 1024);
    assert(payload_channel(psafe, 1) == 1024);
    assert(payload_channel(psafe, 2) == 364);
    assert(payload_channel(psafe, 3) == 1024);
    assert(payload_channel(psafe, 4) == 1024);
    assert(psafe[9] == 0x0c);

    /* Same sticks while armed pass through. */
    hot.armed = 1;
    hot.failsafe = 0;
    rc_build_stick_payload(&hot, plive);
    assert(payload_channel(plive, 2) == 1684);
    assert(payload_channel(plive, 0) == 1684);
    assert(payload_channel(plive, 1) == 364);
    assert(payload_channel(plive, 3) == 1684);

    /* Armed but failsafe also forces control-neutral. */
    hot.failsafe = 1;
    uint8_t pfs[13];
    rc_build_stick_payload(&hot, pfs);
    assert(payload_channel(pfs, 2) == 364);
    assert(payload_channel(pfs, 0) == 1024);

    /* NULL state -> safe control-neutral; NULL out is a no-op. */
    rc_build_stick_payload(NULL, psafe);
    assert(payload_channel(psafe, 2) == 364);
    rc_build_stick_payload(&st, NULL);
}

static void test_payload_failsafe_limits(void)
{
    /* Failsafe from rc_core yields centered roll/pitch/yaw and low throttle
     * (channel 2 = 364), which is distinct from the all-1024 calibration
     * neutral helper. */
    uint8_t p[13];
    rc_config_t cfg;
    rc_config_default(&cfg);
    rc_core_t c;
    rc_core_init(&c, &cfg);
    rc_state_t fs;
    rc_core_set_abs(&c, RC_AXIS_Z, 2048, 10);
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

static void test_key_to_mask_and_event_layout(void)
{
    uint32_t seen = 0;
    for (uint32_t code = 0x130; code <= 0x13f; code++)
        seen |= rc_key_to_mask(code);
    for (uint32_t code = 0x2c0; code <= 0x2c7; code++)
        seen |= rc_key_to_mask(code);
    assert(seen == 0x00ffffffu); /* 24 unique bits, no collision */
    assert(rc_key_to_mask(0x13f) == (1u << 15));
    assert(rc_key_to_mask(0x2c0) == (1u << 16));
    assert(rc_key_to_mask(0x12f) == 0);
    assert(rc_key_to_mask(0x2c8) == 0);

    /* Packed event layout matches SpecialManager::specialRemoteControl. */
    assert(sizeof(n2_duss_event_t) == 33);
    assert(offsetof(n2_duss_event_t, payload) == N2_EVENT_PAYLOAD_OFFSET);
    assert(N2_EVENT_LEN_OFFSET == 0x10);
    assert(N2_EVENT_PAYLOAD_OFFSET == 0x14);
    assert(N2_EVENT_PAYLOAD_LEN == 13);

    /* Process gate helper. */
    assert(rc_comm_is_ui("dji_glasses"));
    assert(rc_comm_is_ui("dji_glasses\n"));
    assert(rc_comm_is_ui("dji_glasses_worker"));
    assert(!rc_comm_is_ui("dji_sys"));
    assert(!rc_comm_is_ui(""));
    assert(!rc_comm_is_ui(NULL));
}

static void test_negative_and_invalid_args(void)
{
    rc_config_t cfg;
    rc_config_default(&cfg);
    rc_core_t c;
    rc_core_init(&c, &cfg);
    rc_state_t st;
    rc_core_update(NULL, 0, &st);
    rc_core_update(&c, 0, NULL);
    rc_core_set_abs(NULL, RC_AXIS_X, 1, 0);
    rc_core_set_abs(&c, -1, 2048, 0);
    rc_core_set_abs(&c, RC_AXIS_COUNT, 2048, 0);
    rc_core_set_key(NULL, 1, 1);
    rc_core_set_key(&c, 1u, 1);
    assert(c.buttons == 1u);
    rc_core_set_key(&c, 1u, 0);
    assert(c.buttons == 0u);
    rc_core_set_kill(NULL, 1);
    rc_core_set_link(NULL, 1);
    rc_core_reset_state(NULL);
    assert(feq(rc_norm_centered(-9999, 0.1f), -1.0f));
    assert(feq(rc_norm_centered(9999, 0.1f), 1.0f));
    assert(feq(rc_norm_throttle(-10), 0.0f));
    assert(feq(rc_norm_throttle(9999), 1.0f));
    assert(rc_mode_from_raw(511) == RC_MODE_NORMAL);
    assert(rc_mode_from_raw(512) == RC_MODE_SPORT);
    assert(rc_mode_from_raw(1536) == RC_MODE_MANUAL);
    assert(rc_axis_to_11bit_centered(99.0f) == 1684);
    assert(rc_axis_to_11bit_centered(-99.0f) == 364);
    assert(rc_axis_to_11bit_throttle(99.0f) == 1684);
}

int main(void)
{
    test_defaults_and_axes();
    test_deadband_invert();
    test_mode_debounce();
    test_arm_interlock_and_failsafe();
    test_payload_golden();
    test_payload_mode_and_arm_gate();
    test_payload_failsafe_limits();
    test_key_to_mask_and_event_layout();
    test_negative_and_invalid_args();
    printf("test_rc_core: OK\n");
    return 0;
}
