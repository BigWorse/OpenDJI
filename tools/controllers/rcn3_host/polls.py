"""Read-only DUML poll-frame builder for RC-N3.

Only commands that have already been sent read-only to our unit (or are
listed directly in the roadmap T2/T3) are allowlisted.  Sending any frame is
a separate, owner-gated live operation; this module only emits bytes offline.

Owner gate: ``06/24 01`` / ``06/24 00`` is a WRITE (simulator/fast input
mode).  ``build_simulator_mode_frame`` refuses unless ``owner_gate=True`` and
only targets 0x06 (never 0x0e, per roadmap §5 T4 / §9).
"""

from __future__ import annotations

from dataclasses import dataclass

from .duml_bridge import CMD_TYPE_ACK, Frame, encode

SOURCE_PC = 0x2A
TARGET_RC = 0x06
TARGET_SPARROW2 = 0x0E
ALLOWED_POLL_TARGETS = frozenset({TARGET_RC, TARGET_SPARROW2})
ALLOWED_SENDERS = frozenset({SOURCE_PC, 0x0A})

# route -> (name, evidence)
READ_ONLY_POLLS: dict[tuple[int, int], tuple[str, str]] = {
    (0x06, 0x01): (
        "RC Channel Params Get",
        "LIVE: read-only 06/01 query answered 2026-12-25 (25 B from 0x0e)",
    ),
    (0x06, 0x27): (
        "RC Detection Info Get",
        "LIVE: read-only 06/27 query answered 2026-12-25 (45 B from 0x06/0x0e)",
    ),
    (0x06, 0x1E): (
        "RC status route (query observed live; pushes 6 B)",
        "LIVE: query produced the same 6 B push, no 19 B reply",
    ),
    (0x06, 0x38): (
        "RC Calibration Value Get (T3, optional after T2)",
        "PUBLIC/STATIC semantics from other models; NOT live-verified on RC-N3",
    ),
}

OWNER_GATED_WRITES: dict[tuple[int, int], str] = {
    (0x06, 0x24): (
        "RC Simulate Flight Mode Set / simulator fast-input mode "
        "(payload 01=enable, 00=restore) - OWNER GATE REQUIRED"
    ),
}


@dataclass(frozen=True)
class PollFrame:
    route: tuple[int, int]
    name: str
    seq: int
    sender: int
    target: int
    cmd_type: int
    wire: bytes
    evidence: str

    @property
    def hex(self) -> str:
        return self.wire.hex()


def build_poll(
    cmd_set: int,
    cmd_id: int,
    seq: int,
    *,
    sender: int = SOURCE_PC,
    target: int = TARGET_RC,
    cmd_type: int = CMD_TYPE_ACK,
    payload: bytes = b"",
    allow_t3_calibration_get: bool = False,
) -> PollFrame:
    """Build a read-only DUML poll frame with exact CRC.

    Raises PermissionError for any write or unknown command, including
    06/24.  T3 (06/38 calibration Get) needs ``allow_t3_calibration_get=True``
    because its semantics are derived from other models, not live-verified.
    """
    route = (cmd_set & 0xFF, cmd_id & 0xFF)
    if route in OWNER_GATED_WRITES:
        raise PermissionError(
            f"{route[0]:02x}/{route[1]:02x} is owner-gated (write); "
            "use build_simulator_mode_frame(..., owner_gate=True) explicitly"
        )
    if route not in READ_ONLY_POLLS:
        raise PermissionError(
            f"refusing to build non-allowlisted DUML command "
            f"{route[0]:02x}/{route[1]:02x}; only read-only polls allowed"
        )
    if route == (0x06, 0x38) and not allow_t3_calibration_get:
        raise PermissionError(
            "06/38 is optional T3 and not live-verified on RC-N3; pass "
            "allow_t3_calibration_get=True only after owner approval"
        )
    if payload:
        raise ValueError("read-only poll frames must have an empty payload")
    if cmd_type != CMD_TYPE_ACK:
        raise ValueError("read-only poll frames use cmd_type 0x40 (ACK)")
    if (target & 0xFF) not in ALLOWED_POLL_TARGETS:
        raise PermissionError(
            f"target {target:#04x} not allowlisted for RC-N3 read-only polls "
            "(allowed: 0x06, 0x0e)"
        )
    if (sender & 0xFF) not in ALLOWED_SENDERS:
        raise PermissionError(
            f"sender {sender:#04x} not allowlisted (allowed: 0x2a, 0x0a)"
        )
    name, evidence = READ_ONLY_POLLS[route]
    frame = Frame(
        sender=sender & 0xFF,
        receiver=target & 0xFF,
        seq=seq & 0xFFFF,
        cmd_type=cmd_type,
        cmd_set=route[0],
        cmd_id=route[1],
        payload=b"",
    )
    wire = encode(frame)
    return PollFrame(
        route=route,
        name=name,
        seq=frame.seq,
        sender=frame.sender,
        target=frame.receiver,
        cmd_type=frame.cmd_type,
        wire=wire,
        evidence=evidence,
    )


def build_rc_channels_poll(
    seq: int = 0x5300, *, target: int = TARGET_RC, sender: int = SOURCE_PC
) -> PollFrame:
    return build_poll(0x06, 0x01, seq, target=target, sender=sender)


def build_rc_detection_poll(
    seq: int = 0x5301, *, target: int = TARGET_RC, sender: int = SOURCE_PC
) -> PollFrame:
    return build_poll(0x06, 0x27, seq, target=target, sender=sender)


def build_rc_status_poll(
    seq: int = 0x500B, *, target: int = TARGET_RC, sender: int = SOURCE_PC
) -> PollFrame:
    return build_poll(0x06, 0x1E, seq, target=target, sender=sender)


def build_calibration_get_t3(
    seq: int = 0x5302,
    *,
    target: int = TARGET_RC,
    sender: int = SOURCE_PC,
    allow_t3_calibration_get: bool = False,
) -> PollFrame:
    return build_poll(
        0x06,
        0x38,
        seq,
        target=target,
        sender=sender,
        allow_t3_calibration_get=allow_t3_calibration_get,
    )


def build_simulator_mode_frame(
    enable: bool,
    seq: int,
    *,
    sender: int = SOURCE_PC,
    target: int = TARGET_RC,
    owner_gate: bool = False,
) -> PollFrame:
    """Build the owner-gated 06/24 01/00 write frame (offline bytes only).

    Refuses unless ``owner_gate=True``.  Refuses targets other than 0x06
    (roadmap explicitly forbids sending 06/24 to 0x0e).
    """
    if not owner_gate:
        raise PermissionError(
            "06/24 01/00 is a WRITE and requires explicit owner_gate=True; "
            "aircraft off/disconnected, baseline saved, always restore with 00"
        )
    if target != TARGET_RC:
        raise PermissionError("06/24 may only target 0x06 per roadmap T4")
    if (sender & 0xFF) not in ALLOWED_SENDERS:
        raise PermissionError(
            f"sender {sender:#04x} not allowlisted (allowed: 0x2a, 0x0a)"
        )
    payload = b"\x01" if enable else b"\x00"
    frame = Frame(
        sender=sender & 0xFF,
        receiver=target & 0xFF,
        seq=seq & 0xFFFF,
        cmd_type=CMD_TYPE_ACK,
        cmd_set=0x06,
        cmd_id=0x24,
        payload=payload,
    )
    return PollFrame(
        route=(0x06, 0x24),
        name=OWNER_GATED_WRITES[(0x06, 0x24)],
        seq=frame.seq,
        sender=frame.sender,
        target=frame.receiver,
        cmd_type=frame.cmd_type,
        wire=encode(frame),
        evidence="OWNER-GATED WRITE; roadmap §5 T4 / §6",
    )


# Roadmap T2 reference vectors (also asserted by tests).
T2_EXAMPLE_06_01 = bytes.fromhex("550d04332a06005340060138e5")
T2_EXAMPLE_06_27 = bytes.fromhex("550d04332a06015340062748aa")
T3_EXAMPLE_06_38 = bytes.fromhex("550d04332a060253400638f25f")
T4_EXAMPLE_06_24_ENABLE = bytes.fromhex("550e04662a060353400624010d68")
T4_EXAMPLE_06_24_DISABLE = bytes.fromhex("550e04662a060453400624005565")
