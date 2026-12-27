# RC-N3 mobile bridge prototype (offline)

Offline/static prototype for Track 2: RC-N3 bottom-port CDC-ACM/DUML ->
Android USB-OTG -> BLE-HID/ESP32 bridge.

No hardware is touched. There is no serial/USB/BLE/hardware code and no DUML
transmit path in this directory. In particular `06/24 01` is owner-gated and
is never sent or implemented here.

- Design, protocol contract, Android limitations and owner gates:
  [`DESIGN_AND_RISK_REPORT.md`](DESIGN_AND_RISK_REPORT.md)
- Saved offline test run: [`TEST_RESULTS.txt`](TEST_RESULTS.txt)

## Run offline tests

```sh
# from the worktree root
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
`BUTTONS_UNMAPPED`), PUBLIC_CLAIM 38 B / 58 B frames mapping through the
default calibration, and the 250 ms watchdog returning to neutral.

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
| `rcn3_duml.py` | Stream parser + RC-N3 `06/01`, `06/27`, `06/1e` decoders with LIVE/PUBLIC_CLAIM separation |
| `hid_mapper.py` | Calibration, 17-byte HID report, watchdog mapper, offline simulator |
| `rcn3_hid_protocol.h` | Portable C header matching the HID report contract |
| `simulate.py` | Offline fixture -> report demo |
| `fixtures/frames.json` | Nine deterministic fixtures (LIVE + PUBLIC_CLAIM) |
| `tests/` | 31 offline unit tests + C header smoke test |
