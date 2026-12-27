# RC-N3 DUML input → host-side virtual joystick (offline/static)

**Status:** offline/static only. **No hardware, USB, serial port, ADB or
`/dev/uinput` device is opened by this package, its CLI or its tests.**
Live T2/T4 against RC-N3 require an explicit **owner gate**.

This track implements the safe PC/HID part of the RC-N3 roadmap (§4–§7):
decode local DUML streams, build read-only poll frames, expose a portable
virtual joystick/HID-report model with a neutral-on-timeout watchdog, and
replay local log/fixtures offline. It deliberately **does not guess** field
mappings that have not been verified by moving sticks/buttons.

## Files

| Path | Purpose |
|---|---|
| `duml_bridge.py` | Reuses the repo codec `tools/duml/duml/frame.py` (no second CRC implementation). |
| `decoder.py` | Incremental DUML v1 stream decoder with CRC/resync; preserves raw wire bytes, source/target, seq/type/route and raw payload; classifies `06/01`, `06/27`, `06/1e` live/public variants. |
| `polls.py` | Offline builder for exact read-only poll frames (`06/01`, `06/27`, plus observed `06/1e` and optional T3 `06/38`). Refuses writes; `06/24` only with explicit `owner_gate=True` and target `0x06`. |
| `hid.py` | Pure-Python `VirtualJoystick` / `HIDReport` model (6 axes, 16 buttons, mode, flags, 16-byte portable report) with neutral-on-timeout watchdog. |
| `uinput_backend.py` | Optional Linux uinput writer, **dry-run by default**; never imported/opened by tests or CLI. |
| `replay.py` | Offline parser/replayer for raw wire-hex fixtures, `WIRE` lines and log-format `RX`/`PUSH`/`TX` lines. |
| `cli.py`, `__main__.py` | CLI: `--replay <log/fixture>`, `--dry-run`, `--emit-polls`, `--json`, `--timeout`, optional unverified-public-mapping opt-in. |
| `fixtures/` | Wire fixtures reconstructed from our 2026-12-25 logs, synthetic public-layout fixtures, log-style excerpt, resync fixture. |
| `tests/` | Stdlib `unittest` suite (42 tests). |
| `test-output.txt` | Saved test run output. |

## Usage (offline only)

```sh
# from repo root:
PYTHONPATH=tools/controllers python3 -m rcn3_host \
  --replay tools/controllers/rcn3_host/fixtures/live_wire_20261225.txt --dry-run

PYTHONPATH=tools/controllers python3 -m rcn3_host --emit-polls --dry-run

PYTHONPATH=tools/controllers python3 -m rcn3_host \
  --replay tools/controllers/rcn3_host/fixtures/log_style_rx.txt --dry-run --json
```

The CLI has no serial-port option and always prints the owner-gate warning to
stderr. No serial/USB module (`pyserial`, `pyusb`) is imported.

## Evidence labels

### LIVE (observed on our RC-N3 bottom port, 2026-12-25 logs)

- `06/01` sent to `0x06`/`0x0e` was answered by `0x0e` with **25 B**
  `00000004000004000004000004000004000004000004000004`.
- `06/27` sent to `0x06`/`0x0e` was answered by `0x06` or `0x0e` with **45 B**
  `002000000038084708e707c80747070000100018...` (byte 19 observed as
  `0x17`/`0x18`).
- `06/1e` arrives as a ~1 Hz push from `0x06` to `0x0a`, type `0x20`,
  seq `0x0001`, **6 B** `280a00006401`; a `06/1e` query produced the same push,
  not a 19 B status reply.
- `0x06` and `0x0e` are not interchangeable in this firmware (routing is
  preserved by the decoder).
- No `06/24`, calibration setter, loader/OTA, top-port iAP or unknown command
  was sent.

### STATIC (repo codec / roadmap / offline artifacts)

- DUML v1 framing and CRC are reused from `tools/duml/duml/frame.py`:
  `55 | len+ver(2) | crc8 | src | dst | seq(2 LE) | type | set | id | payload | crc16 LE`.
- T2 poll vectors (exact bytes, CRC verified by tests):
  - `06/01` seq `0x5300`: `550d04332a06005340060138e5`
  - `06/27` seq `0x5301`: `550d04332a06015340062748aa`
- T3 optional Get vector (`06/38` seq `0x5302`):
  `550d04332a060253400638f25f` (builder requires
  `allow_t3_calibration_get=True`).
- Public claims (not reproduced on our unit) are exposed only as labelled
  `PUBLIC_CLAIM_UNVERIFIED` candidates:
  - `06/01` 38 B: five `uint16 LE` at payload offsets 13/16/19/22/25, idle
    1024, range ~364..1684.
  - `06/27` 58 B: mode byte 28, buttons byte 29.
  - `06/1e` 19 B: battery percent byte 15.
- Live 25 B/45 B/6 B payloads have **no** evidence-backed semantic fields
  yet; `fields` is empty and all bytes stay raw + flagged. Unverified public
  candidates never move the joystick unless the caller explicitly passes
  `--allow-unverified-public-mapping` (and live formats still stay unmapped).

### HYPOTHESIS (explicitly unproven)

- `06/01` 25 B may be a compact status + repeated channel entries in
  non-simulator/Sparrow2 mode; `06/27` 45 B bytes 5–19 may include
  mode/buttons; `06/1e` 6 B may encode ~2600 mV / 100 % / status.
- `06/24 01` (simulator/fast input mode) is the leading hypothesis for why
  our replies differ from public 38 B/58 B formats; target routing/firmware
  revision may also contribute.
- Public axis/button role assignments are unverified on our firmware.

## Exact next safe live tests (owner gate required)

**Preconditions for all:** aircraft off/disconnected (props off), only the
bottom CDC-ACM port used for DUML, top port passive/untouched, other DJI
devices untouched, bounded session duration, save complete logs, no unknown
commands, no OTA/loader, no pairing/calibration writes, no USB descriptor
changes. Live tools are **not implemented** here; these are instructions for
a separately owner-approved pass.

### T1 — Passive listen (RX only)

Read `/dev/ttyACM0` at 115200 8N1 for 10–15 s without sending anything. Expect
~1 Hz `06/1e` 6 B `280a00006401` from `0x06` to `0x0a` and no other frames.
Stop if USB re-enumerates, top port gets traffic, or any DJI device changes
state.

### T2 — Read-only stick/button correlation

Send only these already-proven read-only polls at ~20 Hz for 5–10 s per
single control movement (left X, left Y, right X, right Y, wheel,
S/N/C mode, Fn, photo/rec, pause); the owner moves one control at a time and
each response is saved with timestamp + movement label.

- `06/01` seq `0x5300`: `550d04332a06005340060138e5`
- `06/27` seq `0x5301`: `550d04332a06015340062748aa`

Do not switch target between `0x06`/`0x0e` within one series. Expected:
valid replies with current sizes (25 B / 45 B) and some bytes correlating
with movement/buttons. If nothing changes, that is evidence `06/24 01` or a
different target/mode may be needed — do **not** send writes yet. Stop on
bad CRC/no reply/unexpected source/length change/disconnect.

### T3 — Optional read-only calibration Get (`06/38`)

Only after T2, optional: send **one** `06/38` Get seq `0x5302`
(`550d04332a060253400638f25f`), wait 200 ms, do not loop. Expect a short
status reply or error/no reply. Stop on nonzero status, unexpected long
payload, or if `06/01` stops replying. Never send a calibration setter.

## Owner gate for `06/24 01` / `06/24 00`

`06/24` is a **WRITE** and is refused by default:
`build_poll(0x06, 0x24, ...)` raises; only
`build_simulator_mode_frame(..., owner_gate=True)` (target `0x06` only) can
emit bytes. Do not send it without explicit owner approval.

If and only if T2/T3 do not yield usable axes, and the owner approves:

1. Save T1/T2 baseline; verify `06/01`/`06/27` replies and `06/1e` push.
2. Enable (seq `0x5303`):
   `550e04662a060353400624010d68` (payload `01`).
3. Wait 200–500 ms; listen passively 2 s; poll `06/01` + `06/27` per T2 for
   5 s. Expected: ACK/status and/or switch to 38 B/58 B or higher-rate stream
   with correlated stick data. If nothing changes, stop — no loops, no
   `0x0e` target without a new gate.
4. **Always restore** with `06/24 00` (seq `0x5304`):
   `550e04662a060453400624005565`. Wait 200–500 ms; verify `06/1e` push and
   baseline `06/01`/`06/27` format return. If restore fails, close the port,
   let the unit rest, do not retry blindly, escalate to owner.
5. Stop immediately on USB disconnect, missing ACK, `06/1e` stopping, top-port
   activity, radio/pairing-state change, or failed restore. Never send
   repeated `01` or other payloads; never target `0x0e`.

## Known uncertainties / limitations

- Live 25 B `06/01`, 45 B `06/27`, 6 B `06/1e` field semantics are **not**
  known; the decoder preserves raw bytes/source/target and flags them.
- Public 38 B/58 B/19 B layouts are from public projects/claims and have not
  been reproduced on our firmware; candidate offsets are not locked in as
  truth.
- Whether `06/24 01` changes our reply formats/lengths is untested
  (HYPOTHESIS); exact effect on radio/pairing state is unknown → owner gate.
- The Linux uinput backend's non-dry-run path is untested against the kernel
  and is intentionally unused by tests/CLI; dry-run is the default.
- Virtual joystick report format is this package's portable 16-byte model,
  not a finalized OS HID descriptor; actual uinput/ViGEm/BLE-HID mapping is a
  later step after T2/T4 yields verified fields.
- Never use virtual HID against online/anti-cheat games; no flight tests.

## Tests

```sh
python3 -m unittest discover -s tools/controllers/rcn3_host/tests -v
```

Result: **42 tests OK** (saved in `test-output.txt`), covering CRC/poll
vectors, stream resync (garbage + corrupted CRC + byte-by-byte split),
live 25/45/6 B, public 38/58/19 B, replay fixtures/log parser, timeout/watchdog
neutral behavior, owner-gate refusals, and that the dry-run uinput backend
never calls `os.open` and no serial/USB modules are imported.
