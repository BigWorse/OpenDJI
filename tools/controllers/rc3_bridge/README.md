# rc3_bridge

Offline, stdlib-only reference implementation for the FPV RC3 13-byte stick
payload to HID report bridge on rooted Goggles 3/N3. No hardware/device access
is implemented.

* `REPORT.md` — evidence-tagged layout, compatibility matrix, safety, next
  owner-gated bench test.
* `DESIGN_FUNCTIONFS_LDPRELOAD.md` — design sketch only.
* `rc3_protocol.py`, `hid_map.py`, `simulator.py`, `compat_matrix.py` — code.
* `tests/test_rc3_bridge.py` — synthetic tests; saved output in
  `tests/test-output.txt`.

```sh
python3 -m unittest discover -s tools/controllers/rc3_bridge/tests -v
python3 -m rc3_bridge matrix              # from tools/controllers on PYTHONPATH
python3 -m rc3_bridge decode-stick <hex>  # offline hex decode
```

Safety: do not deploy to goggles/controllers without explicit owner approval,
props off, aircraft disconnected, and a verified stock restore.
