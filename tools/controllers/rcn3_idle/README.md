# RC-N3 idle-beep offline meter (`rcn3_idle`)

Safe/offline analyzer and guarded passive logger for RC-N3 (RC151B)
inactivity-beep research. It parses DUML logs/bytes, measures intervals between
observed canonical `06/1e` status pushes, audits every TX frame, and gives an
explicitly **HYPOTHESIS** timing estimate from configurable family data
(default RC-N1/RC-N2 analogy: 5 min alert / 6 min auto-off). Probabilities and
±windows use an arbitrary illustrative sigma (30 s), not calibrated
measurements.

**No automatic hardware access and no TX/write code path.** Offline file
readers accept ONLY bounded regular files (`stat.S_ISREG`); `/dev` character
devices, FIFOs, directories and symlinks to such targets are rejected before
`open`. Raw/incremental DUML parsers resynchronise past a false `0x55` with a
valid CRC8 plus long claimed length when a complete valid frame follows
(counted separately as a non-fatal `resync_skips`). No USB/pyusb/serial import. A guarded passive logger exists only behind
ALL of `--passive-serial`, `--yes-passive-readonly` and `--passive-log`; it opens
the port `O_RDONLY` and uses `os.read` only for device data. Host tty
termios/raw-mode changes are saved and restored, and may cause USB control
transfers depending on driver — the live mode is a **read-only data-plane**
(RX-only DUML, no DUML TX/writes), not side-effect-free in the USB-control
sense. `--dry-run` never opens hardware or writes a log.

## Usage

Run from the repository root (no hardware):

```sh
# offline policy / forbidden-write list
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --list-policy

# offline dry run plan (no serial/log/family file opened)
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --dry-run --json

# replay our logs/fixtures or a new timestamped log
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --replay \
  tools/controllers/rcn3_idle/tests/fixtures/02-sticks.txt --json
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --replay \
  tools/controllers/rcn3_idle/tests/fixtures/01-probe.txt --json
# NOTE: historical 01-probe fixture contains a forbidden TX on 00/0b and now
# exits 2 with stop=forbidden_write_tx:00/0b, safe=False, writes_detected=True.

# render validated Tier A query frames offline (nothing is sent)
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --print-tier-a

# guarded passive timestamped logger (controller on + owner present):
# requires ALL three flags; RX-only data-plane, no DUML TX/write commands
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py \
  --passive-serial /dev/ttyACM0 --yes-passive-readonly \
  --passive-log /tmp/opencode/rcn3-passive-$(date +%Y%m%d-%H%M%S).log \
  --passive-events /tmp/opencode/rcn3-events.txt \
  --duration 600
```

During a passive run, append observation events from another terminal; the
logger tails the regular event file and writes each line with monotonic + UTC
wall-clock timestamps:

```sh
echo "EVENT power-on" >> /tmp/opencode/rcn3-events.txt
echo "EVENT beep" >> /tmp/opencode/rcn3-events.txt
echo "EVENT auto-off" >> /tmp/opencode/rcn3-events.txt
```

The log format is:

```text
[mono=12.345678 wall=2026-12-27T12:00:12.345678+00:00] RX 06->0a seq=0x0001 t=0x20 0x06/0x1e [6B] 280a00006401
[mono=300.100000 wall=2026-12-27T12:05:00.100000+00:00] EVENT beep
```

Replay it afterward with `--replay <log> --json`; it is
`timestamps.complete_explicit=true` and `reliable_for_wall_clock=true` when
every frame/event has an explicit timestamp and timestamps are monotonic.
Prefer recording `EVENT power-on` (or start the log at power-on); if the log
starts later, pass `--elapsed-offset SECONDS` only if the pre-log elapsed time
is known. The anchor is the last `EVENT power-on`/`user-input`/`last-input` if
present, else the first observed record; it is not automatically idle time
since real power-on/last physical input.

Mixed explicit/untimestamped logs and non-monotonic timestamps are flagged and
trigger stop conditions (`mixed_timestamps`, `non_monotonic_timestamps`);
intervals are suppressed and probabilities/windows are `null` when
`reliable_for_wall_clock=false`. `--synthetic-step` marks untimestamped logs
synthetic.

## Policy

Allowed read-only Tier A (STATIC/LIVE-verified, shape-validated: only
`t=0x40`, observed `src`/`dst`, empty payload except `09/2c` selectors
`544d190500000000`/`544d190600000000`):

| route | purpose |
|---|---|
| `00/01` | get-version |
| `09/2c` | TM identity field query |
| `06/01` | stick/status query |
| `06/27` | detection/buttons query |
| `06/1e` | status query; passive 6 B push `280a00006401` observed |

Forbidden / owner-gated unverified writes (must NOT be sent; any TX on these
is a stop condition): `00/0b` (`uav_general_set_reboot_device` / o-gs "Reboot
Chip" — historical log mislabeled it date/time), `06/f7`, `00/5a`, `00/45`,
`06/48`, `06/24`, `00/8d`, `06/03`, `06/77`, `00/07`, `00/08`, `00/09`,
`00/0a`, `00/0c`, `00/0f`, `00/44`, `00/72`, `00/96`, `00/a5`, `00/de`,
`00/f4`, `06/06`, `06/19`, `06/2d`, `06/2f`, `06/3a`, `06/3d`, `06/46`,
`06/54`, `06/59`, `06/72`, `06/8d`, `06/f1`, plus any unclassified TX or
unapproved Tier A shape (wrong type/src/dst/payload). `writes_detected` /
`non_readonly_tx_detected` is true for any TX that is not approved read-only
(forbidden, owner-gated, unapproved, or unknown).

`06/1e` naming: observed canonical 6 B status push is only `HYPOTHESIS` as an
idle/auto-off proxy; a `06/1e` query can produce the same frame. Pushes within
3 s after a `06/1e` TX are tagged `poll_related` and excluded from passive
interval/timing analysis. Do not poll `06/1e` in timing sessions.

**Do NOT reuse old `probe_rcn3.py`:** it opens the serial port `O_RDWR` and
sends `00/0b` under a wrong "date/time" label (plus non-Tier-A extras). This
track intentionally has no active TX poller; Session 2 active Tier A polling is
owner-gated future work requiring a separate reviewed poller.

## Tests

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/controllers/rcn3_idle/tests -v
```

Fixtures under `tests/fixtures/` are copies of our historical live logs
(`01-probe.txt` contains the mislabeled forbidden `00/0b` TX; `02-sticks.txt`
and `03-top-passive.txt` are replay-safe); the suite also checks the external
log directory `/home/lenny/.opendji-safe/rc-n3-live-20261225/logs/` if present.
Test output is saved in `test-results.txt`.
