# On-device `dji_fw_verify` firmware-decrypt oracle (`IM*H` / `UFIE`)

**Status: ✅ live on the bench ZV900 (Goggles 2, `01.12.0000` / `10.00.81.84`,
2026-12-23/25) for own `2803`, signed-only `zv900.cfg.sig`, `01.12` `2805` and
all 15 public ZV900 `2805` builds; ✅ live
on the bench ZV300 (Goggles N3) for the `UFIE`-sealed `01.00.1100` and
`01.00.1300` `2805` builds (2026-12-24), and on stock `01.00.1300`/build
`38448` for own `1403`, `zv300.cfg.sig` and `2805` (2026-12-25); ✅ live on
Goggles 3 `38460` for own `1403`, `2803` and `zv902.cfg.sig` (2026-12-25);
✅ live on O4 Air Unit `29696` for `za530.cfg.sig` (2026-12-25).**

The stock `/system/bin/dji_fw_verify` CLI on a rooted device decrypts signed
`IM*H` firmware modules and writes their plaintext chunk to `-o` **without
flashing**. The official G2 update log records this CLI producing the exact
plaintext Android OTA zip for the AP module before the updater or recovery was
started. The same mechanism should apply to other rooted DJI goggles/Android
AP devices that expose `dji_fw_verify` and their firmware-verification TA.

## 1. Mechanism

On G2 (`ZV900`), the call chain is:

```text
/system/bin/dji_fw_verify
  -> libfw_util.so  (dji_fw_verify_file, streaming ION chunks)
  -> libfw_util_ca.so  (TEEC client)
  -> TEE firmware-verification TA 09db16c0-873b-4fed-b87e-a5d2b86293a2
  -> /vendor/ta/09db16c0-873b-4fed-b87ea5d2b86293a2.ta
```

`tee-supplicant` starts at boot and exposes `/dev/tee0`; `/dev/ion` is
available for the streaming buffers. The TA verifies the `PRAK` RSA-3072
signature and unwraps the `UFIE` content key; the normal-world client writes
the decrypted chunk (for `2805`, the Android OTA zip) to `-o`. With no `-d/-D`
or `-v/-V` options the TA uses its default key policy (the path used by the
official updater). The TA does not flash anything: recovery/slot writes happen
later in `dji_update_engine`/`update-binary`.

On the bench G2 the `dji_fw_verify`, `libfw_util.so` and `libfw_util_ca.so`
files are identical between the live `01.10` and `01.12` trees; the `09db`
TA payload is also identical (only the 384-byte TA signature differs). No
build/version check was found in `dji_network`'s CLI path or in the client
library; the TA's key policy is the thing that can reject a module.

### Command shape

```sh
/system/bin/dji_fw_verify -n 2805 -c 2805 -o <scratch>/out_2805.zip \
    <scratch>/zv900_2805_<version>_<date>.pro.fw.sig

/system/bin/dji_fw_verify -n 2803 -c 2803 -o <scratch>/out_2803.bin \
    <scratch>/zv900_2803_<version>_<date>.pro.fw.sig
```

Use `/system/bin/dji_fw_verify -h` for the option list. Do not pass `-d/-D`
or `-v/-V` for the proven default path; those options request explicit keys and
versions. The CLI has a known `-D`/`-V` value bug, and the default path is the
one exercised by the official updater.

## 2. Evidence

### ZV900 2026-12-23 live probe (`2803`)

Rooted G2 on stock `01.12.0000` (`10.00.81.84` / incremental `19109`, slot 2,
`uid=0(root)`) was used with the official `01.12` `2803` module:

```sh
/system/bin/dji_fw_verify -n 2803 -c 2803 \
  -o /data/ufie_probe/out_2803.bin \
  /data/ufie_probe/zv900_2803.pro.fw.sig
```

Result: exit `0`, `verify pass`, output `163492` bytes, MD5
`037241cca65d64078f86b79f7243f5ac`, matching the cfg `md5_unsign`. The output
starts with the Lattice Semiconductor CPLD bitstream header (`ff 00 "Lattice
Semiconductor"`). Input and output were scratch files under `/data` and were
removed after the test. No partition, boot slot, `/system` or `/vendor` write
was made.

### ZV900 official upgrade log (`2805`, 01.12)

The device's saved upgrade log (`g2_ap_upgrade_logs/upgrade.log.1`) records the
same CLI invoked by the official updater:

```text
dji_fw_verify -n 2803 -c 2803 -o /data/upgrade/unsignimgs/... '<2803.fw.sig>'
  exit status 0, return 0  ->  163492 bytes, MD5 037241cca65d64078f86b79f7243f5ac

dji_fw_verify -n 2805 -c 2805 -o /cache/ota.zip '<2805.fw.sig>'
  exit status 0, return 0  ->  232291903 bytes, MD5 1f01ab9e26d3e2fe57e6e53156b5aabb
```

The `2805` output MD5 matches `md5_unsign` in `01.12.0000.cfg.sig`; the
recovery/updater command (`dji_update_engine --update_package=/cache/ota.zip`)
appears later in the log. This is a device-produced plaintext OTA zip obtained
without flashing.

### Expected `2805` plaintext outputs

Each signed `2805` module's cfg carries `md5_unsign`; verify size and MD5 after
decrypting. Expected output size/MD5 for the 15 public ZV900 builds:

| Formal | Module version | Output bytes | Expected MD5 (`md5_unsign`) |
|---|---|---:|---|
| `01.01.0000` | `10.01.27.52` | 185,417,305 | `395ede41414cb198ecd3f0591724a97c` |
| `01.02.0000` | `10.00.50.55` | 194,211,507 | `f0a533b9955d016126698ea453a6d52c` |
| `01.03.0000` | `10.00.60.36` | 206,711,284 | `b95c9c93b103c7a2b2557aba844424b1` |
| `01.04.0000` | `10.00.60.48` | 206,963,467 | `fed2648230392987539b00ae749ff4e4` |
| `01.05.0000` | `10.00.70.96` | 221,855,679 | `a0124f6a2f70165a72aed65df0487ade` |
| `01.06.0000` | `10.05.00.78` | 216,410,892 | `46a04f4fe7ed7559f007212daf686e29` |
| `01.07.0000` | `10.05.72.11` | 227,901,306 | `b0dab3c51ee2446125ab20dc1df327c6` |
| `01.08.0000` | `10.00.74.76` | 230,439,090 | `21fa93ddc3e94ecff64845f6e1809109` |
| `01.09.0000` | `10.05.75.27` | 232,363,347 | `5522c47be1812d11b90631957e51ed76` |
| `01.10.0000` | `10.00.79.45` | 231,663,676 | `2eebd9e7016736602763a37ecb5c2dda` |
| `01.11.0000` | `10.00.81.54` | 232,080,406 | `5ce4810961f2a53c480f3e43d1427c55` |
| `01.12.0000` | `10.00.81.84` | 232,291,903 | `1f01ab9e26d3e2fe57e6e53156b5aabb` |
| `01.13.0000` | `10.00.81.94` | 232,551,678 | `f58c15c6237290df3b9e498a58b62e3c` |
| `01.14.0000` | `10.00.81.97` | 232,265,289 | `a6d5f2732f28e3d8c43216b50c327186` |
| `01.15.0000` | `10.00.81.98` | 232,381,517 | `d45c3ada15d53e9f5467f37bfc55b1dd` |

For the `2803` CPLD: `34.08.30.02` produces `163492` bytes with MD5
`037241cca65d64078f86b79f7243f5ac`; the `01.01` `34.07.26.06` module
produces `163491` bytes with MD5 `cf8562c872dc52a4658b3c3e0ddb4c86`.

The `2805` output is the same Android OTA zip that recovery consumes
(`system.new.dat.br`, `vendor.new.dat.br`, `normal.img`, `tos.img`, `scp.img`,
`bootarea.img`); unpack it offline into `system`/`vendor` trees for static
analysis or Ghidra. The boot images inside the OTA remain `PRAK`/`TBIE`
sealed; this oracle returns the plaintext `2805` payload, not the boot-chain
containers.

All 15 ZV900 `2805` outputs were produced on the bench G2 on 2026-12-23 and
matched the expected sizes and MD5 values in the table above.

### ZV300 2026-12-24 live validation (`2805`, `ZV300` `1100`/`1300`)

On rooted Goggles N3 (`e3t_zv300`), the same stock CLI decrypted both public
`UFIE`-sealed `2805` modules without flashing or changing partitions:

| Formal | N3 build / slot | Module version | Output bytes | MD5 (matches cfg `md5_unsign`) |
|---|---|---|---:|---|
| `01.00.1100` | `01.00.1000` / build `32056` / slot 1 | `10.00.62.25` | 223,250,405 | `db2407541af51501c5704a9d31290174` |
| `01.00.1300` | `01.00.0900` / build `29024` / slot 2 | `10.00.67.15` | 295,949,302 | `c98c86efdfee4925e632cef4846cabaa` |

Both outputs are plaintext signed Android OTA ZIPs (`PK\x03\x04`; `unzip -t`
passes) and their byte counts match the IM*H chunk sizes in the cfg manifests.
The 01.00.0900 fw_verify TA MD5 is
`6bd6e7f45c842f9763878f1a407262ae`; the 01.00.1000 TA MD5 is
`c724d1eb13a056c2858ad1d035031608`. The `1300` run was on the `0900` build and
the `1100` run on the `1000` build; the current `dji.prop.external_version` on
the `1000` slot may still read `01.00.09.00` even though the boot incremental
and TA match the `1000` archive. One early `1300` invocation returned
`fw_util_verify_update failed` without output; repeating the identical command
produced the verified output. Treat an isolated TA/stream failure as transient
only after capturing the exact stderr/return; do not change key flags first.
The N3 `/data` partition is small, so a 295 MB input plus output can exceed one
filesystem; use a unique scratch directory on partitions with enough free
space (for example input on `/blackbox/system/` and output on `/data` or
`/blackbox` when free), then remove both files.

### ZV300 N3 2026-12-25 live validation (`1300` build `38448`)

On stock rooted Goggles N3 (`e3t_zv300`, build `38448`, `10.00.67.15`, slot 2,
`u:r:su:s0`, Enforcing, `boot_id`
`9545f76b-364e-44f5-8868-89c9bd4b8945`), the stock CLI decrypted the device's
own `01.00.1300` modules and signed-only config without flashing or changing
partitions:

| Input | CLI `-n/-c` | Output | MD5 (matches cfg) |
|---|---|---:|---|
| `zv300_1403_v48.00.07.47_20260113.pro.fw.sig` (88,128 B) | `1403/1403` | 87,512 B | `9e2d3733e01957b48de0023076f7d69e` (`md5_unsign`) |
| `zv300.cfg.sig` (3,360 B) | `0000/0000` | 2,752 B XML (`<?xml version="1`) | `73a29a569b72cd89cda72031eca02614` (content hash) |
| `zv300_2805_v10.00.67.15_20261019.ar0.pro.fw.sig` (295,949,920 B) | `2805/2805` | 295,949,302 B (`PK\x03\x04`) | `c98c86efdfee4925e632cef4846cabaa` (`md5_unsign`) |

The `2805` decrypt took 21.88 s with `ion_create size: 0x2000000`; input was
on `/blackbox` and output on `/data`, then both were removed. The two small
outputs were pulled to the host and matched their device MD5 values. This
confirms N3's own `1300` TA works on the `1300` build (the earlier 2026-12-24
`1300` `2805` oracle run had been performed on the `0900` slot); no partition,
slot, `/system` or `/vendor` write was made.

### ZV902 G3 2026-12-25 live validation (`1403`)

On rooted Goggles 3 (`e3t_zv902`, build `38460`, `10.00.67.17`, SD-OS,
`uid=0`, Permissive), the stock CLI decrypted the G3's own official
`1403` module (`zv902_1403_v48.00.00.84_20260114.pro.fw.sig`, container
68,288 B) without flashing:

```text
/system/bin/dji_fw_verify -n 1403 -c 1403 -o <scratch>/out_1403.bin <scratch>/in_1403.sig
verify pass
RC=0
output 67,652 B, MD5 2c227b4b35c0cbba261ce7ea2de0afd1
```

The MD5 matches the G3 `zv902.cfg.sig` `md5_unsign` entry. A second G3
own-module run decrypted `2803` (`zv902_2803_v22.11.11.52_20231213.pro.fw.sig`,
146,560 B) to 145,944 B MD5 `3394e7dfb5ab7ba0ce183d9a60bca71a`, also matching
`md5_unsign`. The signed-only config `zv902.cfg.sig` (`-n 0000 -c 0000`)
also decrypted to 3,847 B XML beginning `<?xml version="1`, MD5
`176b3610c5b6c679581a1d3cb6150a00`. Host-pulled copies matched the device
outputs byte-for-byte; the device-side scratch directory was removed
afterwards. No partition, slot, `/system` or `/vendor` write was made. This
closes the G3 own-package oracle gap noted in earlier passes; cross-model G2
modules still must not be assumed to decrypt.

### ZV900 2026-12-25 live validation (`01.12.0000`, G2 build `19109`)

On rooted stock Goggles 2 (`e3t_zv900`, build `19109`, `10.00.81.84`, slot 2,
`uid=0`, `u:r:su:s0`, `boot_id`
`ee45ae06-6591-405b-9af1-c53280181d35`, USB `2ca3:0021` `uvc,bulk,adb`), the
stock CLI decrypted the device's own current `01.12.0000` packages without
flashing:

| Input | CLI `-n/-c` | Output | MD5 (matches cfg) |
|---|---|---:|---|
| `zv900.cfg.sig` (3,200 B) | `0000/0000` | 2,562 B XML (`<?xml version="1`) | `efc83aa614f4bd43f013aa488db7858e` |
| `zv900_2803_v34.08.30.02_20220830.pro.fw.sig` (164,128 B) | `2803/2803` | 163,492 B (Lattice CPLD header `ff 00 "Lattice…"`) | `037241cca65d64078f86b79f7243f5ac` (`md5_unsign`) |
| `zv900_2805_v10.00.81.84_20250226.pro.fw.sig` (232,292,512 B) | `2805/2805` | 232,291,903 B (`PK\x03\x04`) | `1f01ab9e26d3e2fe57e6e53156b5aabb` (`md5_unsign`) |

The `2805` decrypt used `ion_create size: 0x2000000` and took 19.73 s; input
and output were on `/blackbox` and were removed afterwards. The small outputs
were pulled to the host and their MD5s matched the device values. `/data` and
`/blackbox` free space returned to baseline, `boot_id` stayed unchanged, and no
partition, slot, `/system` or `/vendor` write was made. The TEE nodes
`/dev/tee0` (`248:0`) and `/dev/teepriv0` (`248:16`) were present; TA sessions
opened successfully (`fw_util_verify_init/update/final open session success`).

### O4 Air Unit 2026-12-25 live validation (`cfg` only)

On a USB-only O4 Air Unit (`e3t_za530`, build `29696`, `10.00.17.07`, slot 2,
`androidboot.mode=Charger`, Enforcing, no battery), root ADB was enabled
session-only through the `19/31` `dji_blackbox` handler at dst `0x1D`/src
`0x0A` (planted script removed afterwards). Stock `/system/bin/dji_fw_verify
-n 0000 -c 0000` decrypted the signed-only `za530.cfg.sig` (2,080 B) to
1,469 B XML (`<?xml version="1"`), MD5
`c418494b7a19c1d1499b9e3ad6c30013`; the host-pulled copy matched and the
scratch directory was removed. `/dev/tee0` and `/dev/tzlog` were present and
the TA session opened.

The full signed `0802` module (`za530_0802_v10.00.17.07_20260414.ar1.pro.fw.sig`,
166,730,816 B; cfg `md5_unsign`
`1fd76a35c490ab4df6141060d72d73fb`) was **not** decrypted in this pass:
the largest free writable user partition was `/blackbox` at 114 MB (input is
~159 MiB), `/data`/`/cache` are smaller, and the 184 MB `/mnt` tmpfs and `/dev` devtmpfs are
not writable by the `su` domain. Powering O4 externally with USB connected
produced `androidboot.mode=normal` with the same four TAs and no keyrepo
image, but storage remained 103–114 MB free at most, so `0802` is still
pending a writable 167 MB scratch area or streaming input path. No partition,
slot, `/system` or `/vendor` write was made; `boot_id` stayed unchanged per
boot.

## 3. Safe operating bounds

- **Prerequisite:** root ADB/TEE access on the device (`uid=0`, `/dev/tee0`
  usable). On G2, root ADB is the `/data/enable_uvc` marker path; while rooted
  the stock updater cannot see the device, so this oracle is the way to get
  plaintext without removing root.
- **Scratch storage:** G2 partitions are small (`/data` 512 MiB, `/cache`
  256 MiB, `/blackbox` 4 GiB). Put the signed module and output in a unique
  scratch directory that root can write, process **one module at a time**, pull
  the output, verify size/MD5, then delete the device-side files. Do not use
  `/cache/ota.zip`, `/cache/recovery`, `/blackbox/upgrade` or `/data/upgrade`;
  avoid `/data/local/tmp` where the `su` domain is denied.
- **Do not run upgrade daemons/recovery:** `dji_upgrade`, `dji_update_engine`,
  `start_upgrade_test.sh`/`upgrade_test`, `keyrepo_upgrade.sh`, `unrd` writes,
  `boot_control` mutations, `/dev/block` writes, `/system` or `/vendor` writes,
  or `/dev/mem`/`/dev/fmem` are not part of this path. Do not call
  `amt_util_factory keyrepo update_key`.
- **One stream at a time:** the `fw_util` TA keeps cross-command streaming state
  in TA-global memory; do not run concurrent `dji_fw_verify` calls.
- **Failure handling:** a TA rejection is expected as a TEE error such as
  `0xffff0007` (bad state) or `0xffff000a`; record the exact exit/stderr and
  stop for that build. The output is unlinked on failure by `libfw_util`. Do
  not retry with explicit keys unless the default path is understood.
- **No flashing or persistence change:** the CLI reads the signed input and
  writes only the `-o` scratch file. Removing the scratch file and the root
  marker (when desired) returns the device to its prior state.

## 4. Applicability to other DJI goggles and devices

The mechanism is not G2-specific; it is the normal-world client for the
device's own firmware-verification TA. The per-model requirement is a rooted
device with usable TEE access and the stock `dji_fw_verify`/TA pair. Do not
assume that keys, TA policy or the `UFIE` key family are shared across models.

- **Goggles N3 (`ZV300`):** N3 has root ADB/TEE access documented in
  [`n3-root-and-persistence.md`](n3-root-and-persistence.md) and
  [`update-engine-repair.md`](update-engine-repair.md); its update engine
  shells out to `dji_fw_verify -n %s -c %s -o %s '%s'` in the same way. Live
  validation on 2026-12-24 unlocked both `UFIE`-sealed `2805` builds
  (`01.00.1100` and `01.00.1300`) with output sizes/MD5s matching their
  `zv300.cfg.sig` `md5_unsign` values (see the N3 table above). On 2026-12-25,
  the current `01.00.1300`/build `38448` own TA also decrypted its `1403`,
  signed-only `zv300.cfg.sig` and `2805` package with matching hashes.
- **Goggles 3 (`ZV902`):** own-package support is **LIVE-verified** on build
  `38460`/`10.00.67.17` (`1403`, 67,652 B, MD5
  `2c227b4b35c0cbba261ce7ea2de0afd1` matching G3 cfg `md5_unsign`). A G3 used as
  an oracle for G2 `E3T`/`UFIE` modules was measured to reject them with
  `0xFFFF0007` (bad state); cross-model keys are not shared. Other G3 packages
  and `enc_key` types remain per-package verification.
- **Other rooted DJI Android AP devices (including air units):** expect the
  same pattern where the stock update stack calls `dji_fw_verify` and the
  firmware TA is present. Each model can have a different TA UUID, key family,
  key policy or container class; treat a new model as unverified until the
  output size/MD5 matches its own cfg `md5_unsign`. Only test owner-controlled
  hardware; keep firmware changes on the official updater path.

## 5. Related evidence

- [`../firmware/zv900-firmware-matrix.md`](../firmware/zv900-firmware-matrix.md) —
  all 15 ZV900 packages, container metadata, expected `md5_unsign`.
- [`../firmware/zv300-firmware-matrix.md`](../firmware/zv300-firmware-matrix.md) —
  ZV300/N3 package archive and live-decrypted `1100`/`1300` outputs.
- [`crypto-and-containers.md`](crypto-and-containers.md) — `IM*H` v2,
  `UFIE`/`TBIE` rows and public-key negatives.
- [`update-engine-repair.md`](update-engine-repair.md) — how the N3 update
  engine calls `dji_fw_verify` and why recovery/flashing is separate.
- [`../firmware/zv900-ghidra-pass.md`](../firmware/zv900-ghidra-pass.md) —
  per-build plaintext indexing context.
