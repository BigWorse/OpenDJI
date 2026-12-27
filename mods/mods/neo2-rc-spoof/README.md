# neo2-rc-spoof (UI/state spoof scaffold, Gate 0/1)

Goal: rooted DJI goggles can expose a Bumblebee USB-C HID as a synthetic
`rc171` / FPV Remote Controller 3 UI/state and feed 13-byte DUSS `0x01/0x02`
stick frames into `SpecialManager` — **UI/state only, not a radio or air-relay
implementation**.

## What this actually does (static/offline verified)

- `rc_core.c` / `test_rc_core.c`: pure C core + 13-byte DUSS `0x01/0x02`
  payload encoder (golden neutral bytes match) and ARM/failsafe FSM.
- `neo2_rc_spoof.c`: reads `/dev/input/event0..31` for a device name containing
  `Bumblebee`, maps axes, and when `/data/local/tmp/odji/neo2-rc-spoof-spoof`
  exists (and `rc-kill` does not):
  - interposes exported `libapp_util.so` getters via LD_PRELOAD:
    `RCProductTypeManager::getRCType` -> 6, `isRCTypeValid` -> 1,
    `isStandardController` -> 0, `RCConnectionHandler::getRcLinkStatus` -> 1,
    `GfskManager::getGfskState` -> 4;
  - calls `RCProductTypeManager::updateRCInfo(6)` about once per second;
  - calls `SpecialManager::specialRemoteControl` directly with a synthetic
    13-byte `0x01/0x02` payload at 20 Hz.
- `rc-kill` disables the getter spoof and sends one control-neutral frame
  (zeroed state: roll/pitch/yaw centered, throttle low = 364; not all-1024).

## What it does NOT prove / known limitations

- **No RF/air relay:** nothing here configures or talks to the GFSK radio,
  pairing, keys, aircraft, or `dji_gfsk_agent`. UI/Manual gating being visible
  does not mean Manual mode or sticks reach a Neo 2. See
  `findings/controllers/goggles-ui-spoof-assessment.md`.
- **Manual/SB mode and ARM are not encoded:** `rc_build_stick_payload` always
  writes RC3 stick mode 3 (`payload[9] = 0x0c`); bytes 10..12 are always zero.
  No `0x06/0x05` parameter frame is injected. The SB N/S/M state in `rc_core`
  does not currently select Manual in the injected frame.
- **Forced internal state persists:** `updateRCInfo(6)` writes the real
  `RCProductTypeManager` type/valid fields and can overwrite a real Motion 3
  (`rc221` = 5). Removing the flag/using `rc-kill` only stops the getter
  wrappers; the internal type can remain 6 until link loss/reconnect or
  restart. `pushRCInfo()` failure leaves type set but valid cleared while the
  getter override still reports valid=1.
- **`getGfskState` = 4 semantics** are inferred from findings, not proven as
  "connected/rf-up" from the local artifact (getter is a raw byte read).
- **Not yet tested on N3/G3 hardware.** Symbol interposition was verified by
  static disassembly of exported GLOBAL dynamic symbols in `libapp_util.so`
  (N3 1300 and G3 1600), not by a device bench run.

## Controls (verified live on Alioth, 2026-12-24)

- `ABS_X` roll / CH1, `ABS_Y` pitch / CH2, `ABS_Z` throttle / CH3,
  `ABS_RX` yaw / CH4 (raw 0..2048, center 1024).
- `ABS_RY` CH5 = SF latching switch = ARM (0/2048; rising edge + throttle low).
- `ABS_RZ` CH6 = SB 3-way = NORMAL(0) / SPORT(1024) / MANUAL(2048).
- Buttons = CH9..CH32.

## Build / tests (no hardware required)

- Host C test: `sh test_host.sh` (gcc only).
- Offline UI/state simulator + adversarial tests:
  `python3 -m unittest -v tools/controllers/rc_spoof_offline/test_rc_spoof_sim.py`
- Device `.so` build requires **Android NDK r27c** (API 28 clang,
  `aarch64-linux-android28-clang`): set `ANDROID_NDK_HOME` to the r27c NDK or
  use the `opendji-mods-builder` Docker image / `sh build.sh`. Without NDK or
  Docker the script falls back to a host syntax check only.
- Kill file: `/data/local/tmp/odji/rc-kill` (observer sets failsafe/neutral).
- Logs: `/data/local/tmp/odji/neo2-rc-spoof.log`, `.state`

Safety: no auto-arm, ARM requires SF rising edge with throttle low, failsafe
neutral on HID link loss/unplug (`fd` error/ENODEV/poll error) or `rc-kill`;
idle/held sticks do not time out (evdev only emits on value changes), physical
props off for all bench gates. No flight.
