# Controllers

[All findings](../README.md) · [Protocols and USB](../protocol/README.md)

USB/DUML surface of DJI controllers (RC-N3 / RC151), Neo 2 / ELRS controller
tracks, RC Bridge 1403 handoff and goggles-side UI/state spoof assessment.

| Document | Summary | Status |
|---|---|---|
| [RC-N3 USB evidence matrix](rcn3-usb-evidence-matrix.md) | Verified USB identities/states vs unknown input polling, fixture coverage of `tools/controllers/rcn3_usb_validate.py`, write risks | ⚠️ offline fixtures + LIVE probe cross-references |
| [RC Bridge 1403 handoff](rc-bridge-nrf-handoff.md) | G3/N3/RC Bridge static comparison: shared SPI/UART pins, divergences, nRF52810 SPI-count/drive-bit/N3 recovery/host gates; firmware-internal follow-up in [GFSK 1403 RE](../sdr/gfsk-1403-nrf52810-re.md) | ⚠️ STATIC; N3 port untested |
| [Neo 2 / ELRS / RC Bridge status](neo2-elrs-rc-bridge-status.md) | Live `0x0e00` Neo 2 mode path, `odji-rc-spoof` through 1.1.0/N3 fw1500 Tinkerglass, cage results, PR #129 S13 simulator, merged six-track map and safety gates | mixed LIVE bench/cage + STATIC/REPLAY; not flight-safe |
| [Neo 2 / Bumblebee HID validation](../protocol/neo2-bumblebee-hid-host-validation.md) | HID report descriptor parser/decoder, Bumblebee profile and evdev stream validator; descriptor-evidence review | ⚠️ REPLAY + EXTERNAL; hardware capture gate |
| [Motion 3 link FSM](../protocol/motion3-link-fsm.md) | Motion 3 (RC221) WL/RM/DUML-v1 link validator and explicit state machine | ⚠️ STATIC + REPLAY; hardware gates |
| [Goggles UI/state spoof assessment](goggles-ui-spoof-assessment.md) | Goggles UI/state spoof (`mod_neo2_rc_spoof`): verified `libapp_util.so` hook offsets/symbols, `SpecialManager::specialRemoteControl` side effects, ARM/failsafe gate, offline simulator and explicit UI-vs-radio limits | STATIC/cross-built, not deployed/tested on goggles; live path superseded by `0x0e00` |
