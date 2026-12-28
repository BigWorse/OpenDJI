#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_zig.py -- build the nRF52840 sniffer firmware with a portable
`zig cc` (no ARM toolchain install required).

    python build_zig.py            # -> build/sniffer.elf (+ .bin, .hex)
    ZIG=/path/to/zig python build_zig.py

It is a convenience wrapper around the same compile/link flags the Makefile
uses with arm-none-eabi-gcc, plus a built-in ELF->BIN/HEX converter (so no
objcopy is needed either).
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
SRCS = ["sniffer_core.c", "hw_nrf52840.c", "startup.c", "sniffer_main.c", "libc_min.c", "crypto_sim.c", "usb_cdc.c"]
LDSCRIPT = "nrf52840.ld"
OUT = "sniffer"

ARCH = ["-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4"]
CFLAGS = (ARCH + ["-O2", "-Wall", "-Wextra", "-Wno-unused-parameter",
                  "-DNRF52840_XXAA", "-ffreestanding", "-fno-common",
                  "-ffunction-sections", "-fdata-sections",
                  "-fno-strict-aliasing", "-std=c11", "-g3", "-I."])
LDFLAGS = ARCH + ["-nostdlib", "-nostartfiles", "-T", LDSCRIPT, "-Wl,--gc-sections"]


def zig_cmd() -> list:
    env = os.environ.get("ZIG")
    if env:
        return [env, "cc"]
    # 1) a real zig binary on PATH
    z = shutil.which("zig")
    if z:
        return [z, "cc"]
    # 2) the PyPI `ziglang` wheel
    try:
        import ziglang  # noqa: F401
        return [sys.executable, "-m", "ziglang", "cc"]
    except Exception:
        pass
    print("ERROR: no zig found. Install one of:\n"
          "  * put zig on PATH\n"
          "  * python -m pip install ziglang\n"
          "  * or use the Makefile with arm-none-eabi-gcc", file=sys.stderr)
    raise SystemExit(2)


def run(cmd):
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
    if p.stdout.strip():
        print(p.stdout, end="")
    if p.stderr.strip():
        print(p.stderr, end="", file=sys.stderr)
    if p.returncode != 0:
        raise SystemExit(f"command failed ({p.returncode}): {' '.join(cmd)}")


def elf_to_bin(path: str) -> tuple[bytes, int]:
    """Minimal ELF32 little-endian -> flat binary (loadable segments only)."""
    data = open(path, "rb").read()
    if data[:4] != b"\x7fELF":
        raise SystemExit("not an ELF file")
    e_entry, e_phoff = struct.unpack_from("<II", data, 24)
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 42)
    segs = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = \
            struct.unpack_from("<IIIIIIII", data, off)
        if p_type == 1 and p_filesz:          # PT_LOAD
            segs.append((p_paddr, p_offset, p_filesz, p_memsz))
    if not segs:
        raise SystemExit("no loadable segments in ELF")
    base_addr = min(s[0] for s in segs)
    top = max(s[0] + s[3] for s in segs)
    flat = bytearray(top - base_addr)
    for paddr, off, filesz, _memsz in segs:
        flat[paddr - base_addr:paddr - base_addr + filesz] = data[off:off + filesz]
    return bytes(flat), base_addr


def bin_to_hex(blob: bytes, base: int) -> str:
    lines = []
    for i in range(0, len(blob), 16):
        chunk = blob[i:i + 16]
        addr = base + i
        rec = bytes([len(chunk), (addr >> 8) & 0xFF, addr & 0xFF, 0x00]) + chunk
        cks = (-sum(rec)) & 0xFF
        lines.append(":" + rec.hex().upper() + f"{cks:02X}")
    lines.append(":00000001FF")
    return "\n".join(lines) + "\n"


def main() -> int:
    cc = zig_cmd()
    os.makedirs(BUILD, exist_ok=True)
    objs = []
    for src in SRCS:
        obj = os.path.join(BUILD, os.path.splitext(src)[0] + ".o")
        print(f"[cc] {src}")
        run(cc + CFLAGS + ["-c", src, "-o", obj])
        objs.append(obj)
    elf = os.path.join(BUILD, f"{OUT}.elf")
    print("[ld] " + elf)
    run(cc + objs + LDFLAGS + ["-o", elf])

    blob, base = elf_to_bin(elf)
    binp = os.path.join(BUILD, f"{OUT}.bin")
    hexp = os.path.join(BUILD, f"{OUT}.hex")
    open(binp, "wb").write(blob)
    open(hexp, "w", newline="\n").write(bin_to_hex(blob, base))
    print(f"\nOK  {elf}\n    {binp}  ({len(blob)} bytes, load addr 0x{base:08X})\n"
          f"    {hexp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
