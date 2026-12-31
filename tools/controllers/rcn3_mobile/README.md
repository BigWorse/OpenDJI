# RC-N3 mobile bridge prototype (offline)

Offline/static prototype for Track 2: RC-N3 bottom-port CDC-ACM/DUML ->
Android USB-OTG -> BLE-HID/ESP32 bridge.

No hardware is touched. There is no serial/USB/BLE/hardware code, no
transport/TX path and no frame encoder exported by the production modules
(fixtures/tests import `encode` directly from `tools/duml` only to build
synthetic wire frames). In particular `06/24 01` is owner-gated and is never
sent or implemented here.

PUBLIC_CLAIM layouts (public 38 B / 58 B) are opt-in in `HidMapper`:
`allow_public_claim=False` is the default and fails safe to neutral; if
enabled for offline demos/tests, reports still carry `AXES_UNVERIFIED` /
`BUTTONS_UNVERIFIED` flags.

- Design, protocol contract, Android limitations and owner gates:
  [`DESIGN_AND_RISK_REPORT.md`](DESIGN_AND_RISK_REPORT.md)
- Saved offline test run: [`TEST_RESULTS.txt`](TEST_RESULTS.txt)

## Run offline tests

```sh
# from the repository root
python3 -m unittest discover -s tools/controllers/rcn3_mobile/tests -v
```

The C header smoke test compiles `tests/hid_header_smoke.c` with the local C
compiler if available; the Python tests otherwise run without any compiler or
third-party packages.

## Offline demo

```sh
python3 tools/controllers/rcn3_mobile/simulate.py
```

Shows LIVE 25 B / 45 B frames failing safe to neutral (`AXES_UNMAPPED` /
`BUTTONS_UNMAPPED`), the default mapper rejecting PUBLIC_CLAIM 38 B frames
to neutral, an explicit opt-in demo mapping 38 B / 58 B with UNVERIFIED flags,
and the 250 ms watchdog returning to neutral.

## Regenerate fixtures

```sh
python3 tools/controllers/rcn3_mobile/fixtures/build_fixtures.py
```

Fixtures are synthetic DUML v1 wire frames built with the repository codec;
LIVE payload hex comes from the 2026-12-25 read-only logs, PUBLIC_CLAIM
payloads are synthetic constructions of the public-claim layouts.

## Files

| File | Role |
|---|---|
| `rcn3_duml.py` | RX-direction stream parser + RC-N3 `06/01`, `06/27`, `06/1e` decoders with LIVE/PUBLIC_CLAIM separation, scan-ahead resync and `max_buffer >= MAX_FRAME` |
| `hid_mapper.py` | Calibration, 17-byte HID report, monotonic/finite watchdog mapper, opt-in PUBLIC_CLAIM guard, offline simulator |
| `rcn3_hid_protocol.h` | Portable C header matching the HID report contract, deadzone helper and struct-layout static asserts |
| `simulate.py` | Offline fixture -> report demo |
| `fixtures/frames.json` | Nine deterministic fixtures (LIVE + PUBLIC_CLAIM) |
| `tests/` | 49 offline unit tests + C smoke + cross-language C/Python parity probe |
