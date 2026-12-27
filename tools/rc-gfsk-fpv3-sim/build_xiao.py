#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_xiao.py -- build the XIAO nRF52840 sniffer (incl. TX) with zig cc.

    python build_xiao.py

Outputs build/sniffer_xiao.{elf,bin,uf2}
"""
import os, shutil, subprocess, sys, struct

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, "build")
ZIG = r"C:\Users\L\AppData\Local\Microsoft\WinGet\Packages\zig.zig_Microsoft.Winget.Source_8wekyb3d8bbwe\zig-x86_64-windows-0.17.1\zig.exe"

SRCS = ["hw_nrf52840.c", "startup.c", "sniffer_core.c", "sniffer_main.c", "libc_min.c", "crypto_sim.c", "usb_cdc.c"]
ARCH = ["-target", "thumb-freestanding-eabi", "-mcpu=cortex_m4", "-mfloat-abi=soft"]
CFLAGS = ARCH + ["-O2", "-Wall", "-Wextra", "-Wno-unused-parameter",
                 "-DNRF52840_XXAA", "-DBOARD_XIAO_NRF52840",
                 "-ffreestanding", "-fno-common",
                 "-ffunction-sections", "-fdata-sections",
                 "-fno-strict-aliasing", "-std=c11", "-g3", "-I."]
LDFLAGS = ARCH + ["-nostartfiles", "-nostdlib",
                  "-Wl,-T,nrf52840_bl.ld", "-Wl,--gc-sections", "-Wl,-e,Reset_Handler"]


def run(cmd):
    p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
    if p.stdout.strip():
        print(p.stdout, end="")
    if p.stderr.strip():
        print(p.stderr, end="", file=sys.stderr)
    if p.returncode != 0:
        raise SystemExit("failed: " + " ".join(cmd))


def main():
    os.makedirs(BUILD, exist_ok=True)
    objs = []
    for src in SRCS:
        obj = os.path.join(BUILD, "xiao_" + os.path.splitext(src)[0] + ".o")
        print("[cc]", src)
        run([ZIG, "cc"] + CFLAGS + ["-c", src, "-o", obj])
        objs.append(obj)
    elf = os.path.join(BUILD, "sniffer_xiao.elf")
    print("[ld]")
    run([ZIG, "cc"] + objs + LDFLAGS + ["-o", elf])
    binp = os.path.join(BUILD, "sniffer_xiao.bin")
    run([ZIG, "objcopy", "-O", "binary", elf, binp])
    uf2 = os.path.join(BUILD, "sniffer_xiao.uf2")
    run([sys.executable, r"C:\Users\L\Documents\deepseek-harness\default-workspace\work\gfsk\rc-spoof-fw\tools\mkuf2.py", binp, uf2])
    for f in (elf, binp, uf2):
        print("  %-40s %d" % (f, os.path.getsize(f)))


if __name__ == "__main__":
    main()
