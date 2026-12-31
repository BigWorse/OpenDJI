# Protocols and USB

[All findings](../README.md) · [Controller USB notes](../../docs/guides/rc-and-motion-usb.md)

## DUML and DUSS

For Goggles 3, see the [USB observations](g3-mb-route-map.md#g3-usb-observations)
and [message route map](g3-mb-route-map.md).

| Document | Summary | Status |
|---|---|---|
| [`protocol/motion3-link-fsm.md`](motion3-link-fsm.md) | Motion 3 (RC221) link peculiarities vs Neo 2/RC3: `rc221`→type 5, stick mode 6 vs 3, GFSK peer-record notation trap, ~198 Hz cadence, freq mode 14, signal-percent fields; offline log/frame validator + explicit FSM with observed/inferred/unknown labels | ⚠️ STATIC + REPLAY (offline tool, 31 tests; hardware gates listed) |
| [`protocol/duml-and-duss.md`](duml-and-duss.md) | DUML v1 + iAP2/CAN demux, DUSS `logiid2packid`, service & `mb_route_table` map, `duss_event_shell` (`00/89`→`00/8a`), `setup_usb.sh`, AOA `0x53` | ✅ |
| [`protocol/duml-commands-reference.md`](duml-commands-reference.md) | 404 DUML commands extracted from DJI Fly 1.21.8 | ✅ |
| [`protocol/zv901-integra-upgrade-walk.md`](zv901-integra-upgrade-walk.md) | Integra (ZV901) unauthenticated FileTrans + upgrade-service verbs driving the complete stock update ceremony over USB; `signimgs/` mv-wipe behavior, IM*H/RSA-3072 signature boundary, verify-fail janitor | ✅ live fw 01.11 |
| [`controllers/rcn3-usb-evidence-matrix.md`](../controllers/rcn3-usb-evidence-matrix.md) | RC-N3 / RC151 USB-DUML offline validator: verified identities/states vs unknown input polling, fixture coverage, write risks | ⚠️ offline fixtures + LIVE probe cross-references |
| [`firmware/zv901-firmware-matrix.md`](../firmware/zv901-firmware-matrix.md) | Integra (ZV901) live-unit identity, module containers, Pigeon chunk maps, TBIE key status, ZV900 deltas | ⚠ live unit + cache headers; download catalog pending |

## Field hosts

The [mobile host notes](otg-host-and-field-control.md#mobile-field-hosts) cover the portable setup.
The [field controller](../../tools/field/README.md) has its own usage guide.

| Document | Summary | Status |
|---|---|---|
| [`protocol/otg-host-and-field-control.md`](otg-host-and-field-control.md) | USB-C dual-role hosting (debugfs `mode`, Type-C/TCPM, VBUS regulator), stock `2ca3:0020` composition (RNDIS + mass storage + DUML), rooted `acm,adb`, radio die `2ca3:1020`, and the `tools/field` controller; N3 goggles-side host role/control corrected in [N3 USB host/OTG baseline](../digital-video/n3-usb-host-otg-baseline.md) | ⚠️ host-side + ✅ live N3 host baseline |

## USB HID controllers

| Document | Summary | Status |
|---|---|---|
| [`protocol/neo2-bumblebee-hid-host-validation.md`](neo2-bumblebee-hid-host-validation.md) | Host-side HID report descriptor parser (signed semantics, Push/Pop, padding), strict input report decoder, Bumblebee profile check and evdev stream validator with independent synthetic descriptors/event streams (axes 0..2048 center 1024, SB 3-position mode, SF arm state only, aux/dial decoupling, malformed reports, disconnect/reconnect, inactivity diagnostics that never fail safe); HID/hardware evidence matrix — no raw Bumblebee descriptor capture is tracked, N3 capture remains a hardware gate | ⚠️ host-side **REPLAY** + **EXTERNAL** (untracked Alioth note) |
