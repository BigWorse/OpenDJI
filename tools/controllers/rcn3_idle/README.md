# RC-N3 idle-beep offline meter (`rcn3_idle`)

Safe/offline analyzer for RC-N3 (RC151B) inactivity-beep research. It parses
DUML logs/bytes, measures `06/1e` push intervals, audits TX routes, and gives
an explicitly **HYPOTHESIS** timing estimate from configurable family data
(default RC-N1/RC-N2 analogy: 5 min alert / 6 min auto-off).

**No automatic serial access.** No USB/pyusb import. No TX/mute/write path.
A guarded passive live sketch exists only behind both
`--passive-serial <dev>` and `--yes-passive-readonly`; it opens the device
`O_RDONLY` and only calls `os.read`. `--dry-run` never opens anything.

## Usage

Run from the repository root (no hardware):

```sh
# offline policy / forbidden-write list
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --list-policy

# offline dry run (no serial device opened)
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --dry-run --json

# replay our live logs or a new timestamped log
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --replay \
  /home/lenny/.opendji-safe/rc-n3-live-20261225/logs/01-probe.txt --json
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --replay \
  tools/controllers/rcn3_idle/tests/fixtures/02-sticks.txt

# render Tier A query frames offline (nothing is sent)
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --print-tier-a

# guarded passive live read (only with controller on + owner present):
#   requires BOTH flags; RX-only, no TX/write commands
python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py \
  --passive-serial /dev/ttyACM0 --yes-passive-readonly --duration 10
```

Useful options: `--family-json PATH` (custom `alert_seconds`,
`auto_off_seconds`, `alert_sigma_seconds`, `auto_off_sigma_seconds`),
`--elapsed-offset SECONDS` (time already elapsed before the first log event),
`--synthetic-step SECONDS` (spacing for untimestamped logs; marked synthetic),
`--max-malformed N` (default 0).

Timestamped log lines may start with `[12.345]`, `@12.345`, `t=12.345`,
a bare `12.345`, or an ISO timestamp. Event annotations:
`EVENT beep`, `EVENT auto-off` are recorded as observations;
`EVENT usb-drop`, `EVENT unexpected-beep`, `EVENT reboot`, `EVENT fault`,
`EVENT overheat`, etc. trigger stop conditions.

## Policy

Allowed read-only Tier A (STATIC/LIVE-verified):

| route | purpose |
|---|---|
| `00/01` | get-version |
| `09/2c` | TM identity field query |
| `06/01` | stick/status query |
| `06/27` | detection/buttons query |
| `06/1e` | status query / passive push `280a00006401` |

Forbidden / owner-gated unverified writes (must NOT be sent; any TX on these
is a stop condition): `06/f7`, `00/5a`, `00/45`, `06/48`, `06/24`, `00/8d`,
`06/03`, `06/77`, `00/07`/`00/08`/`00/09`/`00/0a`/`00/0c`, plus any
unclassified TX route. `00/0b` was a live-read date/time query in the old
proven session and is accepted only as observed legacy read-only in replay;
it is not Tier A for new sends.

## Tests

```sh
python3 -m unittest discover -s tools/controllers/rcn3_idle/tests -v
```

Fixtures under `tests/fixtures/` are copies of our live logs
(`01-probe.txt`, `02-sticks.txt`, `03-top-passive.txt`); the suite also checks
the external log directory if present. Test output is saved in
`test-results.txt`.
