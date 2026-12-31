# DJI Mini 4 Pro TEE vulnerability chain and bootloader boundary

[Boot and recovery](README.md) · [All findings](../README.md) · [Kernel `/dev/mem` gates](dji-kernel-subsystems.md) · [On-device fw_verify oracle](on-device-fw-verify-oracle.md) · [TA/oracle work plan](ta-oracle-workplan.md)

**Status:** EXTERNAL public disclosure (Black Alps 2026 talk and NCSC/CYD
advisories, 9 December 2026); not reproduced in this repository. The chain
gives root on the main controller, SELinux permissive and code execution inside
two Trusted Applications, but **does not demonstrate a bootloader unlock,
verified-boot bypass, TEE OS-core compromise, hardware unique key disclosure or
signing private-key recovery**.

---

## 1. Sources

- Talk: Nicolae Binică, “[Student Talk] Cracking Open a DJI Drone: From
  Locked-Down Firmware to Playing With TEEs”, Black Alps 2026, 6 November 2026,
  16:15–16:30. Talk page:
  <https://blackalps.ch/ba-26/talk/cracking-open-a-dji-drone-from-locked-down-firmware-to-playing-with-tees>;
  recording: <https://www.youtube.com/watch?v=RB8xh14DL0k> (16:31, upload
  2026-11-08).
- ETH Zurich SysSec thesis listing: “Cracking open a DJI drone: From
  desoldering chips to playing with TEEs (MA)”, student Nicolae Binică,
  supervisors Daniel Hulliger (CYD) and Nicolas Dutly.
  <https://syssec.ethz.ch/theses/>
- CVE records and Cyber-Defence Campus advisories, published 2026-12-09:
  - [CVE-2026-133716](https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133716/)
    — OS command injection in `dji_blackbox` log export → root shell.
  - [CVE-2026-133717](https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133717/)
    — SELinux bypass via `/dev/mem` access from `dji_services`.
  - [CVE-2026-133718](https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133718/)
    — FW Verify TA TOCTOU in firmware-header verification → decryption oracle.
  - [CVE-2026-133719](https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133719/)
    — AMT TA out-of-bounds read/write + stack buffer overflow → code execution
    inside the TA.

---

## 2. Target and hardware path

- Target in the talk: **DJI Mini 4 Pro** (consumer mini drone, ~150 g); the
  speaker states it had no prior public hack.
- Physical path: eMMC chip desoldered from the main-controller board and read
  with a memory reader. The talk states the filesystem was plaintext while the
  **bootloader itself was encrypted** and could not be inspected that way.
- Main controller runs Android and exposes the unauthenticated DUML USB
  protocol (~300 commands observed); a separate flight controller handles
  flight, motors and sensors. The TEE contains four TAs for key management,
  firmware verification, geo-fencing and air-traffic awareness.
- The talk did **not** cover OcuSync or QuickTransfer over-the-air; the
  flight-controller side was not exploited because the board overheated during
  bench work, and its files are in a separate key domain.

## 3. Exploit chain

| Step | Mechanism | CVE / scope |
|---|---|---|
| 1 | AI-assisted analysis of decompiled DUML handlers and fuzzing found an unauthenticated **command injection** in the `dji_blackbox` log-export handler: a caller-supplied filesystem path is embedded unquoted in a `/system/bin/sh` command; path-existence checks do not neutralize shell metacharacters. A file placed on the SD card supplies the injected filename/command. | **CVE-2026-133716** (CVSS 7.0). Affected: Mini 4 Pro `01.00.0600..01.00.1100`; Mini 5 Pro `01.00.0200` and `01.00.0600`; Mavic 4 Pro `01.00.0200`. Shell runs as root in `u:r:dji_services:s0`; dm-verity still protects system/vendor. |
| 2 | **SELinux permissive** from the `dji_services` root domain: vendor policy grants `dji_services` read/write on `/dev/mem`, and the kernel is built without `CONFIG_STRICT_DEVMEM`; writing the SELinux enforcing byte in kernel RAM switches the system to Permissive. RAM-only, reverts on reboot; does not reach secure-world memory. | **CVE-2026-133717** (CVSS 6.8). Mini 4 Pro `01.00.0600..01.00.1100`. Same technique class as klecko’s bypass 1 write-up. |
| 3 | **FW Verify TA TOCTOU:** the TA verifies a firmware/TA header signature in normal-world shared memory, then re-reads the fields from that caller-writable buffer. Rewriting the header after the signature check turns the TA into a **decryption oracle** for images protected by keys available to the device. Requires local root, TA interface access, a genuinely signed carrier image and winning a retryable race. Root key itself is not disclosed. | **CVE-2026-133718** (CVSS 5.6). Mini 4 Pro `01.00.0600..01.00.1100`. |
| 4 | **AMT TA memory corruption:** unchecked caller-supplied array index gives read/write primitives inside the TA; a stack buffer overflow then gives arbitrary code execution inside the AMT TA. Sessions open without authentication and no caller-identity check is performed. Talk describes leaking the TA stack canary and ROP-calling a `derive_key` function to derive ~26 keys from the root secret; keys are used for firmware/TA/log decryption, device identity/certificate/private key recovery and MAC forgery. | **CVE-2026-133719** (CVSS 8.4). Mini 4 Pro `01.00.0600..01.00.1100`. Memory access/execution confined to the AMT TA; does not demonstrate TEE OS-core execution, hardware-unique-key disclosure or signing private-key recovery. |

## 4. What this does and does not prove

**Demonstrated by the public disclosure:**

- Unauthenticated physical-USB → root in `dji_services` on Mini 4 Pro (and
  verified `dji_blackbox` command injection on Mini 5 Pro / Mavic 4 Pro).
- Runtime SELinux permissive on Mini 4 Pro via `/dev/mem` (RAM only).
- Decryption oracle inside FW Verify TA for device-key-protected images.
- Code execution inside the AMT TA; a talk claim of ~26 derived keys covering
  firmware/TA/log decryption, identity material and MAC forgery.

**Not demonstrated / explicitly excluded:**

- **Bootloader unlock, verified-boot bypass or secure-boot key recovery.** The
  bootloader remained encrypted; the advisories state the findings do not
  bypass verified boot, do not disclose the root key / hardware unique key,
  and do not recover a signing private key.
- TEE OS-core compromise or escape beyond the AMT TA.
- Flight-controller key domain or firmware (separate key domain; not covered).
- Persistence (SELinux and `/dev/mem` changes are RAM-only).

The talk’s closing claim about disabling “integrity using code execution in the
TEEs” should be read against the narrower CVE descriptions above; the public
advisories do not claim a dm-verity/verified-boot bypass.

## 5. OpenDJI's own TA / oracle position

OpenDJI already has the client/interface side of a closely related path,
documented in [`on-device-fw-verify-oracle.md`](on-device-fw-verify-oracle.md),
[`crypto-and-containers.md`](crypto-and-containers.md) and
[`../firmware/zv300-post-closeout-deep-dives.md`](../firmware/zv300-post-closeout-deep-dives.md)
§3:

- **Legitimate on-device decrypt oracle:** rooted stock `dji_fw_verify` →
  `libfw_util.so` → `libfw_util_ca.so` → fw_util TA
  `09db16c0-873b-4fed-b87ea5d2b86293a2` (`djita`, `/vendor/ta/09db...ta`) →
  plaintext output. Live-verified on G2 `2803` and all 15 ZV900 `2805` builds
  and on N3 `01.00.1100`/`01.00.1300` `2805` builds; no flashing. It unwraps
  signed-only `PRAK`/`UFIE` content, not the boot-chain `TBIE` containers.
- **TA protocol mapped:** fw_util TEEC commands `0..6`; keyrepo/AMT TA
  `e91c9402-64a0-470f-88e7bf5d3c606b6a` (`teeta`, `/vendor/ta/e91c...ta`)
  TEEC commands `0x40` pack update, `0x41` pack version, `0x42` read key,
  `0x43` key length, with `<32`-char key names and version selectors.
- **Live TA surface:** `/dev/tee0`/`/dev/teepriv0`, `tee-supplicant`,
  `/dev/ion`, TZASC `f5f00000`, OP-TEE 3.2; N3 `dji_services` has `/dev/tee*`
  policy access.
- **What is still missing on our side:** the TA implementations on disk are
  encrypted/signed (`djita`, `teeta` are `TZTA`), the fw_util TA rejects
  `TBIE` targets with `0xffff000a`/zero-filled output, keyrepo has no image
  (`0xffffffff`), explicit key/version flags fail `0xffff0006`, and a
  320-candidate / 1,280-attempt key search had 0 passes. A direct `fw_util_load`
  on `ss_dsp0.fw` caused an OP-TEE panic/reset and is not a safe probe.
- **Contrast with the Mini 4 Pro chain:** that work supplied the missing TA
  memory-safety step — a FW Verify TA TOCTOU that decrypts TA images protected
  by device keys, then an AMT TA OOB/stack bug with a `derive_key` primitive.
  Our oracle currently gives plaintext application/OTA images, not TA images
  or `derive_key`; testing whether our fw_util TA versions share the TOCTOU
  pattern (starting read-only/side-effect-bounded on owned bench hardware) is
  the natural bridge from our existing work to TA internals. Do not repeat
  blind `fw_util_load` or TA fuzzing that previously reset the device.

## 6. Relevance to OpenDJI devices

- **`dji_blackbox` path injection** is the same class as the goggles/O4
  `19/31` log-export RCE in [`../o4/o4-air-unit-hardware.md`](../o4/o4-air-unit-hardware.md)
  and [`n3-root-and-persistence.md`](n3-root-and-persistence.md). Mini 4 Pro
  builds `0600..1100` lack the sanitization; N3 `0900` was unfiltered while
  N3 `1000+` added a path whitelist. Worth comparing the Mini 4 Pro handler
  with N3/G3/O4 builds and checking other file-path/compress handlers.
- **`/dev/mem` SELinux bypass is not portable by assumption.** N3 `0900` has
  `CONFIG_DJI_STRICT_MEM=1` and `CONFIG_DEVMEM_ADDR_LIMIT=1`; G3
  `1400`/`1600` have `CONFIG_DJI_STRICT_MEM=1`; existing live tests show N3
  System-RAM `/dev/mem` reads return `EPERM`, while G3 offset-0 4 KiB reads
  succeeded under both Enforcing and Permissive and useful ranges remain
  untested ([`dji-kernel-subsystems.md`](dji-kernel-subsystems.md),
  [`runtime-permissive-surface.md`](runtime-permissive-surface.md)). O4 Air
  Unit build `29696` SELinux has no `/dev/mem` path documented.
- **TA surface:** the Mini 4 Pro chain needed root first, then TA interface
  access. Goggles/O4 `/vendor/ta` TAs (OP-TEE, four TAs reported on O4) and
  the existing on-device `dji_fw_verify` oracle are natural comparison targets:
  map TA UUIDs/interfaces, check whether sessions are authenticated and whether
  FW Verify/AMT-like TAs exist on N3/G3/G2/O4. Do not assume the same TA bugs
  carry over without testing.
- **Bootloader obstacle:** even with TA code exec and derived keys, this work
  did not unlock the bootloader or recover signing keys. A bootloader unlock
  still needs an EL3/boot-ROM/LK/fuse-level weakness or a signing-key leak, not
  merely a TA bug of this class.
