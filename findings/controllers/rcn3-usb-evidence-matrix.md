# RC-N3 / RC151 USB-DUML protocol deep dive — offline validator evidence matrix

**Date:** 2026-12-30 · **Status:** ⚠️ static + host-verified (offline fixtures; no hardware touched by this work)

Companion to `rc-n3-and-rc151` in the main checkout's `findings/controllers/`
(same name, 2026-12-25/26 probe sessions). This page documents the
offline parser/validator `tools/controllers/rcn3_usb_validate.py`, its byte
fixtures, and what each deliverable proves. All claims are REPLAY
(fixture/synthetic bytes) unless marked LIVE (bytes captured from the RC-N3
during the 2026-12-25/26 read-only probes).

## Deliverables

| File | What it encodes | Evidence |
|---|---|---|
| `tools/controllers/rcn3_usb_validate.py` | Offline validator: LogicLink wrapper walk (`55 cc 49 57 <u32le len>`), raw DUML v1 decode, crc8/crc16 checks, documented-route classification, CLI with `--json` | REPLAY |
| `tools/controllers/tests/fixtures/rcn3_usb/*.hex` | Six REPLAY frames: synthetic re-serializations of the documented LIVE field values (headers rebuilt, CRCs recomputed offline) — not captures | REPLAY |
| `tools/controllers/tests/test_rcn3_usb_validate.py` | Fixture decode, wrapper walk, malformed/truncated rejection, CLI end-to-end | REPLAY |

## Verified USB identities and states (LIVE, 2026-12-25/26 probes)

| Identity / state | Value | Evidence |
|---|---|---|
| USB VID:PID (both ports) | `2ca3:1020`, product `C5`, `bcdDevice 0x0404` | LIVE (lsusb -v) |
| Lower port composition | 6 interfaces; 2× CDC ACM ("ACM DATA") → `/dev/ttyACM0`, `/dev/ttyACM1`; 2× vendor `ff/43/01` | LIVE |
| Upper port composition | IF0 `ff/f0/00` "iAP Interface"; IF1 `ff/f0/01` "com.dji.logiclink" alt1 EP `0x02/0x82` | LIVE |
| DUML identities on the bus | `0x0e` → `rc151b rc ver.a`; `0x06` → `rc151`; `09/2c` f05 → `Sparrow` | LIVE |
| Powered OFF, lower port | no enumeration, no ttyACM | LIVE |
| cmd_type on reply pipe | `0x80` (not `0xC0`) for replies to host queries | LIVE |

## Covered by offline fixtures (REPLAY)

| Case | Fixture / test |
|---|---|
| Ping `00/00` request, host `0x02` → `0x0e` | `lower-ping-00-00.hex` (inline literal) |
| Reply `0x0e → 0x02`, cmd_type `0x80`, payload `00` | `lower-ping-reply.hex` |
| 30 B get-version reply payload (`rc151b rc ver.a` + tail) | `lower-getversion-reply.hex` |
| `09/45` channel/NF reply (10 B) | `lower-0945-reply.hex` |
| `06/1e` battery push `0x06 → 0x0a` | `lower-061e-push.hex` |
| `09/2c` Sparrow identity reply | `lower-092c-sparrow.hex` |
| LogicLink wrapper walk: concatenated wrappers, bad magic, truncated inner | `LogicLinkWrapperTests` |
| Malformed: truncated frame, corrupted crc16, unreasonable length field | `MalformedFrameTests` |

## Unknown input polling (open questions — HYPOTHESIS)

- No stick/button/input stream was seen passively on either port; the
  `06/05` "RC Parameter" push (13 B, five LE u16 channels at 1024) appears
  only when DJI Fly is attached, suggesting an app-handshake gate.
- Whether unknown polls (`06/f5`, `06/40`, vendor IF0/IF1 handshakes) unlock
  an input surface is untested; no unknown command was sent. Any such probe
  needs its own risk assessment and explicit approval.
- No RC-N3 flash backup/rescue path is known; DUML writes remain unmeasured.

## Risks and limitations

- The validator is offline and stdlib-only; it never opens a device. It
  validates bytes, it does not fingerprint new firmware builds.
- Fixture CRCs were cross-checked against the codec's own encoder and the
  published `grom-labs/toolya` vector `550e04662a1b112740076401349d`; they
  are synthetic re-serializations of documented field values, not captures.
- Payload field semantics for `09/2c`, `06/1e` and the 30 B version string
  tail (`29 04 …`) are unmapped; only ASCII identity substrings are asserted.
