# rc-gfsk-fpv3-sim — nRF52840 RC simulator for the FPV3 GFSK control link

Bare-metal firmware for a **Seeed XIAO nRF52840** that plays the RC side of the FPV3
2.4 GHz GFSK control link (Goggles 3 `ZV902` fw `01.00.1600` + Avata 2 `wa520`).
Protocol notes and observed values: [`../../findings/rc-gfsk-fpv3-sim.md`](../../findings/rc-gfsk-fpv3-sim.md).

It completes the RC handshake, answers the goggles' 10-byte polls with the 21-byte `ver1`
reply carrying the 13-byte **S13** stick/button block (and the `0x0605` calibration block
while a calibration page is open), and is driven over USB CDC.

## Files

| file | role |
|---|---|
| `sniffer_main.c` | main firmware: RC handshake/replies, S13 builder, 0x0605 calibration stream, serial console |
| `sniffer_core.c/.h`, `crypto_sim.c/.h` | crypto helpers (AES-CCM / key schedule used by the RC frames) |
| `hw_nrf52840.c`, `hw.h`, `nrf52840.h`, `board.h` | nRF52840 RADIO (2.4 GHz GFSK), timers, GPIO, USB |
| `usb_cdc.c/.h`, `startup.c`, `libc_min.c`, `string_min.h` | USB CDC console, vector table, minimal libc |
| `nrf52840_bl.ld`, `nrf52840.ld` | linker scripts |
| `build_xiao.py`, `build_zig.py`, `Makefile` | build scripts (zig cc cross-compile) |
| `diag_main.c`, `fastscan_main.c`, `scan_main.c`, `swd_main.c` | auxiliary variants (diagnostics / scanning) |

## Build

Requires Python 3 and `zig` (0.17.x) — set `ZIG` in `build_xiao.py` if it is not in the
default path.

```sh
python build_xiao.py
# -> build/sniffer_xiao.uf2 / .bin / .elf
```

## Flash

1. Put the XIAO in UF2 bootloader: send `1` on the USB serial console (or double-tap reset).
2. A `UF2` drive appears; copy `build/sniffer_xiao.uf2` to it. The board reboots into the app.

## Serial console (USB CDC, 115200 baud)

The console takes one command per line. `?` prints the command list, `S` prints counters and
`Z` prints the simulator report (`SIM on=...`, `SIM2 ...`, `SIMK iv ... s13 ...`).

| command | meaning |
|---|---|
| `V<ch>,<val>` | set channel `ch` (0=roll, 1=pitch, 2=throttle, 3=yaw, 4=mode switch, 5=C2) to a CRSF-style `val` |
| `3` / `4` | stick mode 3 (Avata 2: 364..1024..1684) / mode 4 (O3: 192..992..1792) |
| `i<idx>` | CRSF channel used for the wheel (default CH9) |
| `o<ms>` | `0x0605` cadence in ms (default 60) |
| `1` | enter UF2 bootloader |
| `0` | USB soft reset (does not re-enumerate reliably; prefer a cable replug) |
| `S` / `Z` | print counters / simulator report (`cst=` is the calibration-on flag) |

Channel values are CRSF-style 172..992..1811; the firmware maps them into the active stick
mode's 11-bit axis scale. `V4` is the 3-position mode switch (200=S, 992=N, 1800=M); `V5` is C2
(200=down, 992=mid, 1800=up). The `V` command is a debug/test injection — with CRSF input
enabled the channels can also come from a real RC-style channel stream.

## Notes

- Bench use only; restrain the aircraft. The N inner-eight gesture and the M throttle-low +
  C2-down gesture both start the motors (see the findings doc).
- The simulator picks the stick mode from the goggles' poll byte (`0x33` Avata 2 -> mode 3,
  `0x58` O3 -> mode 4) and reconnects by itself after a mode change.
