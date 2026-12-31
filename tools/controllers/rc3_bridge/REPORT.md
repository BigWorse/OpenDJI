# RC3 13-byte bridge — offline reference implementation and report

**Status:** offline/static only. No hardware, USB, ADB, SPI, RF, `/dev` node or
device write was used in this work. All test vectors are synthetic.

**Scope:** decode FPV Remote Controller 3 (`rc171`) 13-byte stick packets into
an 11-byte HID gamepad report, model watchdog/neutral behavior, compare the
RC-N3 / FPV RC3 / Motion 3 paths, and sketch (without deploying) the rooted
goggles `LD_PRELOAD` + FunctionFS bridge.

Evidence labels follow the roadmap: **LIVE** (observed on our units),
**STATIC** (local binary/config RE), **PUBLIC/EXTERNAL** (public captures or
projects), **HYPOTHESIS** (not yet bench-proven).

## 1. What was built

| File | Purpose |
|---|---|
| `rc3_protocol.py` | Decodes/classifies 13-byte stick payloads (`0x01/0x02` DUSS body), 20-byte RM `0x96 0x14` frames, and 25-byte DUSS `0x06/0x05` payloads; preserves raw bytes and flags unknown fields. Strict default gates on flags/mode/range. |
| `hid_map.py` | Maps decoded channels + tail bytes to an 11-byte HID report; transmitter `tx_mode` 1–4, configurable calibration/tail layout, heartbeat dial; rejects non-mode-3 (Motion 3) input. |
| `simulator.py` | Deterministic virtual gamepad simulator with fail-safe neutral on watchdog timeout; re-validates every stick input, ignores non-stick/unknown/bad-checksum/malformed records without refreshing the watchdog, and validates monotonic timestamps. |
| `compat_matrix.py` | Structured RC-N3 vs FPV RC3 vs Motion 3 matrix and payload-length ambiguity table. |
| `__main__.py` | Offline CLI (`decode-rm`, `decode-stick`, `decode-duss25`, `matrix`, `simulate`). |
| `tests/test_rc3_bridge.py` | 32 synthetic + fixed golden-vector unit tests (protocol/gating, HID, simulator, compatibility, CLI). |
| `tests/test-output.txt` | Saved offline test run output (32 passed). |
| `DESIGN_FUNCTIONFS_LDPRELOAD.md` | Design sketch only; no device-opening code. Includes external supervisor/UDC failsafe and authenticated filesystem socket. |

Quick offline check:

```sh
python3 -m unittest discover -s tools/controllers/rc3_bridge/tests -v
```

## 2. Verified layout vs conflict/hypothesis

### 2.1 13-byte stick payload (DUSS `0x01/0x02` body)

| Field | Decoding | Evidence |
|---|---|---|
| raw bytes | Always preserved in `Rc3StickPayload.raw` and report `raw_payload`. | implementation guarantee |
| byte 0 | flags/validity; bit 0 checked by agent drop/gate paths. Public stick capture has `00`; public other0 has `01`. | STATIC + PUBLIC |
| bytes 1..7 | five 11-bit LE packed channels at bit offsets 0, 11, 22, 33, 44. | STATIC bit offsets; PUBLIC role capture |
| channel roles | ch0 right X / roll, ch1 right Y / pitch, ch2 left Y / throttle, ch3 left X / yaw, ch4 wheel. | PUBLIC (hambats roles + Riebart 5th wheel) |
| byte 8 | `00` in observed stick records. | PUBLIC |
| byte 9 | stick mode = `(byte9 >> 2) & 7`. `0x0c` → mode 3 (`rc171`/RC3), `0x18` → mode 6 (`rc221`/Motion 3), `0x10` → mode 4 (unresolved product helper `1695`). | STATIC |
| bytes 10..12 | state/switch/button tail. Public sources disagree on byte 10 vs 11 indexing; all raw bytes are exposed, and both tail interpretations are selectable in `HidMapper`. | PUBLIC conflict / HYPOTHESIS |

**Checksum reconciliation (important):** Riebart's public log states that
`frame[4]` is outside the checksum and calls it unknown. Local STATIC RE says
the RM frame checksum is a little-endian **u16** at `+3..+4` equal to
`sum(frame[5..20]) & 0xffff`. Arithmetic on the public frames shows `frame[4]`
is exactly the checksum high byte (it varies 0..5 as the byte sum crosses 256),
so the STATIC u16 rule is used here. `decode_rm_frame` verifies both bytes.

**Public conflicts exposed by the tests:**

* Channel scale: hambats capture says 192..1792, centre ~992; local findings
  (`neo2-rc3-spoof.md`, `n3-gfsk-motion3-re.md`) and the Riebart capture say
  364..1684, centre 1024. The decoder keeps raw channel values untouched; HID
  calibration is configurable (`CAL_HAMBATS`, `CAL_CAPTURE`). The **safe
  default** for classification, simulator and HID mapper is the locally
  documented 364..1684 (`NOMINAL_RANGE`); 192..1792 is available only as an
  explicit diagnostic/HID calibration opt-in (`PUBLIC_HAMBATS_RANGE`). A
  public-only 344..1704 margin was not traceable to local findings and has been
  removed from the implementation.
* Tail layout/byte 9: hambats documents payload indices 7..9 as `40 00 12`
  (payload index 9 = `0x12` conflicts with STATIC mode byte `0x0c`) with
  payload index 10 switches, index 11 `00`, index 12 buttons. Riebart's RM
  capture shows payload index 9 `0x0c` (protocol mode 3), index 10 `00` in
  stick records, index 11 switch/state values (`00/04/08/0c`) and index 12
  buttons/switch values. It is possible `12` in the hambats document means
  decimal 12 (`0x0c`), but the index 10/11 switch position still differs. Both
  are marked unresolved; decoder preserves all three tail bytes and exposes
  `switches_hambats` and `state_byte_raw`.

### 2.2 RM `0x96 0x14` frame (20 bytes)

STATIC + PUBLIC: `96 14 00 <chk_lo> <chk_hi> 02 <seq> <13-byte body>`.
`decode_rm_frame` rejects wrong length/SOF/total_len, flags bad checksum,
classifies `stick`, `other0`, `unknown` or `bad_checksum`, and retains raw bytes.
`other0` is matched ONLY on actual payload data bytes (`payload[0]=0x01`,
`payload[9]=0x1c`, `payload[10]=0xee`), never on `frame[4]` (which is the
checksum high byte; verified with the same payload at `seq=0xff`, where
`frame[4]=0x03`). Non-stick records never become channel data in the
simulator. `extract_rm_frame` tries offset 0, 0x20, then a SOF scan, covering
both public capture offsets.

### 2.3 Strict gating for HID/watchdog input

`classify_stick_payload()` rejects (`record_type="unknown"` or `"other0"`) and
does not update HID state or watchdog when:

* payload flags bit 0 is set;
* protocol mode bits (payload byte 9 bits 2..4) are not in the allowed set
  (default: only mode 3 / `rc171`); mode 6 (Motion 3) and mode 4 are rejected
  by default and mode 6 is also rejected by `HidMapper.map_stick`;
* any channel is outside `valid_range` (default 364..1684);
* the PUBLIC other0 payload signature matches; or
* the RM frame has bad checksum / `data_type != 2` / malformed framing.

`VirtualGamepad` re-validates every input path (`feed_rm_frame`,
`feed_stick_bytes`, `feed_stick_payload`) and `HidMapper.map_stick` re-runs
strict payload classification, so decoded object shortcuts cannot bypass
gating. `feed_rm_frame_safe` / `feed_stick_bytes_safe` convert malformed
frames into counters without touching state; the strict methods raise
`FrameError` and leave state unchanged. `protocol_mode_bits` (payload mode
3/4/6) is deliberately named separately from transmitter `tx_mode` (HID layout
1–4). Timestamps must be monotonic non-decreasing; `start()` resets stats and
state. A malformed/unknown record holds the last good state only until the
watchdog timeout, never as a newly accepted target.

### 2.4 DUSS `0x06/0x05` 25-byte payload

Decoded as five LE `u16` channels at bytes 0..9 (neutral `0x0400`), byte 12
state flags (record/C1/C2/mode bits are HYPOTHESIS from `neo2-rc3-spoof.md`),
bytes 10..11 and 13..24 preserved and flagged when non-zero. Local STATIC RE
shows the agent's mode 3/4/6 builders emit a fixed neutral payload; non-neutral
channel values are therefore flagged as unverified. The 25-byte length is
ambiguous with the LIVE RC-N3 `06/01` payload; transport/context must
disambiguate.

## 3. HID mapping and simulator

* 11-byte report matches the public hambats layout: X/Y/Z/Rz as `u16 LE`
  (0..1600), byte 8 buttons 1–8 (`payload[12]`), byte 9 buttons 9–16 (tail
  layout configurable), byte 10 Dial heartbeat flipping 0 ↔ 255 every 8 fresh
  packets.
* Transmitter `tx_mode` 2 mapping is PUBLIC-verified: left X = ch3 (yaw), left
  Y = ch2 (throttle, inverted), right X = ch0 (roll), right Y = ch1 (pitch,
  inverted). `tx_mode` 1/3/4 follow the standard 4-mode assignment grid and are
  HYPOTHESIS for this controller until a bench correlation. Protocol mode 6
  (Motion 3) is rejected by this RC3 mapper.
* Default calibration follows the locally documented strict range
  (`CAL_CAPTURE`: 364/1024/1684); `CAL_HAMBATS` (192/992/1792) is opt-in.
* Neutral report: sticks centred, throttle channel at minimum → left Y = 1600
  (HID bottom), other axes = 800 for both default profiles, buttons/dial 0.
* Watchdog: `VirtualGamepad.tick(now)` emits one neutral report when no fresh
  accepted stick record arrived within `watchdog_timeout_s` (default 0.25 s, a
  design choice, not a captured RC3 value). Non-stick/unknown/bad-checksum/
  malformed records do not refresh the watchdog and do not zero last good
  values; this tolerates the ~1 Hz `other0` record inside a ~196 Hz stick
  stream. The watchdog runs only while the daemon lives; crash/exit neutral
  requires the external supervisor/UDC failsafe described in the design doc.
* Raw payload is attached to every mapped report for diagnostics.

## 4. Compatibility matrix (RC-N3 vs FPV RC3 vs Motion 3)

| Item | RC-N3 | FPV Remote Controller 3 (`rc171`) | RC Motion 3 (`rc221`) |
|---|---|---|---|
| Identity | `RC151B`; LIVE `rc151b rc ver.a` from `0x0e`, `rc151` from `0x06` | `rc171` in goggles DUSS `00/ff` table (STATIC); no public `RC171` code found | `RC221` / module `rc3221` |
| USB host | Bottom `2ca3:1020` C5, `ff/43/01` + 2 CDC-ACM; top iAP/LogicLink | No direct USB-HID/CDC joystick path found; rooted goggles becomes USB-HID | `2ca3:1021`, IF0 `ff/43/01` bulk EP01/81 |
| Link | DUML v1 on CDC 115200, target `0x06`/`0x0e` (Sparrow2) | Goggles nRF52810/`1403`/`dji_gfsk_agent`; SPI RM `0x96 0x14` | USB DUML target `0x06`; GFSK to goggles through same agent |
| Stick data | `06/01` / `06/27` payloads; LIVE 25 B / 45 B vs public 38 B / 58 B; LIVE `06/1e` 6 B vs public 19 B | 13-byte `0x01/0x02` body (20-byte RM frame); 25-byte DUSS `06/05` on change | USB `06/F5` 7 B (status+3×u16), `06/38`, `06/7B`, `06/B1`+`03/2B`; GFSK 13 B mode 6 |
| Protocol mode bits | none in USB DUML | mode 3 → payload byte 9 `0x0c` | mode 6 → payload byte 9 `0x18` |
| Channel encoding | public: five `u16 LE` offsets 13/16/19/22/25; LIVE 25 B offset map unverified | five 11-bit packed; scale conflict 192..1792 vs 364..1684 | USB u16; GFSK same 5×11-bit packing |
| Bridge use | PC/mobile USB-HID simulator via DUML polling; **not** a GFSK 13-byte source | Primary target for rooted-goggles tap → HID | Same tap can see mode 6 frames but role/semantics differ |
| Evidence | LIVE + PUBLIC/STATIC | STATIC + PUBLIC; not deployed here | LIVE/PUBLIC/STATIC |

### Why RC-N3 is not the same thing

1. **Different transport and envelope.** RC-N3 talks DUML v1 over USB CDC at
   115200 baud (`06/01`/`06/27`); RC3 is a 13-byte GFSK payload received by
   goggles `dji_gfsk_agent` and wrapped in RM `0x96 0x14`. A DUML payload is not
   a 13-byte stick body.
2. **Different channel encoding and lengths.** RC-N3 public `06/01` uses five
   `u16 LE` values in a 38-byte payload; our LIVE firmware returns the
   unverified 25-byte `00` + `8×00 00 04` shape. RC3 uses 11-bit packed
   channels plus a mode byte and switch/button tail.
3. **Different identity and radio path.** RC-N3 identifies as `rc151b`/`rc151`
   with a Sparrow2 target `0x0e`; RC3 identity is `rc171` on the goggles GFSK
   path. It is not proven that RC-N3 has the same GFSK PHY or can pair to
   goggles; the 1403 air-layer auth/pairing is unverified.
4. **No mode-bit translation on RC-N3.** RC-N3 has no known stick-mode bits
   2..4 field that `gfsk_stick_fwd` uses to choose mode 3 (`rc171`) versus
   mode 6 (`rc221`).

### What a rooted goggles bridge still requires

* Root on Goggles 3/N3 and an owner-gated service-domain tap into
  `dji_gfsk_agent` (LD_PRELOAD `memcmp` length-13 hook or non-consuming ptrace
  read tap; see design sketch) — no RC-N3 firmware modification.
* Decoder/classifier (this package) plus HID gadget export on the goggles;
  kernels reported without `f_hid` need FunctionFS, with descriptors/class
  requests handled by a userspace daemon.
* Watchdog/neutral behavior, heartbeat, and stock restore path.
* For RC-N3 specifically: pairing/GFSK PHY/AES-key/air-relay questions remain
  open; do not assume a 13-byte injection makes RC-N3 a radio RC3. Air-layer
  auth/pairing and whether sticks reach the aircraft directly or via goggles
  relay are still HYPOTHESIS/blocked (see `neo2-rc3-spoof.md`).

## 5. Safety boundaries used in this track

* Offline/static code, synthetic fixtures, fixed golden vectors, and unit tests
  only.
* No `/dev` opens, no USB/ADB/SPI/GPIO, no writes to goggles/RC/N3/G2/G3/O4, no
  RF transmission, no pairing/loader/calibration commands.
* No shared repository files changed; all new files are under
  `tools/controllers/rc3_bridge/`.
* No flight/bench deployment. The design sketch describes future work only.
* A daemon-local watchdog cannot guarantee neutral after process crash/exit;
  any future deployment needs an external supervisor/UDC disconnect failsafe
  and an authenticated filesystem socket as specified in the design doc.

## 6. Next bench test (owner-gated only, none run here)

**Preconditions:** explicit owner approval, root on the test goggles, aircraft
powered off/disconnected (props off, motor/battery removed where practical),
bounded session, stock restore/backup, no pairing/RF/loader commands.

1. **Passive capture on the goggles** using an existing documented method from
   `findings/protocol/n3-gfsk-motion3-re.md` §7 / `docs/guides/rc-and-motion-usb.md`
   (bounded non-persistent debug properties `dbg.gfsk_msg_rc_gls`,
   `dbg.gfsk_msg_gls_rc`, `dbg.gfsk_dump_all_hb`, restored to `0` afterwards),
   or a read-only tap of `dji_gfsk_agent` with a real RC3. Do not invent new
   DUML commands and do not send pairing `06/2f`/WL `0x69` or loader commands.
2. **Verify the three open public questions** with one control at a time:
   channel raw range/centre (192..1792 vs 364..1684), byte 9 mode (`0x0c` for
   RC3 mode 3), and tail bytes 10/11/12 (switch/button correlation). Confirm
   the RM checksum high byte relationship.
3. **Feed recorded frames into the offline simulator** first (no device I/O),
   then—only if approved—run the FunctionFS HID gadget on a bench host with
   neutral-on-timeout verified before connecting anything that could act on
   inputs. Stop on any mismatch, unexpected device state, or missing neutral.
4. **Motion 3 cross-check:** same bounded capture with Motion 3 to confirm mode
   6 (`0x18`) routes to the `rc221` path and keep its HID mapping separate.
5. **Do not** test RC-N3 pairing to goggles, RF transmit, air-unit spoofing, or
   loader/OTA in this phase; those remain separate owner/RF gates.

## 7. Public references read (facts only; no code/fixtures copied)

* `https://github.com/hambats/dji-fpv-remote3-gamepad` (`docs/PROTOCOL.md`) —
  13-byte layout, channel roles, report shape, FunctionFS approach; license per
  repo.
* `https://github.com/Riebart/dji-fpv-rc-3` (`RESEARCH_LOG.md`) — RM `0x96 0x14`
  capture geometry, checksum observation, other0 record, channel bit offsets.
* Local findings: `findings/protocol/neo2-rc3-spoof.md`,
  `findings/protocol/n3-gfsk-motion3-re.md`,
  `findings/protocol/controller-gfsk-public-refs.md`,
  `spoof-roadmap.md`, `docs/guides/rc-and-motion-usb.md`.
