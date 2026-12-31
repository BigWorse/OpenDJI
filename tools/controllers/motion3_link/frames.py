"""Frame parsers and a streaming frame validator for the documented DJI GFSK
link layers that carry a Motion 3 (RC221) controller to N3/G3 goggles.

Layers (do not conflate; see findings/protocol/n3-gfsk-motion3-re.md on the
local main branch, section 3):

- WL local frame, SOF 0x69, AP <-> nRF52810 GFSK modem over SPI.
- RM remote frame, SOF 0x96, modem <-> AP events/sticks. data_type 1 = event
  (body starts with a v1 0x55 frame), data_type 2 = stick (13-byte body).
- v1 / DUSS MB frame, SOF 0x55 (carried inside RM data_type 1 bodies).
- DUSS 0x01/0x02 stick payload (13 B) and 0x06/0x05 parameter push (25 B),
  parsed from the RM stick body.

Evidence labels:
- OBSERVED  — stated verbatim in a cited repo document (address/format string).
- INFERRED  — derived from documented behaviour but not stated byte-exact.
- UNKNOWN   — not documented; the validator never guesses it.

The v1 CRC8/CRC16 are the repo-validated DUML v1 algorithms: reflected poly
0x8C with seed 0x77 over bytes[0:3], and reflected poly 0x8408 with seed 0x3692
over all preceding bytes, stored little-endian (see
findings/protocol/duml-and-duss.md and tools/duml/duml/frame.py, proven live on
N3 and byte-exact against an external test vector). The poly/reflection
parameters remain only for clearly labeled experiments; pass crc=False to skip
CRC verification entirely.
"""

from dataclasses import dataclass, field
from enum import Enum

SOF_WL = 0x69
SOF_RM = 0x96
SOF_V1 = 0x55

WL_MAX_TOTAL = 0x3F          # OBSERVED: byte1 bits[5:0], total_len = payload + 4, max 63
WL_MIN_TOTAL = 4             # OBSERVED: parser rejects len < 4
WL_MAX_PAYLOAD = 0x3C        # OBSERVED: encap logs "invalid wl_data_len" above 60 B
RM_MIN_TOTAL = 7             # OBSERVED: rm total_len valid range 7..0x407
RM_MAX_TOTAL = 0x407         # OBSERVED
V1_LEN_MASK = 0x3FF          # OBSERVED: u16 at +1 low 10 bits = total_len; bits 10..15 hold the version nibble (V1 = 0x04 -> 0x400)
V1_VERSION_V1 = 0x01         # OBSERVED (DUML): byte2 bits 2..7 = version nibble, V1 frames have 0x04 there
V1_MIN_TOTAL = 13            # OBSERVED: payload_len = total - 13 must be >= 0; header fields only exist at total >= 13
V1_MAX_TOTAL = 0x401         # OBSERVED: encap limit "< 0x401"
V1_MAX_PAYLOAD = 0x72        # OBSERVED: payload_len = total - 13 <= 0x72 (114)
V1_CRC8_SEED = 0x77          # OBSERVED seed; reflected poly 0x8C (validated DUML)
V1_CRC16_SEED = 0x3692       # OBSERVED seed; reflected poly 0x8408 (validated DUML)
V1_CRC8_POLY = 0x8C          # OBSERVED reflected (tools/duml/duml/frame.py, live-proven)
V1_CRC16_POLY = 0x8408       # OBSERVED reflected (tools/duml/duml/frame.py, live-proven)
STICK_BODY_LEN = 13          # OBSERVED: gfsk_stick_fwd expects a 13-byte RM body
PARAM_PUSH_LEN = 25          # OBSERVED: 0x06/0x05 payload is 25 bytes

CHANNEL_MIN, CHANNEL_NEUTRAL, CHANNEL_MAX = 364, 1024, 1684  # OBSERVED scale


class Evidence(Enum):
    OBSERVED = "observed"
    INFERRED = "inferred"
    UNKNOWN = "unknown"


class FrameKind(Enum):
    VALID_WL = "valid_wl"
    VALID_RM = "valid_rm"
    VALID_V1 = "valid_v1"
    VALID_STICK = "valid_stick"
    INVALID_LENGTH = "invalid_length"
    INVALID_CHECKSUM = "invalid_checksum"
    UNSUPPORTED_TYPE = "unsupported_data_type"
    STICK_LEN_MISMATCH = "stick_len_mismatch"
    OUT_OF_ORDER = "out_of_order"
    TRUNCATED = "truncated"
    RESYNC = "resync"


@dataclass
class FieldVal:
    value: object
    evidence: Evidence


@dataclass
class FrameEvent:
    kind: FrameKind
    raw: bytes
    offset: int = 0                 # offset in the stream where the frame started
    fields: dict = field(default_factory=dict)   # name -> FieldVal
    detail: str = ""

    def label(self, name):
        fv = self.fields.get(name)
        return fv.evidence if fv else None


@dataclass
class ParsedFrame:
    """Result of parsing one complete frame buffer (no streaming)."""
    ok: bool
    sof: int
    total_len: int
    fields: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)


def _fv(value, evidence):
    return FieldVal(value, evidence)


# ---------------------------------------------------------------- checksums

def crc8(data: bytes, seed: int = V1_CRC8_SEED, poly: int = V1_CRC8_POLY,
          reflected: bool = True) -> int:
    """DJI DUML header CRC-8: seed 0x77, reflected poly 0x8C (OBSERVED/validated).

    Pass reflected=False with another poly only for labeled experiments.
    """
    crc = seed & 0xFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if reflected:
                crc = (crc >> 1) ^ poly if crc & 1 else crc >> 1
            else:
                crc = ((crc << 1) ^ poly) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc & 0xFF


def crc16(data: bytes, seed: int = V1_CRC16_SEED, poly: int = V1_CRC16_POLY,
           reflected: bool = True) -> int:
    """DJI DUML frame CRC-16: seed 0x3692, reflected poly 0x8408 (OBSERVED/validated).

    Pass reflected=False with another poly only for labeled experiments.
    """
    crc = seed & 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            if reflected:
                crc = (crc >> 1) ^ poly if crc & 1 else crc >> 1
            else:
                crc = ((crc << 1) ^ poly) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc & 0xFFFF


# ------------------------------------------------------------- WL (0x69)

def parse_wl(buf: bytes, crc: bool = True) -> ParsedFrame:
    """Parse a WL local frame: SOF 0x69 | len/flags | byte2 | cksum | payload."""
    fields, errors = {}, []
    if len(buf) < 1 or buf[0] != SOF_WL:
        return ParsedFrame(False, buf[0] if buf else -1, len(buf), fields, ["not a WL SOF"])
    if len(buf) < 4:
        return ParsedFrame(False, SOF_WL, len(buf), fields, ["shorter than WL header"])
    total = buf[1] & 0x3F
    fields["total_len"] = _fv(total, Evidence.OBSERVED)
    fields["flag_bit6"] = _fv(bool(buf[1] & 0x40), Evidence.OBSERVED)
    fields["flag_bit7"] = _fv(bool(buf[1] & 0x80), Evidence.OBSERVED)
    fields["byte2"] = _fv(buf[2], Evidence.OBSERVED)          # encoder writes 0x56; parser ignores it
    fields["byte2_meaning"] = _fv(None, Evidence.UNKNOWN)
    fields["checksum"] = _fv(buf[3], Evidence.OBSERVED)
    if total < WL_MIN_TOTAL:
        errors.append(f"invalid wl total_len {total} < {WL_MIN_TOTAL}")
        return ParsedFrame(False, SOF_WL, total, fields, errors)
    if len(buf) < total:
        return ParsedFrame(False, SOF_WL, total, fields, ["truncated WL frame"])
    payload = buf[4:total]
    fields["payload"] = _fv(payload, Evidence.OBSERVED)
    calc = sum(payload) & 0xFF
    fields["calc_checksum"] = _fv(calc, Evidence.OBSERVED)
    if crc and calc != buf[3]:
        errors.append(f"invalid pkt checksum 0x{buf[3]:02x}, calc checksum 0x{calc:02x}")
        return ParsedFrame(False, SOF_WL, total, fields, errors)
    if len(payload) >= 1:
        fields["data_type"] = _fv(payload[0] & 0x1F, Evidence.OBSERVED)
    if len(payload) >= 2:
        fields["payload_b1_low3"] = _fv(payload[1] & 7, Evidence.OBSERVED)
        fields["payload_b1_high5"] = _fv(payload[1] >> 3, Evidence.OBSERVED)
    else:
        fields["payload_b1"] = _fv(None, Evidence.UNKNOWN)  # payload too short to hold byte 1
    if len(payload) >= 3:
        fields["payload_b2"] = _fv(payload[2], Evidence.OBSERVED)
    return ParsedFrame(True, SOF_WL, total, fields, errors)


# ------------------------------------------------------------- RM (0x96)

def parse_rm(buf: bytes, crc: bool = True) -> ParsedFrame:
    """Parse an RM remote frame: SOF 0x96 | u16 total | u16 cksum | type | extra | body."""
    fields, errors = {}, []
    if len(buf) < 1 or buf[0] != SOF_RM:
        return ParsedFrame(False, buf[0] if buf else -1, len(buf), fields, ["not an RM SOF"])
    if len(buf) < 5:
        return ParsedFrame(False, SOF_RM, len(buf), fields, ["shorter than RM header"])
    total = buf[1] | (buf[2] << 8)
    fields["total_len"] = _fv(total, Evidence.OBSERVED)
    fields["checksum"] = _fv(buf[3] | (buf[4] << 8), Evidence.OBSERVED)
    if not (RM_MIN_TOTAL <= total <= RM_MAX_TOTAL):
        errors.append(f"invalid rm total_len {total} outside {RM_MIN_TOTAL}..{RM_MAX_TOTAL:#x}")
        return ParsedFrame(False, SOF_RM, total, fields, errors)
    if len(buf) < total:
        return ParsedFrame(False, SOF_RM, total, fields, ["truncated RM frame"])
    fields["data_type"] = _fv(buf[5], Evidence.OBSERVED)
    # OBSERVED for outgoing event frames (incrementing seq byte); RX meaning UNKNOWN
    fields["byte6_seq_or_extra"] = _fv(buf[6], Evidence.INFERRED)
    body = buf[7:total]
    fields["body"] = _fv(body, Evidence.OBSERVED)
    calc = sum(buf[5:total]) & 0xFFFF
    fields["calc_checksum"] = _fv(calc, Evidence.OBSERVED)
    if crc and calc != (buf[3] | (buf[4] << 8)):
        errors.append("invalid pkt checksum (rm), data_type may be wrong")
        return ParsedFrame(False, SOF_RM, total, fields, errors)
    return ParsedFrame(True, SOF_RM, total, fields, errors)


# ------------------------------------------------------------- v1 (0x55)

def parse_v1(buf: bytes, crc: bool = True,
             crc8_poly: int = V1_CRC8_POLY, crc16_poly: int = V1_CRC16_POLY,
             reflected: bool = True) -> ParsedFrame:
    """Parse a v1/DUSS MB (DUML v1) frame: SOF 0x55 | len_lo | len_hi/ver | crc8 |
    src | dst | u16 seq | type | set | id | payload | crc16 LE.

    The documented minimum total is 13 (payload_len = total - 13 >= 0); shorter
    declarations are classified as invalid length WITHOUT touching header/CRC
    fields, so fuzzed totals 0..16 never raise.
    """
    fields, errors = {}, []
    if len(buf) < 1 or buf[0] != SOF_V1:
        return ParsedFrame(False, buf[0] if buf else -1, len(buf), fields, ["not a v1 SOF"])
    if len(buf) < 3:
        return ParsedFrame(False, SOF_V1, len(buf), fields, ["shorter than v1 length field"])
    raw_len = buf[1] | (buf[2] << 8)
    total = raw_len & V1_LEN_MASK
    version = (buf[2] >> 2) & 0x3F
    fields["len_field_raw"] = _fv(raw_len, Evidence.OBSERVED)
    fields["version_nibble"] = _fv(version, Evidence.OBSERVED)  # V1 = 1 (byte2 = 0x04|len_hi)
    fields["total_len"] = _fv(total, Evidence.OBSERVED)
    if total < V1_MIN_TOTAL or total >= V1_MAX_TOTAL:
        errors.append(f"invalid v1 total_len {total} (need {V1_MIN_TOTAL}..{V1_MAX_TOTAL - 1:#x})")
        return ParsedFrame(False, SOF_V1, total, fields, errors)
    if version != V1_VERSION_V1:
        errors.append(f"unsupported v1 version nibble {version}")
        return ParsedFrame(False, SOF_V1, total, fields, errors)
    if len(buf) < total:
        return ParsedFrame(False, SOF_V1, total, fields, ["truncated v1 frame"])
    fields["crc8"] = _fv(buf[3], Evidence.OBSERVED)
    fields["crc8_poly"] = _fv((crc8_poly, reflected), Evidence.OBSERVED)
    fields["crc8_coverage"] = _fv("bytes +0..+2", Evidence.OBSERVED)
    fields["sender"] = _fv(buf[4], Evidence.OBSERVED)
    fields["receiver"] = _fv(buf[5], Evidence.OBSERVED)
    fields["seq"] = _fv(buf[6] | (buf[7] << 8), Evidence.OBSERVED)
    fields["cmd_type"] = _fv(buf[8], Evidence.OBSERVED)
    fields["cmd_set"] = _fv(buf[9], Evidence.OBSERVED)
    fields["cmd_id"] = _fv(buf[10], Evidence.OBSERVED)
    payload = buf[11:total - 2]
    fields["payload"] = _fv(payload, Evidence.OBSERVED)
    fields["payload_len"] = _fv(len(payload), Evidence.OBSERVED)
    if len(payload) > V1_MAX_PAYLOAD:
        errors.append(f"v1 payload_len {len(payload)} > {V1_MAX_PAYLOAD:#x}")
    fields["crc16"] = _fv(buf[total - 2] | (buf[total - 1] << 8), Evidence.OBSERVED)
    fields["crc16_poly"] = _fv((crc16_poly, reflected), Evidence.OBSERVED)
    if crc:
        if crc8(buf[0:3], seed=V1_CRC8_SEED, poly=crc8_poly, reflected=reflected) != buf[3]:
            errors.append("v1 header crc8 mismatch")
        if crc16(buf[0:total - 2], seed=V1_CRC16_SEED, poly=crc16_poly,
                 reflected=reflected) != fields["crc16"].value:
            errors.append("v1 crc16 mismatch")
    ok = not errors
    return ParsedFrame(ok, SOF_V1, total, fields, errors)


# ------------------------------------------- 13-byte 0x01/0x02 stick payload

def unpack_channels(body: bytes):
    """Five 11-bit LE channels at bit offsets 0,11,22,33,44 of bytes [1..8].

    Offsets OBSERVED (n3-gfsk-motion3-re.md section 4.3 / neo2-rc3-spoof.md
    section 2); scale 364..1024..1684 OBSERVED at the goggle consumer.
    """
    if len(body) < 9:
        return None
    word = int.from_bytes(body[1:9], "little")
    return [(word >> off) & 0x7FF for off in (0, 11, 22, 33, 44)]


def stick_mode_of(body: bytes):
    """stick mode = (u32 @ +9 >> 2) & 7 — OBSERVED (unaligned ldur w8,[x0,9])."""
    if len(body) < 13:
        return None
    w8 = int.from_bytes(body[9:13], "little")
    return (w8 >> 2) & 7, w8


def stick_drop_condition(body: bytes):
    """OBSERVED drop rule at gfsk_stick_fwd 0x22634-0x22688:
    (w8 & 0x1c) == 0x1c and (msg[0] & 1) and not (msg[12] & 2) -> drop."""
    if len(body) < 13:
        return None
    mode, w8 = stick_mode_of(body)
    return (w8 & 0x1C) == 0x1C and (body[0] & 1) and not (body[12] & 2)


def parse_stick(body: bytes) -> ParsedFrame:
    """Parse the 13-byte DUSS 0x01/0x02 payload carried in an RM type-2 body."""
    fields, errors = {}, []
    if len(body) != STICK_BODY_LEN:
        errors.append(f"invalid msg_len: {len(body)}, should be: {STICK_BODY_LEN}")
        return ParsedFrame(False, -1, len(body), fields, errors)
    fields["flags_b0"] = _fv(body[0], Evidence.OBSERVED)          # bit0 checked by agent
    channels = unpack_channels(body)
    fields["channels_11bit"] = _fv(channels, Evidence.OBSERVED)
    fields["channel_scale"] = _fv((CHANNEL_MIN, CHANNEL_NEUTRAL, CHANNEL_MAX), Evidence.OBSERVED)
    mode, w8 = stick_mode_of(body)
    fields["stick_mode"] = _fv(mode, Evidence.OBSERVED)
    fields["w8_u32_at_9"] = _fv(w8, Evidence.OBSERVED)
    fields["drop"] = _fv(stick_drop_condition(body), Evidence.OBSERVED)
    # mode-6 record bits: u16 at msg+0xb, bit8 -> 0x80, bit13 -> 0x40 (gate byte 0x29e6b == 1)
    w16_at_11 = int.from_bytes(body[11:13], "little")
    fields["record_bits_mode6"] = _fv(
        ((w16_at_11 >> 8) & 1) * 0x80 | ((w16_at_11 >> 13) & 1) * 0x40, Evidence.OBSERVED)
    fields["bytes_10_12_meaning"] = _fv(None, Evidence.INFERRED)  # state/record/button bits
    return ParsedFrame(True, -1, len(body), fields, errors)


def parse_param_push(body: bytes) -> ParsedFrame:
    """Parse the 25-byte DUSS 0x06/0x05 payload (OBSERVED layout, re.md section 4.4)."""
    fields, errors = {}, []
    if len(body) != PARAM_PUSH_LEN:
        errors.append(f"invalid 0x0605 payload len {len(body)}, should be {PARAM_PUSH_LEN}")
        return ParsedFrame(False, -1, len(body), fields, errors)
    chans = [int.from_bytes(body[i:i + 2], "little") for i in range(0, 8, 2)]
    fields["channels_u16x4"] = _fv(chans, Evidence.OBSERVED)
    fields["u32_at_8"] = _fv(int.from_bytes(body[8:12], "little"), Evidence.OBSERVED)
    fields["flag_b12"] = _fv(body[12], Evidence.OBSERVED)         # 0x00 / 0x40 / 0x80
    fields["b12_meaning"] = _fv(None, Evidence.INFERRED)           # record/C1/C2 transition
    fields["rest_zero"] = _fv(all(b == 0 for b in body[13:25]), Evidence.OBSERVED)
    return ParsedFrame(True, -1, len(body), fields, errors)


# ------------------------------------------------------- streaming validator

class StreamValidator:
    """Incremental validator for a byte stream of WL/RM frames.

    Verdict classes per frame: VALID_*, INVALID_LENGTH, INVALID_CHECKSUM,
    UNSUPPORTED_TYPE, STICK_LEN_MISMATCH, OUT_OF_ORDER (v1 seq regression),
    TRUNCATED (reported by flush() when the stream ends mid-frame), RESYNC
    (garbage before a SOF). Resync drops the single offending SOF byte and
    rescans; the documents do not specify resync behaviour, so this choice is
    an implementation decision, not an observed fact.
    """

    SOFS = (SOF_WL, SOF_RM)

    def __init__(self, crc: bool = True):
        self.buf = bytearray()
        self.crc = crc
        self.max_v1_seq = None   # highest v1 seq seen (wrap-aware); regressions are OUT_OF_ORDER
        self.offset = 0          # stream offset of buf[0]

    def feed(self, data: bytes):
        self.buf.extend(data)
        events = []
        while True:
            i = next((k for k in range(len(self.buf)) if self.buf[k] in self.SOFS), None)
            if i is None:
                if self.buf:
                    events.append(FrameEvent(FrameKind.RESYNC, bytes(self.buf), self.offset,
                                             detail=f"dropped {len(self.buf)} non-SOF bytes"))
                    self.offset += len(self.buf)
                    self.buf.clear()
                break
            if i:
                events.append(FrameEvent(FrameKind.RESYNC, bytes(self.buf[:i]), self.offset,
                                         detail=f"resync: skipped {i} bytes"))
                self.offset += i
                del self.buf[:i]
            sof = self.buf[0]
            # header bytes needed to learn the frame length
            need = 4 if sof == SOF_WL else 3
            if len(self.buf) < need:
                break
            if sof == SOF_WL:
                total = self.buf[1] & 0x3F
                if total < WL_MIN_TOTAL:
                    events.append(FrameEvent(FrameKind.INVALID_LENGTH, bytes(self.buf[:need]),
                                             self.offset,
                                             fields={"total_len": _fv(total, Evidence.OBSERVED)},
                                             detail=f"wl total_len {total} < {WL_MIN_TOTAL}"))
                    self.offset += 1
                    del self.buf[:1]
                    continue
            else:
                total = self.buf[1] | (self.buf[2] << 8)
                if not (RM_MIN_TOTAL <= total <= RM_MAX_TOTAL):
                    events.append(FrameEvent(FrameKind.INVALID_LENGTH, bytes(self.buf[:need]),
                                             self.offset,
                                             fields={"total_len": _fv(total, Evidence.OBSERVED)},
                                             detail=f"rm total_len {total} outside range"))
                    self.offset += 1
                    del self.buf[:1]
                    continue
            if len(self.buf) < total:
                break  # wait for more bytes; flush() reports TRUNCATED
            raw = bytes(self.buf[:total])
            del self.buf[:total]
            ev = self._parse_frame(sof, raw, self.offset)
            self.offset += total
            events.extend(ev)
        return events

    def flush(self):
        """Call at end of stream: any remaining bytes are a truncated frame."""
        events = []
        if self.buf:
            events.append(FrameEvent(FrameKind.TRUNCATED, bytes(self.buf), self.offset,
                                     detail=f"{len(self.buf)} trailing bytes, incomplete frame"))
            self.offset += len(self.buf)
            self.buf.clear()
        return events

    def _parse_frame(self, sof, raw, offset):
        events = []
        if sof == SOF_WL:
            p = parse_wl(raw, crc=self.crc)
            kind = FrameKind.VALID_WL if p.ok else (
                FrameKind.INVALID_CHECKSUM if any("checksum" in e for e in p.errors)
                else FrameKind.INVALID_LENGTH)
            events.append(FrameEvent(kind, raw, offset, fields=p.fields,
                                     detail="; ".join(p.errors)))
            return events
        p = parse_rm(raw, crc=self.crc)
        if not p.ok:
            kind = (FrameKind.INVALID_CHECKSUM if any("checksum" in e for e in p.errors)
                    else FrameKind.INVALID_LENGTH)
            events.append(FrameEvent(kind, raw, offset, fields=p.fields,
                                     detail="; ".join(p.errors)))
            return events
        dtype = p.fields["data_type"].value
        body = p.fields["body"].value
        events.append(FrameEvent(FrameKind.VALID_RM, raw, offset, fields=p.fields))
        if dtype == 1:
            v = parse_v1(body, crc=self.crc)
            if v.ok:
                seq = v.fields["seq"].value
                events.append(FrameEvent(FrameKind.VALID_V1, raw, offset, fields=v.fields))
                if self.max_v1_seq is not None and ((seq - self.max_v1_seq) & 0xFFFF) >= 0x8000:
                    events.append(FrameEvent(FrameKind.OUT_OF_ORDER, raw, offset,
                                             fields={"seq": v.fields["seq"],
                                                     "max_seq": _fv(self.max_v1_seq, Evidence.OBSERVED)},
                                             detail=f"v1 seq {seq} behind max seen {self.max_v1_seq}"))
                if self.max_v1_seq is None or ((seq - self.max_v1_seq) & 0xFFFF) < 0x8000:
                    self.max_v1_seq = seq
            else:
                events.append(FrameEvent(FrameKind.INVALID_CHECKSUM if any("crc" in e for e in v.errors)
                                         else FrameKind.INVALID_LENGTH,
                                         raw, offset, fields=v.fields, detail="; ".join(v.errors)))
        elif dtype == 2:
            s = parse_stick(body)
            if s.ok:
                events.append(FrameEvent(FrameKind.VALID_STICK, raw, offset, fields=s.fields))
            else:
                events.append(FrameEvent(FrameKind.STICK_LEN_MISMATCH, raw, offset,
                                         fields=s.fields, detail="; ".join(s.errors)))
        else:
            events.append(FrameEvent(FrameKind.UNSUPPORTED_TYPE, raw, offset,
                                     fields=p.fields,
                                     detail=f"not support data type: {dtype}"))
        return events


# ------------------------------------------------------------- encoders (for fixtures/tests)

def encode_wl(payload: bytes, bit6: bool = True, bit7: bool = False, byte2: int = 0x56) -> bytes:
    """Inverse of parse_wl for synthetic fixtures. byte1 = flags | (payload+4)."""
    total = len(payload) + 4
    b1 = total | (0x40 if bit6 else 0) | (0x80 if bit7 else 0)
    return bytes([SOF_WL, b1, byte2, sum(payload) & 0xFF]) + payload


def encode_rm(data_type: int, body: bytes, seq: int = 0) -> bytes:
    """Inverse of parse_rm for synthetic fixtures."""
    total = 7 + len(body)
    head = bytes([SOF_RM, total & 0xFF, total >> 8])
    rest = bytes([data_type, seq]) + body
    chk = sum(rest) & 0xFFFF
    return head + bytes([chk & 0xFF, chk >> 8]) + rest


def encode_v1(sender: int, receiver: int, seq: int, cmd_type: int, cmd_set: int, cmd_id: int,
              payload: bytes = b"", crc8_poly: int = V1_CRC8_POLY, crc16_poly: int = V1_CRC16_POLY,
              reflected: bool = True) -> bytes:
    """Inverse of parse_v1 for synthetic fixtures.

    Byte-exact equivalent of tools/duml/duml/frame.py encode(Frame(...)) with the
    validated reflected CRCs; a cross-implementation test asserts that equality.
    """
    total = 13 + len(payload)
    head = bytearray([SOF_V1, total & 0xFF, ((total >> 8) & 0x03) | (V1_VERSION_V1 << 2)])
    head.append(crc8(bytes(head[:3]), seed=V1_CRC8_SEED, poly=crc8_poly, reflected=reflected))
    head += bytes([sender, receiver, seq & 0xFF, seq >> 8, cmd_type, cmd_set, cmd_id])
    head += payload
    c16 = crc16(bytes(head), seed=V1_CRC16_SEED, poly=crc16_poly, reflected=reflected)
    head += bytes([c16 & 0xFF, c16 >> 8])
    return bytes(head)


def encode_stick(channels=(1024,) * 5, mode: int = 6, flags_b0: int = 0,
                 tail: bytes = b"\x00\x00\x00") -> bytes:
    """Build a synthetic 13-byte 0x01/0x02 payload. Mode 6 = Motion 3, mode 3 = RC3."""
    word = 0
    for i, ch in enumerate(channels):
        word |= (ch & 0x7FF) << (0, 11, 22, 33, 44)[i]
    body = bytearray(STICK_BODY_LEN)
    body[0] = flags_b0
    body[1:9] = word.to_bytes(8, "little")
    w8 = (mode & 7) << 2
    body[9:13] = w8.to_bytes(4, "little")
    body[10:13] = tail[:3]
    return bytes(body)
