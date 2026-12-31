# TA → bootloader key hierarchy and verified-boot boundary

[Boot and recovery](README.md) · [TA/oracle work plan](ta-oracle-workplan.md) · [Mini 4 Pro TEE chain](mini4pro-tee-and-bootloader.md) · [fw_verify oracle](on-device-fw-verify-oracle.md) · [LK boot/slot](lk-boot-and-slot-fallback.md) · [Update engine](update-engine-repair.md) · [Container crypto](crypto-and-containers.md)

**Status:** Track C synthesis (2026-12-25). **STATIC** offline synthesis of
existing extracted artifacts/docs, **LIVE** results cited from prior bench
runs, **EXTERNAL** Mini 4 Pro public disclosure where noted, and **HYPOTHESIS**
for untested reachability. No hardware was touched in this pass. No keys,
binaries, serials or host-specific paths are reproduced here; only UUIDs,
hashes, offsets, sizes and key-identifier strings are cited.

**Bottom line:** On the N3/G2/G3/O4-family AP boot chain, the normal-world and
TA-visible `TBIE` key family is **not** the same custody domain as the AP
BootROM/LK/TZOS boot-chain inner key. TA code execution (FW Verify TA TOCTOU or
AMT/keyrepo TA `derive_key`) is credibly useful for TA/DSP/update/log/identity
keys inside the TEE/keyrepo domain, but **does not by itself unlock the
bootloader or disable verified boot**. Unlocking still needs a separate
BootROM/EL3/ATF/LK/fuse weakness, the PRAK signing private key, or the
SoC/eFuse-derived AP boot-chain inner key plus a signature-bypass path; RPMB
anti-rollback and TZASC remain separate barriers.

---

## 1. Boot and key layers on the AP SoC (N3 baseline, cross-checked G3/O4)

The AP SoC is DJI “Eagle”/`e3t` aarch64 (`ro.product.cpu.abi=arm64-v8a`, DT
`dji,e3t`; kernel 5.4). The following chain is the **STATIC** artifact view;
the LK body and the TOS/LATF body themselves are encrypted and were not
decompiled.

| Layer | Artifact / image | Container / fields (**STATIC**) | Signature gate | Encryption gate | Where the key lives / custody | What is still unknown |
|---|---|---|---|---|---|---|
| 0. Boot ROM | On-SoC ROM, not dumped | Reads eMMC `EXT_CSD[179]` boot-partition selection (`mmcblk0boot0/1`) | Boot-ROM root of trust | Boot-ROM/keymgr path before LK | SoC eFuse/OTP/ROM key ladder; not visible to Linux or TAs | AP Boot-ROM code/algorithm not dumped; no AP BootROM USB rescue exists (Sparrow2 `2ca3:0040` rescues only the radio die) |
| 1. AP LK A/B (`bootloader`) | `boot0.bin` (fw-1000 LK, 4 MiB), `boot1.bin` (fw-0900 LK, 4 MiB), OTA `bootarea.img` (1,127,904 B) | Custom 0x0–0x400 header + `IM*H` v2 image `bootloader`/`TBLD`, `PRAK`/`TBIE`, chunks `BLLK` + `BLFA`; second image `M7firmware`/`M7FW` | `PRAK` RSA-3072 (`auth_alg=0x40003`), 0x180-byte signature at boot0 `0x500` / M7 `0xC00E0` | Outer `TBIE` per-image `scram_key` at `0x430`/`0xC030`; payload at `0x680`/`0xC0260` remains high-entropy after community `TBIE-2021-08` unwrap → **inner eFuse/SoC-keyed layer** | Boot0/1 are encrypted at rest; outer key unwrap is not enough; inner key is SoC-fused/BootROM/LK-domain, not in Linux/TEE | LK body not plaintext; exact AP SoC eFuse keymgr/layout unknown; AP LK fastboot/console presence unknown |
| 2. AP OS images verified/loaded by LK | `normal.img` (kernel + ramdisk + DTBs), `tos.img` (`LATF` + `TZOS`), `scp.img` (`BLM0`) | `IM*H` v2 `PRAK`/`TBIE`: `normal`/`TKRN` 23 chunks; `tos`/`TKRN` `LATF`+`TZOS`; `scp`/`TSCP` `BLM0` | `PRAK` RSA-3072 signature over each container header | All carry `enc_key=TBIE`; payload entropy ≈8.0/byte → inner layer; LK decrypts before jump | Same AP SoC boot-chain key domain as LK; **separate from modem/radio KEK table** (O4 cross-evidence: modem TBIE key fails AP `scp`/`tos`/`normal` `plain_cksum`) | Does LK derive/use one AP key for all four, or per-image keys? Are keys in AP eFuse, CryptoCell key ladder, or sealed in LK? Not visible |
| 3. EL3/ATF + TZOS/OP-TEE | `tos.img`: `LATF` 37,136 B @ `0x3ee00000`; `TZOS` 478,688 B @ `0x3f000000`; OP-TEE 3.2 | `tos` `IM*H` `PRAK`/`TBIE`, entry `0x3ee00000`; DT reserved `atf@3ee00000`, `tzos@3f000000`, `tzasc@f5f00000`, `cryptocell-712-ree@f811a000` | `PRAK` container signature; TZOS/ATF secure-world verification | `TBIE` inner-encrypted; loaded/verified before normal world | EL3/ATF/TZOS secure world; CryptoCell/OTP key ladder; TZASC protects secure RAM | ATF/TZOS bodies not plaintext/decompiled; exact EL3/TZOS→TA key derivation and HUK derivation unknown |
| 4. TAs | `djita` (`09db…ta`, 203,296 B), `teeta` (`e91c…ta`, 284,384 B) | `IM*H` `TZTA` (`djita` date 2023-07-17, `teeta` date 2025-04-11), `PRAK`/`TBIE`, one `TZTA` chunk each | `PRAK` container signature; TEE TA loader | `TBIE` key family; live negative: `fw_util` rejects encrypted `TZTA` (`0xffff000a`/zeros); 320 candidates / 1,280 attempts 0 pass | TEE/keyrepo domain; keyrepo tags `key_repo` in TEE_UNRD/RPMB-backed secure storage (G2 Pigeon plaintext keyrepo TA evidence); N3 unit has no keyrepo pack (`0xffffffff`) | N3 TA key derivation path not recovered; whether `derive_key` can yield TA/TBIE key is Track B |
| 5. DSP / update containers | `ss_dsp0/1.fw` (35,968 B each, `DIMG`), `2805` update (`UFIE`, fw 1100/1300) | `DIMG` `TBIE` 4 chunks; `2805` `PRAK`/`UFIE` | `PRAK` RSA-3072 | `TBIE`/`UFIE`; `dji_fw_verify` oracle decrypts signed `UFIE` 2805 live; rejects encrypted `TBIE` targets | TEE fw_verify TA `09db…` handles `PRAK`/`UFIE`; DSP/TBIE key not recovered | Relationship between AMT `derive_key` root secret and fw_verify TA key policy unknown |
| 6. Radio die (cross-check, not AP) | Sparrow2 `bootarea.img`, `ap/cp/dsp/l1c/scp.img` | `TBIE`/`TKIE`/`FCIE` container families; radio LK `BLLK`/`BLFA` | RSA public-key structure differs per unit/product; `PRAK` in radio containers | Per-unit KEK records `TBIE`/`TKIE`/`FCIE` in LK RAM after `modem-pub_key bootarea.img`; filled from eFuse/OTP; per-unit keys | Radio die eFuse/OTP controller (`0x4802…`/`0x4804…`), LK keymgr; not AP SoC, not Android/TEE | N3 radio LK plaintext available; AP boot chain uses separate key domain |

### Key-family map

| Identifier | Meaning / observed role | Where it appears | Custody / status |
|---|---|---|---|
| `PRAK` | RSA auth key identifier (`auth_key=PRAK`, `auth_alg=0x40003` = RSA-3072) | All AP boot-chain/TA/DSP/OTA containers parsed here | Public verification material/version IDs public; **signing private key not on device / not recovered**; `PRAK-2021-09` PSS/PKCS#1 combinations 0/12 |
| `TBIE` | Trusted Boot Image Encryption key family; `enc_key=TBIE` on AP LK, `normal`, `tos`, `scp`, `djita`, `teeta`, `ss_dsp`, and radio containers | AP containers all carry the tag; outer per-image `scram_key` is wrapped with the selected key family | The **tag** is shared; the **actual key** is per-domain: AP boot-chain inner key (eFuse/SoC custody) ≠ modem KEK (radio eFuse) ≠ TEE/TA key domain |
| `TKIE` | Trusted Kernel Image Encryption key family (`IMAGE ENC KEY V2`) | Radio KEK slot record 1 (radio `ap/cp/dsp/l1c/scp`); not observed as `enc_key` on N3 AP boot images parsed here | Per-unit radio KEK record filled from eFuse; AP-side use not observed |
| `FCIE` | Firmware/container encryption key family (`IMAGE ENC KEY V2` per radio LK string) | Radio KEK slot record 2; not observed on N3 AP boot images parsed here | Per-unit radio KEK record filled from eFuse; AP-side use not observed |
| `STUE` | Alternate key-family label listed alongside `UFIE` in [crypto-and-containers.md](crypto-and-containers.md) | No N3 AP boot-chain artifact parsed here carries `STUE`; not found in boot0/normal/tos/scp/TA/DSP headers | **Unobserved/legacy family**; do not assume it protects AP boot chain |
| `UFIE` | Update Firmware Image Encryption family; `2805` update modules fw `1100`/`1300` | `zv300.cfg.sig`/`2805` modules; live `dji_fw_verify` oracle decrypts signed modules | Handled by fw_verify TA `09db…`; public old UFIE keys fail N3 `1100`/`1300` |
| `HUK` / root secret | Hardware Unique Key / root secret used to derive secure-storage, TA, log, identity subkeys | Secure world / eFuse-OTP / CryptoCell key ladder; not exposed in `/sys` or DT | Not disclosed by public Mini 4 Pro work; direct HUK read not demonstrated |
| `KEK` | Key-encryption-key slot wrapping per-file content keys; in radio LK a 3-record RAM table (`<16 B key><4 CC id><u32 name ptr>`, stride 24, end word 3) | Radio LK RAM only after `modem-pub_key bootarea.img`; records `TBIE`/`TKIE`/`FCIE`; no equivalent AP table visible in normal world | AP-side equivalent (if any) is inside encrypted LK/BootROM; not in Linux/TEE |
| eFuse / OTP | Physical fuse/OTP storage for per-unit keys, root-key hash, lifecycle/security state | AP SoC: **no Linux `nvmem`/efuse device** on N3; only `efuse_power` regulator. Radio die: eFuse controller `0x4802xxxx`/`0x4804xxxx` | AP eFuse content/layout unknown; secure-world/hardware only. Never write fuses/OTP |
| RPMB / secure storage | Anti-rollback counter and keyrepo backing store | `firmware.antirollback` via TA `02941ce9-…`; keyrepo tag `key_repo` via TEE_UNRD/RPMB (G2 Pigeon TA static evidence) | RPMB key in secure world/hardware; `mmcblk0rpmb` write-once; N3 unit has no keyrepo image |

**Key-distinction summary:** `TBIE` is a **header key-family tag**, not one
global key. The AP boot chain's inner encryption key is in a different custody
domain from the radio die's per-unit KEK table and from TA/keyrepo material.
The public Mini 4 Pro chain confirms the same separation at the outcome level:
TA code exec disclosed derived firmware/TA/log/identity keys but left the
bootloader encrypted, verified boot intact and HUK/signing keys undisclosed
(**EXTERNAL**, [mini4pro-tee-and-bootloader.md](mini4pro-tee-and-bootloader.md)).

---

## 2. Concrete static artifacts, offsets, sizes and UUIDs

All values below are **STATIC** from the local extracted archive artifacts (plus
cited **LIVE** prior results). Key bytes are intentionally omitted.

### 2.1 A/B hardware boot partitions and LK container

| Artifact | Size / hash | Relevant offsets / fields |
|---|---|---|
| `boot0.bin` | 4 MiB; SHA-256 `664fdc90a04ea1bfcebdf77caa0f97131234d1f037d381afabbeec149cfb15dd` | fw-1000 LK; date `0x20260609`; `im` marker at `0x3FFE00` |
| `boot1.bin` | 4 MiB; SHA-256 `435cc087c4d8b28cc05ead27aba5f06aa8ea7fd02074383107c8213ac908b7ee` | fw-0900 LK; date `0x20260325`; last sector zero |
| `bootarea.img` (fw-1000 OTA) | 1,127,904 B; SHA-256 `14c2609cc56a15a30cc9a2d8b74b0e864a4ba6dacb0a6414480b118044537bc3` | bit-exact to `boot0[0:0x1135E0]`; rest of boot0 zero padding |
| Boot partition offsets | — | `0x0` custom 0x60/701-byte header blob (identical boot0/boot1); `0x400` `IM*H` image #1 (`bootloader`/`TBLD`, hdr 0x100, sig 0x180, payload `0x680`); `0x430` wrapped `scram_key`; `0x460` type `TBLD`; `0x468` date; `0x46C` `encr_cksum`; `0x4A0` digest; `0x4C0` chunk `BLLK` off 0 size `0x348F8` addr `0xFFFB0000`; `0x4E0` chunk `BLFA` off `0x34900` size `0x80` addr `0xFFFEA000`; `0x500` RSA-3072 sig; `0x38000` plaintext `PL*I` table; `0x390C0` `BDIF`; `0xC0000` `IM*H` image #2 `M7firmware` (hdr `0xE0`, sig `0xC00E0`, `M7FW` payload `0xC0260`, size `0x53377`, addr `0xF2600000`); `0x3FFE00` last-sector marker |
| Parsed `IM*H` fields (both images) | — | magic `IM*H`, header_version 2 (pkg_format 2018), `auth_key=PRAK`, `enc_key=TBIE`, `auth_alg=0x40003`, `anti_version=0` (`0x423` byte check), `plain_cksum` boot0 `0x56f32026` / boot1 `0x684b6549` |

`boot0`/`boot1` are A/B LK slots selected by eMMC `EXT_CSD[179]` (written by
`dji_update_engine`/`mmc_utils bootpart enable` and by LK fallback); there is no
recovery partition and no AP BootROM USB recovery. `env` is unauthenticated
CRC-protected `UNR0` (two copies at `0x0`/`0x800000` of the 16 MiB `env`
partition) holding slot/fallback keys (`boot.mode`, `crash_counter`,
`slot_*.status_*`, `lk_log_*`, `quiet`, `dji.dm_verity`).

### 2.2 Signed/encrypted AP images (fw-1000 OTA baseline)

| Image | Size / key fields | Chunks (offset/size/load) |
|---|---|---|
| `normal.img` | 29,458,400 B; `IM*H` `normal`/`TKRN`; `PRAK`/`TBIE`; hdr `0x3A0`, sig `0x180`, payload `0x520`, 23 chunks, entry `0x80000`, `plain_cksum 0x36a93ec7`, date `0x20260609`, anti 0 | `KERN` @`0x80000` size `0x100000`; `KN01`..`KN16` 1 MiB chunks; remaining `LRFS` ramdisk, `LDTB`, `DTB`..`DTB4` |
| `tos.img` | 516,480 B; `IM*H` `tos`/`TKRN`; `PRAK`/`TBIE`; hdr `0x100`, payload `0x280`, entry `0x3ee00000`, `plain_cksum 0xabba14de`, date `0x20260609` | `LATF` off 0 size `0x9110` addr `0x3ee00000`; `TZOS` off `0x9120` size `0x74DE0` addr `0x3f000000` |
| `scp.img` | 81,952 B; `IM*H` `scp`/`TSCP`; `PRAK`/`TBIE`; hdr `0xE0`, payload `0x260`, entry `0xf5e00000`, version `0x02030000`, `plain_cksum 0xae253434`, date `0x20260609` | `BLM0` off 0 size `0x13DC0` addr `0xf5e00000` |

### 2.3 TA / DSP containers

| Image | Size / fields | UUID / interface | Live negative baseline |
|---|---|---|---|
| `djita` (`09db…ta`) | 203,296 B; `IM*H` `djita`/`TZTA`, `PRAK`/`TBIE`, hdr `0xE0`, payload `0x260`, 1 chunk `TZTA` size `0x317B8`, date `0x20230717`, anti 0 | fw_util TA `09db16c0-873b-4fed-b87ea5d2b86293a2`; TEEC commands `0..6`: 0 verify, 1 load, 2 verify_load2ion, 3 verify_init, 4 verify_update, 5 verify_final, 6 verify_init_ext | Live `TBIE` targets rejected (`0xffff000a`/zeros); explicit key/version flags `0xffff0006`; `fw_util_load` on `ss_dsp0` caused OP-TEE panic/reset — **not an allowed probe** |
| `teeta` (`e91c…ta`) | 284,384 B; `IM*H` `teeta`/`TZTA`, `PRAK`/`TBIE`, hdr `0xE0`, payload `0x260`, 1 chunk `TZTA` size `0x45468`, date `0x20250411`, anti 0 | keyrepo/AMT TA `e91c9402-64a0-470f-88e7bf5d3c606b6a`; TEEC commands `0x40` pack update, `0x41` read pack version, `0x42` read key, `0x43` key length; key names `<32` chars + selector/version | Live `read_pack_version` = `0xffffffff` (no keyrepo image); no keyrepo pack found on unit/archive |
| `ss_dsp0/1.fw` | 35,968 B each; `IM*H` `dspimage`/`DIMG`, `PRAK`/`TBIE`, hdr `0x140`, payload `0x2C0`, 4 chunks `DATE` `0x20` @`0xf00a8000`, `DATE` `0x20` @`0xf0053010`, `DATI` `0x2C0` @`0xf00a0000`, `CODI` `0x86C0` @`0xf0080000`, date `0x20230911` | DSP loader / fw_util path | Rejected by TA command 4 `0xffff000a`; `fw_util_load`/DSP path unsafe |
| Anti-rollback TA | `libamt_util.so` `dji_upgrade_get_unrd("firmware.antirollback", 0x16, …)` | TA UUID `02941ce9-a064-0f47-88e7-bf5d3c606b18`; TEE/RPMB-backed secure storage | High word check `(val >> 16) == 0xdc61` enforces low byte vs `bootarea.img` header offset `0x423` (magic `IM*H` at `+0x400`); N3 packages all `antirollback="0"`/`anti_version=0`; O4 Lite has `antirollback=1`/`0xdc610101` |

### 2.4 TEE / secure-world DT and device surface (N3 live FDT)

- **LIVE + STATIC**: N3 `/sys/firmware/fdt` (165,929 B) has
  `firmware { optee { compatible = "linaro,optee-tz"; method = "smc"; } }`,
  `arm,cryptocell-712-ree@f811a000`, `tzasc@f5f00000`, and reserved regions
  `sec_rsv@3ba00000`, `icc_rsv_mem@3bc00000`, `dsp@3be00000`, `atf@3ee00000`,
  `tzos@3f000000`; **no Linux `nvmem`/efuse device** (only `efuse_power`
  regulator). OP-TEE driver revision 3.2 initializes; `/dev/tee0`,
  `/dev/teepriv0`, `/dev/tzasc`, `/dev/ion`, `tee-supplicant` are present.
- **LIVE**: N3 `dji_services` SELinux policy has `/dev/tee*` access; G2 bench
  has root ADB and both `09db…ta`/`e91c…ta` visible. Reading TZASC-protected
  `0x3ba00000` via `/dev/fmem` caused a reset — avoid `sec_rsv`/`dsp`/`atf`/
  `tzos` physical reads.
- **LIVE (config/static)**: N3 `0900`/`1000`, G3 `1400`/`1600` kernels have
  `CONFIG_DJI_STRICT_MEM=1`; N3 also has `CONFIG_DEVMEM_ADDR_LIMIT=1` and no
  `CONFIG_STRICT_DEVMEM`; `/dev/fmem` is a separate read-only System-RAM path
  from `/dev/mem`; neither changes secure-world/TZASC/OP-TEE boundaries.

### 2.5 Radio-die KEK/eFuse reference (analog, useful static map)

The radio die is a separate domain, but its plaintext LK is the best static
reference for the shared DJI LK framework's keymgr/eFuse path
(**STATIC**; [sparrow2-container-encryption.md](../sdr/sparrow2-container-encryption.md),
[g3-maskrom FINDINGS](../reversing/raw/g3-maskrom/FINDINGS.md),
[O4/DT501 hardware](../o4/sdr2-dt501-hardware.md)):

- N3 radio LK plaintext `lk_bllk.bin` = 87,088 B, base `0x61100000`
  (`artifacts/sparrow2-plaintext/`); strings `TBIE` file `0x14de0`, `TKIE`
  `0x14df8` (also `0xb550`), `FCIE` `0x14e10` (`0xb54c`), `IMAGE ENC KEY`
  `0xd0d4`/`0xd0e2`, `Efuse verify` `0xee3b`, `Not support ROM Key`
  `0x13ee5`.
- G3 radio LK functions: decrypt dispatch `0x6110ada8–0x6110b03e`, key lookup
  `0x6110b39c`, HW-AES scram unwrap `0x6110ac88`, HW cipher init `0x6110ab4c`;
  OTP read helper `0x61102e50` (`[0x48043008]=index`, `[0x48043004]|=4`,
  latch `[0x48043018]`); `keymgr_get_rom_pubkeyhash`/`romrrpk` at
  `0x61103730`, `se_get_image_root_enc_key` at `0x611006b4`; root-key read
  gated on `0x4804003c` bit 25; AES engine `0x11000000`/`0x11001080`; eFuse
  group table at LK `+0x14b54` → MMIO bases `0x48020000`, `0x48021000`,
  `0x48028000`, `0x48029000`, `0x4802a000`, `0x48036000`.
- KEK slot table `<16 B key><4 CC id><u32 name ptr>` stride 24, records
  `TBIE` (`IMAGE ENC KEY`), `TKIE`, `FCIE`, end word `3`; filled from eFuse
  only by `boot_verify_init` (radio `flash modem-pub_key bootarea.img`);
  per-device table address: G3 `0x61114a18`, O4 `0x611149a8`, DT501
  `0x61115bf0`. O4 `scp`/`tos`/`normal` carry product ID `0xb20000` and the
  modem's `TBIE` key fails their checksums → **modem KEK ≠ AP boot-chain key**.
- Radio LK console is output-only on O4; key table is zero in keyless mode
  (`keyid=0x214`), populated only after the pubkey/bootarea flash. No efuse
  writes were made.

---

## 3. What TA code exec can reach vs what stays out of reach

Assumed starting point: local root + TA session access (already present on the
bench G2/N3/G3), plus a Track A/B primitive equivalent to the Mini 4 Pro public
chain: FW Verify TA TOCTOU decrypt oracle and/or AMT/keyrepo TA memory-safety +
`derive_key` (**EXTERNAL** basis; portability to our TA versions is
**HYPOTHESIS** until Tracks A/B verify it).

| Target key / secret | Reachability after TA code exec | Reasoning / evidence | Testable check |
|---|---|---|---|
| TA/firmware update keys handled by fw_verify TA (including `UFIE` path, `PRAK` verify state) | **Plausible / partial** | TA is already the verifier/decryptor; TOCTOU code exec operates inside that TA. Signed `UFIE` `2805` already decrypts through the legitimate oracle; code exec could add arbitrary chunk/header paths or leak TA-local keys | Track A; keep output to scratch, verify against `cfg.sig` `md5_unsign` |
| `TBIE` keys for `djita`/`teeta` TAs and `ss_dsp0/1` DSP containers | **Plausible if same TEE/keyrepo root secret** | Mini 4 Pro AMT TA `derive_key` claim: ~26 keys for firmware/TA/log decryption, identity/private-key recovery, MAC forgery (**EXTERNAL**). Our N3 keyrepo pack is absent, so keys must be derived or sealed in TEE rather than loaded from a pack | After Track B: call derive in TA memory only; offline verify candidate against `TZTA`/`DIMG` `plain_cksum`/SHA-256; do not write flash |
| Device identity / log / MAC keys inside TEE keyrepo | **Plausible** | Same `derive_key` claim; G2 Pigeon keyrepo TA uses TEE_UNRD/RPMB `key_repo` with `%s-V%02d` entries | Static key-name inventory of `libamt_util`/`teeta`; only read-only keyrepo queries |
| AP boot-chain inner key (`boot0/1` LK, `normal`, `tos`, `scp`, `M7firmware`) | **Out of reach by default; HYPOTHESIS only** | Outer `TBIE` unwrap leaves random payload (inner eFuse/SoC-keyed layer). Modem KEK is a separate domain from AP boot chain (**STATIC** O4 cross-evidence). Public Mini 4 Pro TA code exec left bootloader encrypted (**EXTERNAL**). AP eFuse/keymgr is not visible in Linux/TEE; no AP LK/TZOS key derivation path exposed to TAs | If a TA-derived candidate ever exists, offline test it against `boot0`/`normal`/`tos`/`scp` `plain_cksum`/SHA-256; expected fail. Also compare AP vs radio product-ID/key-domain separation |
| EL3/ATF (`LATF`) / TZOS / OP-TEE OS-core | **Out of reach from a TA** | TA runs confined to TA memory under TZOS/OP-TEE; Mini 4 Pro disclosure explicitly does not demonstrate TEE OS-core compromise or escape beyond AMT TA. `tos.img` is `PRAK`/`TBIE` protected and verified before normal world; `atf@3ee00000`/`tzos@3f000000` are TZASC-protected | Requires a separate TZOS/OP-TEE kernel or EL3/ATF bug; static target only for now |
| HUK / root secret itself | **Out of reach** | `derive_key` returns subkeys, not the HUK/root key; public advisories state hardware-unique-key disclosure not demonstrated. HUK lives in SoC eFuse/OTP/CryptoCell ladder, not Linux/TEE memory | Any claim of HUK must show direct extract from secure world/eFuse; TA derive outputs do not establish HUK |
| `PRAK` RSA-3072 signing private key | **Out of reach** | Device carries public verification material / key IDs, not the private key. `PRAK-2021-09` public key is known, private key unrecovered (12 PSS/PKCS#1 combos 0/12); test-keys OTA build key is a separate recovery-package key, not PRAK | Verify any recovered key by valid RSA-3072 signature over a boot container header; no such key in artifacts |
| RPMB anti-rollback counter / RPMB write key | **Counter readable through TA API; key/writes out of reach** | Counter lives in RPMB-backed secure storage via TA `02941ce9-…`; RPMB key is secure-world/hardware; `mmcblk0rpmb` write-once; `update_key`/RPMB writes forbidden. Even if a TA can read/derive MAC keys, lowering the counter is not a demonstrated operation | Read-only stock `dji_upgrade_get_unrd("firmware.antirollback", …)` harness; never write |
| Radio-die KEK table (`TBIE`/`TKIE`/`FCIE` per-unit) | **Out of reach from AP TA** | Separate SoC/die and key domain; populated in radio LK RAM from radio eFuse; AP TA cannot reach radio SRAM/eFuse. Public Mini 4 Pro flight controller was also a separate key domain | Only radio-die research could reach it; no AP-side experiment can |
| TZASC configuration / secure RAM | **Out of reach** | TZASC hardware firewall configured by secure world; normal-world permissive/root and TA access do not rewrite it; `/dev/fmem` reads of protected ranges reset the unit | Observe only via read-only `dmesg`/DT; no protected-range reads |

**Yes/no answer:** **No — TA code execution does not imply bootloader unlock
or verified-boot disable.** It can plausibly expose/derive the
TEE/keyrepo-domain keys (TAs, DSP, update/device/log keys) and thereby make
TA internals decryptable, but the AP boot-chain inner key, PRAK signing key,
HUK/root secret, EL3/ATF/TZOS, TZASC and RPMB hardware key remain outside the
TA boundary. This matches the external Mini 4 Pro outcome and the independent
evidence that the modem/radio KEK domain is separate from the AP boot chain.

---

## 4. What an actual bootloader unlock / verified-boot disable would require

| Gate | Current state on N3/G2/G3/O4 family | What would have to be defeated | Concrete artifact / check | Risk / constraint |
|---|---|---|---|---|
| Boot ROM → LK load/verify | BootROM selects boot0/1 by `EXT_CSD[179]`; LK is `PRAK`/`TBIE` + inner-encrypted; no AP BootROM USB rescue | BootROM/LK parser or memory-safety/flash-lock bug before verification, or an engineering/debug bypass | `boot0`/`boot1`/`bootarea` offsets in §2.1; radio LK's keyless copy-door analogue is radio-side only (**STATIC/LIVE** O4) | Writing bad boot0/1 can brick AP side (no AP BootROM recovery); never write boot partitions |
| `PRAK` boot-image signature | `auth_key=PRAK`, `auth_alg=0x40003`, RSA-3072 header signature on LK, `normal`, `tos`, `scp`, M7, TAs | Recover `PRAK` RSA-3072 private key or find LK/TZOS signature-verification bypass | Signatures at boot0 `0x500`/`0xC00E0`, `normal` after hdr, `tos`, `scp`; public PRAK keys/private-key negatives in [crypto-and-containers.md](crypto-and-containers.md) | Signature gate cannot be satisfied by TA-oracle plaintext alone; TA code exec does not supply private key |
| Inner AP container encryption | Outer `TBIE` unwrap with public `TBIE-2021-08` leaves high-entropy payload (`boot0`/`boot1`, `normal`, `tos`, `scp`); inner key is SoC/eFuse/OTP-derived and separate from modem KEK | Recover/derive AP eFuse/OTP key ladder, or find LK/TZOS decryption bypass; then also satisfy signature | Boot0 payload `0x680`/`0xC0260`; `normal` payload `0x520`; `tos` `0x280`; `scp` `0x260`; all `plain_cksum`/SHA-256 checks; no AP eFuse `nvmem` node | Even knowing inner key does not bypass PRAK unless verification is also bypassed; eFuse writes irreversible |
| EL3/ATF (`LATF`) + TZOS/OP-TEE | `tos.img` `LATF` @`0x3ee00000` + `TZOS` @`0x3f000000`; `PRAK`/`TBIE`; OP-TEE 3.2; TZASC `f5f00000`; CryptoCell `f811a000`; reserved `sec_rsv`/`atf`/`tzos` | EL3/ATF or TZOS/OP-TEE OS-core exploit, or a secure-world SMC/PTA bug that writes fuses/verification state; TA-only code exec is insufficient | DT map §2.4; `tos.img` chunk table §2.2; `djita`/`teeta` TEEC commands §2.3 | TZASC-protected reads caused reset; no hardware debug/JTAG path known; TA bug is below TZOS |
| eFuse/OTP/lifecycle state | AP SoC Linux has no `nvmem`/efuse node, only `efuse_power` regulator; radio die OTP/eFuse controller is radio-side (`0x4804xxxx`); OTP security controller read path in radio LK `0x61102e50` | Hardware fuse programming, secure-world keymgr/LCS state change, or OTP/efuse read primitive | §2.4/§2.5; radio `0x48043000/04/08/18`, status `0x4804003c`; AP equivalent unknown | OTP/eFuse writes are one-way and forbidden; no AP read/write primitive found |
| Verified boot / dm-verity / OTA signature | `/system` dm-verity mode 2 (`restart_on_corruption`); recovery L2 whole-package signature against `/res/keys` (inside encrypted `normal` ramdisk; build is `userdebug/test-keys`); upgrade center L1 can skip `dji_fw_verify` for unsigned packages but recovery L2 remains; OTA RPMB anti-rollback check | Disable dm-verity/cmdline or forge package signature, then flash a valid boot chain; unsigned package still cannot install through recovery; even signed package needs valid PRAK/TBIE boot images | `normal.img` ramdisk `/res/keys` unreadable offline; `boottime_test.sh` env toggles `quiet`, `dji.dm_verity` (LK consumer unverified); `bootarea.img` anti-rollback byte `0x423` | Root can write inactive slots with `dd`, but modified `normal`/system fails boot verification/dm-verity; never use recovery/OTA as a write path without a new owner gate |
| RPMB / anti-rollback | Anti-rollback value in TEE/RPMB secure storage via TA `02941ce9-…`; N3 `antirollback="0"`/`anti_version=0` makes the gate currently inert; O4 Lite `antirollback=1` (`0xdc610101`) enforces | Lowering/erasing RPMB counter or finding a rollback gap; `mmcblk0rpmb` write-once; key in secure world | TA UUID/length `0x16`/magic `0xdc61`/bootarea `0x423`; §2.3 | RPMB/OTP writes forbidden; anti-rollback is a constraint on downgrading to an older LK/OS with a bug, not itself an unlock |
| UNR0 `env` test/state keys | `UNR0` has unauthenticated CRC only; root can edit slot/fallback/test keys via `/dev/unrd` (`unrd -s`); `boot.mode`, `status_*`, `crash_counter`, `quiet`, `dji.dm_verity` affect LK/userspace boot flow | Does **not** bypass PRAK/TBIE boot-image verification; may only change slot/fallback, recovery entry or test logging/verity cmdline semantics | `SCR/boottime_test.sh` sets `unrd quiet 1` + `unrd dji.dm_verity 1`; `lk_log_*` env items and `boot.mode` paths in [lk-boot-and-slot-fallback.md](lk-boot-and-slot-fallback.md) | **HYPOTHESIS**: `dji.dm_verity`/`quiet` or `force_ota` might alter LK-passed cmdline/verity behavior; unverified because LK is encrypted; test only on sacrificial bench with new gate, never by writing env in this track |

**Practical unlock requirement summary:**

1. A **pre-verification code-execution weakness** in BootROM, AP LK, or
   EL3/ATF/TZOS (memory-safety, parser bug, keyless copy/door analogue,
   fastboot/console bug, or a debug/engineering lifecycle bypass), **or**
2. **Recovery of the PRAK RSA-3072 private signing key** (not present on
   device) **plus** the AP boot-chain inner content key (SoC/eFuse-derived),
   **or**
3. A **secure-world/fuse compromise** that changes the verification policy,
   key ladder or boot selection before/outside normal-world/TA execution —
   which a TA bug alone does not provide.

Verified-boot disable additionally needs the dm-verity/OTA-package gate and
the boot-chain signature gate addressed; changing `env`/slot state or flashing
an unsigned inactive slot is not enough.

---

## 5. Testable hypotheses

All are **HYPOTHESIS** unless marked otherwise; none require hardware writes.

1. **H1 — TA-derived keys stay in the TA/DSP/update domain.** If Track B's
   `derive_key` returns candidate keys, test each offline against
   `plain_cksum`/SHA-256 of `djita`, `teeta`, `ss_dsp0/1` first, then against
   `boot0`, `normal`, `tos`, `scp`, `bootarea`. Expected: TA/DSP containers may
   pass if the root secret matches; AP boot-chain containers fail or show a
   different key domain. No key output in repo; compare hashes only.
2. **H2 — AP boot-chain inner key is eFuse/SoC-derived, not the radio KEK or
   TA key.** Static evidence: outer `TBIE-2021-08` unwrap leaves random
   payload; modem KEK fails AP containers on O4; AP DT has no nvmem/efuse
   node; radio LK eFuse keymgr path is separate. Test: any derived/pulled key
   candidate must pass AP `plain_cksum`/SHA-256 to overturn this; also parse
   AP `IM*H` product/flags metadata and compare with radio containers.
3. **H3 — `dji.dm_verity`/`quiet`/`force_ota` are LK-consumed test toggles
   that might alter verity or boot cmdline.** Static script shows the test
   harness writes those env keys; whether LK or userspace consumes them is
   unverified. Read-only test: inspect existing `lk_log_*`/`/blackbox/system/
   lk_log_*.log`, `/proc/cmdline`, `dmesg` for `dm_verity`/`quiet` effects on a
   bench unit (no `unrd` writes); only after a new owner gate and full backup
   could a sacrificial unit test a write.
4. **H4 — LK/ATF boot-chain key is recoverable from a non-secure RAM remnant
   or LK log?** **HYPOTHESIS**; read-only non-secure `/dev/fmem` dump after
   boot could contain plaintext LK/kernel/TZOS fragments or stale buffers
   (never read TZASC-protected `sec_rsv`/`dsp`/`atf`/`tzos` ranges; prior
   protected read reset the unit). If fragments contain a key, verify offline
   against container checksums only; do not commit key material.
5. **H5 — Recovery L2 `/res/keys` might be AOSP test-keys.** Build reports
   `userdebug/test-keys` and `otacerts.zip` testkey, but `/res/keys` is inside
   encrypted `normal.img` ramdisk and was not read offline. Even if package
   signature were bypassed, LK `PRAK`/`TBIE` boot verification and dm-verity
   remain. Read-only test: inspect existing `/cache/recovery/last_log` or a
   bench recovery log if already present; do not invoke recovery writes.
6. **H6 — AP LK container inner decryption/verification path mirrors the
   plaintext radio LK framework.** Radio LK static code shows the keymgr/eFuse
   + HW-AES + `plain_cksum`/SHA-256 flow; AP LK is encrypted/no plaintext.
   Static comparison of container layout/chunk fields is possible offline; a
   live AP LK console/fastboot/log extraction would be required to prove
   behavior. No AP fastboot PID exists in `/etc` configs; AP LK console
   availability remains unknown.
7. **H7 — TZOS/ATF is the wall, not the TA.** A TA bug (S-EL0) should not
   read/write EL3/ATF/TZOS memory, TZASC config, eFuse, or RPMB raw key;
   test only after Track A/B positive and only inside TA/secure-world allowed
   interfaces. Expected: `tos`/`LATF`/`TZOS` and AP boot-chain key remain
   inaccessible; any contrary result would indicate a TZOS/OP-TEE escape,
   which is a separate CVE class.

---

## 6. Read-only / volatile bench experiments (proposed; no writes)

**A. Offline static (no device):**
- Re-parse `boot0`/`boot1`/`bootarea`, `normal`, `tos`, `scp`, `djita`,
  `teeta`, `ss_dsp0` headers (all fields in §2) and record `enc_key`/`auth_key`/
  `anti_version`/chunk offsets; confirm `TBIE` tag sharing and separate
  container metadata/product IDs.
- Parse `UNR0` env copies (read from existing read-only dumps if present) and
  list `quiet`, `dji.dm_verity`, `boot.mode`, `lk_log_*`, slot state; read
  `boottime_test.sh` static.
- Compare the plaintext radio LK keymgr/eFuse offsets in §2.5 against AP
  encrypted LK container fields; no AP plaintext assumed.

**B. Live read-only on an owned rooted bench unit (existing owner rules):**
- Read-only `unrd` (no `-s`/`-d`/`-c`), `mmc_utils extcsd read` (no
  `bootpart enable`), `/proc/cmdline`, `dmesg`, `/sys/firmware/fdt`,
  `/proc/iomem`, device-tree nodes, `/sys/block/mmcblk0boot{0,1}` hashes, and
  any existing `lk_log_*`/`lk_log_*.log` text. Do not write env, boot
  partitions, partitions, OTP/eFuse or RPMB.
- Existing legitimate `dji_fw_verify` default-path oracle runs only with
  signed `PRAK`/`UFIE` inputs and scratch `-o` output (already live-verified on
  G2 `2803`/`2805` and N3 `1100`/`1300`). Do not repeat broad TA fuzzing,
  `fw_util_load`/DSP loads, malformed TA commands, or explicit key/version
  flags (`0xffff0006` negative baseline).
- If a read-only keyrepo query is desired, command `0x41` (read pack version)
  is the existing negative (`0xffffffff`); no update/read-key commands on a
  unit with no keyrepo image without new owner gate.
- Optional read-only anti-rollback check: a user-space harness calling the
  stock documented `libamt_util.so` read API `dji_upgrade_get_unrd(
  "firmware.antirollback", 0x16, …)` (no `update_key`, no RPMB write) to record
  whether the value has high word `0xdc61`/low byte; if unavailable or denied,
  record negative only.

**C. Volatile bench (RAM-only, owner-gated; no persistent state):**
- Read-only non-secure System-RAM capture via `/dev/fmem` on a bench unit
  after boot, strictly avoiding `sec_rsv@3ba00000`, `dsp@3be00000`,
  `atf@3ee00000`, `tzos@3f000000` (prior protected read triggered reset);
  search only for plaintext LK/TZOS/kernel fragments or stale verification
  buffers, never commit key material.
- After Track A/B has a documented bounded TA primitive: exercise it only in
  volatile TA memory against a scratch/copy input or known signed carrier,
  capture return codes/output hashes, and verify derived candidate keys
  offline against container `plain_cksum`/SHA-256. Stop immediately on
  OP-TEE panic/reset, `SW OPTEE panic`, or USB loss. Never invoke on boot
  partitions, never write env/partitions/OTP/eFuse/RPMB.
- If a future owner gate permits testing `dji.dm_verity`/`quiet` semantics,
  do it only on a sacrificial bench unit with full backups and a recovery
  route; not part of this read-only track.

**D. Explicitly not allowed here:** flashing boot0/1/normal/tos/scp, OTA/
recovery writes, `fw_util_load`/DSP load, `/dev/mem` or `/dev/fmem` writes,
malformed TA commands, keyrepo writes (`amt_util_factory keyrepo update_key`),
stopping DJI services, installing modules, changing SELinux, OTP/eFuse/RPMB
operations, or reads of TZASC-protected ranges.

---

## 7. Open questions / remaining unknowns

1. Exact AP SoC eFuse/OTP/KEK map and HUK derivation: no Linux nvmem node; AP
   LK/BootROM/ATF/TZOS bodies encrypted; cannot be read from current artifacts.
2. Relationship between N3 `TBIE` tag on AP bootchain vs modem KEK vs TEE TA
   key: container tags match but keys/domains differ; whether any AP secure
   world key derivation exposes a bootchain key to a TA is untested.
3. Whether Track A/B TA versions expose the Mini 4 Pro TOCTOU/AMT
   `derive_key` primitives on G2/N3/G3/O4; this synthesis assumes them only as
   a hypothetical bridge.
4. `dji.dm_verity`/`quiet`/`force_ota` LK semantics and LK-side slot/fallback
   constants (crash threshold, `status_successful` vs `status_bootable`) are
   inside the encrypted LK; recoverable only via LK plaintext/console/log
   evidence.
5. AP LK fastboot/console presence; no AP btloader USB PID in `/etc` configs
   and no AP BootROM recovery path.
6. Whether a TA code-exec key derivation can ever produce a candidate passing
   AP bootchain `plain_cksum`; expected **no**, testable offline without
   writes.

---

## 8. Related evidence

- [TA/oracle work plan](ta-oracle-workplan.md) — Track C scope and acceptance.
- [Mini 4 Pro TEE chain and bootloader boundary](mini4pro-tee-and-bootloader.md) — **EXTERNAL** public chain limits (root → TA code exec, no bootloader/HUK/signing-key break).
- [On-device fw_verify oracle](on-device-fw-verify-oracle.md) — **LIVE** signed `PRAK`/`UFIE` decrypt oracle and negative `TBIE` baseline.
- [Crypto and containers](crypto-and-containers.md) — `IM*H` v2 fields, `PRAK`/`TBIE`/`UFIE`/`TKIE`/`FCIE`/`STUE` notes and key-negative results.
- [LK boot and slot fallback](lk-boot-and-slot-fallback.md) — `boot0`/`boot1`, `EXT_CSD[179]`, `UNR0`, `PL*I`, `BDIF`, `M7firmware`, A/B recovery.
- [Update engine and repair](update-engine-repair.md) — recovery L2 `/res/keys`, RPMB anti-rollback TA, signed/unsigned package split.
- [Kernel subsystems](dji-kernel-subsystems.md) — `/dev/mem`/`/dev/fmem`, `DJI_STRICT_MEM`, SELinux hooks, TZASC/secure-world boundary.
- [ZV300 post-closeout deep dives](../firmware/zv300-post-closeout-deep-dives.md) — **LIVE** N3 DT/TZASC/OP-TEE facts and `fw_util`/keyrepo negatives.
- [ZV300 1100/1300 plaintext](../firmware/zv300-1100-1300-plaintext.md) — **LIVE** `UFIE` decrypt results and unchanged verification stack.
- [Sparrow2 container encryption](../sdr/sparrow2-container-encryption.md) — **STATIC** radio LK eFuse/keymgr/KEK slot model.
- [G3 LK mask-ROM analysis](../reversing/raw/g3-maskrom/FINDINGS.md) — **STATIC** `keymgr_get_rom*`/OTP/eFuse path, no ROM read primitive.
- [O4/DT501 hardware](../o4/sdr2-dt501-hardware.md) and [O4 Air Unit hardware](../o4/o4-air-unit-hardware.md) — **LIVE** per-unit modem KEK table and separate AP/modem key domains.
