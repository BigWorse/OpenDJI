# Neo 2 / ELRS (Bumblebee) / RC Bridge — status and offline track map

[Controllers](README.md) · [Protocols and USB](../protocol/README.md) · [All findings](../README.md) · [Discovery log](../FINDINGS_LOG.md)

**Date:** 2027-01-01 (updated from 2026-12-31) · **Status:** mixed — live
props-off bench and cage evidence exists for the `0x0e00` Neo 2 path; the
hardened mod/product and flight use remain **bench-only, not flight-safe**;
offline tooling is static/REPLAY. No hardware was touched for this status note.

## Live path (props off bench and cage)

- **Neo 2 O4 air path is `0x01/0x02` to host `0x0e00`** (`vt_gnd:0` /
  Sparrow2 `HIGH_TRA`), not the goggle Linux `0x1c00`/`SpecialManager` UI path.
  The stock Sparrow2 handler accepts a 13-byte RC push, stamps the live SSFN and
  writes a `0x0e→0xc3` flight frame into the HIGH_TRA ring; the goggle Linux
  path is UI/OSD only. See `findings/controllers/neo2-rc-spoof-live.md` on the
  pushed live-evidence branch/tag `archive/n3-premigration-live-20261227`
  (`220a56b`) and the hardened standalone repository
  <https://github.com/LAP87/odji-rc-spoof>.
- **Observed with `fswitch_selection_2_0=0x00` (props off, motors `b32=0`):**
  `payload[12]` bits 2..3 map `1`=Manual (`flyc_state 0`), `2`=Normal (`6`),
  `3`=Sport (`31`). The mode switch is edge-triggered; continuous streaming is
  required to hold Manual. Restore FC `fswitch_selection_2_0=0x07` after tests.
- **Bumblebee HID** (EdgeTX USB Joystick) maps CH1–CH4 to roll/pitch/throttle/
  yaw, CH5=SF arm, CH6=SB 3-position, CH7/CH8 aux dials; `0x0e00` mode stream
  was live-verified.
- **Live bench/cage results through `0.7.0-handoff` (2026-12-31, `odji-rc-spoof`):**
  props-off SF/C2 start/stop cycles in Manual, HID-unplug safe-neutral burst
  stopped motors, arm guards refused start, Normal/Sport CSC start/stop, SW4
  short pause/RTH observed. Cage props-on: Normal CSC/EngineStart/
  AssistedTakeoff/GPSAtti with three auto-confirm landings; Sport takeoff and
  short flight ending in a small-cage wall impact (not an aircraft fault);
  pilot visually verified roll/pitch/yaw/throttle directions in the cage.
  A dual-controller observation with Motion 3 also linked showed no altitude
  gain until Bumblebee USB was unplugged; `neo2-rc-handoff` was not active and
  remains **unverified**. Keep Motion 3 off while flying with Bumblebee.
- **Hardened mod/product status:** `odji-rc-spoof` main (`c3f20f6`, v1.1.0)
  adds latching SF/C2, explicit `neo2-rc-air` gate, Manual clamp, button gate,
  truthful RC-link offline on HID loss, opt-in failsafe-release and
  `neo2-rc-handoff`, a Tinkerglass console page (live toggles/hints/status
  card), and the `1.0.0-product` package (installer/service/restore, cage plan).
  Product 1.0.0 is built/host-tested but the legacy DCS installer did not run
  on N3 fw `01.00.1500`; on fw1500 the native Tinkerglass preload `neo2_rc_spoof`
  (offset `0x134`) is installed/healthy with full Manual flags in
  `/data/local/odji` (`spoof+air+allow-manual+buttons`); Tinkerglass boot start
  is currently off (`tg boot on` to enable). It is **not flight-safe**; the
  older UI-state-only `mod_neo2_rc_spoof` on the offline branch is **superseded
  for live use** by this `0x0e00` path; its offline adversarial simulator/tests
  remain useful for logic review.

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
  and `tools/controllers/hid_descriptor.py`, `tools/controllers/bumblebee_hid.py`
  (REPLAY/offline).
- **RC Bridge / `1403` nRF52810:** [RC Bridge handoff](rc-bridge-nrf-handoff.md)
  and the firmware-internal follow-up
  [GFSK `1403` nRF52810 RE](../sdr/gfsk-1403-nrf52810-re.md). The `1403` app is
  the goggles' controller/RC GFSK link modem (polls, encrypted S13, pairing);
  the `KEY:` log string is referenced and logs only key/IV prefixes. N3 fw1100/
  1300/1500 share the same 87,512 B `1403` application. G3/N3 share SPI/UART
  pins with RC Bridge; the G3-only mod and N3 port/recovery remain unverified.

## Six-track offline branch — merged via PR #151

Branch `elrs_neo2_spoofing` / tag `archive/elrs-neo2-offline-20261227`
(`aa7c8d9`, later `406e3ad`) is **merged into `origin/main`** via PR #151.
It provides `tools/controllers/rcn3_host`, `rcn3_mobile`, `rc3_bridge`,
`rcn3_radio_model`, `rcn3_idle`, `rc_spoof_offline`, cross-tests and findings
(`goggles-ui-spoof-assessment.md`, `rcn3-radio-spoof-feasibility.md`,
`rcn3-idle-beep.md`, `controller-gfsk-public-refs.md`, `neo2-rc3-spoof.md`,
`n3-gfsk-motion3-re.md`, plus the TEE/TA/O4 docs from the same local line).
Test suite: 60+49+32+70+51+40+25 offline tests OK plus C host/smoke checks.

Status of those tracks against current evidence:

- **Track 1/2/3 offline decoders/bridges** remain useful reference/REPLAY
  tooling on `main`; Track 3 should still be cross-checked in detail with the
  S13/mode fields in PR #129 and the `1403` RE.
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
ready, no flight claim. Remaining gates: full log-based/outdoor axis mapping,
C1/C2/record/shutter/gimbal-dial air semantics, product 1.0.0 install/restore
and cage failsafe/handoff/RTH validation, Tinkerglass `tg boot on` persistence
decision, and RC Bridge N3 recovery/SPI-count/drive-bit/host-integration
verification. No unknown DUML writes, flash or RF actions are implied by this
status page.
