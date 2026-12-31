# Neo 2 / ELRS (Bumblebee) / RC Bridge — status and offline track map

[Controllers](README.md) · [Protocols and USB](../protocol/README.md) · [All findings](../README.md) · [Discovery log](../FINDINGS_LOG.md)

**Date:** 2026-12-31 · **Status:** mixed — live bench evidence exists for the
`0x0e00` Neo 2 mode path; the hardened mod and flight use remain **bench-only,
not flight-safe**; offline tooling is static/REPLAY. No hardware was touched
for this status note.

## Live path (props off bench)

- **Neo 2 O4 air path is `0x01/0x02` to host `0x0e00`** (`vt_gnd:0` /
  Sparrow2 `HIGH_TRA`), not the goggle Linux `0x1c00`/`SpecialManager` UI path.
  The stock Sparrow2 handler accepts a 13-byte RC push, stamps the live SSFN and
  writes a `0x0e→0xc3` flight frame into the HIGH_TRA ring; the goggle Linux
  path is UI/OSD only. See `findings/controllers/neo2-rc-spoof-live.md` on the
  local live-evidence branch/tag `archive/n3-premigration-live-20261227`
  (`220a56b`) and the hardened standalone repository
  <https://github.com/LAP87/odji-rc-spoof>.
- **Observed with `fswitch_selection_2_0=0x00` (props off, motors `b32=0`):**
  `payload[12]` bits 2..3 map `1`=Manual (`flyc_state 0`), `2`=Normal (`6`),
  `3`=Sport (`31`). The mode switch is edge-triggered; continuous streaming is
  required to hold Manual. Restore FC `fswitch_selection_2_0=0x07` after tests.
- **Bumblebee HID** (EdgeTX USB Joystick) maps CH1–CH4 to roll/pitch/throttle/
  yaw, CH5=SF arm, CH6=SB 3-position, CH7/CH8 aux dials; `0x0e00` mode stream
  was live-verified. Axes/directions on air, arm/start-stop/C1/C2/button bits,
  and aircraft failsafe remain open hardware gates (cage/RTH plan in
  `odji-rc-spoof/research/cage-test-plan.md`).
- **Hardened mod status:** `odji-rc-spoof` main (`a5189e6`) adds latching
  SF/C2, explicit `neo2-rc-air` gate, Manual clamp, button gate and opt-in
  failsafe-release. It is **not flight-safe**; props-off and cage gates still
  apply. The older UI-state-only `mod_neo2_rc_spoof` on the offline branch is
  **superseded for live use** by this `0x0e00` path; its offline adversarial
  simulator/tests remain useful for logic review.

## Related merged/open work

- **PR #129 (merged):** [FPV3 GFSK RC link](../rc-gfsk-fpv3-sim.md) documents
  the 13-byte S13 stick/button block and an nRF52840 RC simulator
  (`tools/rc-gfsk-fpv3-sim/`); mode 3 uses 364..1024..1684, mode 4 uses
  192..992..1792.
- **PR #147 (open):** extends the simulator with O3 channel map and enclosure;
  not required for the offline Neo 2 tracks.
- **Motion 3 link model:** [Motion 3 link FSM](../protocol/motion3-link-fsm.md)
  and `tools/controllers/motion3_link/` (offline validator/FSM).
- **Bumblebee descriptor/evdev validation:**
  [Neo 2 / Bumblebee HID validation](../protocol/neo2-bumblebee-hid-host-validation.md)
  and `tools/controllers/hid_descriptor.py` (REPLAY/offline).
- **RC Bridge nRF handoff:** [RC Bridge / 1403 handoff](rc-bridge-nrf-handoff.md)
  — G3/N3 share SPI/UART pins with RC Bridge; G3-only mod; N3 port and recovery
  untested.

## Local-only six-track offline branch (not on `origin/main`)

Branch `elrs_neo2_spoofing` / tag `archive/elrs-neo2-offline-20261227`
(`aa7c8d9`) holds the 2026-12-27 offline build of six tracks:
`tools/controllers/rcn3_host`, `rcn3_mobile`, `rc3_bridge`, `rcn3_radio_model`,
`rcn3_idle`, `rc_spoof_offline`, cross-tests and findings
(`goggles-ui-spoof-assessment.md`, `rcn3-radio-spoof-feasibility.md`,
`rcn3-idle-beep.md`, `controller-gfsk-public-refs.md`, `neo2-rc3-spoof.md`,
`n3-gfsk-motion3-re.md`). Test suite at that tag: 60+49+32+70+51+40+25
offline tests OK.

Status of those tracks against current evidence:

- **Track 1/2/3 offline decoders/bridges** remain useful reference/REPLAY
  tooling; Track 3 should be cross-checked with the S13/mode details in
  PR #129. They are not yet rebased onto `origin/main`.
- **Track 4 UI-state spoof:** offline simulator/review remains valid; its
  SpecialManager/`0x1c00` live mod is superseded by the `0x0e00` path above.
- **Track 5 radio-spoof feasibility:** RC-N3-as-RC3/Motion-3 over radio remains
  unproven/blocked; the live `0x0e00` path means Neo 2 O4 control does not
  require that spoof, while FPV3 S13/nRF52840 and RC Bridge are separate
  alternatives with their own hardware/recovery gates.
- **Track 6 idle-beep:** live follow-up confirms the RC-N3 inactivity beep is
  suppressed while DJI Fly is attached (live-evidence branch commit `5d60f44`);
  the offline `06/1e` meter and safe log plan remain applicable.

## Safety / remaining gates

Owner-gated hardware only, props off for bench work, aircraft battery cutoff
ready, no flight claim. Remaining gates: Gate B4 air-axis directions, arm/
start-stop/C1/C2/record button bits, failsafe/RTH behavior in cage, and RC
Bridge N3 recovery/SPI-count/drive-bit verification. No unknown DUML writes,
flash or RF actions are implied by this status page.
