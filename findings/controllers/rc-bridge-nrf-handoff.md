# RC Bridge (1403 radio) static handoff — Goggles 3 and N3

[Controllers](README.md) · [Protocols and USB](../protocol/README.md) · [All findings](../README.md)

**Date:** 2026-12-29 handoff, recorded 2026-12-31 · **Status:** ⚠️ STATIC comparison only; N3 port and recovery untested.
No hardware, USB, RF or flash access was performed for this note. The original
handoff is stored outside the repository at `/home/lenny/Skrivbord/rcbridgehandoff.md`;
this page records its evidence and open gates in the repository.

## What was compared

Both goggles identify the GFSK radio as module `1403`, host `0x0E03`.

| Property | Goggles 3 | Goggles N3 | RC Bridge mod |
|---|---|---|---|
| Platform/release | `zv902` · `01.00.1600` | `zv300` · `01.00.0900` | TinkerGlass mod `0.3.3` · G3 only |
| Radio application | `48.00.00.84` | `48.00.07.47` | `RCBR/2.5` |
| Application size | 67,652 B | 87,512 B | 5,016 B |
| Flash range | `0x1000–0x11843` | `0x1000–0x165D7` | `0x1000–0x2397` |
| Initial SP | `0x20005678` | `0x20006000` | `0x20005678` |
| Reset handler (Thumb bit cleared) | `0x1214` | `0x3FE0` | `0x10C0` |

The G3 package came from `/blackbox/upgrade/part_a/` and the N3 package from
`/blackbox/upgrade/part_b/`. Both payloads matched DJI `md5_unsign`; this
establishes copy integrity only. Neither backup is a full flash readback and
neither was tested for restoration. The RC Bridge source revision
`ef86e1b6a3fd79ba6c5aaa76c25d2404e218f985` rebuilt with Android NDK r30 to a
binary identical to the bundled `assets/nrf_fw.bin`.

## What aligns

| Feature | Evidence from G3, N3 and RC Bridge |
|---|---|
| Application start | All write `0x1000` to vector-table offset register `0xE000ED08` |
| SPI master | `0x40004000`, mode 0, 8 Mbps; SCK P0.09, MOSI P0.06, MISO P0.05, CS P0.10 |
| Baseband UART | `0x40002000`, TX P0.12, RX P0.14, nominal 921,600 baud, no HW flow control |
| Reset convention | Path writes `0xB1` to `GPREGRET`; bootloader behavior unverified |
| Settings boundary | Stock builds reference fields at `0x23000`; RC Bridge linker ends app before `0x23000` |

## Where the binaries diverge

Subtract `0x1000` from a flash address to get the offset in the extracted
application. A G3 address cannot be translated to N3 with a fixed shift.

| Identical stock record | Bytes | G3 flash | N3 flash | Shift |
|---|---:|---:|---:|---:|
| SPI instance | 12 | `0xEC7C` | `0x13794` | `+0x4B18` |
| SPI defaults | 16 | `0xECA0` | `0x1373C` | `+0x4A9C` |
| UART configuration | 24 | `0xEC88` | `0x1374C` | `+0x4AC4` |

No complete 4 KiB page pairs matched; only 2 of 626 complete 108-byte block
pairs matched (both all-zero). Allow-listed relocation found 55 exact runs with
55 different shifts (longest 4,354 B), including strings/data; they are not 55
common functions. The stock interrupt tables use the same slots, but every
nonzero vector word differs. RC Bridge uses polling and routes external
interrupts to its fault handler.

## Open gates before any N3 attempt

1. **SPI count discrepancy:** all three request `0x407` (1,031) in one path;
   stock also has a shorter `0xFC` receive path. nRF52810 SPIM documents
   `0x3FF` (1,023) as maximum. Device names support nRF52810, but silicon ID and
   actual wire transfer length were not measured.
2. **Electrical setup:** stock sets drive bit `0x200` for SCK/MOSI; RC Bridge
   does not explicitly set it. Effective pin configuration is unmeasured.
3. **N3 recovery:** N3 upgrade config and XML disagree on `loader_needed`;
   bootloaders, settings contents and readback protection are unknown; the
   flasher has no readback command. Keep signed packages separate from raw
   images and establish recovery before considering a flash.
4. **N3 host integration:** TinkerGlass integration, Bluetooth/USB input,
   control framing, disconnect behavior and stock restoration remain untested
   on N3. Matching pin assignments does not establish them.

## Relation to other controller tracks

The FPV3 GFSK S13 frame and nRF52840 simulator are recorded separately in
[FPV3 GFSK RC link](../rc-gfsk-fpv3-sim.md). The live Neo 2/O4 path and current
offline track status are summarized in
[Neo 2 / ELRS / RC Bridge status](neo2-elrs-rc-bridge-status.md).

**Firmware-internal follow-up:** [GFSK `1403` nRF52810 RE](../sdr/gfsk-1403-nrf52810-re.md)
extends this comparison from the N3 `1403` application itself and corrects the
older `radio-control-and-telemetry.md` §5 note: `1403` is the goggles'
controller/RC GFSK link modem (polls, encrypted S13, pairing), and the `KEY:`
log string is referenced (logging only key/IV prefixes, not a cleartext key).
The N3 fw1100/1300/1500 `1403` app is bit-identical (87,512 B). N3 port and
recovery still remain untested hardware gates.

All work here remains **STATIC/HYPOTHESIS** until owner-gated bench
verification; no flash or RF action is authorized by this page.
