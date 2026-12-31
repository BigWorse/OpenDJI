# neo2-rc-spoof (UI/state spoof scaffold, Gate 0/1)

Goal: rooted DJI goggles can expose a Bumblebee USB-C HID as a synthetic
`rc171` / FPV Remote Controller 3 UI/state and feed 13-byte DUSS `0x01/0x02`
stick frames into `SpecialManager` — **UI/state only, not a radio or air-relay
implementation**. **STATIC/HYPOTHESIS design; not bench-tested on N3/G3.**

## What this actually does (static/offline verified)

- `rc_core.c` / `test_rc_core.c`: pure C core + 13-byte DUSS `0x01/0x02`
  payload encoder and ARM/failsafe gate.
- `neo2_rc_spoof.c`: reads `/dev/input/event0..31` for a device name containing
  `Bumblebee`, maps axes/buttons, and when all of these hold:
  - `/data/local/tmp/odji/neo2-rc-spoof-spoof` exists and `rc-kill` does not;
  - `/proc/self/comm` identifies the `dji_glasses` process (LD_PRELOAD child
    processes are gated off);
  then it:
  - interposes exported `libapp_util.so` getters via LD_PRELOAD:
    `RCProductTypeManager::getRCType` -> 6, `isRCTypeValid` -> 1,
    `isStandardController` -> 0, `RCConnectionHandler::getRcLinkStatus` -> 1,
    `GfskManager::getGfskState` -> 4;
  - resolves/caches real symbols once and logs resolution; missing real symbols
    fail closed (type/valid/link/gfsk 0, standard 1) and log once instead of
    silently pretending to be stock;
  - calls `RCProductTypeManager::updateRCInfo(6)` about once per second;
  - calls `SpecialManager::specialRemoteControl` directly with a packed 33-byte
    synthetic event (len u32 at +0x10, 13-byte payload at +0x14) at 20 Hz.
- **H1 ARM/failsafe gate:** `rc_build_stick_payload()` forces control-neutral
  (roll/pitch/yaw 1024, throttle low 364) whenever `!armed` or `failsafe`;
  live sticks are injected only while armed. Thus unarmed high throttle cannot
  be injected.
- **Bench-only neutral flag:** `/data/local/tmp/odji/neo2-rc-spoof-bench-neutral`
  injects the golden all-1024 calibration-neutral frame at 20 Hz even without
  HID. Throttle 1024 is mid-throttle: **bench/UI only, no aircraft/props**.
- **Logging:** log contains symbol resolution, process gate/comm, periodic
  `diag ... hooks type/valid/std/link/gfsk <last>(<hits>) inject ok/fail
  neutral force ...`, and injection start/disable transitions.
- `rc-kill` disables the getter spoof and sends one control-neutral frame
  (throttle 364; not all-1024).

## Integration requirement (critical)

Symbol interposition requires this `.so` to be in **`LD_PRELOAD` itself**, not
only `dlopen()`ed by the loader (`mod.json` has `preload: true`; it is in
`mods/manifest.toml` as risk `high`, default off, `needs_ui_restart = true`;
`mods/host/install_mods.py` also has it in `INTERPOSING_MODS`). The manifest
entry does not make it default-on.

## What it does NOT prove / known limitations

- **No RF/air relay:** nothing here configures or talks to the GFSK radio,
  pairing, keys, aircraft, or `dji_gfsk_agent`. UI/Manual gating being visible
  does not mean Manual mode or sticks reach a Neo 2.
- **`SpecialManager` side effects (verified static, now modelled):**
  - On an injected-payload stick-mode change from a non-`0xff` previous value,
    `specialRemoteControl` calls `RCConnectionHandler::setRCLinkStatus(false)`
    (N3 `0x20b814–0x20b88c`, G3 corresponding path), which can clear internal
    RC type/valid via `onRCLinkStatusChanged(false)` and fire link callbacks.
    First injection from clean boot `0xff` skips this once.
  - Type 2 is gimbal/FlyCtrl-lock logic only (no push); type 5 has counter-
    limited push + `handleRadioPacketERP`; type 6 conditionally calls
    `GimbalManager::notifyGimbalVisible()` and invokes callback vectors at
    `this+0x70/+0x88/+0xa0`.
- **Manual/SB mode and buttons are not encoded:** `rc_build_stick_payload`
  always writes RC3 stick mode 3 (`payload[9] = 0x0c`); bytes 10..12 are 0.
  No `0x06/0x05` parameter frame is injected. The SB N/S/M state in `rc_core`
  does not currently select Manual in the injected frame.
- **Forced internal state persists:** `updateRCInfo(6)` writes the real
  `RCProductTypeManager` type/valid fields and can overwrite a real Motion 3
  (`rc221` = 5). Removing the flag/using `rc-kill` only stops the getter
  wrappers; the internal type can remain 6 until link loss/reconnect or
  restart. `pushRCInfo()` failure leaves type set but valid cleared while the
  getter override still reports valid=1.
- **`getGfskState` = 4 semantics** are inferred from findings, **not proven**
  as "connected/rf-up" from the local artifact (the getter is a raw byte read).
- **Not yet tested on N3/G3 hardware.** Symbol interposition was verified by
  static disassembly of exported GLOBAL dynamic symbols in `libapp_util.so`
  (N3 1300 and G3 1600), not by a device bench run.
- **Thread/callback risk:** worker thread calls `updateRCInfo`/callbacks and
  `SpecialManager` without stock synchronization; `mod_exit` now joins the
  worker (bounded 5 ms loop) but callbacks themselves remain bench-unverified.
  Use crash guard / `DISABLED` restore on bench.

## Controls (verified live on Alioth, 2026-12-24)

- `ABS_X` roll / CH1, `ABS_Y` pitch / CH2, `ABS_Z` throttle / CH3,
  `ABS_RX` yaw / CH4 (raw 0..2048, center 1024).
- `ABS_RY` CH5 = SF latching switch = ARM (0/2048; rising edge + throttle low).
- `ABS_RZ` CH6 = SB 3-way = NORMAL(0) / SPORT(1024) / MANUAL(2048).
- Buttons = CH9..CH32; `rc_key_to_mask()` maps 0x130..0x13f to bits 0..15 and
  0x2c0..0x2c7 to bits 16..23 (24 unique bits).

## Build / tests (no hardware required)

- Host C test: `sh test_host.sh` (gcc only, tmp under `$TMPDIR` or `/tmp`).
- Offline UI/state simulator + adversarial tests (40 tests):
  `sh tools/controllers/rc_spoof_offline/run_tests.sh`
  (from repo root) or `python3 -m unittest -v
  tools/controllers/rc_spoof_offline/test_rc_spoof_sim.py`.
- Device `.so` build requires **Android NDK r27c** (API 28 clang,
  `aarch64-linux-android28-clang`): set `ANDROID_NDK_HOME`/`ANDROID_NDK_ROOT`
  or `make mod_neo2_rc_spoof.so` with NDK on PATH / Docker
  `opendji-mods-builder`. Without NDK/Docker, `build.sh` runs host syntax check
  and exits **2** (no artifact produced).
- Flags under `/data/local/tmp/odji/`:
  - `neo2-rc-spoof-spoof` — enable UI/state spoof (20 Hz)
  - `rc-kill` — disable getter spoof + one control-neutral frame
  - `neo2-rc-spoof-bench-neutral` — **bench-only** golden all-1024 injection
    (even without HID; never with aircraft/props)
- Logs: `/data/local/tmp/odji/neo2-rc-spoof.log`, `.state`
- Version: `0.3.0-b1` (same in `mod.json` and `N2_VERSION`).

Safety: no auto-arm, ARM requires SF rising edge with throttle low, unarmed or
failsafe injection is control-neutral (throttle 364), failsafe neutral on HID
link loss/unplug or `rc-kill`; idle/held sticks do not time out (evdev only
emits on value changes), physical props off for all bench gates. No flight.
