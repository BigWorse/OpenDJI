# rc3_bridge

Offline, stdlib-only reference implementation for the FPV RC3 13-byte stick
payload to HID report bridge on rooted Goggles 3/N3. No hardware/device access
is implemented.

Default behavior is strict RC3 gating: protocol mode 3 (`rc171`) only, flags
bit 0 clear, channels within the locally documented 364..1684 range, other0
payload signature rejected. PUBLIC hambats endpoints 192..1792 are explicit
diagnostic/calibration opt-in only. Mode 6 (Motion 3) is rejected by the RC3
HID mapper and requires a separate mapper.

* [`REPORT.md`](REPORT.md) — evidence-tagged layout, strict gating,
  compatibility matrix, safety, next owner-gated bench test.
* [`DESIGN_FUNCTIONFS_LDPRELOAD.md`](DESIGN_FUNCTIONFS_LDPRELOAD.md) — design
  sketch only (authenticated filesystem socket, external crash/exit supervisor
  + UDC failsafe).
* `rc3_protocol.py`, `hid_map.py`, `simulator.py`, `compat_matrix.py` — code.
* `tests/test_rc3_bridge.py` — synthetic + golden-vector tests; saved output in
  `tests/test-output.txt`.

```sh
python3 -m unittest discover -s tools/controllers/rc3_bridge/tests -v
python3 -m rc3_bridge matrix              # from tools/controllers on PYTHONPATH
python3 -m rc3_bridge decode-stick <hex>  # offline hex decode/classification
```

Safety: do not deploy to goggles/controllers without explicit owner approval,
props off, aircraft disconnected, external supervisor neutral/UDC failsafe,
and a verified stock restore + alternate recovery path.
