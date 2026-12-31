# Motion 3 (RC221) link peculiarities — offline validator and state machine

**Date:** 2026-12-30 · **Status:** ⚠️ STATIC + REPLAY (offline). No device was
touched; every input to the validator is synthetic. Live facts cited below were
recorded earlier on N3 `e3t_zv300` build `38448` + Motion 3 + Neo 2 (see the
source list in §6). This page focuses on **Motion 3 vs Neo 2/RC3 peculiarities**;
it is not a redo of the Neo 2 spoof FSM.

Deliverable tool: [`tools/controllers/motion3_link/`](../../tools/controllers/motion3_link/README.md)
(offline log/frame validator + explicit state machine, 40 host tests including
cross-implementation checks against the repo's validated DUML codec, synthetic
fixtures).

## 1. Documented Motion 3 facts and their evidence labels

| Fact | Value | Label | Source |
|---|---|---|---|
| Goggles-side identity reply | `NAVI rc221 20240812|110759` on `peer_host 0x0d01`, `msg_id 0xff`, matched by `strstr` in `getFpvRCInfoSync` | **OBSERVED** (live log string; table static) | `neo2-rc3-spoof.md` §3 (local main), `neo2-rc-spoof-live.md` §2 (fix/neo2-rc-failsafe worktree) |
| Product-code → enum table | `rcjs170`→1, `rcss170`→2, `rcs231`→3, `rm220`→4, **`rc221`→5**, `rc171`→6 | **OBSERVED** (static table) | `neo2-rc3-spoof.md` §3 |
| Motion 3 enum | `RC_TYPE_RC221` = **type 5**; live log `updateRCInfo: rc type change from 0 to 5`; before that `rc_ctrl->rc_type invalid` | **OBSERVED** (live) | `neo2-rc-spoof-live.md` §2 |
| Stick mode | Motion 3 sends **stick mode 6** (`gfsk_stick_fwd, freq: 198Hz, ..., stick mode: 6`); FPV RC3 (`rc171`) uses **mode 3** (`out[9]=0x0c`) | **OBSERVED** (live vs static/expected) | `neo2-rc-spoof-live.md` §2, `neo2-rc3-spoof.md` §3 |
| Mode → helper selection | mode = `(u32@+9 >> 2) & 7`; only modes 3/4/6 handled: 6→`gfsk_special_stick_fwd_221`, 3→`..._171`, 4→`..._1695`; helper chosen **only** from the mode bits, never from peer type/model/sta | **OBSERVED** (static RE) | `n3-gfsk-motion3-re.md` §4/§5.4 (local main) |
| GFSK peer record | 40 B: `+0` sta, `+4` non-crypto hash (SN+`"_0"`, live `aaf79afe`), `+8` type **hardcoded 6** on create, `+0xa` "model" (init 4, **overwritten with sta** on link up), `+0xc` 24 B SN, `+0x24` flags `|=7`. Live dump `[7E7XM2J0031K3B, aaf79afe, 6, 1, 1]` ⇒ `model=1` is just `sta=1`, **not** an identity | **OBSERVED** (static + live) | `n3-gfsk-motion3-re.md` §5.2 |
| Stick rate | `stick_proc: %s, freq: %dHz, curr seq_id: %d, stick mode: %d`, live **~198 Hz** (one call per RM stick frame); global seq u16 incremented every call | **OBSERVED** (live + static) | `n3-gfsk-motion3-re.md` §4.1 |
| Mode-6 forwarding | `0x01/0x02` (13 B) to **both `0x1c06` and `0x1c00` on every call** (no rate limit); `len != 13` → `invalid msg_len: %d, should be: %d`; `0x06/0x05` (25 B) on record-bit edge (u16 @+0xb bits 8/13 → 0x80/0x40) | **OBSERVED** (static) | `n3-gfsk-motion3-re.md` §4.2 |
| Mode-3/4 forwarding | `0x01/0x02` to `0x1c00` only, **50 ms rate-limited**; `0x06/0x05` on C1/C2/record change | **OBSERVED** (static) | `n3-gfsk-motion3-re.md` §4.2 |
| Drop condition | `(w8 & 0x1c) == 0x1c && msg[0] & 1 && !(msg[12] & 2)` → `stick_proc: %s, drop` | **OBSERVED** (static) | `n3-gfsk-motion3-re.md` §4.1 |
| No auth on AP path | `gfsk_stick_fwd` checks **no** peer state / RC type / signature; only additive checksums at WL/RM layer; whether the air frame carries AES-CCM is **UNKNOWN** | **OBSERVED** (static) + **UNKNOWN** (air) | `n3-gfsk-motion3-re.md` §3.2/§4.2, `neo2-rc3-spoof.md` §6 |
| GFSK stick frequency/sequence | freq modes 1..15 from `gfsk_agent_cfg.json`; live **mode 14** = dual carrier **2407 MHz / 10 MHz + 2469 MHz / 8 MHz** (CE priority `[14,12,13]`); FCC SS3-TKMO324: 37 channels, 2 MHz spacing, 2402..2474 MHz, 1/2 Mbps GFSK | **OBSERVED** (cfg + live) / **EXTERNAL** (FCC) | `n3-gfsk-motion3-re.md` §6, `controller-gfsk-public-refs.md` §3.4 (local main), [FCC](https://fccid.io/SS3-TKMO324) |
| Link/signal percent | `RCSignalPercent: rcSignalPercent=90, rc2GlsSignalPercent=90, gls2UavSignalPercent=90, Flag1=1, Flag2=1`; `isGfskSupported 1, StandardRCConnected 0, isStandardRcOwnFlightAuth 0`; aircraft `uav_current_product_type=140`, battery 82 % | **OBSERVED** (live) | `neo2-rc-spoof-live.md` §2 |
| USB identity (contrast) | Motion 3 USB `2ca3:1021` (same PID as RC 2), DUML module `0x06` (`rc3221`), heartbeats `00/81`/`00/82`, stick set `06/F5`, `06/38`, `06/7B`, `06/B1`, `03/2B` | **OBSERVED** (probe) + **EXTERNAL** (public MIT repo) | `docs/guides/rc-and-motion-usb.md`, `controller-gfsk-public-refs.md` §3.2 |
| Type-5 consumer behaviour | `rc221` (type 5) maps to UI class `RcRc221RC`: counter-gated periodic channel push + `RCProductTypeManager::handleRadioPacket`; channel scaling for type 4/5 differs (`ch_a`/`ch_e` = `(v-1)*100/254`, others `(v-364)*100/1320`) | **OBSERVED** (static decomp, untracked local evidence) | `analysis/subagents/neo2-rc-spoof/w1-rc-ingress.md` §3.2/§4 (see §6) |
| Mode-6 special axis | in the 13-byte payload, mode 6 uses bits 55–62 of the channel word as an 8-bit special axis | **OBSERVED** (static decomp, untracked local evidence) | `analysis/subagents/neo2-rc-spoof/w2-relay.md` §3 (see §6) |

## 2. Motion 3 vs Neo 2 / RC3 peculiarities

1. **Two different "type 6"s.** The GFSK peer record's `type=6` is a hardcoded
   default and its "model" byte mirrors `sta`; the goggle identity enum's
   `rc171`=6 comes only from the `device_info` string match. Motion 3 is
   `rc221`=**5** there, while the agent picks the Motion 3 stick helper purely
   from **stick mode 6**. Do not map agent `type=6` to `rc171`.
2. **Mode 6 is forwarded differently from mode 3/4:** un-rate-limited, and
   duplicated to `0x1c06` (ARHome) in addition to `0x1c00` — the only mode with
   the extra copy. Mode 3 (RC3) is 50 ms rate-limited to `0x1c00` only.
3. **~198 Hz stick cadence** for Motion 3 (one RM `0x96` data_type-2 frame per
   call), vs the 50 ms (~20 Hz) cap on modes 3/4.
4. **Identity is non-cryptographic** (`strstr` on `device_info`); the peer
   hash is an identifier key, not a signature. Air-layer AEAD remains UNKNOWN.
5. **Frequency plan:** Motion 3 live on N3 used freq mode 14 (dual carrier
   2407/10 + 2469/8 MHz), matching the CE priority list; the FCC grant gives
   the 37-channel 2 MHz grid but no hopping sequence (UNKNOWN).
6. **Neo 2 context:** with Motion 3 linked, N3 logged the Neo 2 aircraft
   (`UAV-common_UAV-WA020-...`, product type 140) and `RCSignalPercent=90`
   across `rc`/`rc2Gls`/`gls2Uav` with both flags set — the Motion 3 link is the
   RC leg of that chain; Neo 2 USB data mode separately suppresses the O4 RF
   link (see `neo2-rc-spoof-live.md` §4).

## 3. Offline validator and explicit state machine

`tools/controllers/motion3_link/` (see its
[README](../../tools/controllers/motion3_link/README.md)):

- `frames.py` — parsers for WL `0x69`, RM `0x96`, v1/DUML `0x55`, the 13-byte
  `0x01/0x02` stick payload and the 25-byte `0x06/0x05` push, plus a streaming
  validator with verdicts `VALID_*`, `INVALID_LENGTH`, `INVALID_CHECKSUM`,
  `UNSUPPORTED_TYPE`, `STICK_LEN_MISMATCH`, `OUT_OF_ORDER` (seq regression),
  `TRUNCATED` (stream ends mid-frame), `RESYNC`. Every field is labelled
  observed/inferred/unknown; undocumented items (WL byte-2 meaning, RM byte-6
  on RX, stick bytes 10..12 semantics) are never guessed. The v1 frame is the
  repo-validated **DUML v1** layout: version nibble 0x04 in byte2, CRC8 over
  bytes 0..2 (seed 0x77, reflected poly 0x8C), CRC16 LE over the rest (seed
  0x3692, reflected poly 0x8408) per [`duml-and-duss.md`](duml-and-duss.md) and
  [`tools/duml/duml/frame.py`](../../tools/duml/duml/frame.py); the tests assert
  byte-exact equality with that codec (vector `55 0d 04 33 0d 01 05 00 00 00 ff
  aa c7`), so no self-round-trip. Short frames (WL payload < 3 B, v1 total < 13,
  RM type-1 short bodies) are classified without throwing (fuzzed totals 0..16).
- `logparse.py` — classifiers for the documented log lines (stick freq/seq/mode,
  peer dump, `NAVI` identity, `updateRCInfo`, `RCSignalPercent`, pair status/ack,
  area/freq-mode, checksum/type/len/drop errors).
- `fsm.py` — explicit session FSM:
  `NO_PEER → PEER_RECORDED(sta=3,type=6,model=4) → LINKED(sta 1/2, model mirrors sta)
  → IDENTIFIED(rc221→type 5) → LINK_LOST → NO_PEER`, with stick sub-states
  `IDLE/MODE3/MODE4/MODE6/MODE_OTHER` and pairing sub-states
  `PAIR_IDLE/PAIR_STARTING/PAIR_CANCELLING`. Invalid/truncated/out-of-order
  frames are counted and flagged but never change link state, matching the
  agent's drop-and-log behaviour. Identity events (`NAVI`/`device_info`/
  `updateRCInfo`) arriving while the link is down are invalid transitions:
  counted as out-of-order and change **nothing** (`getFpvRCInfoSync` only runs
  while link status is true). `IDENTIFIED` is sticky while the link stays up —
  routine `rc-sta[1]`/peer-dump notifications do not regress it to `LINKED`;
  identity (`rc_type`/`rc_code`) is cleared on `LINK_LOST`/`NO_PEER` and on a
  fresh peer record. The `NAVI` parser implements `strstr` semantics (ordered
  substring scan over the whole reply, not just the first token).
- `validate.py` — CLI for log and hex input; `fixtures/` holds **synthetic**
  (REPLAY) log lines and byte frames derived from the documents above.

```sh
python3 tools/controllers/motion3_link/validate.py --format log tools/controllers/motion3_link/fixtures/motion3_session.log
python3 tools/controllers/motion3_link/validate.py --format hex tools/controllers/motion3_link/fixtures/motion3_frames.hex
python3 -m unittest discover -s tools/controllers/motion3_link/tests   # 40 tests, OK
```

## 4. Gaps and reconciliations found while encoding the documents

- **v1 CRC reconciliation (fixed):** the local-main Motion RE doc names
  `duss_util_crc8_append`/`crc16_append` with seeds 0x77/0x3692; the repo's
  live-validated DUML v1 codec ([`duml-and-duss.md`](duml-and-duss.md),
  [`tools/duml/duml/frame.py`](../../tools/duml/duml/frame.py)) pins the
  algorithms: reflected poly **0x8C** and **0x8408**. The validator now defaults
  to those; an earlier draft's MSB 0x07/0x1021 assumption produced frames
  (`55 0d 04 60 ... 1c 33`) that the repo codec rejects with `header crc8
  mismatch: got 0x60, want 0x33` — that assumption is disproven and kept only
  as a labeled `reflected=False` experiment. Cross-implementation tests assert
  byte-exact equality with `tools/duml` in both directions.
- The WL pair-request note "header byte1 `0x44` for a 4-byte payload" contradicts
  the same document's parse rule `total_len = payload + 4` (= `0x48` for 4 B);
  under the rule, `0x44` is a valid **empty-payload** frame. The validator
  follows the parse rule and the test pins the discrepancy.
- Mode-4 helper `gfsk_special_stick_fwd_1695` has no identified product code;
  RM byte-6 meaning on RX frames; WL byte-2 (`0x56`) nibble semantics — all
  UNKNOWN.

## 5. Remaining hardware gates (not done here — offline only)

Live RC3 (`rc171`) capture on the same N3 to confirm mode-3 C1/C2/record bit
positions; mode-4 stick capture; the `wlm_product_type_table[6]` provider
library; air-layer AEAD/pairing-key questions; SPI read-only capture of
`/dev/slave_nrf52810_rx`; Neo 2 USB-vs-O4 priority confirmation; any bench
injection test (props off) — all require hardware sessions and are out of scope
for this offline page.

## 6. Sources

**Untracked local evidence (user checkout, read-only; not in git, hence not
linkable — cited with absolute paths):** `/home/lenny/Projekt/OpenDJI/analysis/subagents/neo2-rc-spoof/`
contains `live-linked-motion3-neo2-n3.md` (the live N3 fw 1300/build 38448
Motion 3 + Neo 2 baseline: `NAVI rc221 20240812|110759` → `RC_TYPE_RC221` →
`updateRCInfo 0→5`, `stick mode: 6` @ 198 Hz, peer dump
`[7E7XM2J0031K3B, aaf79afe, 6, 1, 1]`, `RCSignalPercent=90` across
rc/rc2Gls/gls2Uav, `uav_current_product_type=140`), plus `w1-rc-ingress.md`,
`w2-relay.md`, `w4-rc3-link.md` (static decomp cross-checks: strstr table
order, type-5 `RcRc221RC` behaviour, mode-6 `0x1c06` copy and special-axis
bits, 50 ms rate limit for modes 3/4, freq-mode table incl. mode 14
2403–2411 + 2466–2472). All central rc221/type-5/mode-6/~198 Hz claims above
were cross-checked against these files.

**Committed refs on other branches/worktrees (read via `git show`, quoted as
text because they are absent from this branch's tree):**
`findings/protocol/n3-gfsk-motion3-re.md`, `findings/protocol/neo2-rc3-spoof.md`,
`findings/protocol/controller-gfsk-public-refs.md` (local `main`);
`findings/controllers/rc-n3-and-rc151.md`
(`backup/research-n3-firmware-premigration`);
`findings/controllers/neo2-rc-spoof-live.md` and `docs/neo2-rc-spoof-workplan.md`
(`fix/neo2-rc-failsafe` worktree).

**On this branch (linked):** [Controller USB notes](../../docs/guides/rc-and-motion-usb.md),
[FPV3 GFSK RC link sim](../rc-gfsk-fpv3-sim.md),
[DUML/DUSS](duml-and-duss.md),
[DUML codec](../../tools/duml/duml/frame.py).

**EXTERNAL:** FCC ID [SS3-TKMO324](https://fccid.io/SS3-TKMO324) (public
regulatory record).
