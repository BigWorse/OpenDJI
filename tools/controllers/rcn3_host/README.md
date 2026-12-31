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
| `decoder.py` | Incremental DUML v1 stream decoder with early header CRC8 validation and resync; preserves raw wire bytes, source/target, seq/type/route and raw payload; classifies live `t=0x80` as reply, `t=0x20` as push, `t=0x40/0x42` as request, unknown types flagged; classifies `06/01`, `06/27`, `06/1e` live/public variants. |
| `polls.py` | Offline builder for exact read-only poll frames (`06/01`, `06/27`, plus observed `06/1e` and optional T3 `06/38`). Refuses writes; allowlists targets `0x06/0x0e` and senders `0x2a/0x0a`; `06/24` only with explicit `owner_gate=True` and target `0x06`. |
| `hid.py` | Pure-Python `VirtualJoystick` / `HIDReport` model (6 axes, 16 buttons, mode, flags, 16-byte portable report) with neutral-on-timeout watchdog; opt-in public 38 B axes (validated range) and 58 B mode/buttons mapping. |
| `uinput_backend.py` | Optional Linux uinput writer, **dry-run by default**; modern consistent `UI_DEV_SETUP` + `UI_ABS_SETUP` setup, injectable syscalls for fake-based tests, watchdog contract documented; never opened by CLI/tests. |
| `replay.py` | Offline parser/replayer for raw wire-hex fixtures, `WIRE` lines and log-format `RX`/`PUSH`/`TX` lines (log lines are re-encoded, not raw CRC captures). Reads only bounded regular files (`stat.S_ISREG`); devices/FIFOs/directories/symlinks to devices are rejected before `open`. |
| `cli.py`, `__main__.py` | CLI: `--replay <log/fixture>`, `--dry-run` (informational marker; always offline), `--emit-polls`, `--json`, `--timeout`, optional unverified-public-mapping opt-in. Shows per-message joystick steps, active-before-timeout state and explicit timeout-neutral state. |
| `fixtures/` | **Reconstructed** wire fixtures from our 2026-12-25 logs, **synthetic** public-layout fixtures, log-style excerpt, resync fixture. |
| `tests/` | Stdlib `unittest` suite (60 tests). |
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
stderr. No serial/USB module (`pyserial`, `pyusb`) is imported. `--dry-run` is
an informational marker: this build never opens a backend regardless of it.

## Evidence labels

### LIVE (observed on our RC-N3 bottom port, 2026-12-25 logs)

- `06/01` sent to `0x06`/`0x0e` was answered by `0x0e` with **25 B**
  `00000004000004000004000004000004000004000004000004`.
- `06/27` sent to `0x06`/`0x0e` was answered by `0x06` or `0x0e` with **45 B**
  `002000000038084708e707c70747070000100017...`. Payload **byte 11 varied
  `0xc7`/`0xc8`** and **byte 19 varied `0x17`/`0x18` independently** across
  log samples (`c7/17`, `c8/18`, `c7/18`); both are exposed as LIVE
  observation-only candidates, not semantic fields.
- `06/1e` arrives as a ~1 Hz push from `0x06` to `0x0a`, type `0x20`,
  seq `0x0001`, **6 B** `280a00006401`; a `06/1e` query produced the same push,
  not a 19 B status reply.
- Live replies use **`t=0x80`** (classified `reply`), live pushes use
  **`t=0x20`** (classified `push`), requests use `t=0x40/0x42`
  (`request`); unknown `cmd_type` values are flagged `unknown_cmd_type`.
- `0x06` and `0x0e` are not interchangeable in this firmware (routing is
  preserved by the decoder).
- No `06/24`, calibration setter, loader/OTA, top-port iAP or unknown command
  was sent.

### STATIC (repo codec / roadmap / offline artifacts)

- DUML v1 framing and CRC are reused from `tools/duml/duml/frame.py`:
  `55 | len+ver(2) | crc8 | src | dst | seq(2 LE) | type | set | id | payload | crc16 LE`.
  Our `StreamDecoder` validates header CRC8 as soon as 4 header bytes exist,
  **before** waiting for the claimed total length, and scans ahead for a
  complete CRC-valid frame when a false `0x55` has a valid CRC8 plus a long
  claimed length. It therefore recovers both bogus-CRC8 and valid-CRC8/long
  false syncs without swallowing the following valid frame. (The shared
  `frame.py` `decode_stream` was left unchanged.)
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
  With opt-in: 38 B axes require all five values inside ~364..1684 (all-zero
  or out-of-range rejects the update instead of clamping to full deflection);
  58 B mode (`0x00/0x10/0x20` -> 0/1/2) and public button bits are mapped
  while preserving axes.
- Fixtures under `fixtures/live_wire_20261225.txt` are **reconstructed** by
  re-encoding logged fields/payloads with the shared codec (the logs contain
  no raw RX wire/CRC); `fixtures/public_claim_layout_wire.txt` is
  **synthetic**. They test decoder plumbing, not independent hardware CRC or
  offset proof. Log-style replay re-encodes RX fields and does not verify the
  original capture CRC.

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
  known (only observation-only varying bytes 11/19 in 45 B); the decoder
  preserves raw bytes/source/target and flags them.
- Public 38 B/58 B/19 B layouts are from public projects/claims and have not
  been reproduced on our firmware; candidate offsets are not locked in as
  truth, and fixtures built from the same table cannot independently validate
  them.
- Whether `06/24 01` changes our reply formats/lengths is untested
  (HYPOTHESIS); exact effect on radio/pairing state is unknown → owner gate.
- The Linux uinput backend's non-dry-run path uses modern `UI_DEV_SETUP` +
  `UI_ABS_SETUP` (`0x401C5504`) and is tested only with fake/injected
  syscalls; it has not been exercised against a real kernel device and is
  never used by CLI/tests. It has no timer: a real caller must call
  `joystick.tick()` / `emit()` (or `emit_tick()`) periodically even when no
  DUML frames arrive, to enforce neutral-on-timeout.
- Virtual joystick report format is this package's portable 16-byte model,
  not a finalized OS HID descriptor; actual uinput/ViGEm/BLE-HID mapping is a
  later step after T2/T4 yields verified fields.
- Risk reminder: T4 `06/24` may affect radio/pairing state; virtual HID/spoof
  can violate warranty/ToS and be flagged by anti-cheat. Never use virtual
  HID against online/anti-cheat games; no flight tests, aircraft off, props
  off.

## Tests

```sh
python3 -m unittest discover -s tools/controllers/rcn3_host/tests -v
```

Result: **60 tests OK** (saved in `test-output.txt`), covering CRC/poll
vectors including the external toolya vector, live reply/push/unknown
classification, early-CRC8 resync (false sync with plausible header both
whole-buffer and byte-by-byte, CRC8/CRC16 errors, bad version/short length,
truncated completion/reset), live 25/45/6 B including both byte-11 and
byte-19 variations, public 38/58/19 B and opt-in validation/58 B mapping,
CLI opt-in active/timeout reporting, watchdog neutral behavior, owner-gate
refusals, fake-syscall uinput setup (`UI_ABS_SETUP=0x401C5504`), dry-run
`os.open` prohibition, and source-tree import scan for serial/USB/socket/
subprocess.
