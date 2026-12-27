# Offline RC spoof state simulator

Host-only **logic model** and adversarial test suite for the goggles
UI/state spoof in `mods/mods/neo2-rc-spoof/`. No NDK, no hardware, no
USB/ADB/RF and no `/dev` access. It is not proof of stock UI behaviour,
on-device interposition or air-relay acceptance.

Run:

```sh
sh tools/controllers/rc_spoof_offline/run_tests.sh
# or individually:
python3 -m unittest -v tools/controllers/rc_spoof_offline/test_rc_spoof_sim.py
```

What is modelled from static RE of N3 1300 / G3 1600 `libapp_util.so`:

- `RCProductTypeManager::getFpvRCInfoSync` substring table
  (`rcjs170`..`rc171`), update gating and `updateRCInfo`/`pushRCInfo` failure
  effects.
- `getRCType` (+0x134), `isRCTypeValid` (+0x138), `isStandardController`
  (product category == 3), `getRcLinkStatus` (state == 1), raw
  `getGfskState` byte.
- `SpecialManager::specialRemoteControl` length check (event+0x10 == 13),
  payload at +0x14, stick mode bits, RC type branches 1..6 (including type 2
  gimbal-only, type 5 counter-limited push + `handleRadioPacketERP`), gimbal
  condition, mode-change `setRCLinkStatus(false)` side effect and callback
  counters at `this+0x70/+0x88/+0xa0`.
- `gfsk_stick_fwd` mode 3/4/6 selection, 50 ms rate limit, invalid modes and
  mode-7 drop condition (no peer/auth check).
- Existing mod hook values, process gate (`dji_glasses`), cached-symbol
  resolution/fail-closed fallback, flag/kill/bench-neutral behavior, 20 Hz
  injection, ARM/failsafe control-neutral gate and disable neutral frame.
- A separate inert radio/air-relay tripwire to assert that UI spoof never
  calls radio methods or delivers air commands.
- Cross-check tests read `mod_event.h`, `mod.json`, `mods/manifest.toml` and
  `mods/Makefile` to prevent layout/version/manifest drift.

The Python model is validated against the C host tests (`test_host.sh`),
golden payload vectors and shared header constants but remains a separate
implementation; C tests verify the actual core helpers and packed event layout.
