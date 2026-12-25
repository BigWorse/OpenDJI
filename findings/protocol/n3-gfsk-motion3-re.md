# N3 GFSK agent / Motion 3 controller link — static RE

**Status:** static, read-only reverse engineering of the pulled N3 binaries and
configuration. No device was modified and no vendor binary is copied into this
repository. Complements
[`neo2-rc3-spoof.md`](neo2-rc3-spoof.md) and
[`controller-gfsk-public-refs.md`](controller-gfsk-public-refs.md); the live
Motion 3 / N3 baseline and USB notes live in
[`../../docs/guides/rc-and-motion-usb.md`](../../docs/guides/rc-and-motion-usb.md).

---

## 1. Scope and evidence

Analyzed from pulled N3 `e3t_zv300` build `38448` binaries/config (local scratch only; vendor files are not committed):

| File | Size | Build ID / SHA-256 (first 16) | Role |
|---|---:|---|---|
| `dji_gfsk_agent` | 164,032 | `b9024fe2c8d87911a6c9bcc8d9806087` / `ab526b7cd1ffa9c9` | GFSK peer/pair/stick/loader agent (`0x0e03`, DUML id `0x6e`) |
| `dji_wlm` | 1,570,104 | `95088500b8256a140182dbf1e9dc8a13` / `6b8cb5b916f5c2a8` | WLM master; has `.gnu_debugdata` symbols |
| `libwlm.so` | 356,976 | `13398ca43563c9367bcf7e5e4eecc71c` / `706639a4be359f8e` | WLM shared library / share-info helpers |
| `dji_glasses` | 276,072 | `cd04d752daf14635f13e0cd62b44e6f1` / `0e223e0552fccef3` | Goggles service binary (thin; UI `SpecialManager` not in this file) |
| `gfsk_agent_cfg.json` | 4,698 | `4cd05d3fcb0dcfb2` | `/system/etc/gfsk_agent_cfg.json` copy |
| `dji.json` | 215,832 | `df9ae313726582b4` | DUSS route table / service config |

Tools: `r2`, `llvm-objdump`, `strings`, `readelf`, `objdump`. Addresses are
ELF virtual addresses in the un-relocated PIE image. Where a check is an
inference rather than an instruction-level fact it is marked **(inference)**.

---

## 2. Architecture

```
 controller (Motion 3 / RC)
        │ 2.4 GHz GFSK (air PHY, not covered here)
        ▼
 nRF52810 GFSK modem  ── SPI ──  dji_gfsk_agent
   /dev/master_nrf52810_rx        ├─ gfsk_data_io_task (0x12400/0x1241c)
   /dev/slave_nrf52810_rx         ├─ local msgq  (0x69 WL responses)
   GPIO 56 reset / 91 fem /       ├─ remote msgq (0x96 RM frames)
   83 sync / 93 dtm_uart          ├─ event_fwd  (v1/DUSS ↔ RM 0x96)
                                  ├─ link_mgr/dev_mgr (peer cache, pairing)
                                  ├─ stick_proc (gfsk_stick_fwd 0x22600)
                                  └─ upgrade_proxy / v1 loader
                                         │ DUSS event client / Unix socket
                                         ▼
                              `/duss/mb/0x<local_router_host_id>` (0x1c01)
                                         │
                 host 0x1c00 (gls_sdr) / 0x1c06 (ar_home) / 0x1c01 (system)
```

Verified wiring:

- `gfsk_agent_cfg.json` sets `host_id: 0x0e03`, `local_router_host_id:
  0x1c01`, `product_type: ZV300`, `service_type: GND`. `dji.json`
  `gfsk_agent_service.mb_route_table.gfsk` is `vt_gnd` index 3 (`0x0e03`) and
  has local glass routes for `0x1c0`, `0x1c1`, `0x1c5`, `0x1c6` (plus
  `0x1c0`/`0x1c1` for `dji_wlm` and `gls_sdr`). `router_control.wlm_hostid` is
  host 14 index 7 (`0x0e07`).
- `gfsk_event_fwd_init` (`0x13c80`): builds peer address with format `%s/0x%x`
  (`0xa524`) from string `/duss/mb` (`0x9599`) and the configured
  `local_router_host_id`, creating a Unix datagram socket (`socket(1,2,0)`,
  fd stored at handle `+0x958`). `gfsk_event_fwd_to_internal` (`0x13ee0`)
  sends v1 messages to this address; `gfsk_event_fwd_to_external` (`0x141e0`)
  wraps outgoing v1 messages in RM `0x96` frames for the modem.
- Data I/O threads initialized in `gfsk_data_io_init` (`0x11610`):
  local rx msgq `+0xa10` (depth `0x276`), remote rx msgq `+0xa28` (depth
  `0x1423`), tx msgq, and three tasks: `gfsk_data_io_local_msgq_proc_task`
  (`0x11d10`), `gfsk_data_io_remote_msgq_proc_task` (`0x120e0`), and
  `gfsk_data_io_task` (`0x12400`, includes SPI slave read/tx path).
- `gfsk_data_io_task` reads the SPI slave `/dev/slave_nrf52810_rx` via
  `gfsk_spi_slave_read` and scans bytes for SOF `0x69` (`gfsk_wl_api_get_sof`
  returns 0 only for `0x69`/`0x96`, `-1` otherwise) or `0x96`. It parses each
  frame and routes it as described in §3.
- `dji_gfsk_agent` is linked against `libwlm.so` and uses only
  `wlm_share_info_peek` (plus local hash/peer code); WLM itself consumes the
  higher-level bind/product state (§5.4).

---

## 3. Protocol / frame layout

There are three distinct layers; do not conflate the byte layouts.

### 3.1 WL local frame (SOF `0x69`, AP ↔ GFSK modem)

Encapsulated by `gfsk_wl_api_encap_wl_msg` (`0x1e020`), parsed by
`gfsk_wl_api_parse_wl_msg` (`0x1df30`), checked by
`gfsk_wl_api_check_integrity` (`0x1dd70`). Also used as the payload type of the
normal 0x69 path through the local msgq (`gfsk_data_io_local_data_handle`,
inlined in `gfsk_data_io_local_msgq_proc_task` at `0x11d10`).

```
off  size  field
+0   1     SOF 0x69
+1   1     bits[5:0] = total_len (payload_len + 4, max 63)
           bit6/bit7 = flags (parser returns both separately)
+2   1     encoder writes 0x56 here (arg5=5 high nibble, arg6=6 low nibble);
           parser ignores this byte
+3   1     checksum = (sum of payload bytes) & 0xff
+4   N     payload[0..N-1]
```

- Check: `len = (u16 at +1) & 0x3f`; rejects `len < 4`; sums bytes `+4 .. +4+len-4`
  and compares low 8 bits with `+3` (log `invalid pkt checksum 0x%x, calc
  checksum 0x%x` at `0x459a`).
- Parse outputs (`0x1df30`):
  - `total_len` (u16, from check)
  - `byte1.bit6`, `byte1.bit7`
  - `payload[0] & 0x1f` → **data_type** (5 bits)
  - `payload[1] & 7`
  - `payload[1] >> 3` (5 bits)
  - `payload[2]` (full byte)
  - return `max(0, total_len - 7)` (remaining bytes after the fixed fields;
    the caller keeps the frame itself, e.g. `frame + 7` for stick in RM, see
    §3.2; for 0x69 the local handler re-parses the whole frame).
- Encoder flags: typical requests call with `w4=5, w5=6, w6=0, w7=1`, giving
  byte1 = `0x40 | (payload_len + 4)` and byte2 = `0x56`. `w6=1, w7=0` gives
  byte1 = `0x80 | len` (seen on time-sync path); `w6` drives bit7 and
  `!(w6&1) && (w7!=0)` drives bit6. Maximum payload passed to encap is
  `< 0x3c` (60 B); longer logs `invalid wl_data_len`.
- Outbound 0x69 request/response data types (verified in the caller switch
  table at `0xa8c2`; response dispatch in `gfsk_data_io_local_data_handle`):

| data_type (`payload[0]&0x1f`) | Handler / meaning | Evidence |
|---:|---|---|
| 1 | `gfsk_dev_mgr_set_rf_ver_info` (RF version info) | case target `0x11f9c` |
| 2 | `gfsk_dev_mgr_update_dev` (link status / RF / RC stats) | `0x12034` |
| 3 | `gfsk_dev_mgr_set_pwr_level_ack` | `0x12048` |
| 4 | `gfsk_dev_mgr_pair_ack` | `0x12004` |
| 5 | `gfsk_dev_mgr_recv_freq_info_ack` | `0x12018` |
| 6 | `gfsk_ci_test_ack` | `0x12024` |
| 7 | `gfsk_upgrade_proxy_proc_fw_entry_ack` | `0x1205c` |
| 13 (`0x0d`) | `gfsk_dev_mgr_recv_rtc_counter_from_gfsk` | `0x12070` |
| 20 (`0x14`) | `gfsk_log_mgr_record_chip_log` | `0x12084` |
| 22 (`0x16`) | `gfsk_log_mgr_record_crash_dump` | `0x12094` |
| 31 (`0x1f`) | `gfsk_factory_test_ack` | `0x11ff4` |
| other 1..31 | no-op (`0x11d8c`) | jump-table default |

  Sample outbound payloads (little-endian):
  - RF get version: 4 B `01 00 00 00` (`0x15090`).
  - Pair start: 4 B `04 00 00 01` (`0x15678`); cancel: `04 00 00 02`
    (`0x15768`; function `gfsk_dev_mgr_cancel_pair` at `0x156b0`, `w8=4 |
    0x200<<16`, len 4).
  - Write freq mode: 5 B `05 00 00 02 <mode>` (`0x15f90`, payload[4]=mode).
  - Write country/area info: 7 B `05 00 00 01 <area> <country[0..1]>`
    (`0x160a0`).
  - Enter loader / FW entry: 4 B `07 00 00 00` (`0x1c310`, also `0x133c8`).
  - Time sync uses the `w6=1,w7=0` variant (byte1 `0x80|len`), payload 9 B
    (`0x18928`).
- Incoming 0x69 frames are always forwarded to the local rx msgq (`0x1277c`)
  after parse. The "not support data type" log (`0x12880`) is emitted for
  data types other than 2/20 but does not drop the frame; `local_data_handle`
  later dispatches using the table above.

### 3.2 RM remote frame (SOF `0x96`, modem ↔ AP events/sticks)

Encapsulated by `gfsk_wl_api_rm_encap_wl_msg` (`0x1e650`), parsed by
`gfsk_wl_api_rm_parse_wl_msg` (`0x1e5c0`), checked by
`gfsk_wl_api_rm_check_integrity` (`0x1e3a0`).

```
off  size  field
+0   1     SOF 0x96
+1   2     total_len (u16 LE; valid 7..0x407)
+3   2     checksum (u16 LE) = sum(payload bytes at +5..total-1), truncated 16 bits
+5   1     data_type / forward type (parser output #1)
+6   1     second byte (for outgoing event frames = incrementing seq byte at bss 0x29df8)
+7   N     body (total_len - 7 bytes)
```

- `rm_check_integrity` sums bytes from `+5` for `len-5` bytes and compares the
  u16 to `+3` (`invalid pkt checksum ... data_type may` log at `0x4b2b`).
- `rm_parse_wl_msg` outputs: `total_len` (`u16`), byte `+5` (data_type), byte
  `+6` (extra/seq), and `halfword total_len - 7` (body length). In
  `gfsk_data_io_task` (`0x126d8`):
  - `data_type == 1`: enqueue whole frame to remote msgq (`0x127dc`,
    device `+0xa28`). `gfsk_data_io_remote_msgq_proc_task` (`0x120fc`)
    validates SOF `0x96`/len, re-parses, and if byte `+5` is 1 calls
    `gfsk_event_fwd_to_internal(frame + 7)` (body starts with the v1 `0x55`
    message).
  - `data_type == 2`: call `gfsk_stick_fwd(frame + 7, total_len - 7)`
    (`0x126f4`–`0x126fc`). **This is the only call site of
    `gfsk_stick_fwd` in the binary.** Stick frames arrive as RM `0x96`, not
    normal WL `0x69`. Body length is expected to be 13.
  - other data_type: logs `not support data type: %d` and drops.
- Outbound RM from `gfsk_event_fwd_to_external` (`0x141e0`):
  payload = `[1, seq_byte, v1_msg_bytes...]`, `seq_byte` taken from and
  incremented at bss `0x29df8`; total length = `v1_len + 7`; `rm_encap`
  called with payload length `v1_len + 2`. Check `len < 0x408`.
- No AEAD/MAC is checked at this layer; only the additive checksum is
  verified.

### 3.3 v1 / DUSS MB frame (SOF `0x55`)

Encapsulated by `gfsk_v1_api_encap_v1` (`0x1d150`) →
`gfsk_v1_api_encap_v1_internal` (`0x1d230`); parsed by
`gfsk_v1_api_parse_input_v1` (`0x1cf00`) (uses `mb_parse_message_v1`), sent
by `gfsk_v1_api_send_rcv_parse` (`0x1d3c0`). Used for DUSS event forwarding
(in RM `data_type 1`) and for loader-mode commands.

```
off  size  field
+0   1     SOF 0x55
+1   2     uint16 total_len | 0x400   (total = payload_len + 13)
+3   1     CRC8 (duss_util_crc8_append(buf, 4, seed 0x77))
+4   1     sender (e.g. 0x6e in loader commands; MB host id in events)
+5   1     receiver
+6   2     uint16 seq (0 in loader commands)
+8   1     cmd_type
+9   1     cmd_set
+10  1     cmd_id
+11  N     payload
last 2    CRC16 (duss_util_crc16_append(buf, total, seed 0x3692))
```

- `gfsk_v1_api_parse_input_v1` checks `mb_parse_message_v1` success, requires
  `payload_len = total_len - 13 <= 0x72` (114), and returns sender/receiver at
  `+4/+5`, cmd_type/set/id at `+8/+9/+10`, payload copy. Verbose debug log at
  `0x608b` prints `sender 0x%x, receiver 0x%x, cmd type 0x%x, cmd set 0x%x,
  cmd id 0x%x`; length log at `0x6463` prints `v1 len, payload len, sof, hdr
  crc`.
- Max v1 encap total is `< 0x401`; payload length is carried in the low bits
  with flag `0x400` (the parser masks `& 0x3ff`). `gfsk_v1_proto_init`
  (`0x1ce50`) initializes a 1024-byte ring buffer at handle `+0x400`.

### 3.4 DUSS event-send header used by `gfsk_stick_fwd`

`duss_event_send(handle+0x950, &hdr)` expects a 20-byte header followed by
payload; verified from the exact stores in `gfsk_stick_fwd`:

```
off  size  field
+0x00 2    cmd_id  (low u16)              ┐ packed as 32-bit
+0x02 2    cmd_set (high u16)             ┘ event_id = (cmd_set<<16)|cmd_id
+0x04 2    zero (part of memset region)
+0x06 2    destination host id (0x1c00 or 0x1c06; encoder writes 4 bytes, upper 0)
+0x08 2    zero in these frames (attr field in other DUSS messages)
+0x0a 2    zero
+0x0c 2    global seq_id (u16, bss 0x29e5c)
+0x0e 2    zero
+0x10 4    payload_len (u32)
+0x14 N    payload (rest of the 0x404-byte buffer zeroed)
```

The first four bytes of the 0x0102 frame are `02 00 01 00`, i.e. `cmd_id=2`,
`cmd_set=1` (`0x00010002`); the 0x0605 frame has `05 00 06 00`, i.e.
`cmd_id=5`, `cmd_set=6` (`0x00060005`).

---

## 4. Stick path, message IDs and special modes

`gfsk_stick_fwd(uint8_t *msg, uint16_t len)` at **`0x22600`** (size 2820 B)
contains inlined copies of the named helpers whose `__func__` strings remain
in `.rodata`:

| Embedded helper name | String addr | Mode handled (bits 2..4 of u32 at `msg+9`) |
|---|---:|---:|
| `gfsk_stick_fwd_to_1c06` | `0x235f` | 6 (first 0x0102 copy to `0x1c06`) |
| `gfsk_stick_fwd_to_1c00` | `0x6976` | 6 (second 0x0102) and shared sender for modes 3/4 |
| `gfsk_special_stick_fwd_221` | `0x5ca8` | 6 (Motion 3 / `rc221` live case) |
| `gfsk_special_stick_fwd_1695` | `0x9765` | 4 |
| `gfsk_special_stick_fwd_171` | `0x9d1c` | 3 (RC3 / `rc171` per existing doc) |

### 4.1 Entry checks and common state

- `w8 = *(u32 *)(msg + 9)` (unaligned load `ldur w8,[x0,9]`).
- Drop condition at `0x22634`–`0x22688`: if `(w8 & 0x1c) == 0x1c` (stick mode
  bits all ones), `msg[0] & 1` is set, and `w8.bit25` (`msg[12] & 2`) is clear
  → log `gfsk_agent: stick_proc: %s, drop` (`0x9744`) and return.
- Global seq counter at `0x29e5c` is incremented on every call; `seq_id` is
  copied into header `+0x0c`.
- Stick mode = `(w8 >> 2) & 7` (`ubfx w8,w8,#2,#3` at `0x226c8`). Only modes
  **3, 4, 6** have handling; 0,1,2,5,7 fall through to the periodic log only.
- Periodic log (`0x23034`–`0x230a0`): every 1,000,000 boot-time units since
  bss `0x29e50`, logs `gfsk_agent: stick_proc: %s, freq: %dHz, curr seq_id:
  %d, stick mode: %d` (string at `0x4152`), then resets count/time. Live
  `~198 Hz` matches one call per stick frame.
- `duss_osal_get_boot_time` result is also used for the 50 ms rate limiter:
  bss `0x29e48` stores last send time; threshold `0xc351` (50,001 units,
  inferred 50 ms if boot time is microseconds).

### 4.2 Per-mode behaviour

| Mode | Path (address) | `0x01/0x02` to `0x1c06` | `0x01/0x02` to `0x1c00` | `0x06/0x05` to `0x1c00` | State slots (bss) |
|---:|---|---|---|---|---|
| 6 | `0x226e4` (`221` helper) | Yes, every call, full 13 B msg | Yes, every call, 13 B copy | On change/record edge | last 13 B `0x29e5e`; last record byte `0x29e6c`; gate byte `0x29e6b` |
| 4 | `0x229b0` (`1695` helper) | No | Yes, 50 ms rate-limited, 13 B copy | On change/record edge | last 13 B `0x29e90`; gate `0x29ea1`; record byte `0x29ea0` |
| 3 | `0x22c14` (`171` helper) | No | Yes, 50 ms rate-limited, 13 B copy | On C1/C2/record change | last 13 B `0x29e70`; C1/C2/record bytes `0x29e80/84/88` |

Mode-specific details verified in `stick_fwd.asm`:

- **Mode 6 (`0x221`)**: first builds 0x0102 with dest `0x1c06` (`0x22708`),
  copies `arg2` bytes from `msg` into payload (`__memcpy_chk` limit `0x3f0`),
  sends, logs `gfsk_agent: stick_proc: %s, failed to send 0102 to host
  0x%04x, %d` (`0xa83e`) on error. Second send dest `0x1c00`, hardcodes
  length 13 and copies 13 bytes (`0x227bc`–`0x227f4`), logs `send 0x0102 to
  0x1c00 error: %d` (`0xa360`). If `len != 13`, logs `invalid msg_len: %d,
  should be: %d` (`0xa882`) and returns. If `arg2 == 13`, computes record
  flag from `msg+0xb` bits 8/13 when global `0x29e6b == 1`:
  `msg[0xb..0xc]` bit8 → `w21=0x80`, bit13 → `w21=0x40`, else 0. Compares the
  first 13 bytes against saved `0x29e5e`; if changed and `(w21>>6)` differs
  from saved `0x29e6c`, logs `stick_proc: %s, record: %d` (`0x5293`) and
  sends 0x0605.
- **Mode 4 (`0x1695`)**: skips entirely if `msg[0] bit0` or `msg[12] bit1`
  set (`0x229b0`–`0x229c4`). Then same 50 ms gate for 0x0102 to `0x1c00`.
  After verifying `len == 13`, checks saved bytes at `0x29e90` and a record
  flag derived from bits of bytes 8..12 (`tbnz x10,#0x20`, `#0x25` etc.),
  sends 0x0605 with the `0x1695` log strings. Uses the same 25-byte payload
  builder as mode 6.
- **Mode 3 (`0x171`)**: 50 ms rate-limited 0x0102 to `0x1c00`; after `len ==
  13` check builds a 40-bit word from `msg[8..12]` (`ldr w10,[msg,8]`,
  `ldrb w12,[msg,0xc]`, `bfi x10,x12,#0x20,#8`), derives C1/C2/record:
  `w14 = ((x11>>26)<<2)+4`, `C2/record` via `tst (x11>>26 ^ x10>>26),3`,
  `record` bits `0x40/0x80` from bits `0x20/0x25` of the byte/word; logs
  `stick_proc: %s, C1: %d, C2: %d, record: %d` (`0x941c`) when changed
  (`0x29e80/84/88`), then sends 0x0605.
- No peer type/status/authentication check exists on any of these paths. A
  missing peer/timeout does not emit a neutral frame here; forwarding is
  stateless per received RM frame.

### 4.3 `0x01/0x02` payload (13 B, DUSS cmd_set 1 / cmd_id 2)

Modes 3/4/6 forward the 13-byte `msg` from the RM body unchanged for modes
3/4 and verbatim copy for mode 6. The payload field interpretation from the
existing goggle-side analysis (not re-derived from `dji_glasses` here, see
[`neo2-rc3-spoof.md`](neo2-rc3-spoof.md) §2):

- `[0]` flags; agent checks bit 0 for drop / mode-4 gate.
- `[1..8]` five packed 11-bit LE channels (bit offsets 0, 11, 22, 33, 44;
  neutral 1024 = `0x400`; scale 364..1684).
- `[9]` bits 2..4 = stick mode (agent reads `u32 @ +9`).
- `[10..12]` state/record/button bits; agent reads `msg[11..12]` bits 8/13
  in mode 6, `msg[12]` bits 0/1/5 and word bits 0x20/0x25 in mode 4, and
  bytes `8..12` in mode 3.

### 4.4 `0x06/0x05` payload (25 B, DUSS cmd_set 6 / cmd_id 5)

Constructed identically by all three special paths:

```
+0..+7   four uint16 LE = 0x0400 (v0.4h = 4<<8)   ; 4 neutral channels
+8..+11  uint32 LE = 0x00000400                    ; byte8..9 = 0x0400, byte10..11 = 0
+12      one byte: 0x00, 0x40, or 0x80             ; record/C1/C2 transition flag
+13..+24 zero (xzr stores at hdr+0x21 and hdr+0x29)
```

So bytes `0..9` are five neutral `uint16` channels (1024), byte 12 is the
button/mode flag; matches the 25-byte `RC_PUSH_RC_PARAMETER` layout in the
existing doc. The payload length field in the event header is `0x19` (25).

---

## 5. Pairing, bind and peer information

### 5.1 Pairing control in `dji_gfsk_agent`

`gfsk_dev_remote_ctrl_proc` (`0x16f40`) handles the host pairing command
event (`payload[0]` = op_code, `payload` at event `+0x14`; jump table at
`0xa8e1`). The DUSS pair is `cmd_set 6 / cmd_id 0x2f` per
[`neo2-rc3-spoof.md`](neo2-rc3-spoof.md) §3; the dispatch glue into this
handler is via the DUSS event framework (no direct `bl` caller in the agent),
but the handler logic is fully verified:

| op_code | Action | Response byte |
|---:|---|---|
| 0 | status query (logs `[PAIR][STATUS]:pairing op_code: %d from host: 0x%x, seq: %d, pair_state: %d` at `0x30f8`) | `(rf_state == 4)` |
| 4 | status variant sharing the op0 handler | no response (branch at `0x17084`) |
| 1,5,6,7 | start pairing: if `rf_state == 3` (RF closed) returns error via `duss_event_resp_err(0xdc, {8})` and logs `start pairing, rf closed...` (`0x490d`); otherwise cleanup if `pair_action==2`, clear KCC cert flag if global `0xbda==1` (`rm_update_ctrl_info_by_area_code`), set `pair_action=1`, create 1 s monitor timer, send `04 00 00 01` via WL `0x69` | `1` |
| 2 | cancel pairing: set `pair_action=2`, create monitor timer, send `04 00 00 02` | `(rf_state != 4) << 1` |
| 3 | get state: map `rf_state` 0..4 → `3,4,6,3,5`; invalid → `8` | mapped byte |

Pair state globals: `pair_action` at handle `+0xb28` (`get/set_pair_action`
`0x15490`/`0x15940`), monitor timer at handle `+0xb18`, timer callback
`gfsk_dev_mgr_pair_monitor_cb` (`0x1a630`), period `0xf4240` (1 s). Every tick
logs `timeout, didn't get ack of pair action: %d` (`0x884c`), then retries
`gfsk_dev_mgr_start_pair` (`0x155c0`) if action==1 or
`gfsk_dev_mgr_cancel_pair` (`0x156b0`) if action==2.

Pair ack path: modem 0x69 response with data_type 4 is dispatched to
`gfsk_dev_mgr_pair_ack(frame)` (`0x157a0`). It reads `byte[frame+7]` as
error/result (`w20`) and `byte[frame+8]` as sub cmdid (`w19`): if `w20 == 0`
logs `get succ ack of sub cmdid: 0x%x` (`0x295a`), sets pair action 0 and
destroys monitor timer; otherwise logs `get err ack of sub cmdid: 0x%x, ret:
%d` (`0x5027`) and does the same cleanup.

Start/cancel pair request (WL `0x69`, header byte1 `0x44` for 4-byte payload,
byte2 `0x56`) is 4 bytes: `04 00 00 01` / `04 00 00 02` (verified at
`0x15678` / `0x15768`).

### 5.2 Peer-dev record (40 B, `gfsk_agent` link_mgr)

`gfsk_link_mgr_init` (`0x1ae80`) creates mutex `peer_dev_lock` at handle
`+0xe08` and task `gfsk_link_mgr_task` (`0x1b550`). Global peer record is at
handle `+0xe10` (40 bytes), copied by `get_peer_dev` (`0x1a900`) and
`set_peer_dev` (`0x1ad10`). Layout verified from `create`/`update`/`dump`
(`gfsk_link_mgr_query_peer_rc_ack` `0x1b1d0`, `update_peer_dev` `0x1ab90`,
`link_mgr_task` dump `0x1b65c`):

```
+0x00 u8  sta (link/peer state; 1/2 seen as linked, 0 cleared, 3 initial create)
+0x01..03 pad
+0x04 u32 hash-id (wlm_compute_hash_value_by_name over SN + literal "_0")
+0x08 u8  type   (new records hardcode 6)
+0x09 u8  pad
+0x0a u8  "model" (new records initialize 4; overwritten by update_peer_dev with sta)
+0x0b u8  pad
+0x0c 24B SN string (zero padded)
+0x24 u32 flags (new records set 7)
```

Evidence and caveats:

- `query_peer_rc_ack` (`0x1b1d0`) reads payload `+0x14` (`ack_ret`, `w20`),
  `+0x15` u16 (`sn_len`, must be `< 0x19`), SN starts at payload `+0x17`.
  It compares the new 24-byte SN with current `+0x0c`:
  - If current `sta` is 1 or 2: copies new SN into `+0x0c`, recomputes hash at
    `+0x04`, preserves type/model/flags, stores via `set_peer_dev`.
  - Else (0 or >2): builds a fresh 40-byte record at stack `sp+8`:
    `sta=3` (`0x1b3c0`), **type=6, model=4** (`mov w9,#6` + `movk
    w9,#4,lsl#16` → bytes `06 00 04 00` at offset +8), copies SN to `+0x0c`,
    computes hash, sets flags `|= 7` at `+0x24`. Hash function at `0x1b480`
    appends `_0` (`.rodata 0x9669`) to the 24-byte SN and returns a 32-bit
    non-cryptographic identifier (observed live hash `aaf79afe`).
- Dump log format (`0x8361`): `link_mgr: %s tag=%s, sn/hash-id/type/model/sta
  [%s, %x, %d, %d, %d]`; fields come from `+0x0c` (SN), `+0x04` (hash),
  `+0x08` (type), `+0x0a` ("model"), `+0x00` (sta). `gfsk_link_mgr_task_handle`
  logs `tag=period` periodically when a peer exists and `tag=...` on events.
- `gfsk_link_mgr_update_peer_dev(status)` (`0x1ab90`): reads current record,
  compares `sta`, logs `sta curr/new[%d -> %d]`. If new status is 1 or 2 it
  writes the new status to **both `+0x00` and `+0x0a`** (`sturb w9,[x29,#-0x26]`
  where base is `x29-0x30`) and clears SN/flags (`+0x0c..+0x24`) when old
  status was not 3 before calling `set_peer_dev` + `query_peer_rc_info`.
  **Consequence:** the byte logged as `model` is overwritten with `sta` on
  link up; live `[7E7XM2J0031K3B, aaf79afe, 6, 1, 1]` therefore has
  `type=6`, and `model=1` equals `sta=1` (the default model 4 is only visible
  on a freshly constructed record before a status update). Do not treat
  `model=1` as a stable product/model code without further evidence.
- `gfsk_dev_mgr_update_dev` (`0x149c0`) processes WL 0x69 data_type 2 status
  frames and calls `gfsk_link_mgr_update_peer_dev` when byte `[x20+0xb] <= 2`;
  `gfsk_link_mgr_task_handle` (`0x1b550`) starts
  `gfsk_link_mgr_query_peer_rc_info` (`0x1b090`) when no peer is present
  (approx. every 1 s; live log matches). `query_peer_rc_info` builds a small
  fixed message (local host id at handle `+0x04`, constants `0x51`, `0x40`) and
  sends it via `gfsk_event_pack_and_send` (`0x12de0` → external/modem path).
- `query_peer_rc_ack` (`0x1b1d0`) has no direct `bl` caller in
  `dji_gfsk_agent`; it is presumably reached through an indirect DUSS/event
  callback or is unused in this build (see open questions).

### 5.3 Bind / product structures in `dji_wlm` / `libwlm.so`

`dji_wlm` carries full local symbols in `.gnu_debugdata`; key verified
functions and observations:

- **Bind status**: `wlm_bind_status_changed` (`0xea730`) copies the first 6
  bytes of the DUSS event payload (`event+0x14`) and logs `recv bind_status:
  ver %u, status %u, scene %u, %s` (`0x1329d`). Layout confirmed by
  switch on byte 1:
  - `status 0` = unknown (`recv unknow bind_status`, `0x622df`)
  - `status 1` = start (`bind_status: start`, `0x62311`)
  - `status 2` = success (`bind_status: success`, `0x588b6`; allocates a
    20-byte update context and schedules `wlm_bindsta_update_fin_cb`)
  - `status 3` = failed (`bind_status: failed`, `0x22c84`; posts mid-looper
    msg type 2/0x32)
  - `status 4` = cancel (`bind_status: cancel`, `0x1fa5d`; same post)
  - values >4 treated as unknown; response is a 3-byte buffer
    (`duss_event_resp_data_without_retcode`, `wlm_event_resp_data_without_retcode`
    at `0xf34d0`) of `{result, 0, 0}`. It forwards the event to the LTE host
    with `duss_event_forward` and updates the dev-manager bind flag
    (`wlm_set_bind_flag` `0xeb590`, read `wlm_get_bind_flag` `0xea470`,
    lock-protected byte at dev_mgr `+0x11`).
- **Bind completion**: `wlm_bindsta_update_fin_cb` (`0xeaea0`) runs after
  success: resets mid/device state, updates beacon session id, resets local
  dev info (product name → dev type/idx via `wlm_product_name_to_idx`), calls
  `wlm_agt_mgr_bind_state_update(2)`, publishes notice, frees context and
  clears bind flag.
- **HDVT bindinfo**: `wlm_get_hdvt_bindinfo` (`0xec140`) rejects payload
  lengths > `0xa7` (the error string at `0x22d15` names
  `hdvt_sn_bind_push_t-[%zu]`), reads `dev_type` at payload `+1` (`0..9`),
  `dev_role` at `+2` (`0..3`), and copies/compares a `0x60`-byte block at
  payload `+4` (four 24-byte SN fields; log `hdvt report bindinfo change:
  cmd_type-[%d], dev_type-[%s], dev_role-[%u %s], uav_sn-[%s],mrc_sn-[%s],
  arc_sn-[%s], gls_sn-[%s]` at `0x1c8f0`). That is 4 × 24-byte SNs at
  `+4..+0x63`; remaining bytes are flags/state (inference).
- **peer_dev list in WLM**: `wlm_create_peer_dev_node_if_nonexist` (`0xea030`)
  takes a dev-info record with fields at `+0` (type/role flag, compared to
  4/1), `+1` (subtype compared to 2), `+3` (20-char SN string used in logs),
  `+0x18` (generated halfword), `+0x25` (index/flag used in wait-confirm
  list), `+0x26` (v3 support flag). It calls
  `wlm_create_dev_node_if_nonexist` (`0xa8230`) on the list at dev_mgr
  `+0x290`; the list is walked/found via `wlm_peer_dev_list_*` (`0xe99b0`
  etc.). This is a distinct WLM dev-node list, not the 40-byte GFSK peer
  record in §5.2.
- **product_conn**: `wlm_receive_product_conn_sta` (`0xfe790`) validates a
  12-byte DUSS payload (`0xc`) and copies it into link-state at `+0x44`,
  writing it to shared memory via `wlm_shm_write_product_conn` /
  `wlm_share_info_write_product_conn` (libwlm `0x464a0`, 12-byte record;
  read counterpart `0x42ff0`; libwlm dump strings mention
  `local_product_type` and `peer_product_type`).
- **Product-type tables (not present in these artifacts)**:
  - `libwlm.so` imports `wlm_product_type_table` and `wlm_product_type_nr`
    as `UND` (GOT at `0x56528`/`0x56530`), and `wlm_obtain_product_name` as
    `UND`. `dji_wlm` imports `wlm_obtain_product_name`,
    `wlm_product_name_to_idx`, `wlm_get_product_model_num` and
    `dev_type_name_safe` as `UND`. The actual table lives in another pulled-later
    library (one of the NEEDED `libduml_*` / `libc++` set; provider not
    verified here).
  - `wlm_product_name_to_idx` (libwlm `0x40770`): loops `dev_type` 0..9 while
    `wlm_product_type_nr[dev_type] != 0`; searches
    `wlm_product_type_table[dev_type][0..count-1]` by `strcmp`; on match
    writes `dev_type` (byte) to arg2 and product index/model (byte) to arg3,
    returns `0`; no match returns `1` and logs
    `transfer product name to idx failed: name %s`.
  - `wlm_get_product_model_num(dev_type)` (libwlm `0x40950`) returns
    `wlm_product_type_nr[dev_type]` as u8.
  - `check_dev_type_model` (dji_wlm `0x147e80`) validates `struct {u8 dev_type;
    u8 pad; u8 model;}` (`dev_type <= 9` and `model <
    wlm_get_product_model_num(dev_type)`).
  - `dev_type_map` at dji_wlm `0x174ee0` is a 10-byte table
    `00 01 02 04 08 00 00 00 00 00`; `dev_type_map_safe` (`0xb3cd0`) bounds-checks
    index `< 0xa`; `wlm_dev_type_init` (`0xb42a0`) special-cases device types
    `5,6,9` (mask `0x260` in `1<<dev_type`) and `is_common_rc` (`0x1480d0`,
    true for type=1 with model 7/8) as controller-like (`ctx+0x68 = 2`).
    `wlm_check_dev_type_is_match_role` (`0xb3dc0`) only handles types
    0,1,5,6.

### 5.4 What does `type 6, model 1` map to?

- In `dji_gfsk_agent` the peer record's **type is hardcoded to 6 for every new
  GFSK RC peer** in `query_peer_rc_ack`; it is not parsed from the ack payload
  and is not Motion-3-specific. The adjacent byte logged as **model** starts
  at 4 but `gfsk_link_mgr_update_peer_dev` writes the link state into it, so
  the live `model=1` is exactly `sta=1` (see §5.2). It cannot be used to
  identify `rc221` vs `rc171`.
- This is **not** the goggle `RCProductTypeManager` enum in the existing doc
  where `rc221` (Motion 3) → type 5 and `rc171` (RC3) → type 6; that identity
  comes from a DUSS `00/FF` device-info reply on peer host `0x0d01`
  (`getFpvRCInfoSync` `strstr` table in
  [`neo2-rc3-spoof.md`](neo2-rc3-spoof.md) §3), not from the GFSK peer record.
  Do not map agent `type=6` to `rc171`.
- The special-stick product selection happens **only** from the stick frame's
  mode bits `(u32@+9 >> 2) & 7`: mode 6 → `gfsk_special_stick_fwd_221`
  (matches Motion 3 `rc221`, live), mode 3 → `gfsk_special_stick_fwd_171`
  (matches `rc171` / RC3), mode 4 → `gfsk_special_stick_fwd_1695` (third
  product/RC variant; public product code not identified in these artifacts —
  note `WM1695` is an O3 Air Unit code, not a controller, so the helper name
  should not be conflated with it). The agent does not consult peer type,
  model, or `sta` when choosing the helper.
- WLM `type 6` appears in the 0..9 WLM dev_type enum where `wlm_dev_type_init`
  treats types 5/6/9 as controller-like; the corresponding product names/model
  numbers are in `wlm_product_type_table[6]`, which is external to this
  artifact set. Resolving that table is the missing step to name model 1
  independently of the status-mirror issue.

---

## 6. Configuration and frequency modes

`gfsk_parse_config` loads `/system/etc/gfsk_agent_cfg.json` (`0x4719`) via
`duss_access_file`/`duss_load_file` + `cJSON_Parse`; failure logs `failed to
load json file: %s` / `failed to parse json file: %s`. Parsed sections:

| Section | Keys / constants | Notes |
|---|---|---|
| `general_info` | `service_type` (`GND` only; `unknown service_type`), `product_type` (`ZV300` or `ZV902`; `unknown product_type`), `gfsk_rf_hw_ver` (`zv300 gfsk v00`), `host_id` (`0x0e03`, logged `0x%04x`), `local_router_host_id` (`0x1c01`) | stored in handle (`+0x04` host/area fields, event path uses `local_router_host_id`) |
| `hw_info.gpio` | `gpio_dev_path: /sys/class/gpio`; `group_list`: `reset_pin` group1 pin24 gpio56, `fem_pin` group2 pin27 gpio91, `sync_pin` group2 pin19 gpio83, `dtm_uart_pin` group2 pin29 gpio93; each with `config` | gpio init logs values |
| `hw_info.spi` | `master: /dev/master_nrf52810_rx`, `slave: /dev/slave_nrf52810_rx` | `gfsk_spi_open`/ioctl |
| `gfsk_log_info` | `dls_channel_name: gfsk_chip_log`, `dls_dump_channel_name: gfsk_crash_dump` | DLS blackbox channels; `dji.json` lists same names |
| `protocol_info.v1` | `v1_ack_wait_times` (cfg 400; default 200 if missing), `v1_ack_sleep_ms` (cfg 5; default 5 ms) | used by `gfsk_v1_api_send_rcv_parse` |
| `protocol_info.wl` | `wl_ack_wait_times` (cfg 50; default 50), `wl_ack_sleep_ms` (cfg 5; default 5 ms) | WL sync wait |
| `rm_info.freq_mode_config` | modes 1..15, each `mode_idx`, `range_num`, `range_list[{center,bw,dw,up,location}]` | table below; parser logs `mode: %d, rang_num: %d` and per-range `[center,bw,dw,up,location]` |
| `rm_info.area_config` | `EMPTY/CE/KCC/FCC/MIC/OTHER` each `area_idx`, `f_mode_pri[3]`, `gfsk_wifi_gap` | §6.2 |
| `conn_alarm_info` | `enable:1`, `sliding_window_cnt:3`, `packet_loss_min_threshold:800`, `packet_loss_max_threshold:995` | dev_mgr conn-alarm reporting |

### 6.1 Frequency mode table (`gfsk_agent_cfg.json`)

| Mode | Ranges (`center / bw / dw..up @ location`) |
|---:|---|
| 1 | 2467 / 16 / 2460–2474 @1 |
| 2 | 2409 / 16 / 2402–2416 @0 |
| 3 | 2405 / 8 / 2402–2408 @0; 2471 / 8 / 2468–2474 @1 |
| 4 | 2439 / 16 / 2432–2446 @1 |
| 5 | 2467 / 16 / 2460–2474 @1 |
| 6 | 2409 / 16 / 2402–2416 @0 |
| 7 | 2405 / 10 / 2401–2409 @0; 2471 / 8 / 2468–2474 @1 |
| 8 | 2411 / 16 / 2404–2418 @0 |
| 9 | 2407 / 8 / 2404–2410 @0; 2471 / 8 / 2468–2474 @1 |
| 10 | 2465 / 16 / 2458–2472 @1 |
| 11 | 2407 / 8 / 2404–2410 @0; 2469 / 8 / 2466–2472 @1 |
| 12 | 2465 / 16 / 2458–2472 @1 |
| 13 | 2411 / 16 / 2404–2418 @0 |
| 14 | 2407 / 10 / 2403–2411 @0; 2469 / 8 / 2466–2472 @1 |
| 15 | 2438 / 74 / 2402–2474 @0 (wideband single range) |

Live N3/Motion 3 report `frequency mode 14` with carriers `2407 MHz / 10 MHz`
and `2469 MHz / 8 MHz` matches mode 14 exactly.

### 6.2 Area / country selection

`gfsk_get_area_idx` (`0x145f0`) maps country/area string to index by
`strcmp`: `EMPTY`→0, `CE`→1, `KCC`→2, `FCC`→3, `MIC`→4, `OTHER`/else→5.

| Area | idx | `f_mode_pri` | `gfsk_wifi_gap` |
|---|---:|---|---:|
| EMPTY | 0 | `[0,0,0]` | 0 |
| CE | 1 | `[14,12,13]` | 5 |
| KCC | 2 | `[11,10,8]` | 5 |
| FCC | 3 | `[10,8,11]` | 5 |
| MIC | 4 | `[10,8,11]` | 5 |
| OTHER | 5 | `[11,10,8]` | 5 |

`gfsk_dev_mgr_rm_update_ctrl_info_by_area_code` (`0x17430`) validates `0..5`,
loads the area's priority list and default mode (first entry), copies selected
range center/bw/dw/up into the runtime RF control block (handle `+0xbfc..`),
and calls `gfsk_dev_mgr_rm_set_freq_mode_sync(new_mode)` if changed. Log format
(`0x925e`): `area[%d, %s] def-mode/r_num[%d, %d] fm-changed[%d->%d]
fm-info[%d, %d-%d, %d-%d]`. `gfsk_dev_mgr_rm_set_freq_mode_sync` (`0x199e0`)
writes the mode via `gfsk_dev_mgr_rm_ctrl_write_freq_mode` (`0x15f90`), waits
on event at handle `+0xc08`, retries up to 3 times (`duss_osal_event_wait`
timeout `0xd40 | 3<<16`).

Runtime freq control from host/WLM:

- `gfsk_dev_remote_ctrl_proc` and `gfsk_dev_wlm_rm_ctrl_set` (`0x17ac0`)
  handle RF-control events (fields at event payload `+0x14..+0x27`, including
  sender host at payload `+0x24` compared with local `host_id` at handle
  `+0x04`; owner check logs `freq_info owner host is equal to current host`).
- Frequency/country writes use WL 0x69 data_type 5 requests:
  `write_freq_mode` len 5 (`05 00 00 02 <mode>`),
  `write_country_info` len 7 (`05 00 00 01 <area> <country[0..1]>`).
  KCC certification flag clear via pairing is in `0x1722c`; area update on
  clear calls `rm_update_ctrl_info_by_area_code`.
- `gfsk_dev_mgr_recv_freq_info_ack` (`0x16820`) handles data_type 5 ack and
  wakes the waiting `rm_set_freq_mode_sync`.

---

## 7. Debug flags

Main loop polls three Android properties once per second
(`property_get_int32` at `0xdc88`, `0xdcb0`, `0xdcd4`) and stores bits in the
flags word at handle `+0x00`; help strings at `0x36cb`/`0x3703`/`0x373b`
show the setprop usage (non-persistent):

| Property | Bit | Effect |
|---|---:|---|
| `dbg.gfsk_msg_gls_rc` (`0x3775`) | 0 | Logs goggles→RC messages forwarded in `gfsk_mb_pre_process_cb` (`0x12c28`), format `gfsk_agent: event: gfsk_event_fwd_to_external, 0x%x -> 0x%x, msg_id: 0x%x, seq: %d, msg len: %d` (`0x578e`) |
| `dbg.gfsk_msg_rc_gls` (`0x52bb`) | 1 | Logs RC→goggles v1 messages in `gfsk_event_fwd_to_internal` (`0x13ee0`), format `gfsk_agent: event_fwd: %s, 0x%x -> 0x%x, msg_id: 0x%x, seq: %d, msg len: %d` (`0x8bad`) |
| `dbg.gfsk_dump_all_hb` (`0x4704`) | 2 | Forces every `gfsk_dev_mgr_update_dev` (`0x149c0`) status dump instead of every second counter tick (`0x14dd8`: counter at bss `0xdfc`; even → log; odd → log only if bit2 set). Emits the large `dev_mgr: rf/rssi1/2[...] rc-sta[...] ... rc[%s,%x,%d][%d]` line (`0x1e4a`) |

No property is required for normal stick forwarding; flags only control
logging. The agent's own logging uses `duss_log_print` level `0x6f` and
blackbox DLS channels from `gfsk_log_info`.

---

## 8. Upgrade proxy / loader mode

`gfsk_upgrade_proxy_init` (`0x1c170`) creates msgq `gfsk_upgrade_proxy_msgq`
(depth `0x800`) and task `gfsk_upgrade_proxy_msg_task` (handler at `0x1c70c`). When `gfsk_upgrade_proxy_is_upgrading` is true, the DUSS
pre-process callback (`gfsk_mb_pre_process_cb` `0x12c28`) filters upgrade
messages via `gfsk_upgrade_proxy_filter_upg_msg` (`0x1bf80`) and enqueues them
to the proxy msgq (`gfsk_upgrade_proxy_msg_send` `0x1bfc0`).

Two protocol generations are handled:

1. **WL-proto (`0x69`) path**
   - `gfsk_dev_rf_fw_entry` (function at `0x133c8`; string `0x99a8`) sends WL
     request `07 00 00 00` (len 4, data_type 7) through `gfsk_data_io_tx_msgq_insert`
     after clearing the ack flag (`gfsk_upgrade_proxy_clear_fw_entry_ack`
     `0x1be70`); waits ~1 s (`usleep(0x1e8480)`) and checks
     `gfsk_upgrade_proxy_get_fw_entry_ack` (`0x1be90`). If no ack, switches to
     the v1 entry function; if ack, sets progress `2`, calls
     `gfsk_spi_slave_to_master` (`0x20020`) and logs `upgrading get ack of
     WL_CMD_FW_ENTRY/DUSS_MB_CMD_FW_ENTRY, switch to loader mode(v1-proto)`.
   - `gfsk_upgrade_proxy_enter_loader_mode` (`0x1c310`) sends the same WL
     payload `07 00 00 00` (len 4) and logs `upgrade_proxy: %s,
     WL_CMD_FW_ENTRY`.
   - Ack is WL 0x69 data_type 7 → `gfsk_upgrade_proxy_proc_fw_entry_ack`
     (`0x1bd70`): reads byte `[frame+8]` as error code; zero logs `get succ
     ack of WL_CMD_FW_ENTRY` and sets done byte handle `+0x9f8=0`; nonzero logs
     `get err ack: %d of WL_CMD_FW_ENTRY` and sets `+0x9f8=1`.
2. **v1-proto (`0x55`, loader/DUSS MB) path**
   - `gfsk_upgrade_proxy_enter_loader_mode_by_v1` (`0x1c590`): builds a v1
     frame via `gfsk_v1_api_encap_v1` with sender `0x6e`, receiver `0x6e`,
     seq `0`, cmd_type `0x40`, cmd_set `0x00`, cmd_id **`0x07`**, payload
     length 1 (`0x00`); sends/receives with `gfsk_v1_api_send_rcv_parse`
     expecting cmdid 7.
   - `gfsk_upgrade_proxy_reboot_loader` (`0x1c410`): same framing but cmd_id
     **`0x0b`**, expected cmdid `0x0b`, payload len 1 (`0x00`), logs
     `DUSS_MB_CMD_DEVICE_REBOOT`.
   - `gfsk_upgrade_proxy_msg_task` (`0x1c70c`) switches on intercepted host
     upgrade command ids (observed ids `8..12` and `0x41` in the switch at
     `0x1c898`/`0x1c9b8`; `cmdset` checked earlier) and relays via v1
     `send_rcv_parse` with expected ids 8, 9, 10, 11, 12, logging progress
     through `gfsk_upgrade_proxy_set_upg_progress` (`0x1beb0`) and the
     `GFSK_PXY_UPG_PRG` string table (`UPGRADE_PXY_PROGRESS_FW_ENTRY`,
     `..._DEVICE_STATUS`, `..._FW_START`, `..._FW_TRAMSMIT`,
     `..._FW_FINISH`, `..._DEVICE_REBOOT`, `..._SUCC`, `..._FAIL`;
     progress field at handle `+0x9f4`). On entry-ack success it sets progress
     2 and switches SPI mode; on finish/reboot completion it logs
     `upgrading v1-proto back to wl-proto, upgrading finish` (`0x6039`) and
     resets `gfsk_data_io_tx_msgq_reset`, clears watchdog, etc.
   - `gfsk_upgrade_proxy_msg_send` (`0x1bfc0`) validates `len < 0x81` (max
     128 B) and enqueues `{msg_type, len, data...}` to the proxy msgq.

The loader protocol uses the v1 frame layout in §3.3. `gfsk_upgrade_proxy_is_upgrading`
(`0x1bf60`) is checked by `gfsk_data_io_task` (`0x1241c`); while upgrading the
I/O task sleeps (`usleep` loop at `0x12478`) and direct SPI master/slave
switching is done by the proxy (`gfsk_spi_slave_to_master` `0x20020`,
`gfsk_spi_master_to_slave` `0x1ff20`). Do not probe loader/OTA paths casually
on a live unit; the public survey warns about RC2 bootloader side effects and
we did not test anything here.

---

## 9. Open questions

1. **`type 6 / model 1` semantics**: `type=6` is a hardcoded default in
   `gfsk_link_mgr_query_peer_rc_ack`, and `model=1` is overlapped by the link
   status write in `update_peer_dev`. The real WLM dev_type/product mapping
   requires `wlm_product_type_table` / `wlm_product_type_nr` /
   `wlm_obtain_product_name` / `dev_type_name_safe`, which are imported but
   not defined in the pulled files (`libwlm.so` / `dji_wlm`). The provider
   library is one of the other NEEDED `libduml_*` libraries (not verified).
2. **`gfsk_special_stick_fwd_1695` product mapping**: mode 4 helper has no
   matching controller product code in the current public table (`WM1695` is
   an aircraft/O3 Air Unit code). Need the controller product table or a
   mode-4 stick capture to name it.
3. **Dispatch glue for DUSS `06/2f` and peer-info ack**: `gfsk_dev_remote_ctrl_proc`
   and `gfsk_link_mgr_query_peer_rc_ack` have no direct `bl` callers in
   `dji_gfsk_agent`; they are reached through indirect/dynamic command or
   event tables whose relocation is compressed (`ANDROID_RELA`) and not
   resolved here. Confirm exact cmdset/cmdid registration and ack direction
   from `libduml_frwk`/runtime table if needed.
4. **`0x69` byte2 (`0x56`) and bit6/bit7 flag semantics**: parser ignores byte2
   and treats byte1 bits 6/7 as separate booleans; outgoing requests use
   `0x40` (normal) or `0x80` (time sync). Meaning of nibbles 5/6 and response
   flags is not decoded.
5. **Mode 3 C1/C2/record bitfield**: the exact button bit assignment in
   `msg[8..12]` for mode 3 (and bits 8/13 in mode 6, bits 0x20/0x25 in mode 4)
   needs a live stick capture correlated with button presses; existing doc
   has partial goggle-side inference.
6. **Air-layer security**: `gfsk_agent` only checks local additive checksums;
   whether the GFSK air frame carries AES-CCM/MAC from the `1403` modem and
   whether pairing provisions keys remains unverified from these AP files.

---

## 10. Suggested next experiments

1. **Pull the missing symbol providers read-only** from the N3 (or G3)
   `/system/lib64`: `libduml_hal.so`, `libduml_util.so`, `libduml_frwk.so`
   (and `libew_gls.so` if present), then resolve:
   - `wlm_product_type_table[6][0..]`, `wlm_product_type_nr[6]`,
     `wlm_obtain_product_name`, `dev_type_name_safe(6)` → what product/model 1
     is in WLM.
   - `dji_glasses` / `libew_gls` `getRCType`/`updateRCInfo` table and
     `SpecialManager::specialRemoteControl` to confirm `rc221`→5 vs
     `rc171`→6 and whether any product maps to mode 4/`1695`.
2. **Live N3 debug trace** with `setprop dbg.gfsk_msg_rc_gls 1`,
   `dbg.gfsk_msg_gls_rc 1`, `dbg.gfsk_dump_all_hb 1` for a bounded window,
   Motion 3 idle vs moving vs button/wheel:
   - confirm RM `0x96` data_type 2 body bytes and mode 6 record bits;
   - capture `0x0102`/`0x0605` logs to confirm 198 Hz stick rate and edge
     timing;
   - check peer period log before/after link to see the exact
     `type/model/sta` tuple and verify whether model tracks sta.
3. **Compare RC3 (rc171) vs Motion 3 (rc221)** on the same N3 with the same
   debug flags: verify RC3 emits stick mode 3 (`out[9]=0x0c`) and the mode-3
   C1/C2/record bit positions, and whether mode 4/1695 appears for another
   controller family.
4. **Read-only SPI/USB capture** if props are insufficient: probe SPI signals
   on `/dev/slave_nrf52810_rx` or logic-analyze `reset/fem/sync` without
   writing modem state; verify 0x69/0x96 framing, checksum fields, byte2
   `0x56`, and v1 loader frames if a controlled upgrade test is desired.
5. **Frequency-mode validation (read-only or config diff)**: observe
   `dev_mgr: area[...] def-mode/r_num[...]` and `write freq mode` logs while
   changing region/country only on a bench unit; confirm mode 14 dual-carrier
   selection and KCC clear-by-pairing path.
6. **Do not run destructive loader/OTA experiments** on live goggles/controller;
   if loader details need validation, use the existing v1 frame/loader notes
   and a recoverable bench unit with backups.

---

## Appendix A — verified function / string address map (`dji_gfsk_agent`)

| Address | Name / role |
|---:|---|
| `0x22600` | `gfsk_stick_fwd` (inlined `gfsk_stick_fwd_to_1c06/1c00`, `gfsk_special_stick_fwd_221/1695/171`) |
| `0x12400`/`0x1241c` | `gfsk_data_io_task` (SPI frame reader; calls `gfsk_stick_fwd` at `0x126fc` for RM type 2) |
| `0x11d10` | `gfsk_data_io_local_msgq_proc_task` / `gfsk_data_io_local_data_handle` (0x69 dispatch table at `0xa8c2`) |
| `0x120e0`/`0x120fc` | `gfsk_data_io_remote_msgq_proc_task` (RM type 1 → `event_fwd_to_internal`) |
| `0x11610` | `gfsk_data_io_init` (queues/tasks) |
| `0x1e380`/`0x1dd70`/`0x1df30`/`0x1e020` | WL SOF/integrity/parse/encap (0x69) |
| `0x1e3a0`/`0x1e5c0`/`0x1e650` | RM integrity/parse/encap (0x96) |
| `0x1d150`/`0x1d230`/`0x1cf00`/`0x1d3c0`/`0x1ce50`/`0x1dcb0` | v1 encap/parse/send-recv/proto/api init |
| `0x13c80`/`0x13ee0`/`0x141e0`/`0x12de0`/`0x12c28` | event_fwd init/internal/external/pack/pre_process_cb |
| `0x149c0` | `gfsk_dev_mgr_update_dev` (WL data_type 2) |
| `0x18bb8` | `gfsk_dev_mgr_watchd_check` |
| `0x1ae80`/`0x1b550` | link_mgr init/task |
| `0x1a900`/`0x1ad10`/`0x1ab90`/`0x1aa80` | peer get/set/update/reset |
| `0x1b090`/`0x1b1d0`/`0x1b480` | query_peer_rc_info / query_peer_rc_ack / hash |
| `0x15490`/`0x15940`/`0x155c0`/`0x156b0`/`0x157a0`/`0x178c0`/`0x1a630` | pair action get/set, start/cancel/ack, monitor timer/cb |
| `0x16f40` | `gfsk_dev_remote_ctrl_proc` (pairing op 0..7) |
| `0x145f0` | `gfsk_get_area_idx` |
| `0x17430` | `gfsk_dev_mgr_rm_update_ctrl_info_by_area_code` |
| `0x15f90`/`0x160a0`/`0x199e0`/`0x16820` | write freq mode / write country info / set freq sync / freq ack |
| `0x17ac0`/`0x16f40` | WLM/remote RF control handlers |
| `0x1c170`/`0x1c310`/`0x1c410`/`0x1c590`/`0x1bfc0`/`0x1bf80`/`0x1bd70`/`0x1beb0`/`0x1c70c` | upgrade proxy init / enter WL / reboot loader / enter v1 / msg send / filter / fw_entry ack / progress / msg task |
| `0x133c8` | `gfsk_dev_rf_fw_entry` (WL entry + v1 fallback) |
| `0xde80` | `gfsk_parse_config` (JSON loader; path `0x4719`) |

## Appendix B — verified function map (`dji_wlm` / `libwlm.so`)

| Address | Name / role |
|---:|---|
| `dji_wlm 0xea730` | `wlm_bind_status_changed` (payload ver/status/scene; status 0..4; 3-byte resp) |
| `dji_wlm 0xeaea0` | `wlm_bindsta_update_fin_cb` (post-bind reset/notice) |
| `dji_wlm 0xea470`/`0xeb590` | `wlm_get_bind_flag` / `wlm_set_bind_flag` (dev_mgr `+0x11`) |
| `dji_wlm 0xec140` | `wlm_get_hdvt_bindinfo` (payload +1 type, +2 role, +4 4×24B SN) |
| `dji_wlm 0xea030` | `wlm_create_peer_dev_node_if_nonexist` (dev-info record fields) |
| `dji_wlm 0xfe790` | `wlm_receive_product_conn_sta` (12-byte product_conn) |
| `dji_wlm 0x147400` | `parse_dev_type` (strncmp vs `dev_type_name_safe(0..9)`) |
| `dji_wlm 0x147e80` | `check_dev_type_model` (type<=9, model < `wlm_get_product_model_num(type)`) |
| `dji_wlm 0xb4080`/`0xb42a0` | `wlm_dev_type_cfg_parse` / `wlm_dev_type_init` (types 5/6/9 mask `0x260`) |
| `dji_wlm 0xb3dc0` | `wlm_check_dev_type_is_match_role` (types 0,1,5,6) |
| `dji_wlm 0xb3cd0` | `dev_type_map_safe` (10-byte map at `0x174ee0`) |
| `dji_wlm 0x1480d0` | `is_common_rc` (type 1, model 7/8) |
| `dji_wlm 0x147d10` | `get_product_sn` (reads `/proc/cmdline` `production_sn=`) |
| `libwlm.so 0x40770` | `wlm_product_name_to_idx` (searches `wlm_product_type_nr/table` 0..9) |
| `libwlm.so 0x40950` | `wlm_get_product_model_num` (`nr[type]` u8) |
| `libwlm.so 0x464a0`/`0x42ff0` | `wlm_share_info_write/read_product_conn` (12 B) |
| `libwlm.so 0x406b0`/`0x406d0` | `dev_role_name_safe` / `service_type_name_safe` |

`wlm_product_type_table`, `wlm_product_type_nr`, `wlm_obtain_product_name`
and `dev_type_name_safe` are `UND` in the pulled artifacts; see open question 1.
