# Offline RC spoof state simulator

Host-only model and adversarial test suite for the goggles **UI/state** spoof
in `mods/mods/neo2-rc-spoof/`. No NDK, no hardware, no USB/ADB/RF and no
`/dev` access.

Run:

```sh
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
  payload at +0x14, stick mode bits and RC type branch, using interposed
  getters.
- `gfsk_stick_fwd` mode 3/4/6 selection, 50 ms rate limit and mode-7 drop
  condition (no peer/auth check).
- Existing mod hook values, flag/kill fallback, 20 Hz injection and disable
  neutral frame.
- A separate inert radio/air-relay stub to assert that UI spoof never changes
  radio pairing/link state or delivers air commands.

The simulator is an offline verification of logic, not proof of on-device
behaviour, RF compatibility, pairing or aircraft acceptance.
