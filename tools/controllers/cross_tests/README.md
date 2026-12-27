# RC-N3 / RC3 cross-track offline tests

Offline integration checks for the six controller/RC-N3/RC3/goggles tracks.
They import the pure-Python modules only; no serial port, USB device, ADB
device, socket, uinput node or hardware path is opened.

Run from the repository root:

```sh
python3 -B -m unittest discover -s tools/controllers/cross_tests -p 'test_*.py' -v
# or:
sh tools/controllers/cross_tests/run_tests.sh
```

## What is checked

- Shared 2026-12-25 live wire fixture decodes identically in the host, mobile
  and idle-beep tracks; LIVE 25/45/6 B payloads never get guessed axes/buttons.
- Host and idle-beep read-only Tier A poll frames for `06/01`, `06/27`, `06/1E`
  are byte-identical and accepted by the idle TX audit.
- Forbidden routes (`00/0B`, `06/24`, `06/F7`, `00/5A`, `00/45`, `06/48`,
  `06/2F`, ...) are blocked consistently; `06/24` is owner-gated, only targets
  `0x06`, and is still classified as forbidden by the TX audit.
- Historical `01-probe.txt` contains the mislabeled `00/0B` reboot TX and is
  flagged as a stop condition; no `06/24` or `06/2F` TX exists in the logs.
- Watchdogs in the host, mobile and RC3-bridge implementations force neutral
  on timeout; stale/backwards time is rejected; mode 6 (Motion 3) never updates
  the RC3 gamepad.
- The 13-byte RC3 stick layout, 25-byte DUSS `06/05` frame and channel range
  agree between the RC3 bridge and the radio-spoof gap model.
- Goggles UI spoof emits control-neutral when unarmed, and the radio/air-relay
  tripwire shows zero radio API calls/TX frames.
- Production Python modules import no serial/USB/BLE/HID/socket/subprocess
  modules (AST scan).

## Evidence labels

`LIVE` = observed on own RC-N3/RC3 logs; `STATIC` = code/offline test; `PUBLIC`
or `EXTERNAL` = third-party/public claims; `HYPOTHESIS` = unverified design.
Live hardware testing remains owner-gated and is not performed by these tests.
