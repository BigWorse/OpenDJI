# Neo 2 / Bumblebee host-side HID descriptor and evdev validation

[Protocols and USB](README.md) · [All findings](../README.md) · [Discovery log](../FINDINGS_LOG.md)

Host-side validation tooling and evidence review for a Jumper Bumblebee
(EdgeTX USB Joystick mode) read over USB HID on DJI goggles. Scope: host
only — no device access, no RF, no RC injection, no arm encoding. All
descriptor and event-stream tests here are synthetic (**REPLAY**); no
hardware capture is claimed by the tests.

## Evidence matrix

| # | Claim | Label | Evidence | Limitation |
|---|---|---|---|---|
| E1 | N3 `0900` and G3 `1400`/`1600` kernels build in `CONFIG_USB_HID=1`, `CONFIG_HID_GENERIC`, `CONFIG_INPUT_EVDEV=1`, `CONFIG_INPUT_UINPUT=1`; no `CONFIG_INPUT_JOYDEV`, no `CONFIG_HIDRAW` | **STATIC** | Embedded `autoconf.h` via [USB host drivers](../digital-video/usb-host-driver-options.md) | Config-level fact for the named builds; not a Bumblebee enumeration |
| E2 | N3 external USB-C switches to host role and enumerates a self-powered gadget (`otg_state` 3→9, xHCI, 480 Mbps) | **LIVE** | [N3 USB host/OTG baseline](../digital-video/n3-usb-host-otg-baseline.md) (2026-12-22) | The gadget was a phone (CDC), not a HID radio; host mode drops ADB on the shared port |
| E3 | A Bumblebee in EdgeTX USB Joystick mode enumerates on a Xiaomi Alioth host (kernel 4.19) as `1209:4F54` "OpenTX Jumper Bumblebee Joystick", `hid-generic`, `/dev/input/event10`; evdev mapping `ABS_X/Y/Z/RX/RY/RZ/THROTTLE/RUDDER` = CH1..CH8; CH5 (`ABS_RY`) = SF latching switch (user-designated arm), CH6 (`ABS_RZ`) = SB 3-position switch; axes span 0..2048, center ≈1024 | **EXTERNAL** | Untracked local note `analysis/subagents/neo2-rc-spoof/bumblebee-hid-live-alioth.md` (2026-12-24, read via sysfs/getevent on Alioth) | Different host and kernel than N3/G3; the raw getevent log and descriptor dump are no longer present on disk; switch labels are user-confirmed, not independently verified |
| E4 | Bumblebee HID report descriptor: 24 buttons, 8 × 16-bit absolute axes (X, Y, Z, Rx, Ry, Rz, Slider, Dial) logical 0..2048, plus 8-bit battery strength (page `0x06` usage `0x20`) logical 0..100 → 20-byte input report | **EXTERNAL, unverified transcription** | 68-byte hex block in the same untracked note | See "Descriptor evidence status" below: the transcription contains three size-0 Logical Minimum items and differs from the canonical 71-byte EdgeTX layout; no raw binary capture is tracked anywhere in the repository; **no descriptor has ever been captured on N3/G3** |
| E5 | The 2026-12-26 USB evidence in the same untracked directory covers only the Neo 2 itself (DJI `2ca3:0020` lsusb) and passive DUSS/IF4 traffic (JSONL); it contains no Bumblebee HID data | **STATIC** (review of `analysis/subagents/neo2-rc-spoof/2026-12-26_neo2-usb-lsusb.txt` and `2026-12-26_neo2-if4-passive-6s.jsonl`) | This review, 2026-12-30 | Scoped to those two files |
| E6 | Host-side descriptor parser, strict report decoder, Bumblebee profile check and evdev stream validator implemented and passing 40 unit tests on independent synthetic descriptors and event streams | **REPLAY** | [`tools/controllers/hid_descriptor.py`](../../tools/controllers/hid_descriptor.py), [`tools/controllers/tests/test_hid_descriptor.py`](../../tools/controllers/tests/test_hid_descriptor.py) | Synthetic input only; validates tooling, not hardware |

## Descriptor evidence status

**No real Bumblebee report descriptor capture is tracked in this repository.**
The only descriptor-level evidence is the 68-byte hex transcription referenced
in E4, in a git-ignored local note. Parsed with the new tool it shows three
`size-0 Logical Minimum` items (`0x14` with no data byte) where the canonical
EdgeTX `HID_JOYSTICK_ReportDesc` uses `15 00` (71 bytes total), and a
different item ordering in the button section — consistent with hand
transcription errors, but unprovable without the raw capture, which is no
longer on disk. Tolerant parsing (mirroring Linux `hid-parser`, which reads a
size-0 global as 0) yields the E4 shape and passes the profile check; strict
parsing flags all three anomalies. Descriptor-level claims about real
hardware therefore remain **open** until a fresh raw capture (PC
`usbhid-dump`/`lsusb -v`, then N3 host mode) is validated with
`hid_descriptor.py profile`.

## What the host-side tool validates

[`tools/controllers/hid_descriptor.py`](../../tools/controllers/hid_descriptor.py)
(pure stdlib, no device access) provides:

- `parse` — HID short-item report descriptor parser with strict/tolerant
  modes; expands every input field (buttons, axes, other usages) with usage
  page/usage, logical range, bit offset/size and report ID; computes
  per-report-ID input report sizes; collects anomaly warnings (size-0
  logical minimum/maximum, logical max < min, zero report size/count,
  unbalanced Push/Pop, unsupported Array/Relative inputs). Signed semantics
  follow HID 1.11: logical/physical min/max item payloads are sign-extended
  per item size, a field is signed when its logical minimum is negative, and
  the decoder sign-extends such fields from two's complement (a one-byte
  `25 ff` logical maximum is −1, not 255 — unsigned 0..255 requires the
  two-byte `26 ff 00` encoding). Global Push/Pop implement a global-state
  stack; Constant inputs are padding (bits consumed, no fields). Limits:
  short items only, only Input reports decoded, Array/Relative inputs
  warned and skipped.
- `decode` — strict raw input report decoder: exact length required, unknown
  report IDs rejected, field values outside the descriptor logical range
  rejected (never silently clamped), signed fields decoded as two's
  complement.
- `profile` — objective check of a candidate descriptor against the Bumblebee
  reference profile (E4): button count, axis usages/ranges/bit sizes, battery
  field, input report size. Exit code 1 on any discrepancy.
- `HidStreamValidator` — timestamped evdev-style stream validator whose axis
  ranges, center and switch thresholds come from the parsed descriptor, not
  hardcoded constants. Enforced and tested behaviors:
  - axes normalized from the descriptor logical range (verified on 0..2048
    center 1024 and independently on 0..1023 center ≈512, 0..255 and signed
    −127..127);
  - SB three-position mode switch with debounce; thresholds scale with the
    descriptor range (quarter-span boundaries);
  - SF arm switch as **state only** (boolean vs descriptor mid; no edge,
    latch or action semantics; no auto-arm after reconnect);
  - aux/dial decoupling: aux axes (`ABS_THROTTLE`, `ABS_RUDDER`) are tracked
    separately and provably never influence stick/mode/arm outputs; aliased
    role mappings and role/aux overlaps are rejected at construction;
  - malformed events: out-of-range axis values rejected and counted, state
    untouched; unknown codes/kinds counted; key autorepeat ignored;
  - disconnect → immediate failsafe with cleared raw state; events after
    disconnect keep the failsafe; reconnect → fresh session, neutral axes
    until first event, arm off until the arm axis is observed again;
  - **inactivity is diagnostic only, never a failsafe**: evdev emits solely
    on value change, so silence cannot distinguish a held control from link
    loss. The validator reports `stale`/`last_event_age_ms` and always
    preserves the last known state (regression-tested with held roll + arm
    beyond the diagnostic threshold); only an explicit `disconnect()`
    fails safe. Link loss cannot be inferred from evdev silence.

Related companion work: the evdev-level `getevent` parser and canonical mapper
`tools/controllers/bumblebee_hid.py` with its 10 tests is included in this
integration branch (originally from local live-evidence branch
`backup/research-n3-firmware-premigration`); this tool complements it at the
descriptor/report level and with stream-robustness validation. The live
findings on that branch also record the 68-byte descriptor hex transcription
in `findings/controllers/neo2-rc-spoof-live.md`; it remains an unverified
transcription pending a fresh raw capture.

## Verification

```
python3 -m unittest discover -s tools/controllers/tests -p 'test_*.py' -v
# Ran 44 tests — OK (40 new hid_descriptor tests + 4 pre-existing rc_usb_probe tests)
python3 tools/controllers/hid_descriptor.py profile "<descriptor hex>"
```

## Remaining hardware gates

1. Capture the raw Bumblebee report descriptor on a PC host
   (`usbhid-dump -d` / `lsusb -v`) and run `hid_descriptor.py profile` +
   `parse --strict` on it; resolve the E4 transcription anomalies.
2. Enumerate the Bumblebee on N3 in host mode (props off, bench gates per
   [N3 USB host bench](../../docs/guides/n3-usb-host-bench.md)); confirm the
   evdev node, ABS mapping and 0..2048 range on the N3 kernel 5.4, and the
   SELinux label/permissions of the new `eventN` for the intended reader.
3. Measure VBUS/power behavior of the radio on the goggles port (no 5 V
   regulator in the N3 DT; self-powered vs hub).
4. Only then consider any consumer of the validated state; injection, arm
   encoding and RF remain out of scope for this track.
