#!/usr/bin/env python3
"""Host-side HID report descriptor parser, report decoder and evdev stream validator.

Gate 0 tooling for the Neo 2 / Bumblebee HID evidence track. Host-only, pure
stdlib, no device access, no RF, no injection, no arm encoding: this module
never opens a USB or evdev node and never produces output intended for a
device. It exists so that any future raw capture (PC or goggles) can be
validated objectively instead of assumed.

Three independent parts:

1. ``parse_report_descriptor`` — a HID short-item report descriptor parser
   (strict and tolerant modes) that expands every input field (buttons,
   axes, other usages) with its usage page/usage, logical range, bit
   size/offset and report ID, computes per-report-ID input report sizes,
   and collects a warning list for descriptor anomalies.
2. ``decode_input_report`` — a strict raw input report decoder driven by the
   parsed descriptor. Short/long reports, unknown report IDs and values
   outside the descriptor logical range are rejected, never silently
   clamped into state.
3. ``HidStreamValidator`` — a timestamped evdev-style event stream validator
   whose axis ranges, center and switch thresholds come from the parsed
   descriptor (not hardcoded). It enforces: centered-axis normalization,
   three-position mode switch with debounce, arm switch *state only*
   (boolean, no edge/latch/action semantics), aux/dial decoupling (aux axes
   never influence stick/mode/arm outputs; aliased role mappings are
   rejected at construction), malformed event rejection with counters, and
   disconnect/reconnect handling with no auto-arm. Inactivity is diagnostic
   only (``stale`` / ``last_event_age_ms``): evdev emits solely on value
   change, so silence cannot distinguish a held control from link loss and
   never fails safe — only an explicit ``disconnect()`` does.

Parser scope and limits: short items only (long items raise); logical and
physical min/max item payloads are sign-extended per item size and a field
is signed when its logical minimum is negative (Linux ``hid-input`` rule),
with :func:`decode_input_report` sign-extending such fields from two's
complement; global Push/Pop implement a global-state stack; Input items
flagged Constant are padding (bits consumed, no fields); Array and Relative
inputs are warned about and skipped; only Input reports are decoded
(Output/Feature are parsed for structure); usages outside the naming table
keep numeric names.

Evidence status of the built-in reference data: ``BUMBLEBEE_REFERENCE_HEX``
is the 68-byte descriptor hex transcribed in the untracked local note
``analysis/subagents/neo2-rc-spoof/bumblebee-hid-live-alioth.md`` (Jumper
Bumblebee, EdgeTX USB Joystick mode, captured 2026-12-24 on a Xiaomi Alioth
host, VID:PID 1209:4F54). That transcription contains three size-0 Logical
Minimum items and differs from the canonical 71-byte EdgeTX
``HID_JOYSTICK_ReportDesc`` layout; the raw capture files are no longer
present and no descriptor has ever been captured on N3/G3 goggles. Treat the
reference as an unverified transcription: the parser flags its anomalies in
strict mode, and descriptor-level claims about real hardware remain open
until a fresh raw capture is validated with this tool.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# HID report descriptor parsing
# ---------------------------------------------------------------------------

_USAGE_PAGE_GENERIC_DESKTOP = 0x01
_USAGE_PAGE_BUTTON = 0x09

# Generic Desktop usages we name; anything else keeps a numeric name.
_AXIS_USAGE_NAMES = {
    0x30: "X", 0x31: "Y", 0x32: "Z", 0x33: "Rx", 0x34: "Ry", 0x35: "Rz",
    0x36: "Slider", 0x37: "Dial", 0x38: "Wheel",
}

_GLOBAL_TAGS = {
    0x0: "usage_page", 0x1: "logical_minimum", 0x2: "logical_maximum",
    0x3: "physical_minimum", 0x4: "physical_maximum", 0x5: "unit_exponent",
    0x6: "unit", 0x7: "report_size", 0x8: "report_id", 0x9: "report_count",
    0xA: "push", 0xB: "pop",
}
_LOCAL_TAGS = {0x0: "usage", 0x1: "usage_minimum", 0x2: "usage_maximum"}
_MAIN_TAGS = {
    0x8: "input", 0x9: "output", 0xA: "collection", 0xB: "feature",
    0xC: "end_collection",
}


class DescriptorError(ValueError):
    """Raised when a report descriptor is structurally malformed."""


class ReportError(ValueError):
    """Raised when a raw input report does not match its descriptor."""


@dataclass
class HidField:
    """One variable field inside an input report."""

    kind: str            # "button" | "axis" | "other"
    name: str
    usage_page: int
    usage: int | None
    logical_min: int
    logical_max: int
    bit_offset: int       # bit offset inside the report body (excl. report ID byte)
    bit_size: int
    report_id: int        # 0 when the descriptor uses no report IDs

    @property
    def center(self) -> int:
        return (self.logical_min + self.logical_max) // 2

    @property
    def signed(self) -> bool:
        """True when the logical minimum is negative (Linux hid-input rule);
        report bits for such fields are two's complement."""
        return self.logical_min < 0


@dataclass
class HidReportDescriptor:
    fields: list[HidField] = field(default_factory=list)
    report_sizes: dict[int, int] = field(default_factory=dict)  # report_id -> body bytes
    uses_report_ids: bool = False
    warnings: list[str] = field(default_factory=list)
    application_usage: tuple[int, int] | None = None  # (page, usage)

    def axes(self) -> list[HidField]:
        return [f for f in self.fields if f.kind == "axis"]

    def buttons(self) -> list[HidField]:
        return [f for f in self.fields if f.kind == "button"]

    def field_for_usage(self, usage_page: int, usage: int) -> HidField | None:
        for f in self.fields:
            if f.usage_page == usage_page and f.usage == usage:
                return f
        return None

    def input_report_size(self, report_id: int = 0) -> int:
        """Total bytes on the wire, including the report ID byte when used."""
        size = self.report_sizes.get(report_id)
        if size is None:
            raise ReportError(f"no input report for report ID {report_id}")
        return size + (1 if self.uses_report_ids else 0)


def parse_report_descriptor(data: bytes, strict: bool = False) -> HidReportDescriptor:
    """Parse a HID report descriptor into expanded input fields.

    Structural problems (truncated item header/payload, long items, data
    past the end, unclosed collections) always raise :class:`DescriptorError`.
    Semantic anomalies (size-0 logical minimum/maximum, logical max < min,
    input items with zero report size/count, unbalanced Push/Pop, unsupported
    Array/Relative inputs) are collected in ``warnings``; with ``strict=True``
    the first anomaly raises instead. Tolerant mode mirrors what Linux
    ``hid-parser`` effectively does with a size-0 global item: the value
    reads as 0.

    Signed semantics (HID 1.11 6.2.2.7): logical/physical minimum and maximum
    item payloads are sign-extended from the item size, and a report field is
    signed when its logical minimum is negative (Linux ``hid-input``
    behavior); :func:`decode_input_report` sign-extends such fields from
    two's complement. Global Push/Pop implement a global-state stack.
    Input items flagged Constant are padding (bits consumed, no fields);
    Array and Relative inputs are warned about and skipped. Only Input
    reports are decoded.
    """
    if not data:
        raise DescriptorError("empty descriptor")
    desc = HidReportDescriptor()
    globals_: dict[str, int] = {
        "usage_page": 0, "logical_minimum": 0, "logical_maximum": 0,
        "report_size": 0, "report_count": 0, "report_id": 0,
    }
    global_stack: list[dict[str, int]] = []
    usages: list[tuple[int, int]] = []
    usage_min: tuple[int, int] | None = None
    usage_max: tuple[int, int] | None = None
    bit_offsets: dict[int, int] = {}
    collection_stack: list[tuple[int, int]] = []
    used_names: set[str] = set()
    i = 0

    def warn(msg: str) -> None:
        if strict:
            raise DescriptorError(msg)
        desc.warnings.append(msg)

    def reset_locals() -> None:
        nonlocal usages, usage_min, usage_max
        usages, usage_min, usage_max = [], None, None

    while i < len(data):
        prefix = data[i]
        i += 1
        if prefix == 0xFE:  # long item — not supported, always malformed here
            raise DescriptorError(f"long item at offset {i - 1} not supported")
        size = {0: 0, 1: 1, 2: 2, 3: 4}[prefix & 0x03]
        itype = (prefix >> 2) & 0x03
        tag = prefix >> 4
        if i + size > len(data):
            raise DescriptorError(f"truncated item payload at offset {i - 1}")
        payload = data[i:i + size]
        i += size
        offset_of_item = i - size - 1
        # Logical/physical min/max are signed quantities sign-extended from
        # the item size (HID 1.11 6.2.2.7); other globals read unsigned.
        signed_item = itype == 0x01 and _GLOBAL_TAGS.get(tag) in (
            "logical_minimum", "logical_maximum",
            "physical_minimum", "physical_maximum")
        value = (int.from_bytes(payload, "little", signed=signed_item)
                 if size else 0)

        if itype == 0x01:  # global
            name = _GLOBAL_TAGS.get(tag)
            if name is None:
                warn(f"unknown global tag {tag} at offset {offset_of_item}")
                continue
            if name == "push":
                global_stack.append(dict(globals_))
                continue
            if name == "pop":
                if not global_stack:
                    warn(f"pop without matching push at offset {offset_of_item}")
                else:
                    globals_ = global_stack.pop()
                continue
            if name in ("logical_minimum", "logical_maximum") and size == 0:
                warn(f"size-0 {name} at offset {offset_of_item} (reads as 0)")
            if name == "report_id":
                desc.uses_report_ids = True
            globals_[name] = value
        elif itype == 0x02:  # local
            name = _LOCAL_TAGS.get(tag)
            if name == "usage":
                usages.append((globals_["usage_page"], value))
            elif name == "usage_minimum":
                usage_min = (globals_["usage_page"], value)
            elif name == "usage_maximum":
                usage_max = (globals_["usage_page"], value)
            else:
                warn(f"unknown local tag {tag} at offset {offset_of_item}")
        elif itype == 0x00:  # main
            name = _MAIN_TAGS.get(tag)
            if name == "collection":
                usage = usages[-1] if usages else (globals_["usage_page"], 0)
                collection_stack.append(usage)
                if len(collection_stack) == 1:
                    desc.application_usage = usage
            elif name == "end_collection":
                if not collection_stack:
                    raise DescriptorError("end_collection without collection")
                collection_stack.pop()
            elif name in ("input", "output", "feature"):
                if name == "input":
                    report_id = globals_["report_id"]
                    report_size = globals_["report_size"]
                    report_count = globals_["report_count"]
                    if report_size == 0 or report_count == 0:
                        warn(f"input item with report_size={report_size} "
                             f"report_count={report_count} at offset {offset_of_item}")
                        reset_locals()
                        continue
                    flags = value  # bit0 Constant, bit1 Variable, bit2 Relative
                    total_bits = report_size * report_count
                    offset = bit_offsets.get(report_id, 0)
                    if flags & 0x01:
                        # Constant: padding — consume bits, create no fields.
                        bit_offsets[report_id] = offset + total_bits
                        desc.report_sizes[report_id] = max(
                            desc.report_sizes.get(report_id, 0),
                            (offset + total_bits + 7) // 8)
                        reset_locals()
                        continue
                    if not (flags & 0x02):
                        warn(f"array input not supported at offset {offset_of_item} "
                             f"(bits consumed, no fields)")
                        bit_offsets[report_id] = offset + total_bits
                        desc.report_sizes[report_id] = max(
                            desc.report_sizes.get(report_id, 0),
                            (offset + total_bits + 7) // 8)
                        reset_locals()
                        continue
                    if flags & 0x04:
                        warn(f"relative input not supported for validation at "
                             f"offset {offset_of_item} (bits consumed, no fields)")
                        bit_offsets[report_id] = offset + total_bits
                        desc.report_sizes[report_id] = max(
                            desc.report_sizes.get(report_id, 0),
                            (offset + total_bits + 7) // 8)
                        reset_locals()
                        continue
                    if globals_["logical_maximum"] < globals_["logical_minimum"]:
                        warn(f"logical max {globals_['logical_maximum']} < min "
                             f"{globals_['logical_minimum']} at offset {offset_of_item}")
                    page = globals_["usage_page"]
                    field_usages = list(usages)
                    if not field_usages and usage_min is not None and usage_max is not None:
                        field_usages = [(usage_min[0], usage_min[1] + k)
                                        for k in range(usage_max[1] - usage_min[1] + 1)]
                    for index in range(report_count):
                        if index < len(field_usages):
                            upage, usage = field_usages[index]
                        else:
                            upage, usage = page, None
                        if upage == _USAGE_PAGE_GENERIC_DESKTOP and usage in _AXIS_USAGE_NAMES:
                            kind, fname = "axis", _AXIS_USAGE_NAMES[usage]
                        elif upage == _USAGE_PAGE_BUTTON:
                            kind = "button"
                            fname = f"button_{usage}" if usage is not None else f"button_{index}"
                        else:
                            kind = "other"
                            fname = (f"page{upage:02x}_usage{usage:02x}"
                                     if usage is not None else f"page{upage:02x}_field{index}")
                        if fname in used_names:
                            fname = f"{fname}_{index}"
                        used_names.add(fname)
                        desc.fields.append(HidField(
                            kind=kind, name=fname, usage_page=upage, usage=usage,
                            logical_min=globals_["logical_minimum"],
                            logical_max=globals_["logical_maximum"],
                            bit_offset=offset, bit_size=report_size,
                            report_id=report_id))
                        offset += report_size
                    bit_offsets[report_id] = offset
                    size_bytes = (offset + 7) // 8
                    desc.report_sizes[report_id] = max(
                        desc.report_sizes.get(report_id, 0), size_bytes)
            # Local items apply only to the next main item (HID 1.11 6.2.2.8).
            reset_locals()
        else:
            warn(f"reserved item type {itype} at offset {offset_of_item}")
            reset_locals()

    if collection_stack:
        raise DescriptorError("unclosed collection at end of descriptor")
    if global_stack:
        warn(f"{len(global_stack)} unclosed push item(s) at end of descriptor")
    if not desc.fields:
        raise DescriptorError("descriptor defines no input fields")
    return desc


# ---------------------------------------------------------------------------
# Raw input report decoding
# ---------------------------------------------------------------------------

def _extract_bits(data: bytes, bit_offset: int, bit_size: int) -> int:
    value = 0
    for bit in range(bit_size):
        byte_index = (bit_offset + bit) // 8
        bit_index = (bit_offset + bit) % 8
        if byte_index >= len(data):
            raise ReportError("field extends past end of report")
        value |= ((data[byte_index] >> bit_index) & 1) << bit
    return value


def decode_input_report(desc: HidReportDescriptor, data: bytes,
                        report_id: int | None = None) -> dict:
    """Decode one raw input report strictly against the descriptor.

    ``data`` is the full report as read from the interrupt endpoint; when the
    descriptor uses report IDs the first byte must be the report ID. Exact
    length is required, unknown report IDs are rejected, and any field value
    outside its descriptor logical range raises :class:`ReportError` — the
    caller never receives a silently clamped state.
    """
    if desc.uses_report_ids:
        if not data:
            raise ReportError("empty report for descriptor with report IDs")
        rid = data[0]
        if report_id is not None and rid != report_id:
            raise ReportError(f"report ID {rid} != expected {report_id}")
        body = data[1:]
    else:
        rid = 0
        if report_id not in (None, 0):
            raise ReportError(f"descriptor has no report IDs, got {report_id}")
        body = data
    expected = desc.input_report_size(rid)
    if len(data) != expected:
        raise ReportError(f"report length {len(data)} != expected {expected} "
                          f"for report ID {rid}")
    fields: dict[str, int] = {}
    for f in desc.fields:
        if f.report_id != rid:
            continue
        raw = _extract_bits(body, f.bit_offset, f.bit_size)
        if f.signed and f.bit_size > 0 and raw >= (1 << (f.bit_size - 1)):
            raw -= 1 << f.bit_size  # two's complement -> signed value
        if not (f.logical_min <= raw <= f.logical_max):
            raise ReportError(f"field {f.name} value {raw} outside logical range "
                              f"{f.logical_min}..{f.logical_max}")
        fields[f.name] = raw
    return {"report_id": rid, "fields": fields}


# ---------------------------------------------------------------------------
# Bumblebee reference profile (unverified transcription — see module docstring)
# ---------------------------------------------------------------------------

# 68-byte hex exactly as transcribed in the untracked Alioth note. Contains
# three size-0 Logical Minimum items (0x14 without a data byte) where the
# canonical EdgeTX layout uses 15 00; strict parsing flags all three.
BUMBLEBEE_REFERENCE_HEX = (
    "05 01 09 05 a1 01 09 01 a1 00 05 09 75 01 14 25 01 19 01 29 18 "
    "95 18 81 02 05 01 09 30 09 31 09 32 09 33 09 34 09 35 09 36 09 37 "
    "14 26 00 08 75 10 95 08 81 02 c0 05 06 09 20 14 25 64 75 08 95 01 "
    "81 02 c0"
)

# Expected profile, derived from the same note's prose (24 buttons, 8 axes
# 0..2048, battery strength 0..100) — used only to *check* a candidate
# descriptor, never as a claim about hardware.
BUMBLEBEE_EXPECTED = {
    "button_bits": 24,
    "axis_usages": ["X", "Y", "Z", "Rx", "Ry", "Rz", "Slider", "Dial"],
    "axis_logical_min": 0,
    "axis_logical_max": 2048,
    "axis_bit_size": 16,
    "battery": {"usage_page": 0x06, "usage": 0x20, "logical_min": 0,
                "logical_max": 100, "bit_size": 8},
    "input_report_bytes": 20,
}


def hex_to_bytes(text: str) -> bytes:
    """Parse hex bytes; accepts spaced pairs or a continuous hex string."""
    return bytes.fromhex(text)


def bumblebee_profile_discrepancies(desc: HidReportDescriptor) -> list[str]:
    """Compare a parsed descriptor against the expected Bumblebee profile.

    Returns a list of human-readable discrepancies; an empty list means the
    descriptor matches the reference profile. This is the objective check a
    future raw capture (PC or N3/G3) should pass before any mapping is
    trusted.
    """
    problems: list[str] = []
    exp = BUMBLEBEE_EXPECTED
    button_bits = sum(f.bit_size for f in desc.buttons())
    if button_bits != exp["button_bits"]:
        problems.append(f"button bits {button_bits} != expected {exp['button_bits']}")
    axes = desc.axes()
    names = [f.name for f in axes]
    if names != exp["axis_usages"]:
        problems.append(f"axis usages {names} != expected {exp['axis_usages']}")
    for f in axes:
        if (f.logical_min, f.logical_max) != (exp["axis_logical_min"], exp["axis_logical_max"]):
            problems.append(f"axis {f.name} logical range {f.logical_min}..{f.logical_max} "
                            f"!= expected {exp['axis_logical_min']}..{exp['axis_logical_max']}")
        if f.bit_size != exp["axis_bit_size"]:
            problems.append(f"axis {f.name} bit size {f.bit_size} != expected {exp['axis_bit_size']}")
    bat = exp["battery"]
    battery = desc.field_for_usage(bat["usage_page"], bat["usage"])
    if battery is None:
        problems.append("battery strength field (page 0x06 usage 0x20) missing")
    else:
        if (battery.logical_min, battery.logical_max) != (bat["logical_min"], bat["logical_max"]):
            problems.append(f"battery logical range {battery.logical_min}..{battery.logical_max} "
                            f"!= expected {bat['logical_min']}..{bat['logical_max']}")
        if battery.bit_size != bat["bit_size"]:
            problems.append(f"battery bit size {battery.bit_size} != expected {bat['bit_size']}")
    size = desc.report_sizes.get(0)
    if size != exp["input_report_bytes"]:
        problems.append(f"input report size {size} != expected {exp['input_report_bytes']} bytes")
    return problems


# ---------------------------------------------------------------------------
# Evdev stream validation
# ---------------------------------------------------------------------------

# Linux hid-input mapping observed live on the Alioth capture (hid-generic):
# evdev ABS code -> (usage page, usage). Slider/Dial follow the observed
# ABS_THROTTLE/ABS_RUDDER assignment.
EVDEV_ABS_TO_USAGE = {
    "ABS_X": (0x01, 0x30), "ABS_Y": (0x01, 0x31), "ABS_Z": (0x01, 0x32),
    "ABS_RX": (0x01, 0x33), "ABS_RY": (0x01, 0x34), "ABS_RZ": (0x01, 0x35),
    "ABS_THROTTLE": (0x01, 0x36), "ABS_RUDDER": (0x01, 0x37),
}

DEFAULT_ROLES = {
    "roll": "ABS_X", "pitch": "ABS_Y", "throttle": "ABS_Z", "yaw": "ABS_RX",
    "mode": "ABS_RZ", "arm": "ABS_RY",
}
# evdev codes treated as aux/dial controls by default: tracked separately,
# never allowed to influence the canonical stick/mode/arm outputs.
DEFAULT_AUX_CODES = ("ABS_THROTTLE", "ABS_RUDDER")

MODE_LABELS = ("LOW", "MID", "HIGH")


@dataclass(frozen=True)
class EvdevEvent:
    t_ms: float
    kind: str          # "ABS" | "KEY" | "SYN"
    code: str
    value: int


@dataclass
class ValidatedState:
    roll: float = 0.0
    pitch: float = 0.0
    throttle: float = 0.0     # 0.0 = low end of the descriptor range
    yaw: float = 0.0
    mode: str = MODE_LABELS[0]
    arm_switch: bool = False  # state only: no edge, latch or action semantics
    aux: dict[str, int] = field(default_factory=dict)
    buttons: set[str] = field(default_factory=set)
    failsafe: str | None = None   # None | "disconnect" (explicit disconnect only)
    session: int = 1
    rejected_events: int = 0
    unknown_events: int = 0
    # Inactivity diagnostics only — never a failsafe trigger: evdev emits
    # solely on value change, so silence cannot distinguish a held control
    # from link loss. Last known state is always preserved.
    stale: bool = False
    last_event_age_ms: float | None = None

    def as_dict(self) -> dict:
        return {
            "roll": round(self.roll, 4), "pitch": round(self.pitch, 4),
            "throttle": round(self.throttle, 4), "yaw": round(self.yaw, 4),
            "mode": self.mode, "arm_switch": self.arm_switch,
            "aux": dict(sorted(self.aux.items())),
            "buttons": sorted(self.buttons), "failsafe": self.failsafe,
            "session": self.session,
            "rejected_events": self.rejected_events,
            "unknown_events": self.unknown_events,
            "stale": self.stale,
            "last_event_age_ms": (round(self.last_event_age_ms, 1)
                                  if self.last_event_age_ms is not None else None),
        }


class HidStreamValidator:
    """Validate a timestamped evdev-style event stream against a descriptor.

    Axis ranges, center and switch thresholds are taken from the parsed
    descriptor fields for the configured role codes. The validator is a
    host-side checking tool: it produces a canonical state or an explicit
    failsafe state, and counts rejected/unknown events instead of silently
    absorbing them.

    Inactivity handling is diagnostic only (``stale`` / ``last_event_age_ms``
    on the state): evdev emits only on value change, so a silent stream can
    be a perfectly present controller with held sticks/switches. Inactivity
    therefore never clears state and never fails safe; only an explicit
    :meth:`disconnect` (device node gone) produces a failsafe.
    """

    def __init__(self, desc: HidReportDescriptor,
                 roles: dict[str, str] | None = None,
                 aux_codes: tuple[str, ...] = DEFAULT_AUX_CODES,
                 stale_timeout_ms: float = 200.0,
                 mode_debounce_ms: float = 80.0,
                 deadband: float = 0.0):
        self.desc = desc
        self.roles = dict(roles or DEFAULT_ROLES)
        self.aux_codes = tuple(aux_codes)
        # Diagnostic threshold only: age beyond this sets state.stale=True.
        self.stale_timeout_ms = stale_timeout_ms
        self.mode_debounce_ms = mode_debounce_ms
        self.deadband = deadband
        codes = list(self.roles.values())
        if len(set(codes)) != len(codes):
            raise ValueError(f"aliased role mapping: {self.roles}")
        overlap = set(codes) & set(self.aux_codes)
        if overlap:
            raise ValueError(f"role codes also listed as aux: {sorted(overlap)}")
        # Resolve each role code to its descriptor field (range source).
        self._role_field: dict[str, HidField | None] = {}
        for role, code in self.roles.items():
            usage = EVDEV_ABS_TO_USAGE.get(code)
            self._role_field[role] = desc.field_for_usage(*usage) if usage else None
        self.raw: dict[str, int] = {}
        self.buttons: set[str] = set()
        self.aux: dict[str, int] = {}
        self._last_event_ms: float | None = None
        self._failsafe: str | None = None
        self._session = 1
        self._rejected = 0
        self._unknown = 0
        self._mode_stable = MODE_LABELS[0]
        self._mode_candidate: str | None = None
        self._mode_since_ms: float | None = None
        self._arm_seen = False

    # -- helpers ----------------------------------------------------------

    def _field(self, code: str) -> HidField | None:
        usage = EVDEV_ABS_TO_USAGE.get(code)
        return self.desc.field_for_usage(*usage) if usage else None

    def _range(self, role: str) -> tuple[int, int]:
        f = self._role_field.get(role)
        if f is None:
            raise ValueError(f"role {role!r} code {self.roles[role]!r} has no "
                             f"matching axis field in the descriptor")
        return f.logical_min, f.logical_max

    def _normalize_centered(self, role: str, raw: int) -> float:
        lo, hi = self._range(role)
        half = (hi - lo) / 2.0
        if half <= 0:
            return 0.0
        v = (raw - (lo + hi) / 2.0) / half
        v = -1.0 if v < -1.0 else 1.0 if v > 1.0 else v
        return 0.0 if abs(v) < self.deadband else v

    def _normalize_unipolar(self, role: str, raw: int) -> float:
        lo, hi = self._range(role)
        if hi <= lo:
            return 0.0
        v = (raw - lo) / float(hi - lo)
        return 0.0 if v < 0.0 else 1.0 if v > 1.0 else v

    def _mode_from_raw(self, raw: int) -> str:
        lo, hi = self._range("mode")
        span = hi - lo
        if span <= 0:
            return MODE_LABELS[0]
        if raw < lo + span / 4.0:
            return MODE_LABELS[0]
        if raw < lo + 3.0 * span / 4.0:
            return MODE_LABELS[1]
        return MODE_LABELS[2]

    def _update_mode(self, raw: int, t_ms: float) -> str:
        cand = self._mode_from_raw(raw)
        if cand == self._mode_stable:
            self._mode_candidate = None
            self._mode_since_ms = None
            return self._mode_stable
        if self.mode_debounce_ms <= 0:
            self._mode_stable = cand
            self._mode_candidate = None
            self._mode_since_ms = None
            return self._mode_stable
        if cand != self._mode_candidate:
            self._mode_candidate = cand
            self._mode_since_ms = t_ms
            return self._mode_stable
        if self._mode_since_ms is not None and t_ms - self._mode_since_ms >= self.mode_debounce_ms:
            self._mode_stable = cand
            self._mode_candidate = None
            self._mode_since_ms = None
        return self._mode_stable

    def _failsafe_state(self, reason: str) -> ValidatedState:
        return ValidatedState(
            failsafe=reason, session=self._session,
            rejected_events=self._rejected, unknown_events=self._unknown,
        )

    def _clear_raw(self) -> None:
        self.raw.clear()
        self.buttons.clear()
        self.aux.clear()
        self._arm_seen = False
        self._mode_stable = MODE_LABELS[0]
        self._mode_candidate = None
        self._mode_since_ms = None

    # -- public API --------------------------------------------------------

    def feed(self, ev: EvdevEvent) -> ValidatedState | None:
        """Apply one event. Returns the new state for ABS/KEY events, else None."""
        self._last_event_ms = ev.t_ms
        if self._failsafe == "disconnect":
            # Events after a disconnect are anomalous; keep the failsafe.
            self._unknown += 1
            return self._failsafe_state("disconnect")
        if ev.kind == "SYN":
            return None
        if ev.kind == "KEY":
            if ev.value == 1:
                self.buttons.add(ev.code)
            elif ev.value == 0:
                self.buttons.discard(ev.code)
            # value 2 (autorepeat) is ignored.
            return self.state(ev.t_ms)
        if ev.kind != "ABS":
            self._unknown += 1
            return None
        code = ev.code
        in_roles = code in self.roles.values()
        if not in_roles and code not in self.aux_codes:
            self._unknown += 1
            return self.state(ev.t_ms)
        f = self._field(code)
        if f is None:
            self._unknown += 1
            return self.state(ev.t_ms)
        if not (f.logical_min <= ev.value <= f.logical_max):
            # Malformed axis value: reject, count, leave state untouched.
            self._rejected += 1
            return self.state(ev.t_ms)
        if code in self.aux_codes:
            self.aux[code] = ev.value
        else:
            self.raw[code] = ev.value
            if code == self.roles.get("arm"):
                self._arm_seen = True
        return self.state(ev.t_ms)

    def disconnect(self, t_ms: float) -> ValidatedState:
        """Device node disappeared: immediate failsafe, raw state cleared."""
        self._last_event_ms = t_ms
        self._failsafe = "disconnect"
        self._clear_raw()
        return self._failsafe_state("disconnect")

    def reconnect(self, t_ms: float) -> ValidatedState:
        """New enumeration: fresh session, neutral state, no auto-arm.

        Axes stay at neutral/low until their first event arrives; the arm
        switch reads False until the arm axis is observed again.
        """
        self._session += 1
        self._last_event_ms = t_ms
        self._failsafe = None
        self._clear_raw()
        return self.state(t_ms)

    def state(self, t_ms: float) -> ValidatedState:
        """Current canonical state with inactivity diagnostics.

        Inactivity never fails safe and never clears state: evdev emits only
        on value change, so a silent stream can be a present controller with
        held controls. ``stale``/``last_event_age_ms`` are reported for
        diagnostics; the last known state is preserved. Only an explicit
        :meth:`disconnect` produces a failsafe.
        """
        age_ms: float | None = None
        stale = False
        if self._last_event_ms is not None:
            age_ms = t_ms - self._last_event_ms
            stale = age_ms > self.stale_timeout_ms
        if self._failsafe is not None:
            st = self._failsafe_state(self._failsafe)
            st.stale = stale
            st.last_event_age_ms = age_ms
            return st

        def centered(role: str) -> float:
            if not self._role_field.get(role):
                return 0.0
            raw = self.raw.get(self.roles[role])
            return 0.0 if raw is None else self._normalize_centered(role, raw)

        def unipolar(role: str) -> float:
            if not self._role_field.get(role):
                return 0.0
            raw = self.raw.get(self.roles[role])
            if raw is None:
                raw = self._range(role)[0]  # not yet seen: low end
            return self._normalize_unipolar(role, raw)

        mode = MODE_LABELS[0]
        if self._role_field.get("mode"):
            lo, _ = self._range("mode")
            mode = self._update_mode(self.raw.get(self.roles["mode"], lo), t_ms)
        arm_switch = False
        if self._role_field.get("arm") and self._arm_seen:
            lo, hi = self._range("arm")
            arm_switch = self.raw.get(self.roles["arm"], lo) >= (lo + hi) // 2
        return ValidatedState(
            roll=centered("roll"), pitch=centered("pitch"),
            throttle=unipolar("throttle"), yaw=centered("yaw"),
            mode=mode, arm_switch=arm_switch, aux=dict(self.aux),
            buttons=set(self.buttons), failsafe=None, session=self._session,
            rejected_events=self._rejected, unknown_events=self._unknown,
            stale=stale, last_event_age_ms=age_ms,
        )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _summary(desc: HidReportDescriptor) -> dict:
    return {
        "application_usage": desc.application_usage,
        "uses_report_ids": desc.uses_report_ids,
        "report_sizes": {str(k): v for k, v in sorted(desc.report_sizes.items())},
        "warnings": desc.warnings,
        "fields": [
            {
                "kind": f.kind, "name": f.name, "usage_page": f.usage_page,
                "usage": f.usage, "logical_min": f.logical_min,
                "logical_max": f.logical_max, "signed": f.signed,
                "bit_offset": f.bit_offset,
                "bit_size": f.bit_size, "report_id": f.report_id,
            }
            for f in desc.fields
        ],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("parse", help="parse a descriptor hex dump")
    p.add_argument("hex")
    p.add_argument("--strict", action="store_true",
                   help="raise on semantic anomalies instead of warning")

    p = sub.add_parser("decode", help="decode a raw input report hex dump")
    p.add_argument("hex")
    p.add_argument("report")
    p.add_argument("--report-id", type=int, default=None)

    p = sub.add_parser("profile",
                       help="check a descriptor against the Bumblebee reference profile")
    p.add_argument("hex")
    p.add_argument("--strict", action="store_true")

    args = ap.parse_args(argv)
    try:
        data = hex_to_bytes(args.hex)
        if args.cmd == "parse":
            desc = parse_report_descriptor(data, strict=args.strict)
            print(json.dumps(_summary(desc), indent=2, sort_keys=True))
            return 0
        if args.cmd == "decode":
            desc = parse_report_descriptor(data)
            report = hex_to_bytes(args.report)
            print(json.dumps(decode_input_report(desc, report, args.report_id),
                             indent=2, sort_keys=True))
            return 0
        # profile
        desc = parse_report_descriptor(data, strict=args.strict)
        problems = bumblebee_profile_discrepancies(desc)
        print(json.dumps({"warnings": desc.warnings, "discrepancies": problems},
                         indent=2, sort_keys=True))
        return 1 if problems else 0
    except (DescriptorError, ReportError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
