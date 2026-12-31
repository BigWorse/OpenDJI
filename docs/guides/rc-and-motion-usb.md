# Controllers on USB, and what the radio can add

Two scripts for an evening with the RC 2, an RM-series controller and the RC
Motion 3 attached to a Linux box, plus the goggles for the radio half.

```sh
python3 -m venv ~/venvs/dji-rc && ~/venvs/dji-rc/bin/pip install pyusb
PY=~/venvs/dji-rc/bin/python

$PY tools/controllers/rc_usb_probe.py list              # descriptors, no I/O
$PY tools/controllers/rc_usb_probe.py duml --wait 1.2   # handshake + versions
$PY tools/controllers/rc_usb_probe.py listen 20 --out rc2.jsonl
$PY tools/controllers/rc_usb_probe.py raw 30 --out motion3.bin
```

`list` only walks descriptors; `duml`, `listen` and `raw` read from the vendor
interface using pyusb's `timeout=` keyword. Probe versions that passed
`timeout_ms=` instead raised `TypeError` on every read, swallowed by the read
loop, so a `0 frames` / `0 byte` / `(no response)` result captured with those
versions means the probe was broken, not that the device was silent — re-run
with the fixed probe before drawing conclusions from such a capture.

## What each controller should look like

| Device | USB ID | Interfaces | What the vendor interface carries |
|---|---|---|---|
| RC 2 (`rc331`, QCS5430) | `2ca3:1021` | IF0 vendor bulk (subclass `0x43`), IF1 MTP, IF2 ADB stays offline | DUML: heartbeats `00/81`, `00/82`; `00/00`, `00/01`, `00/09`, `00/42` answer `0x01` |
| RM-series smart controller | `2ca3:1023` | vendor bulk, EP `0x02`/`0x83` | DUML carrying stick positions |
| RC Motion 3 (observed 2026-12-25) | `2ca3:1021` (same PID as RC 2; disambiguate by interfaces) | IF0 `ff/43/01` bulk EP `0x01` OUT / `0x81` IN, maxpkt 64; IF1 `ff/43/01` no endpoints; full speed 12 Mbps; `iProduct` `USB Composite Device`, `iSerial` `123456789FEDCBA` | No response to DUML `0x0A -> 0x0D` probes `00/00`, `00/01`, `00/09`, `00/42` (a historical `00/0B` was also sent then; now forbidden/refused — do not repeat) ; `listen` 5 s = 0 frames — use `raw`/`usbmon` |
| Goggles (stock) | `2ca3:0020` | RNDIS + mass storage + DUML + ACM when rooted | DUML to `0x1C`/`0xBC` |

`duml` sends from `0x0A` (PC) to `0x0D` (RC). It only sends the read-only
allowlist (`00/00`, `00/01`, `00/09`, `00/42`); `00/0B` is
`uav_general_set_reboot_device` / "Reboot Chip" and is **refused** (the old
"date/time" label in historical logs was wrong; never send it as a probe). A
single `0x01` byte back is the "not authorised" answer, not a failure — the
interface still answers, which is what `dji-rc-joystick` exploits to read
sticks without root.

## Motion 3

Observed on 2026-12-25 (Motion 3 powered and linked to N3): `2ca3:1021`,
`iProduct: USB Composite Device`, `iSerial: 123456789FEDCBA`, `bcdDevice
0x0404`, full speed 12 Mbps, two `ff/43/01` interfaces — IF0 with bulk
`0x01`/`0x81` maxpkt 64, IF1 with no endpoints. Unlike RC 2 there is no
MTP/ADB interface. An earlier `rc_usb_probe.py --pid 0x1021 duml` run sent the
`0x0A -> 0x0D` probes (`00/00`, `00/01`, `00/09`, `00/42`, and a historical
`00/0B` now classified as forbidden reboot) and got no response; `listen 5`
saw 0 frames. Do not repeat `00/0B`; the current tool refuses it. **Public protocol notes** (see
[`findings/protocol/controller-gfsk-public-refs.md`](../../findings/protocol/controller-gfsk-public-refs.md))
show Motion 3 is instead addressed as DUML target **`0x06`** with heartbeats
`00/81`/`00/82` (containing `rc3221`) and the stick set: `06/F5` (status +
trigger/joy X/joy Y), `06/38` calibration, `06/7B` buttons/wheel,
`06/B1`/`03/2B` IMU. The target `0x0D` probe was therefore aimed at the RC 2
address; probe `0x06` first next time. RC-N3 uses `2ca3:1020` (iAP +
LogicLink upper port) and a CDC ACM DUML port (`06/01` axes, `06/27` mode/
buttons, `06/1E` status, `06/24 01` fast mode).

The same link was visible on N3 (`e3t_zv300` build `38448`) in
`/blackbox/system/system.log`: `gfsk_agent` logs a connected peer
`rc[7E7XM2J0031K3B, aaf79afe, 1]`, `gfsk_stick_fwd, freq: ~198 Hz, stick
mode: 6`, frequency mode 14 with two carriers (`2407 MHz / 10 MHz` and `2469
MHz / 8 MHz`), and `peer_dev tag=period, sn/hash-id/type/model/sta
[7E7XM2J0031K3B, aaf79afe, 6, 1, 1]`. N3 debug props for raw GFSK tracing:
`dbg.gfsk_msg_rc_gls`, `dbg.gfsk_msg_gls_rc`, `dbg.gfsk_dump_all_hb` (set to
`1`; non-persistent, restore to `0` after a bounded capture).

Useful first steps:

1. `raw 30 --out motion3_idle.bin` with the controller untouched.
2. `raw 30 --out motion3_move.bin` while moving it.
3. Compare with `cmp -l` or the byte-histogram in the JSONL timing file: a
   stream that changes with motion is the payload; a stream that does not is
   housekeeping.
4. If no USB frames appear, capture host enumeration/vendor requests with
   `usbmon`/tshark and use the N3 GFSK log/debug trace as the ground truth.

If it enumerates with an ID not in the table, `list` still prints the full
descriptor tree, which is what identifies the interface worth dumping.

## Radio half

```sh
python3 sdr/rc_link_capture.py plan --freq 2440        # NF code arithmetic
python3 sdr/rc_link_capture.py snapshot                 # current RF/RXDFE regs
python3 sdr/rc_link_capture.py run --freq 2440 --bytes 0x100000
python3 sdr/rc_link_analyze.py artifacts/rc-link/capture.iq
```

`plan` is pure arithmetic from the L1C band table: band 1 is NF 1001–1200 at
2400.5–2599.5 MHz in 1 MHz steps, so 2440 MHz is NF 1041.

`snapshot` and `run` need a `die_probe` session that is already running; they
never flash, reboot or touch `/system`. They also do **not** switch frequency —
the register that selects band and NF on RXDFE is not verified, so every capture
is written with a JSON sidecar recording both the requested frequency and the
NF code, and marked `"applied": false`.

The analyser is the part that already works on any capture: DC removal,
spectrum peak, occupied bandwidth, burst count/length/duty, and a baud range
derived from the occupied bandwidth (`BW ≈ Rs·(1+h)`, h in 0.25–0.6). On a
synthetic 2.048 MBd GFSK signal with h = 0.3 it reports 2.64 MHz occupied and
1.65–2.11 MBd, which brackets the truth.

## Why the radio half matters

USB gives identity, versions, settings traffic and — on the RM-series — stick
positions. It never gives the air protocol: hopping, GFSK framing and timing
between controller and aircraft. That only exists on the air, and the goggles
are the one device in this repository that can receive band 1 at 1 MHz
granularity.

## Sources

- `whitelewi1-ctrl/dji-rc2-research` — RC 2 descriptors, DUML replies, WiFi ports 8901/8902/40007/40009, Assistant firmware cache (`IM*H`, `PRAK`).
- `gregszero/dji-rc-joystick` — RM-series vendor bulk EP `0x02`/`0x83`, sticks over DUML, `uinput`.
- `o-gs/dji-firmware-tools` — DUML framing and CRCs (the same code this repo's `tools/duml` derives from).
- `samuelsadok/dji_protocol`, `sworrl/GlassFalcon` — DUML framing background, per-airframe opcodes.

