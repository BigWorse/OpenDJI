# Motion 3 (RC221) link — offline log/frame validator and state machine

Read-only, host-side validator for the documented DJI Motion 3 (RC221) ↔
N3/G3 GFSK controller link. It parses **synthetic or recorded** input only:
no device access, no RF, no writes. Companion to the finding
[`findings/protocol/motion3-link-fsm.md`](../../../findings/protocol/motion3-link-fsm.md).

## What it validates

Three documented frame layers plus the two DUSS payloads
(`tools/controllers/motion3_link/frames.py`):

| Layer | SOF | Key documented facts |
|---|---|---|
| WL local frame (AP ↔ nRF52810 modem, SPI) | `0x69` | `+1` bits[5:0] = total_len = payload+4 (max 63), rejects < 4; `+2` = `0x56` (parser ignores); `+3` = additive checksum of payload; `payload[0]&0x1f` = data_type |
| RM remote frame (modem ↔ AP) | `0x96` | `+1` u16 total_len valid 7..0x407; `+3` u16 additive checksum over `+5..end`; `+5` data_type (1 = event/v1, 2 = stick); `+7` body |
| v1 / DUSS MB (DUML v1) frame (inside RM type 1) | `0x55` | `+1` u16 low 10 bits = total (min 13, < 0x401), byte2 bits 2..7 = version nibble (V1 = 0x04); `+3` CRC8 over bytes 0..2, seed 0x77, **reflected poly 0x8C**; `+4/+5` sender/receiver; `+6` u16 seq; `+8/+9/+10` cmd_type/set/id; payload_len = total−13 ≤ 0x72; trailing CRC16 LE, seed 0x3692, **reflected poly 0x8408** — the repo-validated DUML v1 algorithms ([`tools/duml/duml/frame.py`](../../duml/duml/frame.py), [DUML/DUSS doc](../../../findings/protocol/duml-and-duss.md)), cross-checked byte-exact in the tests |
| DUSS `0x01/0x02` stick payload (RM type-2 body) | — | 13 B; `[0]` flags; `[1..8]` five 11-bit LE channels at bit offsets 0/11/22/33/44 (neutral 1024, scale 364..1684); `[9]` bits 2..4 = stick mode (mode = `(u32@+9 >> 2) & 7`); drop if `(w8&0x1c)==0x1c && msg[0]&1 && !(msg[12]&2)` |
| DUSS `0x06/0x05` parameter push | — | 25 B; four u16 `0x0400` at +0..7, u32 `0x400` at +8..11, flag byte at +12 (0x00/0x40/0x80), rest zero |

Every decoded field carries an evidence label **observed / inferred / unknown**;
undocumented items (WL byte-2 meaning, RM byte-6 meaning on RX, stick bytes
10..12 button semantics) are labelled and never guessed. Short frames
(WL payload < 3 B, v1 total < 13, RM type-1 short bodies) are classified as
invalid-length/truncated without throwing — fuzz-tested for totals 0..16.

## Verdict classes

`VALID_WL`, `VALID_RM`, `VALID_V1`, `VALID_STICK`, `INVALID_LENGTH`,
`INVALID_CHECKSUM`, `UNSUPPORTED_TYPE`, `STICK_LEN_MISMATCH`, `OUT_OF_ORDER`
(v1 seq / stick seq_id regression behind the wrap-aware maximum), `TRUNCATED`
(stream ends mid-frame; `flush()` reports it, split feeds resume), `RESYNC`
(garbage before a SOF).

## State machine

`fsm.py` implements the explicit session FSM:

```
link:  NO_PEER -> PEER_RECORDED (sta=3, type=6 hardcoded, model=4)
       -> LINKED (sta 1/2; dump model byte mirrors sta)
       -> IDENTIFIED (device_info strstr: rc221 -> RC_TYPE_RC221 type 5;
          rc171 -> type 6; only while link is up)
       -> LINK_LOST (sta 0) -> NO_PEER
stick: IDLE -> MODE6 (Motion 3: 0x01/0x02 to 0x1c06 AND 0x1c00 every frame,
       not rate-limited) | MODE3/MODE4 (50 ms rate-limited to 0x1c00 only)
       | MODE_OTHER (periodic log only)
pair:  PAIR_IDLE -> PAIR_STARTING (op 1/5/6/7, WL 04 00 00 01) | PAIR_CANCELLING
       (op 2, 04 00 00 02) -> PAIR_IDLE on data_type-4 ack
```

Invalid/truncated/out-of-order frames never change link state; they are counted
and flagged, matching the agent's drop-and-log behaviour. Identity events
arriving while the link is down are invalid transitions: counted as
out-of-order, changing nothing (no link state, no rc_type). `IDENTIFIED` is
sticky while the link stays up (routine `rc-sta[1]`/peer dumps do not regress
it); identity is cleared on link loss / new peer record.

## Usage

```sh
python3 tools/controllers/motion3_link/validate.py --format log  tools/controllers/motion3_link/fixtures/motion3_session.log
python3 tools/controllers/motion3_link/validate.py --format hex  tools/controllers/motion3_link/fixtures/motion3_frames.hex
python3 tools/controllers/motion3_link/validate.py --no-crc --strict FILE...   # exit 1 on any invalid/truncated/out-of-order
python3 -m unittest discover -s tools/controllers/motion3_link/tests -v        # 40 tests
```

## Fixtures

`fixtures/motion3_session.log` and `fixtures/motion3_frames.hex` are
**synthetic (REPLAY)**: derived from the format strings and layouts quoted in
the source documents, not captured from a device. v1 frames use the
repo-validated DUML v1 CRCs and include a byte-exact cross-implementation
vector (`55 0d 04 33 0d 01 05 00 00 00 ff aa c7`, accepted by
`tools/duml/duml/frame.py` and the Android strict validator); the test suite
asserts equality with that codec rather than round-tripping only itself.
