# Cross-device TA / oracle inventory (N3, G2, G3, O4 Air Unit, SDR2)

[Boot and recovery](README.md) · [TA/oracle work plan](ta-oracle-workplan.md) · [fw_verify oracle](on-device-fw-verify-oracle.md) · [Mini 4 Pro TEE chain](mini4pro-tee-and-bootloader.md) · [Crypto containers](crypto-and-containers.md)

**Status:** Track D, static inventory (2026-12-25) plus live read-only
baselines on G2, G3, N3 and O4 Air Unit. G2/G3/N3 match their static
TA/client hashes; O4 Air Unit live `29696` exposes four TAs (two known UUIDs
plus two extra UUIDs) and matches the G3 `0029`–`0300`/G2 client binaries
checked below. G2 `0x41` returned keyrepo pack version `1` (factory pack
present), while G3/N3/O4 `0x41` (and N3/O4 `0x43`) returned `0xffffffff`
origin 4 (no image). Own-package `dji_fw_verify` oracle runs covered G2 full
`cfg`/`2803`/`2805`, G3 full `1403`/`2803`/`cfg`, N3 full
`1403`/`cfg`/`2805`, and O4 `cfg` only (the 166.7 MB `0802` input does not
fit free user storage on this USB-only unit). No `fw_util_load`, malformed TA
calls, keyrepo writes, `0x40`/`0x42` calls, `/dev/mem` writes or service stops
were performed. No serials, keys or host-specific paths are reproduced; only
UUIDs, sizes, container metadata and SHA-256 hashes are cited.

---

## 1. Bottom line

- **G2, G3, N3 and O4 Air Unit share the two `/vendor/ta` UUIDs `09db…` and
  `e91c…`; O4 also carries two additional TAs:**
  - fw_util / firmware-verify TA `09db16c0-873b-4fed-b87ea5d2b86293a2`
    (on-disk container `djita`, type `TZTA`, 203,296 B on every G2/G3/N3 build
    checked). `libfw_util_ca.so` contains this TA UUID; `dji_fw_verify` and
    `libfw_util.so` do not contain the literal UUID.
  - AMT / keyrepo TA `e91c9402-64a0-470f-88e7bf5d3c606b6a` (on-disk container
    `djita` on G2 and early N3/G3 builds, `teeta` on later N3/G3 builds; size
    175,328–288,544 B). `libamt_util.so` contains this TA UUID.
- **The container tag is not bound to the UUID:** the same `e91c…` UUID has a
  `djita` tag on G2 all builds, G3 `0029`–`0300` and N3 `0112`–`0400`, and a
  `teeta` tag on G3 `0900`–`1600` and N3 `0500`–`1300`. All checked TA files are
  `IM*H` v2, `PRAK`/`TBIE`, one `TZTA` chunk, `anti_version 0`.
- **Client binaries are stable within each device family but not across
  families:** G2 has identical `dji_fw_verify`, `libfw_util.so` and
  `libfw_util_ca.so` across all 15 public builds; G3 changed at `0300`/`0900`;
  N3 has one set across all 10 builds except `libamt_util.so` at `0500`. The N3
  client set is much smaller (~7.5 KiB `dji_fw_verify`) than G2/G3 (~68.5 KiB).
- **Full-file TA SHA-256 values differ across every checked build and every
  device family.** No exact TA file hash was shared between G2, G3 and N3 in
  the local artifact set; the shared UUID/interface does not establish a shared
  key policy or TA implementation.
- **Live G2 (`e3t_zv900`, build `19109`, `10.00.81.84`, slot 2) exact-matches
  static `01.12.0000`:** both `/vendor/ta` files and all four client binaries
  have identical SHA-256 values. Root ADB is active, `/dev/tee0` (248:0),
  `/dev/teepriv0` (248:16), `/dev/tzasc` (10:53), `/dev/ion` (10:62),
  `/dev/fmem` (241:1) and `/dev/mem` (1:1) exist. The initial probe did no TA
  call; the 2026-12-25 follow-up (below) ran the own-package oracle and
  read-only keyrepo queries, finding **keyrepo pack version 1** on G2.
- **Live G3 `1600` and N3 `1300` exact-match static `1600`/`1300` hashes.**
  G3 `38460` (`10.00.67.17`) and N3 `38448` (`10.00.67.15`, slot 2) both have
  `tee-supplicant` running, `/dev/tee0`/`/dev/teepriv0`/`/dev/tzasc`/`/dev/tzlog`/
  `/dev/ion`/`/dev/fmem`/`/dev/mem`, empty `/data/tee`, and read-only keyrepo
  queries returning `0xffffffff` origin 4 (no keyrepo image). N3's live
  `1300` TA/client SHA-256 values match the static `1300` row exactly; both
  devices also passed own-package `dji_fw_verify` oracle runs.
- **O4 Air Unit (`e3t_za530`, build `29696`) live 2026-12-25: four
  `/vendor/ta` images.** `09db…` (203,296 B) and `e91c…` (284,448 B) have
  distinct hashes from G2/G3/N3; the two additional UUIDs are
  `789463d1-d97d-4e90-a2f6039376e92644` (315,040 B) and
  `ad09a153-f7b6-4dea-8d3034d070d0dc73` (125,280 B), which public research
  maps to NFZ/geozone and ADS-B crypto roles. O4 is Enforcing, `androidboot.mode=Charger`
  (USB-only, no battery); root ADB was enabled session-only through the
  unfiltered `19/31` `dji_blackbox` handler at dst `0x1D`/src `0x0A` and the
  planted `/data/dji/boot-adb.sh` was removed afterwards. `/data/tee` is
  empty and keyrepo `0x41`/`0x43` returned `0xffffffff` origin 4 (no keyrepo
  image). The signed-only `za530.cfg.sig` decrypted live; the full `0802`
  package oracle was not run because the 166,730,816 B input does not fit any
  writable user partition in this mode. SDR2 has no local package/TA listing
  and no live TA probe; its hardware doc records `dji_amt`/`amt_test_cmd`
  userland services only.

---

## 2. TA UUID / interface matrix

| UUID | Role | On-disk file | Container / size summary | Client reference | Documented TEEC command surface | Devices/builds observed |
|---|---|---|---|---|---|---|
| `09db16c0-873b-4fed-b87ea5d2b86293a2` | fw_util / firmware verify (`fw_verify`) | `09db16c0-873b-4fed-b87ea5d2b86293a2.ta` | `IM*H` v2 `TZTA`, tag `djita`, `PRAK`/`TBIE`, 1 chunk, 203,296 B everywhere; date `0x20220513` G2, `0x20230717` G3/N3 | `libfw_util_ca.so` (UUID literal present); CLI `dji_fw_verify` via `libfw_util.so` | N3/G2 docs: commands `0` verify, `1` load, `2` verify_load2ion, `3` verify_init, `4` verify_update, `5` verify_final, `6` verify_init_ext | G2 all 15 public builds, G3 all 8 public + live `1600`, N3 all 8 public/live + `1100`/`1300` |
| `e91c9402-64a0-470f-88e7bf5d3c606b6a` | AMT / keyrepo TA | `e91c9402-64a0-470f-88e7bf5d3c606b6a.ta` | `IM*H` v2 `TZTA`, `PRAK`/`TBIE`, 1 chunk; tag/size varies by device/build (see §3) | `libamt_util.so` (UUID literal present) | N3/G2 docs: `0x40` update pack, `0x41` read pack version, `0x42` read key, `0x43` key length; key names `<32` chars and version selector | G2 all 15 public builds + Pigeon rootfs, G3 all 8 public + live `1600`, N3 all 8 public/live + `1100`/`1300` |
| `789463d1-d97d-4e90-a2f6039376e92644` | NFZ / geozone role (public mapping; not locally proven by client strings) | `789463d1-d97d-4e90-a2f6039376e92644.ta` | O4 live `29696`: 315,040 B, SHA-256 `9e853370896e54dd6a4ce6a6af57262654965ab0a0a44b9c2503f28217faced7`; container metadata not yet parsed locally | not mapped in this pass | not tested | O4 Air Unit live `29696` only | **LIVE O4** + **EXTERNAL** role mapping |
| `ad09a153-f7b6-4dea-8d3034d070d0dc73` | ADS-B crypto role (public mapping; not locally proven by client strings) | `ad09a153-f7b6-4dea-8d3034d070d0dc73.ta` | O4 live `29696`: 125,280 B, SHA-256 `4c04d1239a6587e6650bfe157218ce41955f60885e250268b5a978200c8b7ad7`; container metadata not yet parsed locally | not mapped in this pass | not tested | O4 Air Unit live `29696` only | **LIVE O4** + **EXTERNAL** role mapping |
| `02941ce9-a064-0f47-88e7-bf5d3c606b18` | TEE UNRD / anti-rollback interface reported through `libamt_util.so` `dji_upgrade_get_unrd("firmware.antirollback", 0x16, …)` | No `/vendor/ta/*.ta` file with this name in the G2/G3/N3 extracted sets | — | `libamt_util.so` per Track C synthesis | TEE/RPMB-backed secure-storage read (not one of the two `09db`/`e91c` `/vendor/ta` files) | Cited in [Track C](ta-to-bootloader-key-hierarchy.md); not independently matched as a literal 16-byte TEEC UUID in the G2/G3/N3 client binaries scanned in this pass |

**Container field baseline (all checked `09db` and `e91c` files):** magic `IM*H`,
header version 2, header `0xE0`, signature `0x180`, `auth_alg 0x40003`,
`auth_key PRAK`, `enc_key TBIE`, `anti_version 0`, one `TZTA` chunk.

---

## 3. Per-device TA file hash matrix

Full-file SHA-256, size and container tag/date. All values are **STATIC** from
the local extracted artifact corpus; the G2 `01.12` row is confirmed **LIVE**
(see §6).

### G2 (`ZV900`, 15 public builds)

| Build | `09db…ta` tag/date, size, SHA-256 | `e91c…ta` tag/date, size, SHA-256 |
|---|---|---|
| `01.01.0000` | `djita` `20220513` 203,296 `6c9779731f24b9a4de6b15af94b127cefeaf5a53ad90d8445adae917808a4a04` | `djita` `20220805` 251,008 `658d12c136f1c24ac641cd1870c38da80ac826083a30d5cc0145ad9a0289f254` |
| `01.02.0000` | `djita` `20220513` 203,296 `5240812b90ce2901b017a41418a52a56648fa5dbe013f1f2fc79b0f5b2892c8e` | `djita` `20220805` 251,008 `2e4d0b0154bd956c3ecb0549fcf3268a13b6234bcfde38854982b108e7c7f144` |
| `01.03.0000` | `djita` `20220513` 203,296 `f22c1ccf760303f5c4e26e7d52f2d84bc2cda665d7dd7a9dde58903ee8941ffa` | `djita` `20221021` 255,104 `641c5a02fc48ecd2b85a284744020c3438d28eb2bb21cfd7de5e37ca01953a9b` |
| `01.04.0000` | `djita` `20220513` 203,296 `a3ac69efe66d3bbbc1839c2ada9cd874fc67b1044defcfdfe95e5146ae55c289` | `djita` `20221021` 255,104 `54ccaec5c278642297aab1b5bdfccf9f8b0d53827f1d5b765b2b9fa4b9c6b0f5` |
| `01.05.0000` | `djita` `20220513` 203,296 `2d0323a3972014e414ed554d734ec5060fa4a95659f58202c91ae984aefcea17` | `djita` `20221021` 255,104 `c1eed6030eafda4a0d1c1456d228e0b47b3ebaaa5de761312c59d7f67a903047` |
| `01.06.0000` | `djita` `20220513` 203,296 `d7ccb49dc35ef3851d70a5cb83b9bd0849127113eec132e41dbe3ab7e7bd0a9d` | `djita` `20221021` 255,104 `79ceb05d942a2dc62591dcd5abea903b45e26decd2986fa79fb048aaa2326cd2` |
| `01.07.0000` | `djita` `20220513` 203,296 `26594ce9f5163fcf9dcec8f2995f8d9b68125ee726eb0365f534beabe7da90bd` | `djita` `20221021` 255,104 `1f146780edd73bd7a5ec5a2c695b2c6cc6073ceb8310a980d7da47f90e7eee83` |
| `01.08.0000` | `djita` `20220513` 203,296 `86f9951c93eea93434d637a028c7568f9835573b04568082f8ccd0e26a15af4e` | `djita` `20221021` 255,104 `fe139f50d30999391e4fc07abefd6d26fd2446890ed894cf5ded3696afa82634` |
| `01.09.0000` | `djita` `20220513` 203,296 `e2ef1f31a5cbaa80ee0e358f37cd695c8adf95dbf10cf5f5bd19b292f78a483e` | `djita` `20231031` 263,296 `e9f820d3c8efa67586a72fb4234907c67cbd36bdf86638d7568d70b0659afed3` |
| `01.10.0000` | `djita` `20220513` 203,296 `b99158ba98db356df5b8bc8b9df7b67725b62eef9f094554f7a62789f05d17d7` | `djita` `20231031` 263,296 `7b34fa6f584aca34dde3cd0682c2e9bba86222baa8ea0e8d47ede58b7faa1c88` |
| `01.11.0000` | `djita` `20220513` 203,296 `00b9d1f3555fac7ef8d7ef2101b61c4cdc0e8219fadd14b3e9884bfd6dc1258a` | `djita` `20231031` 263,296 `2b5e7f11dba5c749e1d3aae803b17b321207629e4248d0d3845fd369d296cf2c` |
| `01.12.0000` | `djita` `20220513` 203,296 `84d83db511630f8cb8c4626f5060c5dbfd8c154e0fba4db598e201f4c077bd28` | `djita` `20231031` 263,296 `aaf3b6dd67ff542664f26183050aab482851e27f410d1f758f1f4ea06f5a61a7` |
| `01.13.0000` | `djita` `20220513` 203,296 `17a89c6e710855b99dfb7cf29a47a23fc3ecfc1519007bb96fb9fc8c59e7155f` | `djita` `20231031` 263,296 `1bf84754b5fb62b4a675508969cadd79317a2f5d539020bb763c77a6a85ef042` |
| `01.14.0000` | `djita` `20220513` 203,296 `76fee03b92fe02a4987ca6d133173a426ff58581e48065f7e7b3fde5f3a9e178` | `djita` `20231031` 263,296 `d5ca1e56ad22d447586f1de4909c294eb2aa8360bd245af1f42756d3bc042edb` |
| `01.15.0000` | `djita` `20220513` 203,296 `a7a3a41f5fae251ca31d1edd9d6d337feb06488db838ac49d444315254ad441c` | `djita` `20231031` 263,296 `11f1cc76aa490266d025ec5015015e05615863869570c8ce8fa63bf6a59b00e2` |

**G2 Pigeon rootfs (`01.10`/`01.12` extracted tree):** `/vendor/ta` carries an
additional/alternate `e91c…ta` image: `djita`, `20220513`, 175,328 B, SHA-256
`9791c4afa4d780e07e9d3de966cb9c062b1f1757ac01db7c28ad3dde6db0f359`.
No `09db…ta` file is present in that Pigeon rootfs `vendor/ta` directory.

### G3 (`ZV902`, 8 public builds + live `1600` tree)

| Build | `09db…ta` tag/date, size, SHA-256 | `e91c…ta` tag/date, size, SHA-256 |
|---|---|---|
| `0029` | `djita` `20230717` 203,296 `95590c042db87359e539ea0ada37ae67cac51a8e936ffc47b1d6a917487df8f1` | `djita` `20240129` 276,192 `90620e10f7c0a3e59944c5b26ddbc23102572e87c4d96d85b387106c3ce105b9` |
| `0100` | `djita` `20230717` 203,296 `34cc54c52660c03c1f8c025c942695fe2f5e7c4326bed020bb9cd31fc1e92f02` | `djita` `20240129` 276,192 `7ce68ad7ff68e1d915f5ea24c919f75f9f9dc5054330f7f6528ae4e7a848915d` |
| `0200` | `djita` `20230717` 203,296 `24fb2d110d773a278d3f4982a3d1ea870c92223ccdd32e045a71d168d5f5f071` | `djita` `20240129` 276,192 `07bdb4295364c80aadc9c58468c3b779b3596f62f4407e463da64fe78ec7c7a5` |
| `0300` | `djita` `20230717` 203,296 `24a13869b7fdcd121f8acd126e7b61450022ba43ee45fafe34aad2edd8b77086` | `djita` `20240520` 284,448 `1d2f1b13c59da68235cc59d8bf2b92f8566059bc1a203fa80b73e41052e7cc4d` |
| `0900` | `djita` `20230717` 203,296 `be931e1230b4c8d430b8edb288845a02efd6f776498f4fcc7839b8f4344bb2b5` | `teeta` `20250411` 284,384 `b359289f67efcd9e1f16673c269f212a98eb813ced7b53d10880896a6a75de9b` |
| `1000` | `djita` `20230717` 203,296 `a8a346e6511db7a302cac09613f2c0d2beae9d353467b6f21c75667901eba549` | `teeta` `20250411` 284,384 `456fe5bb747133454f4b08d4f2d2338ea214e4d6828d3c5068dfa197a43de57d` |
| `1300` | `djita` `20230717` 203,296 `a2a20b305a398ddd81565c5852deb5cfea1e0dae3de5acf678858b6fbd325891` | `teeta` `20250411` 284,384 `ad20f2ed48ec4b38cbed8bf40941edaadbdcd9869cecdf40cc7b8e96f23ecb4d` |
| `1400` | `djita` `20230717` 203,296 `b6addddedc0a099b56bd4b7abb5bba9d29a9620141416d77ef32168bdfd10eaa` | `teeta` `20250411` 284,384 `726083050eabc0d60d0a9241a250332006e22e8b5662d05d959de03f649af95b` |
| `1600` | `djita` `20230717` 203,296 `65fdeb9af4de591aaec001fc138415f501b64e28093ee1143c57b95599642ea0` | `teeta` `20250411` 284,384 `436578aa1f1a2aebaff7d70569577665a209849f5d3b573a0fd47a5e8aaa7841` |

### N3 (`ZV300`, 8 public/live builds + `1100` and `1300` plaintext trees)

| Build | `09db…ta` tag/date, size, SHA-256 | `e91c…ta` tag/date, size, SHA-256 |
|---|---|---|
| `0112` | `djita` `20230717` 203,296 `95ff452ec14c8d78e38f5bbe66a84868237923f4db1c768bb4c48548a7e46c6d` | `djita` `20240621` 288,544 `9b1adce6ad9453801d0996937b840331cb411f8dc3ab24cbb5ff1fde65cc35ff` |
| `0200` | `djita` `20230717` 203,296 `95ff452ec14c8d78e38f5bbe66a84868237923f4db1c768bb4c48548a7e46c6d` | `djita` `20240621` 288,544 `9b1adce6ad9453801d0996937b840331cb411f8dc3ab24cbb5ff1fde65cc35ff` |
| `0300` | `djita` `20230717` 203,296 `0da6655d6e6a65e8d63efdfc99af69494884f6b54e170b4230b76b7521c0cd45` | `djita` `20240621` 288,544 `838af6f9451cf36418bfb00d0d55b89b2845f75bff22743a1414864a176c0ecf` |
| `0400` | `djita` `20230717` 203,296 `fb16abc9c20458f35ed027f157a42dfbd016405156cadac0cbc393fee2d9544b` | `djita` `20240621` 288,544 `ffc33b0c8672852078cb31db443469787d4a3b20bbab2eea427a4b0d24d3d2da` |
| `0500` | `djita` `20230717` 203,296 `bc8ce64cbadd474f37d6dba16cbd17faf4e40e6a4c30747fc0d0c14311abc056` | `teeta` `20250411` 284,384 `253e1735548eb58c29fe1eb5a98fe15bf3d9f0a44c7279c5764b5453342373e6` |
| `0600` | `djita` `20230717` 203,296 `0e97a4c59deb3efb4342816e6258a73414258f28e4c2e2329d85b017d8d2bcd2` | `teeta` `20250411` 284,384 `71159733cb2faffb7050d8d0a76192ad1b2bc46ef840536f3dd2647088ca8c89` |
| `0900` | `djita` `20230717` 203,296 `1bc92808c1edced29e4b2e3a2f796bb61c2136de8d0a8aa2250a594b3b806e6c` | `teeta` `20250411` 284,384 `b60ae3409bb2a520be755f579a376bac2711a35a2e3b4f853d6a84068803b408` |
| `1000` | `djita` `20230717` 203,296 `17768c13cdc824b99a47b322895a54a8b9a0452fcefaebb4a57b5c2d93039a48` | `teeta` `20250411` 284,384 `a4035194bd852fe785a410c69f5b2b5867432514680f4358b65a4544f23bc0a3` |
| `01.00.1100` | `djita` `20230717` 203,296 `a852d9e0a24491b60a65cf6aad058c24acd4dccce15e4e3ebc98ef38ce6fe50f` | `teeta` `20250411` 284,384 `aed0caff3731796c2127f34ca7b2aee0c0c72eaf5cde5015bbdbdfc6d6e62295` |
| `01.00.1300` | `djita` `20230717` 203,296 `b3427fa8869779b3dfdfb846603aed7efb47f6324dab290c04b2e439848d8793` | `teeta` `20250411` 284,384 `9f759da198488e01dc4ae950c30caca4d69a26a1e3c8be7b308570a69d96bb4e` |

**O4 Air Unit and SDR2:** no extracted `/vendor/ta` files or TA hashes are
available in the local artifact corpus (see §7 and §8).

---

## 4. Client library / oracle binary matrix

UUID literals are binary 16-byte TEEC UUIDs in the client libraries; the CLI
and `libfw_util.so` do not carry them. Hashes are full-file SHA-256, grouped by
the build range that shares them.

| Device / tree | File | Size | SHA-256 | Builds covered | Literal TEEC UUID found |
|---|---|---:|---|---|---|
| G2 AP (`ZV900`) | `system/bin/dji_fw_verify` | 68,552 | `ebfc692dad900a8ab07ab4ca599c420ec37c59ba55a5cbf8c6129b366415331a` | all 15 public builds; live `01.12` match | none |
| G2 AP | `system/lib64/libfw_util.so` | 68,248 | `cfc5cb040dc73d97977f42d22d63d837956d5a36b13f2492c6919ef8dda906fb` | all 15; live `01.12` match | none |
| G2 AP | `system/lib64/libfw_util_ca.so` | 68,112 | `bd76f2f7150227499541bfbc4eba6d9d5ca91ce73c0cd62a59c5ff96c2a0ee54` | all 15; live `01.12` match | `09db16c0-…-a5d2b86293a2` |
| G2 AP | `system/lib64/libamt_util.so` | 68,616 | `20a2fc245df235313c003e35146dc2dcd225ed9f8173e816c28b5465ebddcc68` | `01.01`–`01.02` | `e91c9402-…-5d3c606b6a` |
| G2 AP | `system/lib64/libamt_util.so` | 68,624 | `43944dab784f4e7d1f282329d5084535cb6f87ebc15aec92235bea832f1c4704` | `01.03`–`01.08` | `e91c9402-…-5d3c606b6a` |
| G2 AP | `system/lib64/libamt_util.so` | 68,712 | `b6e9057a7e2c6cec88c7a865437715fe93a7b8efbb6d4862d99429bdb0864fe9` | `01.09`–`01.15`; live `01.12` match | `e91c9402-…-5d3c606b6a` |
| G2 Pigeon rootfs | `system/bin/dji_fw_verify` | 18,048 | `2b1b000c862a7425c400134483026e76976f76b503bd4a0d7f5abdba1abe3aa2` | `01.10`/`01.12` Pigeon tree | none |
| G2 Pigeon | `system/lib/libfw_util.so` | 17,992 | `e583428f620608413e330b8216aed08df8608827a100e70fa8bdbe43daa1eda2` | same | none |
| G2 Pigeon | `system/lib/libfw_util_ca.so` | 22,092 | `c95dba2e38c38ca996af8e68fb3d85ca736900dff125bbeecf3c82901cb4978c` | same | `09db16c0-…-a5d2b86293a2` |
| G2 Pigeon | `system/lib/libamt_util.so` | 46,944 | `b866fd18c4b2cdb91e28645050130cc1aa419ab6ce5481cebc02eba12c895594` | same | `e91c9402-…-5d3c606b6a` |
| G3 (`ZV902`) | `system/bin/dji_fw_verify` | 68,544 | `913b32cd457beecd45102d581b3ac03fd4c18cd5f2e84eb4230d76a1f05cb129` | all 8 public builds + `1600` | none |
| G3 | `system/lib64/libfw_util.so` | 68,240 | `0e107e89f584614aaff80af2569bd82a54f79a4f99ac16dbc528c1bb104a9626` | `0029`–`0200` | none |
| G3 | `system/lib64/libfw_util.so` | 68,240 | `ae1bf441d3e71993f720c814c1dfb36d5e2037b18ba699a65789b98cc02f76b8` | `0900`–`1600` | none |
| G3 | `system/lib64/libfw_util_ca.so` | 68,120 | `7979a0d9977ef2f207c046a1deff4af2000667b74b547def9190a416f2bb0639` | `0029`–`0300` | `09db16c0-…-a5d2b86293a2` |
| G3 | `system/lib64/libfw_util_ca.so` | 68,112 | `b35ae516220648411cf98ddc979d6e959a2999a8b84fc2cdd8c6843dddf0f070` | `0900`–`1600` | `09db16c0-…-a5d2b86293a2` |
| G3 | `system/lib64/libamt_util.so` | 68,824 | `dc9e209fb10aa4e3e502da9029ff311e5f34c42236d26dc0253a7238630c377e` | `0029`–`0200` | `e91c9402-…-5d3c606b6a` |
| G3 | `system/lib64/libamt_util.so` | 134,360 | `ca41c58d4c71f1616624c6129900d04a1a4303d5c5f05ce6cac5c6fd245547a1` | `0300` | `e91c9402-…-5d3c606b6a` |
| G3 | `system/lib64/libamt_util.so` | 134,360 | `034268d6dcdebf5fda95b950f64b99b37e233333f6f52db09df10eb50f19467e` | `0900`–`1600` | `e91c9402-…-5d3c606b6a` |
| N3 (`ZV300`) | `system/bin/dji_fw_verify` | 7,584 | `136476ac4e94c119eade1e71d1160f8a5520bd6c7cac6168cd7b5808e2efa458` | all 8 public/live + `1100`/`1300` | none |
| N3 | `system/lib64/libfw_util.so` | 12,760 | `17a17ac5e334ab985685242a882959815d6d1b599fe5b46d1c581213d8b78afa` | same 10 builds | none |
| N3 | `system/lib64/libfw_util_ca.so` | 14,208 | `e034d4bcbdc5c3ea00f22f39274334da778ea8f4750cd34c0966d32fc831453e` | same 10 builds | `09db16c0-…-a5d2b86293a2` |
| N3 | `system/lib64/libamt_util.so` | 75,984 | `a0cc10cce6a8bfd4eae9df51fe6f9b47c67a66d407d42947fcfa4697777a9a67` | `0112`–`0400` | `e91c9402-…-5d3c606b6a` |
| N3 | `system/lib64/libamt_util.so` | 77,344 | `d1c587e9c4fa4b9e6219bc2bf8810b7956f2c47294abcfaccc1c9f0bc31a1f7a` | `0500`–`1300` | `e91c9402-…-5d3c606b6a` |

**Note:** G2 `libfw_util_ca.so` (`bd76…`) and G3 `0900`–`1600`
`libfw_util_ca.so` (`b35a…`) are different hashes despite both being 68,112 B;
do not assume byte identity across device families. O4/SDR2 client libraries
were not available locally.

---

## 5. Kernel TEE / memory config snapshots

**STATIC** from local kheaders/autoconf snapshots; these are the defined TEE,
ION and memory-isolation symbols present, not a full kernel `.config`.

| Config symbol | N3 `0900` | N3 `1000` | G3 `1400` | G3 `1600` |
|---|---|---|---|---|
| `CONFIG_OPTEE` | 1 | 1 | 1 | 1 |
| `CONFIG_TEE` | 1 | 1 | 1 | 1 |
| `CONFIG_ION` | 1 | 1 | 1 | 1 |
| `CONFIG_ION_EAGLE` | 1 | 1 | 1 | 1 |
| `CONFIG_ION_CARVEOUT_NO_ZERO` | 1 | 1 | 1 | 1 |
| `CONFIG_OPTEE_SHM_NUM_PRIV_PAGES` | 1 | 1 | 1 | 1 |
| `CONFIG_CRYPTO_DEV_CCREE` | 1 | 1 | 1 | 1 |
| `CONFIG_DJI_TZASC_CALLBACK` | 1 | 1 | 1 | 1 |
| `CONFIG_DJI_STRICT_MEM` | 1 | 1 | 1 | 1 |
| `CONFIG_DEVMEM_ADDR_LIMIT` | 1 | 1 | absent | absent |
| `CONFIG_STRICT_DEVMEM` / `CONFIG_IO_STRICT_DEVMEM` | absent | absent | absent | absent |
| `CONFIG_MMC_RPMB` / `CONFIG_RPMB` | absent | absent | absent | absent |

- **G2:** no kernel config snapshot is present in the local artifact set. The
  live G2 probe confirms the TEE/ION/TZASC device nodes and `tee-supplicant`
  are active; `/dev/fmem` and `/dev/mem` also exist (see §6).
- **N3 `1100`/`1300`:** plaintext userspace trees are available, but no separate
  kernel config snapshot was in the local artifact set; `dji_fw_verify`,
  `libfw_util*` and `libamt_util.so` are byte-identical to `1000`.
- **O4 Air Unit / SDR2:** no kernel config snapshots are in the local artifact
  set. Prior hardware docs record only the kernel versions and, for O4, the
  four-OP-TEE-TA `/vendor/ta` count.

---

## 6. Live read-only probes (2026-12-25)

### Live G2 read-only probe

Only one ADB device was attached. It was confirmed as the bench G2 **before**
running the remaining read-only commands; the serial selector is intentionally
omitted. Commands used (all read-only; no TA call, `fw_util_load`,
`dji_fw_verify`, write, or service restart):

```sh
adb devices -l
adb shell 'id; getprop ro.product.name; getprop ro.product.device; getprop ro.build.fingerprint; getprop ro.dji.build.version; getprop ro.boot.slot_suffix; getprop ro.build.type; getprop ro.debuggable; getprop ro.secure'
adb shell 'ls -l /vendor/ta'
adb shell 'sha256sum /vendor/ta/* /system/bin/dji_fw_verify /system/lib64/libfw_util*.so /system/lib64/libamt_util.so'
adb shell 'ls -l /dev/tee* /dev/tzasc /dev/ion /dev/fmem /dev/mem'
adb shell 'ps -A | grep -i tee-supplicant'
```

### Identity and root state

- `ro.product.name` / `ro.product.device`: `e3t_zv900` / `e3t_zv900`
- Fingerprint: `e3t/e3t_zv900/e3t_zv900:9/PD1A.180720.031/19109:userdebug/test-keys`
- `ro.dji.build.version`: `10.00.81.84`
- Slot suffix: `2`; build type `userdebug`; `ro.debuggable=1`; `ro.secure=1`
- `id`: `uid=0(root) gid=0(root) groups=0(root),1004(input),1007(log),1011(adb),1015(sdcard_rw),1028(sdcard_r),3001(net_bt_admin),3002(net_bt),3003(inet),3006(net_bw_stats) context=u:r:su:s0`

### Live `/vendor/ta` and client binary hashes

| Path | Size (B) | SHA-256 | Static `01.12.0000` match |
|---|---:|---|---|
| `/vendor/ta/09db16c0-873b-4fed-b87ea5d2b86293a2.ta` | 203,296 | `84d83db511630f8cb8c4626f5060c5dbfd8c154e0fba4db598e201f4c077bd28` | exact |
| `/vendor/ta/e91c9402-64a0-470f-88e7bf5d3c606b6a.ta` | 263,296 | `aaf3b6dd67ff542664f26183050aab482851e27f410d1f758f1f4ea06f5a61a7` | exact |
| `/system/bin/dji_fw_verify` | 68,552 | `ebfc692dad900a8ab07ab4ca599c420ec37c59ba55a5cbf8c6129b366415331a` | exact |
| `/system/lib64/libfw_util.so` | 68,248 | `cfc5cb040dc73d97977f42d22d63d837956d5a36b13f2492c6919ef8dda906fb` | exact |
| `/system/lib64/libfw_util_ca.so` | 68,112 | `bd76f2f7150227499541bfbc4eba6d9d5ca91ce73c0cd62a59c5ff96c2a0ee54` | exact |
| `/system/lib64/libamt_util.so` | 68,712 | `b6e9057a7e2c6cec88c7a865437715fe93a7b8efbb6d4862d99429bdb0864fe9` | exact |

`/vendor/ta` permissions: both `-rw-r--r-- root root`, dated `1970-01-01 01:00`.
No extra `/vendor/ta` file beyond the two UUID-named TAs was listed.

### Live device nodes and `tee-supplicant`

| Path | Type / major:minor | Mode / owner | Notes |
|---|---|---|---|
| `/dev/tee0` | char `248:0` | `0600 root:root` | OP-TEE client node |
| `/dev/teepriv0` | char `248:16` | `0600 root:root` | OP-TEE private/client-supplicant node |
| `/dev/tzasc` | char `10:53` | `0600 root:root` | TZASC device |
| `/dev/ion` | char `10:62` | `0666 root:root` | ION allocator |
| `/dev/fmem` | char `241:1` | `0600 root:root` | present |
| `/dev/mem` | char `1:1` | `0600 root:root` | present |

`ps -A` shows `tee-supplicant` running as `root` in state `S` with kernel wait
`optee_supp_recv`. No TA command or oracle was invoked against these nodes.

---

### Live G2 `01.12.0000`/build `19109` own-package oracle + keyrepo probe (2026-12-25)

Rooted G2 (`e3t_zv900`, build `19109`, `10.00.81.84`, slot 2, `uid=0`,
`u:r:su:s0`, `boot_id` `ee45ae06-6591-405b-9af1-c53280181d35`, USB
`2ca3:0021` `uvc,bulk,adb`, `/data/enable_uvc` present) confirmed the TEE
inventory and ran only safe queries:

- `/dev/tee0` `248:0` `0600 root:root`, `/dev/teepriv0` `248:16`,
  `/dev/tzasc` `10:53`, `/dev/ion` `10:62`, `/dev/fmem` `241:1`,
  `/dev/mem` `1:1`; `/sys/class/tee/tee0` and `teepriv0` present; `/proc/devices`
  `tee` major 248; `/data/tee` empty; `/dev/tzlog` and `/dev/rpmb` absent.
  TA sessions opened successfully (`fw_util_verify_* open session success`).
- Own `01.12.0000` `dji_fw_verify` oracle: `zv900.cfg.sig` -> 2,562 B XML
  MD5 `efc83aa614f4bd43f013aa488db7858e`; `2803` -> 163,492 B MD5
  `037241cca65d64078f86b79f7243f5ac`; `2805` -> 232,291,903 B MD5
  `1f01ab9e26d3e2fe57e6e53156b5aabb` (all host-pulled small outputs matched;
  large input/output removed; `boot_id` unchanged).
- Read-only keyrepo: `/system/bin/amt_util_factory` (`c668aad3…`)
  `keyrepo read_version` printed `read key pack_version: 1` (RC 0); minimal
  `dji_keyrepo_read_pack_version` (`0x41`) returned rc `0` / version `1`.
  `dji_keyrepo_get_key_length` (`0x43`) for benign candidates
  `odji_probe`, `e3t_zv900`, `pigeon_zv900`, `e3t`, `zv900`, `ZV900`, `G2`,
  `product`, `key_repo` (selector 0/1) returned `0xffffffff` origin 4 / rc
  `-1` with output unchanged. No `0x42`/`0x40` call; no key length or key
  material returned. Scratch `/data/g2tee` and `/blackbox/g2tee_*` removed.

### Live N3 `1300`/build `38448` read-only + oracle + keyrepo probe (2026-12-25)

Stock Enforcing N3 (`e3t_zv300`, build `38448`, `10.00.67.15`, slot 2,
`boot_id` `9545f76b-364e-44f5-8868-89c9bd4b8945`, kernel
`5.4.123-rt59-g4d0cc6697013-ab38448`) was reached with root ADB via the
documented DCS tar traversal path (all exploit hooks/scripts/tar cleaned
afterwards; no `/vendor`/`/system` write).

| Path | Size (B) | SHA-256 | Static `01.00.1300` match |
|---|---:|---|---|
| `/vendor/ta/09db16c0-873b-4fed-b87ea5d2b86293a2.ta` | 203,296 | `b3427fa8869779b3dfdfb846603aed7efb47f6324dab290c04b2e439848d8793` | exact |
| `/vendor/ta/e91c9402-64a0-470f-88e7bf5d3c606b6a.ta` | 284,384 | `9f759da198488e01dc4ae950c30caca4d69a26a1e3c8be7b308570a69d96bb4e` | exact |
| `/system/bin/dji_fw_verify` | 7,584 | `136476ac4e94c119eade1e71d1160f8a5520bd6c7cac6168cd7b5808e2efa458` | exact |
| `/system/lib64/libfw_util.so` | 12,760 | `17a17ac5e334ab985685242a882959815d6d1b599fe5b46d1c581213d8b78afa` | exact |
| `/system/lib64/libfw_util_ca.so` | 14,208 | `e034d4bcbdc5c3ea00f22f39274334da778ea8f4750cd34c0966d32fc831453e` | exact |
| `/system/lib64/libamt_util.so` | 77,344 | `d1c587e9c4fa4b9e6219bc2bf8810b7956f2c47294abcfaccc1c9f0bc31a1f7a` | exact |
| `/system/lib64/libteec.so` | 12,840 | `858cb17e4c135c67b2e4305ce9951956ad1fa64af46fcc84ff0f1078004f6dc8` | exact |

Live TEE/device inventory under `dji_services` (`u:r:dji_services:s0`,
`Enforcing`, `tee-supplicant` PID 893): `/dev/tee0` `248:0`,
`/dev/teepriv0` `248:16`, `/dev/tzlog` `242:0`, `/dev/tzasc` `10:116`,
`/dev/ion`, `/dev/fmem`, `/dev/mem`; `/proc/devices` lists `tee` major 248,
`tzlog` 242, `fmem` 241; `/data/tee` is empty; no `/dev/rpmb` node. `/dev/tzlog`
reports OP-TEE 3.2.0 (`tos f300a6ea icc 9b94666 e3t 4bd1b71e`) and
`anti-rollback values: 0xdc610000`; dmesg shows OP-TEE revision 3.2 initialized
and TZASC ports 0–6 configured (9 regions each), with no panic.

Read-only keyrepo probes via `libamt_util.so` returned the clean absent-image
error on both commands:

| Cmd | Client wrapper | Result |
|---|---|---|
| `0x41` | `dji_keyrepo_read_pack_version` | `TEEC_InvokeCommand failed with code 0xffffffff origin 0x4`, rc `-1`, `out` unchanged `0xdeadbeef` |
| `0x43` | `dji_keyrepo_get_key_length("odji_probe", 0, &out)` | same `0xffffffff` origin 4, rc `-1`, `out` unchanged `0xdeadbeef` |

`tee-supplicant` PID 893 and UI stayed alive; boot_id/slot unchanged. The
own-package `dji_fw_verify` oracle results for this `1300` build are in
[`on-device-fw-verify-oracle.md`](on-device-fw-verify-oracle.md).

---

### Live O4 Air Unit `29696` read-only + cfg oracle + keyrepo probe (2026-12-25)

O4 Air Unit (`e3t_za530`, build `29696`, `10.00.17.07`, slot 2) was attached
USB-only with no battery (`androidboot.mode=Charger`, Enforcing, `boot_id`
`9b3b7ae6-1702-4bd8-82b5-2df1445065b4`). Stock composition was
`rndis,mass_storage,bulk,acm`; a read-only `o4_identify` pass selected the O4
by USB `iProduct` `O4-*`, retrieved `ZA530 AC Ver.01`/`ZA530 AC Ver.A` and a
1,468 B identity XML (formal `01.00.0400`, module `0802`, `10.00.17.07`,
`antirollback=1`). Session root ADB (`uid=0`, `u:r:su:s0`) was then enabled
through the `19/31` `dji_blackbox` handler at dst `0x1D`/src `0x0A`; the
planted `/data/dji/boot-adb.sh` was removed afterwards, and the ADB
composition is runtime-only (reverts on power cycle).

| `/vendor/ta` UUID | Size (B) | SHA-256 |
|---|---:|---|
| `09db16c0-873b-4fed-b87ea5d2b86293a2` | 203,296 | `538a1c8f7a1a77d2b6ac722ff9539e81623a8c2a36b96cd157bc44ce30820e8e` |
| `e91c9402-64a0-470f-88e7bf5d3c606b6a` | 284,448 | `326815457fe8cc27c7203ca6d3d2d81a7a7a33b4af614e1c7951f9476b33bdad` |
| `789463d1-d97d-4e90-a2f6039376e92644` | 315,040 | `9e853370896e54dd6a4ce6a6af57262654965ab0a0a44b9c2503f28217faced7` |
| `ad09a153-f7b6-4dea-8d3034d070d0dc73` | 125,280 | `4c04d1239a6587e6650bfe157218ce41955f60885e250268b5a978200c8b7ad7` |

Client binaries: `dji_fw_verify` 68,544 B `913b32cd…` (same as G3),
`libfw_util.so` 68,240 B `0e107e89…`, `libfw_util_ca.so` 68,120 B
`7979a0d9…`, `libamt_util.so` 68,824 B `dc9e209f…` (the last three match
G3 `0029`–`0200`/`0300`), `libteec.so` 68,400 B `589238…`,
`amt_util_factory` 68,488 B `c668aad3…` (same as G2), plus `dji_amt`
150,504 B, `amt_test_cmd` 68,392 B, `tee-supplicant` 68,840 B.

TEE/device nodes: `/dev/tee0` `248:0` `0600 root:root`, `/dev/teepriv0`
`248:16`, `/dev/tzlog` `242:0`, `/dev/tzasc` `10:118`, `/dev/ion` `10:127`
`0666`, `/dev/fmem` `241:1`, `/dev/mem` `1:1`; `/sys/class/tee/tee0` and
`teepriv0` present; `/proc/devices` lists `tee` 248, `tzlog` 242, `rpmb` 243,
`fmem` 241; `/dev/rpmb` and `/data/tee` empty/absent. `/dev/tzlog` reports
OP-TEE 3.2.0 (`tos 813316c6 icc 969e793 e3t()`) and anti-rollback
`0xdc610101`, matching the cfg; TEE sessions opened (`dji_fw_verify` and
keyrepo probes) with no panic and unchanged `boot_id`.

After external/battery power was applied with USB connected, O4 re-enumerated
in `androidboot.mode=normal` (`boot_id`
`e01c9a2d-58e8-47db-b80c-8ef7a8dbecf9`) with the same four TA hashes, still
Enforcing. Session ADB was re-enabled via `19/31` (`/data/dji/boot-adb.sh`
removed after use); keyrepo `0x41`/`0x43` and `amt_util_factory read_version`
still returned `0xffffffff` origin 4 (no image, RC 255). Free user storage was
still too small for the 166,730,816 B `0802` input (`/blackbox` 103–114 MB,
`/data` 58 MB, `/mnt` tmpfs and `/dev` not writable by `su`), so the full
`0802` oracle remains pending.

- Keyrepo: `amt_util_factory keyrepo read_version` -> `TEEC_InvokeCommand
  failed with code 0xffffffff origin 0x4`, `read pack_version failed`, RC
  `255`; helper `0x41` and `0x43("odji_probe", 0)` both returned `0xffffffff`
  origin 4 / rc `-1` / output unchanged (`0xdeadbeef`). **No keyrepo image**;
  no key material read.
- Oracle: `za530.cfg.sig` (2,080 B, `-n 0000 -c 0000`) -> 1,469 B XML
  (`<?xml version="1`), MD5 `c418494b7a19c1d1499b9e3ad6c30013`; host-pulled
  copy matched. Full `0802` (`166,730,816 B`, cfg `md5_unsign`
  `1fd76a35c490ab4df6141060d72d73fb`) was **not** run live: the largest free
  writable user partition was `/blackbox` at 103–114 MB across Charger and
  powered normal boots, while the input alone is ~159 MiB; `/mnt` tmpfs
  (184 MB) and `/dev` devtmpfs are not writable by the `su` domain. Powered
  normal mode confirmed the same four TAs and no keyrepo image. Scratch
  files were removed; no partition/`/vendor`/`/system` writes.

---

## 7. Live accessibility and oracle status by device

| Device | Live probe in this pass | Prior documented live accessibility | Oracle / TA status |
|---|---|---|---|
| **G2 / `ZV900`** | **Yes (read-only + own-package oracle + keyrepo):** build `19109`/`10.00.81.84`, slot 2, root `su:s0`, `boot_id` `ee45ae06…`; TA/client hashes match static `01.12`; `/dev/tee0` (248:0), `/dev/teepriv0`, `/dev/tzasc`, `/dev/ion`, `/dev/fmem`, `/dev/mem`; no `/dev/tzlog`/`/dev/rpmb`; `/data/tee` empty | G2 `01.12`/build `19109` root ADB; `01.10`/`01.12` live trees; Pigeon rootfs | Stock `dji_fw_verify` oracle live for own `cfg.sig` (2,562 B MD5 `efc83aa6…`), `2803` (163,492 B MD5 `037241…`) and `2805` (232,291,903 B MD5 `1f01ab…`), plus prior all 15 ZV900 `2805` (see oracle doc); **keyrepo `0x41` live pack version `1`** (stock `amt_util_factory read_version` and helper), `0x43` candidates `0xffffffff` origin 4, no key material; `0x40`/`0x42` untested/forbidden; direct `fw_util_load` on `ss_dsp0.fw` caused OP-TEE panic/reset and remains forbidden |
| **G3 / `ZV902`** | **Yes (read-only + own-package oracle):** build `38460`/`10.00.67.17`, root `su:s0`, Permissive; TA/client hashes match static `1600`; `/dev/tee0`/`/dev/teepriv0`/`/dev/tzasc`/`/dev/ion`/`/dev/fmem`/`/dev/mem`; `tee-supplicant` PID 601 | Prior `1400`/`1600` live: OP-TEE 3.2 initialized, `tee-supplicant` running on SD-OS `1600`; live `1600` tree pulled | G3 own `1403` (`67,652 B`, MD5 `2c227b4b35c0cbba261ce7ea2de0afd1`) and `2803` (`145,944 B`, MD5 `3394e7dfb5ab7ba0ce183d9a60bca71a`) `dji_fw_verify` oracles live-verified (both match cfg `md5_unsign`); G3 rejects G2 `E3T`/`UFIE` modules with `0xFFFF0007`; keyrepo `0x41` read-only returned `0xffffffff` origin 4 (no image); fw_util `09db…` and keyrepo/AMT `e91c…` present; no malformed TA calls |
| **N3 / `ZV300`** | **Yes (read-only + own-package oracle):** build `38448`/`10.00.67.15`, slot 2, Enforcing, `boot_id` `9545f76b…`; TA/client hashes match static `1300`; `/dev/tee0`/`/dev/teepriv0`/`/dev/tzlog`/`/dev/tzasc`/`/dev/ion`/`/dev/fmem`/`/dev/mem`; `tee-supplicant` PID 893; OP-TEE 3.2.0 | Prior live `0900`/`1000` and `1100`/`1300` root ADB/TEE access; OP-TEE 3.2, TEE nodes, `tee-supplicant`; `/vendor/ta` two TAs | Stock `dji_fw_verify` oracle live for own `1403`, `zv300.cfg.sig` and `UFIE`-sealed `2805` (build `38448`: 87,512 B MD5 `9e2d…`, 2,752 B XML MD5 `73a29a…`, 295,949,302 B MD5 `c98c86…`); keyrepo `0x41` and `0x43` returned `0xffffffff` origin 4 (no image); `TBIE` targets rejected (`0xffff000a`/zeros), explicit key/version flags `0xffff0006`; `fw_util_load` panic note applies |
| **O4 Air Unit / `ZA530_LITE`** | **Yes (read-only + cfg oracle + keyrepo):** live `29696`/`10.00.17.07`, slot 2, Enforcing, both USB-only `androidboot.mode=Charger` (`boot_id` `9b3b7ae6…`) and powered `androidboot.mode=normal` (`boot_id` `e01c9a2d…`); session root ADB via `19/31` dst `0x1D`/src `0x0A`; four `/vendor/ta` files with UUID/size/SHA-256 recorded; `dji_fw_verify`/`libfw_util*`/`libamt_util`/`amt_util_factory` hashes; `/dev/tee0` (248:0), `/dev/teepriv0` (248:16), `/dev/tzlog` (242:0), `/dev/tzasc`, `/dev/ion`, `/dev/fmem`, `/dev/mem`; OP-TEE 3.2.0 anti-rollback `0xdc610101` | Prior doc live `29696`: root ADB via DUML, air-side DUML map, 4 OP-TEE TAs counted; no hashes then | Own `za530.cfg.sig` oracle live (1,469 B XML MD5 `c418494b…`); full `0802` oracle not run (166.7 MB input exceeds free user storage; `/mnt` unwritable by `su`; cfg `md5_unsign` `1fd76a35…`); keyrepo `0x41`/`0x43` returned `0xffffffff` origin 4 (no image), `amt_util_factory read_version` RC 255; `0x40`/`0x42` untested/forbidden; no key material |
| **SDR2 / `DT501` RX** | No (not attached; untouched) | Prior doc live `35728`: root ADB via UVC mode; userland `dji_amt` / `amt_test_cmd` listed; no `/vendor/ta`, UUID, hash or TEE node inventory recorded; no local package/firmware tree | No TA/oracle validation in this pass; `eagle4_dt501` is distinct from `e3t_za530`/`zv902`/`zv900`/`zv300` |

---

## 8. Gaps and safe next read-only steps

1. **O4 Air Unit remaining TA/oracle gaps:** live `29696` inventory is now
   recorded (four TAs, clients, nodes, tzlog, keyrepo absent, cfg oracle), but
   only the signed `0802` package is local (`za530_0802_v10.00.17.07_20260414.ar1.pro.fw_0802`,
   `E3T`, `PRAK`/`UFIE`, `anti_version=1`, 166,730,816 B); no extracted
   `system`/`vendor` tree exists locally. The full `0802` oracle was not run
   because the input exceeds free writable storage on this USB-only Charger
   boot (largest free user partition 114 MB; `/mnt` is not writable by `su`).
   A future pass needs a writable 167 MB scratch area (or a piped/streaming
   storage path), and metadata parsing of the two extra O4 TAs. O4 Air Unit Pro
   remains unverified.
2. **SDR2 static/live TA gap:** no local package/extracted tree and no prior
   `/vendor/ta` or TEE-node inventory. A future read-only root probe on owned
   SDR2 RX hardware should collect the same minimal file/hash/node list, plus
   confirm whether `dji_amt`/`amt_test_cmd` use the same `e91c…` TA UUID and
   whether a fw-util TA exists.
3. **Kernel config coverage:** snapshots exist only for N3 `0900`/`1000` and G3
   `1400`/`1600`; G2, N3 `1100`/`1300`, O4 and SDR2 kernel TEE/ION configs
   were not available locally. G2 live nodes confirm the active stack but not
   the complete config symbol set.
4. **TA interface equivalence is not key equivalence:** same UUIDs/client
   libraries across G2/G3/N3 do not imply shared keys, key policy, TA version
   or memory-safety behavior. Full-file TA hashes differ across all checked
   builds/families, and the G2 Pigeon `e91c…ta` (175,328 B) differs from the G2
   AP `e91c…ta` (251,008–263,296 B). Any TA command or oracle test must stay
   on its own device/build and follow [the work plan](ta-oracle-workplan.md)'s
   read-only/volatile gate.
5. **Anti-rollback/UNRD UUID:** `02941ce9-a064-0f47-88e7-bf5d3c606b18` is
   referenced in the Track C synthesis via `libamt_util.so`
   `dji_upgrade_get_unrd("firmware.antirollback", 0x16, …)`; it has no
   corresponding `/vendor/ta/*.ta` file in the G2/G3/N3 sets and was not
   independently matched as a literal 16-byte TEEC UUID in the scanned client
   binaries here. Treat it as a TEE/RPMB-backed UNRD interface reference, not as
   a third on-disk `/vendor/ta` image, until confirmed by a direct read-only
   caller check.

---

## 9. Related findings

- [On-device `dji_fw_verify` oracle](on-device-fw-verify-oracle.md) — G2/N3
  oracle commands, expected output sizes/MD5s, safe bounds.
- [ZV300 post-closeout deep dives](../firmware/zv300-post-closeout-deep-dives.md)
  §3 — N3 live `fw_util`/keyrepo TA tests and key-search negatives.
- [ZV900 firmware matrix](../firmware/zv900-firmware-matrix.md) and
  [ZV902 firmware matrix](../firmware/zv902-firmware-matrix.md) — package/build
  coverage and live trees.
- [O4 Air Unit hardware](../o4/o4-air-unit-hardware.md) and
  [SDR2 DT501 hardware](../o4/sdr2-dt501-hardware.md) — O4/SDR2 live inventory
  and four-TA/`dji_amt` notes.
- [Crypto and containers](crypto-and-containers.md) — `IM*H`/`UFIE`/`TBIE`
  container context.
- [TA → bootloader key hierarchy](ta-to-bootloader-key-hierarchy.md) — key
  custody and anti-rollback/UNRD interface reference.
