# FPV3 GFSK RC link: S13 stick frame, mode-3 unlock, and an nRF52840 RC simulator

**Status:** live-verified end-to-end on Goggles 3 (`ZV902`, firmware `01.00.1600`) + Avata 2 (`wa520`) with
a custom nRF52840 2.4 GHz GFSK transmitter (Seeed XIAO nRF52840) that replaces the stock RC.

**Scope & method.** Owned hardware, bench setup (props removed or restrained for anything that can spin
the motors). Every value below was observed either in the goggles' own logcat/OSD fields while the
simulator was the active RC, or in the simulator's serial telemetry. The RC side was built by black-box
observation of the air frames and the goggles' reactions. No vendor firmware, binary or extracted
string is included.

## Summary

- The goggles-to-RC 2.4 GHz GFSK link uses a short handshake followed by 10-byte polls; the RC answers
  with a 21-byte `ver1` reply (plus optional attached blocks).
- The stick/button state travels in a 13-byte **S13** block carried inside the `ver1` reply.
- `S13[9]` selects the **stick mode**: `0x0c` for Avata 2 (mode 3: axes 364..1024..1684),
  `0x12` for O3/O4 (mode 4: axes 192..992..1792).
- `S12` bits 2-3 carry the 3-position mode switch: `0x00` -> `fc_mode 31` (S), `0x04` -> `fc_mode 0` (M),
  `0x08` -> `fc_mode 6` (N).
- The goggles' 10-byte poll `payload[2]` identifies the connected video unit (`0x33` Avata 2,
  `0x58` O3), so the simulator can pick the stick mode automatically.
- Two unlock gestures were found. N (`fc_mode 6`): **inner-eight** (roll min, pitch min, throttle min,
  yaw max). M (`fc_mode 0`): **throttle low + C2 down**.
- The `0x0605` rc-param stream (emitted while the goggles' stick-calibration page is open) uses the
  "calibration" scale 364..1024..1684 in both modes: mode 3 reports the S13 axis values as they are,
  mode 4 rescales them by 0.825.

## 1. S13 (13-byte stick/button block)

| byte | content |
|---|---|
| 0 | `0x00` |
| 1..8 | 4 x 11-bit axes + 11-bit wheel, little-endian bit packing (see below) |
| 9 | stick mode: `0x0c` = mode 3 (Avata 2), `0x12` = mode 4 (O3/O4) |
| 10 | C2: mode 3 bits 7-6 = `0x00` up / `0x40` mid / `0x80` down; mode 4 uses `0x15`/`0x55`/`0x95` plus C1/start/pause low bits |
| 11 | C1: mode 3 `0x0c` idle / `0x0d` pressed (mode 4: always 0) |
| 12 | bits 2-3 = mode switch; bit 0/5 = photo/start; bit 4/7 = pause/stop |

Axis packing (bit offsets from byte 1): **Roll 0, Pitch 11, Throttle 22, Yaw 33**, wheel 44 (11 bits each).
A 11-bit axis value is transferred as-is; the value range depends on the stick mode:

| stick mode | axis range (min..centre..max) | notes |
|---|---|---|
| 3 (`0x0c`) | 364 .. 1024 .. 1684 | Avata 2 / wa520 |
| 4 (`0x12`) | 192 .. 992 .. 1792 | O3 / O4 air unit |

`S12` bits 2-3 ("original mode value") -> `special_mode_channel` -> `fc_mode` (from goggles OSD):

| S12 bits 2-3 | S12 byte | special_mode_channel | fc_mode | position |
|---|---|---|---|---|
| 0 | `0x00` | 7 | 31 | S |
| 1 | `0x04` | 2 | 0 | M |
| 2 | `0x08` | 0 | 6 | N |

The centre position is `0x08` -> N (`fc_mode 6`).

## 2. Auto stick mode from the poll

The goggles poll (10 bytes) carries a unit-dependent byte 2:

| poll byte 2 | meaning | simulator action |
|---|---|---|
| `0x33` | Avata 2 connected | mode 3 |
| `0x58` | O3 connected | mode 4 |
| `0xf2` | SDR down | hold current mode |

Switching after 20 consecutive identical polls (~50 ms). A mode change makes the goggles log
`stick mode changed` and re-establish the RC link; in testing the RC reconnected on its own.
This is an empirical correlation, not a documented contract.

## 3. Unlock / motor state (Avata 2, mode 3)

The goggles' OSD exposes `fc_mode`, `MoterUp`/`Motor State Change`, `RelativeHeight`, `LandStatus`.

- **N (`fc_mode 6`) - inner-eight.** roll min, pitch min, throttle min, yaw max (11-bit
  `364, 364, 364, 1684`) held ~2 s: `Motor State Change 0 -> 1`, `fc_mode 6 -> 41 -> 10`.
  The **same gesture again** locks the motors (`1 -> 0`, `fc_mode 10 -> 6`). Returning the sticks to
  centre does **not** stop them.
- **M (`fc_mode 0`) - throttle low + C2 down.** throttle min (`364`) plus C2 down (`S10 = 0x80`):
  `Motor State Change 0 -> 1`. C2 back to mid (`0x40`) -> `1 -> 0`. C2 up (`0x00`) does nothing.
  In one such test the OSD `RelativeHeight` went 0 -> 1 -> 4 and `take off succeeded` appeared while
  the throttle was at minimum: **treat the M + C2 unlock as a take-off-capable path** (restrain the
  aircraft when testing).

## 4. Stick calibration stream (`0x0605`)

While the goggles' 「RC calibration」 page is open, the RC streams a 38-byte DUML block
(`0x0605`, `dji_rc_channel_params_push_t`): `u16 LE ch_a@0, ch_e@2, ch_t@4, ch_r@6, GYRO@8`, flags at
`0x0c`. The four channels use the same **364..1024..1684** scale the calibration page
displays (0%..50%..100%).

- mode 3: the S13 axes are already in that scale -> report the raw 11-bit value.
- mode 4: the S13 axes are 192..992..1792 -> rescale `1024 + (ax - 992) * 0.825`.

Verified on the calibration page: centre `1024` = 50%; extremes `364` = 0% and `1684` = 100%.

## 5. Simulator notes

- Hardware: Seeed XIAO nRF52840 (bare-metal C, nRF52840 RADIO in 2.4 GHz GFSK, USB CDC for control).
- It implements the RC side of the handshake, the `ver1` replies (with the S13 block), and the
  `0x0605` calibration block; a small serial command set injects channel values (`V<ch>,<val>`),
  prints status (`Z`) and selects stick mode (`3`/`4`).
- A small 11-bit CRSF-like input path exists so the simulator can also be driven from a normal
  RC-style channel stream.
- Validation covered: mode 3/4 frame formats, auto stick mode, all three mode-switch positions,
  N inner-eight start/lock, M+C2 start/stop, calibration values, and goggles reboot reconnect.
- Known limitations: not a general-purpose RC (no telemetry uplink beyond the observed replies);
  a USB `reset` command does not survive a SYSRESET without a cable replug.
- Firmware sources: `tools/rc-gfsk-fpv3-sim/` (see its README).
