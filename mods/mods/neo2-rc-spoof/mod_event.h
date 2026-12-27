/* Packed DUSS event layout consumed directly by SpecialManager::specialRemoteControl.
 * Verified from N3 1300 (0x20b4e0) and G3 1600 (0x186e28): len u32 at +0x10,
 * 13-byte payload at +0x14; header cmd_id/cmd_set are not read by the callee. */
#ifndef NEO2_MOD_EVENT_H
#define NEO2_MOD_EVENT_H

#include <stdint.h>

#define N2_EVENT_HDR_SIZE 20
#define N2_EVENT_LEN_OFFSET 0x10
#define N2_EVENT_PAYLOAD_OFFSET 0x14
#define N2_EVENT_PAYLOAD_LEN 13

typedef struct __attribute__((packed)) {
    uint8_t hdr[N2_EVENT_HDR_SIZE];
    uint8_t payload[N2_EVENT_PAYLOAD_LEN];
} n2_duss_event_t;

#endif
