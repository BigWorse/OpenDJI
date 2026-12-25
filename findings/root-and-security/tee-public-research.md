# Public-source research: DJI TEE/TAs, SELinux bypass and tooling

[Boot and recovery](README.md) · [Mini 4 Pro TEE chain](mini4pro-tee-and-bootloader.md) · [TA/oracle work plan](ta-oracle-workplan.md) · [On-device fw_verify oracle](on-device-fw-verify-oracle.md)

**Status:** Track F output (2026-12-25). Public sources only; no vendor
binaries, keys or code were copied into this repository. This document adds
detail, cross-model fingerprints and reuse boundaries to
[`mini4pro-tee-and-bootloader.md`](mini4pro-tee-and-bootloader.md); it does not
change the work plan's hardware rules.

**Method and cutoff:** web search via Exa MCP (OpenCode web-search credits
were unavailable), direct HTTP fetches, GitHub API/search, and the YouTube
auto-generated transcript for the Black Alps recording, all read on
2026-12-25. Confidence: **High** = primary advisory/official text or a public
artifact with reproducible hashes; **Medium** = secondary/derived or
abstract-only; **Low** = unverified community claim or pre-event claim.

---

## 1. Sources

### 1.1 Mini 4 Pro disclosure and SELinux reference

| Source | URL | Date | License / reuse | Confidence |
|---|---|---|---|---|
| Black Alps 2026 talk page and program | <https://blackalps.ch/ba-26/talk/cracking-open-a-dji-drone-from-locked-down-firmware-to-playing-with-tees> ; <https://blackalps.ch/ba-26/program> | Talk 2026-11-06; page current | Site copyright; no slides or slide-download link on page | High for abstract/schedule |
| Talk recording (YouTube) and auto-captions | <https://www.youtube.com/watch?v=RB8xh14DL0k> | Recorded 2026-11-06; uploaded 2026-11-08; 16:31 | Standard YouTube; description has no slides/repo link | High for talk content; captions contain transcription errors |
| EPFL/CYD master-thesis interview | <https://actu.epfl.ch/news/interview-nicolae-binica-cyd-master-thesis-fellow/> | 2026-08-24 | EPFL site copyright; no reuse license stated | Medium (scope only) |
| ETH SysSec thesis list | <https://syssec.ethz.ch/theses/> | Current list | Site copyright; no thesis PDF listed | Medium |
| CYD advisory CVE-2026-133716 | <https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133716/> | 2026-12-09 | Site copyright; no reuse license stated | High |
| CYD advisory CVE-2026-133717 | <https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133717/> | 2026-12-09 | Site copyright; no reuse license stated | High |
| CYD advisory CVE-2026-133718 | <https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133718/> | 2026-12-09 | Site copyright; no reuse license stated | High |
| CYD advisory CVE-2026-133719 | <https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133719/> | 2026-12-09 | Site copyright; no reuse license stated | High |
| CVE records (NCSC.ch CNA) | <https://www.cve.org/CVERecord?id=CVE-2026-133716> … `-133719`; API: <https://cveawg.mitre.org/api/cve/CVE-2026-133718> | Reserved 2026-11-20; published 2026-12-09; `-133719` updated 2026-12-15 | CVE Program terms; factual citation | High |
| Klecko, “SELinux bypasses” | <https://klecko.github.io/posts/selinux-bypasses/> | 2024-10-21 | **CC BY 4.0** | High |
| CYD vulnerability index (other DJI entries) | <https://cyber-defence-campus.github.io/projects/vulnerabilities/> | Current | Site copyright | High for list, not TEE-related |

### 1.2 DJI TEE/TA research and public tooling

| Source | URL | Date | License / reuse | Confidence |
|---|---|---|---|---|
| HexHive/taemu repository | <https://github.com/HexHive/taemu> | Created 2026-01-28; latest commits 2026-09-21 | **No top-level LICENSE** (GitHub license API returns none). Some bundled headers carry BSD-2-Clause notices; bundled DJI TA ELFs are third-party binaries | High that artifact exists; reuse restricted |
| taemu `09db` FW Verify TA writeup | <https://github.com/HexHive/taemu/blob/main/emulator/TA_09db16c0_fwverify_bugs_writeup.md> | Added in commit `c01acd916a7277c6924c2ca8dfde413c93c75af5`, 2026-08-24 | Same repo; no top-level license | High for published analysis (not independently reproduced here) |
| taemu `e91` AMT/SSD TA writeup | <https://github.com/HexHive/taemu/blob/main/emulator/TA_e91c9402_ssd_bugs_writeup.md> | 2026-08-24 commit | Same repo; no top-level license | High for published analysis |
| taemu OPTEE PoCs and public TA ELFs | <https://github.com/HexHive/taemu/tree/main/optee/pocs> ; <https://github.com/HexHive/taemu/tree/main/optee/tas> ; `interact_e91c9402.py` | 2026-08-24 commit; repo current | No repo license; PoCs not for device use; vendor TA ELFs third-party | High |
| TÄMU paper (Oakland/IEEE S&P 2026) | <https://arxiv.org/abs/2601.20507> ; <https://hexhive.epfl.ch/publications/files/26Oakland.pdf> | arXiv 2026-01-28; proceedings 2026 | arXiv **CC BY 4.0**; IEEE proceedings copyright; artifact = taemu (no LICENSE) | High for emulator/paper; DJI not named in paper text |
| “Oversharing: Exposing Double Fetch Vulnerabilities in Trusted Applications” (ScHMuzz) | <https://hexhive.epfl.ch/publications/files/27NDSS.pdf> | PDF dated 2026-10-13; NDSS 2027, 22–26 Mar 2027 | Public paper PDF; artifact = taemu (no LICENSE) | High for method; DJI not named in paper text |
| Philipp Mao writeups/site | <https://philippmao.github.io/> ; <https://philippmao.github.io/writeups/beanpod/> | Site current; BeanPod writeup Apr 2025 | No explicit license stated | Medium (background; not DJI) |
| HexHive/GlobalConfusion artifact (TIPI) | <https://github.com/HexHive/GlobalConfusion> | Created 2024-06-14; pushed 2025-05-09 | **No LICENSE** | Medium (GP type-confusion detector; OPTEE mode) |
| HexHive/spill_the_tea artifact | <https://github.com/HexHive/spill_the_tea> | Created 2024-06-21; pushed 2025-10-25 | **No LICENSE** | Low relevance to TA memory bugs |
| OP-TEE client/OS/test | <https://github.com/OP-TEE/optee_client> ; <https://github.com/OP-TEE/optee_os> ; <https://github.com/OP-TEE/optee_test> | Current | `optee_client`/`optee_os` **BSD-2-Clause**; `optee_test` host **GPL-2.0**, test TAs **BSD-2-Clause** (per-file notices apply) | High |
| Qiling / Unicorn (taemu dependencies) | <https://github.com/qilingframework/qiling> ; <https://github.com/unicorn-engine/unicorn> | Current | **GPL-2.0** | High |

### 1.3 Roots of trust, bootloader, firmware and cross-model repos

| Source | URL | Date | License / reuse | Confidence |
|---|---|---|---|---|
| 40C3 2026 talk “From Silicon to Spectrum: Reverse Engineering DJI's Drone Security Stack” (Dongok Kim) | <https://events.ccc.de/congress/2026/hub/en/event/40c3-3212-from-silicon-to-spectrum-reverse-engineering-dji-s-drone-security-stack/> | Scheduled Day 2, 2026-12-28, 15:15–15:55 (upcoming on cutoff date) | Event page abstract; no slides/recording yet | **Medium** (pre-event abstract only; technical claims not yet published) |
| NIST CMVP certificate #4352, DJI Core Crypto Engine | <https://csrc.nist.gov/projects/cryptographic-module-validation-program/certificate/4352> ; Security Policy: <https://csrc.nist.gov/CSRC/media/projects/cryptographic-module-validation-program/documents/security-policies/140sp4352.pdf> | Cert initial 2022-11-02; policy v1.1 Oct 2022; historical status | “DJI Public Material – May be reproduced only in its original entirety (without revision)” | High (primary vendor/FIPS document, but historical H6/Eagle-1E generation) |
| o-gs/dji-firmware-tools wiki, `Firmware m0801` | <https://github.com/o-gs/dji-firmware-tools/wiki/Firmware-m0801> | Edited 2021-09-24 | Repo **GPL-3.0**; wiki text citable | High/Medium (community reverse engineering) |
| o-gs wiki, `Firmware m0901` | <https://github.com/o-gs/dji-firmware-tools/wiki/Firmware-m0901> | Edited 2021-08-03 | Repo **GPL-3.0** | Medium (older Leadcore platform) |
| o-gs `dji_imah_fwsig.py` | <https://github.com/o-gs/dji-firmware-tools/blob/master/dji_imah_fwsig.py> | Current | **GPL-3.0**; contains published historical key constants | High for format/key labels |
| fvantienen/dji_rev (`derive_key.py`) | <https://github.com/fvantienen/dji_rev> | 2017 | **GPL-3.0** | Medium (pre-TA legacy KDF) |
| debugmo.de, “Custom Firmware for DJI Mini 2” (Felix Domke) | <https://beta.debugmo.de/2022/05/dji-mini-2/> | 2022-05-03 | No explicit license found on fetched page | High for Mini 2/Ambarella/iMXRT path |
| Felix Domke, “WTF DJI, UAV CTF?!” CCC Camp 2023 | <https://media.ccc.de/v/camp2023-57063-wtf_dji_uav_ctf> | 2023-08-18 | media.ccc.de page; license not parsed | Medium |
| Schiller et al., NDSS 2023 “Drone Security and the Mysterious Case of DJI's DroneID” | <https://www.ndss-symposium.org/ndss-paper/drone-security-and-the-mysterious-case-of-djis-droneid/> | 2023-02 | Public paper PDF; reuse license not checked | High for SDRH/signature bypass, not TEE |
| Nozomi Networks, Mavic 3 firmware analysis parts 1–2 | <https://www.nozominetworks.com/blog/dji-mavic-3-drone-research-part-1-firmware-analysis> ; <https://www.nozominetworks.com/blog/dji-mavic-3-drone-research-part-2-vulnerability-analysis> | 2023-03-28; 2024-04-02 | Blog copyright; cite only | High for Mavic 3 key/format context |
| KTH thesis, Edström & Zeynalli, “Penetration testing a civilian drone” | <https://kth.diva-portal.org/smash/get/diva2:1463784/FULLTEXT01.pdf> | 2020-06-08 | No explicit license found in PDF | Medium (early Mavic 2 Zoom OP-TEE client) |
| lmdegreeds/DJI-WA151-LITOX1-FW-RESEARCH | <https://github.com/lmdegreeds/DJI-WA151-LITOX1-FW-RESEARCH> | Docs 2026-12-18; releases 2026-12-18 | **MIT** for original project work; third-party firmware remains owners' rights | High/Medium (hash/role tables; no TA bug analysis) |
| ggurov/dji-goggles3-display-unit, `FIRMWARE_CONTAINERS_AND_DUML.md` | <https://github.com/ggurov/dji-goggles3-display-unit/blob/master/FIRMWARE_CONTAINERS_AND_DUML.md> | Repo 2026-06-16; pushed 2026-11-28 | **No LICENSE** | Medium/High (independent G3/G2 measurements; no TA internals) |
| AndriiShramko/shramko-goggles-link, N3 knowledge pack | <https://github.com/AndriiShramko/shramko-goggles-link/tree/main/docs/research/n3> | Snapshot 2026-12-01; imported from Zethrus fork | **AGPL-3.0** | Medium (derived/historical docs; no raw artifacts) |
| E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP | <https://github.com/E420Z/DJI-GOGGLE-N3-ADB-ROOT-SHELL-APP> | 2026-11-26; pushed 2026-12-05 | **AGPL-3.0** | Low (root-shell app; `probe_n3_amt_proto.py` only strings/inventory) |
| whitelewi1-ctrl/dji-rc2-research | <https://github.com/whitelewi1-ctrl/dji-rc2-research> | 2026-03-11 to 2026-03-16 | **No LICENSE** | **Low** (unverified community report; QSEE/RC2, not OP-TEE AP) |
| scanfsec/cim-diffs-public | <https://github.com/scanfsec/cim-diffs-public> | Created 2026-10-07 | **No LICENSE** | Low (Hasselblad firmware diffs mention `libfw_util_ca`/`libamt_util`) |

---

## 2. Technical facts

### 2.1 Black Alps 2026 talk: additional detail beyond the advisories

The recording transcript (auto-captions; transcription errors noted below) adds
these details to [`mini4pro-tee-and-bootloader.md`](mini4pro-tee-and-bootloader.md):

- **Target and hardware route:** two broken Mini 4 Pro units; eMMC desoldered
  and read directly. Filesystem was plaintext; the bootloader was encrypted.
  The aircraft has two Android-side controllers: main controller (battery, SD,
  camera, non-flight services) and flight controller (flight, motors, sensors,
  air traffic), in separate key domains. The flight-controller board overheated
  during bench work, so it was not pursued.
- **Protocols in scope:** USB DUML only; OcuSync and QuickTransfer were
  explicitly out of scope. DUML is unauthenticated and exposed ~300 commands.
- **LLM-assisted fuzzing loop:** binaries were first cleaned up for
  decompilation (function names, types, structs), then an orchestrator spawned
  analyzer agents (via an MCP decompiler interface) and payload-generation
  agents with a feedback loop from live device responses. The command injection
  in the compression/log-export path was found this way; the speaker said it
  yielded a root shell in `dji_services`.
- **TA oracles and escalation described in the talk:**
  1. Started from an encrypted/signed-on-disk TA problem and a hint from
     “Philip Mao from Hex-Rays from EPFL” about “Temu” research on a previous
     drone (Mavic 3), whose keys had leaked, where TAs were examined and an
     out-of-bounds crash was found. **Correction (High confidence):** this is
     Philipp Mao of EPFL **HexHive** (not Hex-Rays) and the **TÄMU/TAemu**
     project (auto-caption “Temu” for TAemu); see §2.3.
  2. Built a 4-byte-aligned equality oracle to map non-zero TA memory and watch
     state changes/brute-force small values.
  3. Built a conditional arbitrary-read oracle; it recovered some debug strings
     (~30% of the TA) but not enough.
  4. Built an arbitrary-write oracle (similar mechanism, partially overlapping
     bytes) and used it to remove the read oracle's conditions, obtaining a
     stronger arbitrary read and leaking the TA stack/canary.
  5. With a stack overflow, used a ROP chain to call a `derive_key` function
     with chosen cryptographic material, deriving “26 keys or so” from the root
     secret. The speaker said these cover firmware/device-log decryption,
     identity certificate/private-key recovery and MAC forgery (e.g. DJI Care
     or anti-theft binding), but explicitly said he had not checked every key's
     use.
- **Limits stated in the talk:** all key material/attacks apply only to the
  main controller, not the flight controller's separate key domain. The
  SELinux/permissive change is RAM-only. The talk claims disabling “integrity
  using code execution in the TEEs” near the end, but this is a brief closing
  remark not backed by a CVE description; the advisories explicitly do not
  demonstrate a verified-boot or dm-verity bypass, HUK disclosure, signing-key
  recovery or TEE OS-core compromise.
- **Disclosure process remarks:** the speaker described DJI responses as slow
  and the reporting platform/PGP exchange as problematic; no technical
  exploit details were provided there.

CYD advisory details (primary text, 2026-12-09):

- **CVE-2026-133716 (CWE-78, CVSS 7.0/6.8):** root-privileged `dji_blackbox`
  log-export daemon builds `/system/bin/sh` command from caller-supplied path
  without quoting; existence checks do not neutralize metacharacters; DUML
  handler unauthenticated; shell runs as root in `dji_services`, dm-verity
  still protects system/vendor. Verified on Mini 4 Pro `01.00.0600..01.00.1100`,
  Mini 5 Pro `01.00.0200`/`01.00.0600`, Mavic 4 Pro `01.00.0200`.
- **CVE-2026-133717 (CWE-250, CVSS 6.8):** vendor SELinux policy grants
  `dji_services` read/write on `/dev/mem`; kernel built without
  `CONFIG_STRICT_DEVMEM`; access reaches Linux kernel RAM (all processes) but
  **not secure-world memory**; enforcing-state byte writable; switch to
  Permissive removes MAC system-wide; RAM only. Advisory explicitly says “same
  technique as bypass 1” in klecko's write-up. Mini 4 Pro `0600..1100` only.
- **CVE-2026-133718 (CWE-367, CVSS 5.6):** FW Verify TA verifies signature of
  an IMAH header **in place in normal-world shared memory**, then re-reads
  crypto fields from that same caller-writable buffer. Rewriting the header
  after the signature check lets the caller control every later field,
  including the wrapped image key the TA unwraps, turning the TA into a
  decryption oracle for firmware **and TA images** protected by keys available
  to the device. Root key itself is not disclosed; requires local root, TA
  interface access, a genuinely signed carrier image and a retryable race.
  Confirmed on physical device; Mini 4 Pro `0600..1100`; other builds untested.
- **CVE-2026-133719 (CWE-129 + CWE-121, CVSS 8.4/6.7):** AMT TA indexes
  fixed-size arrays with caller-supplied value without bounds check (read/write
  within TA), then a stack buffer overflow gives arbitrary code execution in
  the AMT TA, including key derivation through its own interfaces. Sessions
  open without authentication; no caller-identity check. Memory access/exec is
  confined to the AMT TA; does not demonstrate TEE OS-core execution, HUK
  disclosure or signing-private-key recovery. Confirmed on physical device;
  Mini 4 Pro `0600..1100`.
- **Lifecycle:** advisories note DJI classified Mini 4 Pro as end-of-life;
  Mini 5 Pro and Mavic 4 Pro remain supported. The CVE `-133716` record was
  updated 2026-12-15 (no extra technical detail beyond advisory text).

**Unpublished as of 2026-12-25:** no slides, thesis PDF, exploit PoC or author
repository found for this talk. The Black Alps talk page has no slide link; the
YouTube description has no slides/repo; ETH SysSec lists the completed thesis
but no PDF link. The CYD advisory pages contain only summaries.

### 2.2 Klecko SELinux bypass 1 and the `/dev/mem` variant

Klecko's post (2024-10-21, CC BY 4.0) is a generic Android kernel-exploitation
reference, tested on a Samsung Galaxy A34, Huawei Mate 20 Pro and Xiaomi Redmi
Note 12, mostly Linux 5.15 code with notes for 4.14/4.19/5.4/6.6.

- **Bypass 1 — disable SELinux:** `avc_denied()` returns `-EACCES` only if
  `enforcing_enabled(state)` is true (and permissive flag absent), where
  `enforcing_enabled()` is `READ_ONCE(state->enforcing)`. Setting
  `state->enforcing` false makes denials log-only.
- **Struct/layout:** `struct selinux_state` has `enforcing` after optional
  `disabled`. With `CONFIG_SECURITY_SELINUX_DEVELOP=y` and
  `CONFIG_SECURITY_SELINUX_DISABLE` off (usual), `enforcing` is at offset 0,
  so the primitive is an 8-bit zero write to `selinux_state` (klecko's
  `kwrite8(selinux_state_addr, 0)`). On 4.19/5.4 where `disabled` was always
  present, `enforcing` is at offset 1; on 6.6 `disabled` was removed; on 4.14
  the target was the global `selinux_enforcing`.
- **Constraints:** requires an arbitrary kernel write and `DEVELOP=y`; if
  `DEVELOP` is disabled the field is compiled as constant 1 and cannot be
  switched to permissive. Samsung/Huawei hypervisors protected the variable or
  related data on those devices, which is why the post also covers bypasses
  2–6 (permissive map, AVC cache, initialization flag, class mapping,
  security hook lists). Those are not needed for the DJI chain summary, but
  explain why bypass 1 is not universal.
- **How CYD applied it to DJI:** CVE-2026-133717 is **not** a new SELinux kernel
  bug; the distinct DJI issue is the vendor policy granting `dji_services`
  read/write `/dev/mem` on a kernel without `CONFIG_STRICT_DEVMEM`, plus leaving
  the enforcing field writable. Thus the “`/dev/mem` technique” requires both
  the policy/kernel misconfiguration and the generic bypass-1 mechanism. On
  N3/G3, existing configs include `CONFIG_DJI_STRICT_MEM` /
  `CONFIG_DEVMEM_ADDR_LIMIT` and live tests differ; this is a Track E question,
  not assumed portable.

### 2.3 HexHive / Philipp Mao Mavic 3 TA research (and TAemu tooling)

**Identity correction:** the Black Alps transcript's “Hex-Rays … Temu” is an
auto-caption error. Public records identify Philipp Mao at EPFL **HexHive**,
the **TÄMU** paper/artifact (`taemu`), and the follow-up ScHMuzz “Oversharing”
work. There is no evidence of Hex-Rays (the decompiler vendor) DJI TA research.

- **TÄMU (Oakland/IEEE S&P 2026; arXiv 2026-01-28):** rehosts GP-compliant
  ARM64 TAs at the GlobalPlatform API layer using Qiling/Unicorn high-level
  emulation; supports OP-TEE plus several other TEEs
  (`optee`, `qsee`, `qsee_nongp`, `kinibi`, `teegris`, `mitee`, `trustedcore`,
  `beanpod`, etc.). Paper reports emulating 67 TAs across four TEEs and 17
  zero-day bugs in 11 TAs. Artifact is `HexHive/taemu`.
- **ScHMuzz / “Oversharing” (NDSS 2027; PDF dated 2026-10-13):** three-stage
  shared-memory double-fetch fuzzing built on TÄMU: exploration with a
  Redis-backed recorder that snapshots overlapped fetches, fetch-anchored
  fuzzing on the second fetch, then distillation to prove attacker
  triggerability. Paper reports 66 TAs from five TEEs, 30 operating directly on
  shared memory, overlapped fetches in 23, and six 0-day TOCTOU bugs in five
  TAs. The paper text does not name DJI; the DJI OPTEE work was merged into the
  public artifact on 2026-08-24 (`c01acd91`) together with two writeups, four
  PoCs and two Mavic 3 TA ELFs. Do not attribute the paper's aggregate numbers
  to DJI specifically.
- **Public Mavic 3 TA binaries in the artifact:** `optee/tas/` contains both
  DJI TAs as plaintext ELF64 AArch64 files (not `IM*H` containers):
  `09db16c0-873b-4fed-b87ea5d2b86293a2.ta` is 202,352 bytes, SHA-256
  `47d1ab14b77bf2a6100ddc9c9ce7c3ef7d18fd301c7385e1d95de3925148974e`;
  `e91c9402-64a0-470f-88e7bf5d3c606b6a.ta` is 237,744 bytes, SHA-256
  `7034ad5949e0d2f22b8ba83f6a5e3d37e72248749d2a6a0f66cedefc0741abb4`.
  The writeups describe them as Mavic 3 firmware, statically linked OP-TEE TAs
  with `libutee` baked in, image base `0x100000`. These are vendor binaries;
  their redistribution terms are unclear and they must not be copied into this
  repo.
- **`interact_e91c9402.py`:** a public client-side helper that talks to the
  taemu emulator's interactive TCP protocol (framed function ids + System V
  shared memory) to open an e91 session and invoke command `0x27` with a
  `0x6d`-byte `MEMREF_INPUT`. It is emulator-only interaction tooling, not a
  device client; the file has no separate license notice.

#### 2.3.1 `09db` FW Verify TA writeup (Mavic 3 build)

The writeup labels the TA role `TA_KeyDerivation` / secure-boot, firmware and
model authentication, and says it owns derived keys and the key repository.
Command dispatch is a switch at `TA_InvokeCommandEntryPoint` (`0x100204`),
with strict `paramTypes` checks on every handler:

| Cmd | Handler (writeup name) | `paramTypes` | Notes |
|---|---|---|---|
| 0 | `fw_image_verify` | `0x1157` | stateless, signature-gated |
| 1 | `fw_image_load` | `0x1155` | stateless, signature-gated |
| 2 | `fw_image_verify_load2ion` | `0x1157` | **BUG 4**, stack overflow before signature check |
| 3 | `dji_fw_verify_init` | `0x5` | initializes verify context |
| 4 | `dji_fw_verify_update` | `0x17` | **BUG 1**, double-fetch/BSS overflow |
| 5 | `dji_fw_verify_final` | `0x0` | zeroizes context |
| 6 | `dji_fw_verify_init_ext` | `0x1555` | **BUG 2**, unvalidated key-name memrefs |

Published bugs (as claimed by the public writeup; **not run here**):

1. **Cmd 4 (`dji_image_verify_update`, `FUN_00103d40`) — double-fetch of
   `header_size` → secure `.bss`/heap overflow.** `header_size` at image
   `+0x10` is read first at `0x103e3c` for the size check, used in signature
   verification, then re-read at `0x103f74` as the length of a `memcpy` into a
   fixed `0x4f8`-byte global verify context (`DAT_001211f8`) at `+0x24`, with
   no upper bound against `0x4d4` available bytes. It requires a signed image
   and winning the race, and can reach adjacent `.bss` and `ta_heap`
   (`0x122660`). The verify context holds a plaintext AES scramble key at
   `+0x476`, though the writeup notes several key/cipher fields are
   reinitialized later in the same call and the TA has no direct secure→normal
   copy path from that context; escalation would require data-only/heap work.
2. **Cmd 2 (`fw_image_verify_load2ion`, `FUN_00100798`) — unauthenticated
   stack overflow via image name.** The 32-byte stack buffer `local_28` receives
   `strlen(image + 0x40)` bytes at sink `0x1008dc`, before
   `image_verifiy_decrypt()` performs signature checks. The only nominal cap is
   the chunk-count field at `+0x9c`, read once for the `<= 0x10` check and again
   when `strlen` walks the name; a second normal-world thread can race `+0x9c`
   so the name exceeds 92 bytes and the copy is unbounded. On hardware the
   handler's one-time `TA_KeyDerivation` precondition always succeeds; the
   public emulator models it with forced-return flags. Deterministic and racy
   PoCs exist in the repo.
3. **Cmd 6 (`dji_fw_verify_init_ext`, `FUN_00100d78`) — unvalidated memref
   strings.** `paramTypes == 0x1555`; memref pointers/sizes are used as
   NUL-terminated key names for keyrepo lookup (`inject_key_from_keyrepo`)
   without validating `param1.size`/`param2.size`. Impact is confined to
   normal-world shared memory (OOB read); writeup rates it Low/Medium.
4. **Systemic in-place shared-memory processing:** verify/load pipelines parse
   header fields, chunk tables and sizes directly from CA shared memory. The
   writeup notes the chunk-count copy itself is single-fetched/non-vulnerable,
   but the pattern is the root cause behind cmd 2/4 and candidate future
   double-fetches.

#### 2.3.2 `e91` TA writeup (Mavic 3 build, SSD command family)

The writeup covers the “SSD” handlers (`0x26–0x2e`), not the `0x40–0x43`
keyrepo commands mapped on our N3 client. All share an unchecked 16-bit slot
index into two 32-entry secure globals: `ssd_info_ptr_array` at `0x129c30`
(0x100 bytes) and `ssd_nonce_array` at `0x129e60` (0x80 bytes). Forward of
those lie a 16-byte derived AES-CMAC secure-debug auth key (`0x129ee0`),
`onetime_enable_flag` (`0x129ef8`) and the 32 KB `ta_heap` (`0x129f30`).
`paramTypes` is strictly checked per handler, so GP type confusion is not
available in this build.

- **Cmd `0x27` (`ssd_verify` → `ssd_save_info_to_memory`) — unauthenticated
  write-what-where.** `paramTypes == 5`, `param0.size == 0x6d`; index at
  `buffer+1`, no `< 32` check. On the RPMB-miss branch (true for unprovisioned
  large indexes) no authentication happens: if `ssd_info_ptr_array[idx] == 0`,
  it allocates `0x6e` bytes, stores the heap pointer into the OOB array slot,
  and copies attacker bytes; otherwise it copies `0x6d` bytes through the
  existing pointer plus a status byte. Critical.
- **Cmd `0x26` (`ssd_get_challenge`) — unauthenticated double-fetch/OOB
  write + DoS.** `paramTypes == 7`, size `0x4c`; index at `buffer+2` is
  refetched three times. With a valid/provisioned index at the gate, a second
  thread can flip to an out-of-range index before `TEE_GenerateRandom` writes
  four random bytes at `ssd_nonce_array[idx]` (up to ~256 KB forward), then
  read back; a large index at the gate also triggers a secure-world data abort.
- **Cmds `0x28`/`0x29`/`0x2e` (`ssd_bind`/`unbind`/`bind_external`)** — same
  unchecked index; writes are CMAC-gated but `ssd_verify_onetime_msg` reads
  the nonce at the unchecked index before the CMAC check, giving an
  unauthenticated OOB read/data-abort gate.
- The writeup explicitly says the remaining ~30 non-SSD command handlers were
  not exhaustively swept.

### 2.4 Roots of trust, eFuse/OTP and bootloader research

1. **NIST CMVP #4352 — “DJI Core Crypto Engine” (H6 SoC, Eagle series):
   primary public RoT documentation.** FIPS 140-2 historical (initial
   2022-11-02), hardware version `0xDF`, firmware TEE/REE 1.1.0 and TEE secure
   boot ROM 1.0.0, tested on Linux 4.9 on a DJI H6 SoC (ARM Cortex-A7). The
   module is a firmware-hybrid sub-chip component spanning Secure Core (TEE)
   and Public Core (REE), communicating via persistent-state registers, inside
   a host with TrustZone monitor and TEE/REE memory split. It provides
   cryptography, key management, platform identity, secure boot and secure
   lifecycle state.
   - Key hierarchy facts stated in the Security Policy: `Kdr` is a 256-bit
     device root key installed during manufacturing and held in **OTP and a
     hardware register**, used to derive device-specific keys (`Krpmb`) via
     SP800-108 KBKDF; `Krpmb` is an RPMB HMAC key derived from `Kdr`.
     `Boot-PubK` (two RSA-2048 public keys) verifies firmware during secure
     boot; the public keys are in flash while their SHA-256 hashes are in
     **OTP**. Roles are CO (manufacturer) and User; the module does not
     authenticate operators and assumes roles by service.
   - This covers the H6/Eagle-1E generation, not the newer Eagle-3 hardware
     key-slot design described in the upcoming 40C3 abstract. The document
     allows reproduction only in original entirety, so cite facts rather than
     copying tables/figures.
2. **o-gs wiki `m0801` (H3 Eagle and related platforms).** Trusted side is
   OP-TEE (`TZOS`) inside `normal.img`/`recovery.img`; TAs are standard TA
   format but wrapped in an `IM*H` header and encrypted, decrypted by the
   loader before execution. Crypto is hardware-accelerated via CryptoCell 310
   SDK. The boot ROM (internal, not eMMC) reads `IM*H` and contains keys to
   decrypt the bootloader; the LittleKernel-derived bootloader decrypts
   `normal`/`recovery`, loads `KERN` for Linux and `TZOS` for trusted side.
   Keys use four-character IDs (e.g. `UFIE`, `TBIE`); most are derived inside
   TrustZone using CryptoCell from inputs including a master key, the public
   part of `PRAK` and a descriptive string; not all derivation inputs are in
   `TZOS`. `dji_fw_verify` relays crypto operations to TrustZone, and DJI
   defines a few custom SMC commands beyond standard OP-TEE.
3. **o-gs wiki `m0901` (older Leadcore platform).** Boot ROM validates
   `bootarea` `PRAK` RSA-2048 public key by comparing its SHA-256 with an eFuse
   value; U-Boot reads OTP keys from eFuses/env, loads key image `IAEK` and
   `tl420`, then loads `normal`/`recovery` and TZOS; crypto on that platform
   was software-implemented, so keys were handled in TrustZone but not
   hardware-accelerated. Older than our target devices, but documents the
   eFuse-rooted boot pattern.
4. **o-gs `dji_imah_fwsig.py` key table** lists only published historical
   constants: six `TBIE` entries dated 2018-07..2021-08 and five `UFIE` entries
   2018-01..2021-08, plus eight `PRAK` public keys. The newest public entries
   are from 2022 (Mavic 3/`UFIE-2022-04`, `TBIE-2022-04`, published by Felix
   Domke and added manually by Nozomi; not all are in upstream). No key bytes
   are copied here.
5. **fvantienen/dji_rev `derive_key.py` (2017)** mimics old `dji_derivekey`:
   AES-CBC with zero IV over padded key/text, output truncated to 16 bytes.
   This is an older product key-derivation utility, **not** the TA `derive_key`
   function reached by ROP in the Mini 4 Pro AMT TA. Its terminology overlaps
   but the mechanism is different.
6. **Mini 2 / Ambarella / iMXRT path (debugmo.de 2022; CCC Camp 2023; NDSS
   2023).** Mini 2 does not use TrustZone for its main security: flight
   controller is iMXRT1064 with fused Bus Encryption Engine flash key
   (AES-ECB), Ambarella ROM has no secure boot and supports USB boot, boot
   chain LDR1 holds a whiteboxed transport/`factory` key and queries
   “Secure Debug”, and key configuration table encryption can be disabled
   because its key is all-zero. The NDSS 2023 paper found unsigned/plaintext
   `SDRH` files applied by the S1 bootloader yielding a firmware-signing
   bypass and arbitrary code execution on several models, plus 16 bugs total.
   This is useful historical context but is a different SoC/security model
   from E3T/Sparrow2 OP-TEE devices.
7. **Mavic 3 firmware decryption context (Nozomi 2023/2024).** Nozomi extracted
   Mavic 3 firmware from DJI cloud, added `UFIE-2022-04`/`TBIE-2022-04`
   published by Felix Domke to `dji_imah_fwsig.py`, and decrypted Mavic 3
   Classic modules/OTA/kernel rootfs; their later work was QuickTransfer
   vulnerabilities (e.g. CVE-2023-6951), not TEE exploitation. This explains
   why Mavic 3 TAs became publicly analyzable in taemu.
8. **40C3 2026 abstract (upcoming, 2026-12-28) — chipset RoT generations.**
   Speaker Dongok Kim (ENKI WhiteHat) compares Eagle 1E, Eagle 2, Eagle 3 and
   Eagle 4 AP families with Sparrow 1, Pigeon 1 and Sparrow 2 CP families:
   - Eagle 1E, Eagle 2 and Pigeon 1 use ARM CryptoCell-based RoTs.
   - Sparrow 1 and Sparrow 2 use a different **eFuse-based** design; on
     Sparrow 1, derived keys were verified against previously published key
     material.
   - Starting with **Eagle 3**, DJI added a proprietary **hardware key-slot
     RoT** alongside CryptoCell. It performs hardware-bound decryption rather
     than key derivation, without exposing the decryption key; firmware update
     packages and boot firmware encryption moved to this design, so a leaked
     universal key no longer decrypts all firmware for the affected model.
   - The abstract also mentions tracing firmware encryption, boot-time firmware
     protection and flight-log encryption, and separate OcuSync 4/DroneID
     analysis. It makes **no** claim of a bootloader unlock or vulnerability.
   - This is an abstract, not yet a published technical result; treat chip
     assignments for our specific models as provisional until slides/video are
     available.
9. **Community RC2 eFuse report (low confidence).** `whitelewi1-ctrl/dji-rc2-research`
   describes a Qualcomm QCS5430 (QSEE) DJI RC2: fastboot `flashing unlock`
   sets a software unlocked flag but also irreversibly burns an eFuse tamper
   bit; `persist.dji.crypto.state` becomes `15`, and DJI Fly reportedly
   self-removes/refuses decryption even after reflash/re-lock. The report is
   unverified and no license is granted; it is useful only as a **caution**
   that bootloader/OEM-unlock experiments on DJI devices can irreversibly
   change eFuse/tamper state. It is not evidence about our OP-TEE APs.

### 2.5 Cross-model TA inventory from public sources

| Platform / source | FW Verify (`09db…`) | AMT/keyrepo (`e91c…`) | Other TAs | Notes |
|---|---|---|---|---|
| Mavic 3 / taemu writeups | Plaintext ELF 202,352 B, SHA-256 `47d1ab…`; commands 0–6; cmd 2 stack overflow, cmd 4 double-fetch/BSS overflow | Plaintext ELF 237,744 B, SHA-256 `7034ad…`; SSD cmds `0x26–0x2e` with unchecked slot index | — | Writeup says `09db` also owns keyrepo; see conflicts §3 |
| WA151 Lito X1 / lmdegreeds (E3 + Sparrow2 per docs) | 0200 ELF 210,632 B `1c92a3e8…`; 0600 ELF 210,632 B `57cd06a7…`; container 211,584 B `2255f54c…` | 0200 ELF 283,424 B `3310f03f…`; 0600 ELF 287,520 B `f8483296…`; 0200 container 284,384 B `80f909a0…` | NFZ `789463d1…` 355,312/359,424 B; ADS-B `ad09a153…` 128,400 B (same in 0200/0600, only ADS-B ELF shipped in checkout) | Roles: image verification/loading; device data, secure storage, logging; geozone; ADS-B crypto. No bug analysis |
| N3 0600 / AndriiShramko knowledge pack | — | Container 284,384 B `71159733…` (TZTA/TBIE); client maps auth verify cmd `2` (180 B), nonce retrieval cmd `5`, secure-debug state query cmd `0x20` | — | Same e91 UUID but different container digest from WA151 0200 (`80f909a0…`), proving size alone cannot identify a TA build |
| G3/G2 / ggurov measurements | `dji_fw_verify` accepts single-chunk containers; G3 accepts `ZV90` 2805 (real zip), rejects G2 `E3T`/`UFIE` with `0xffff000a`; multi-chunk reject `0xffff000a`; modem/boot-chain passes write all-zero output | Not analyzed | — | Independent container/oracle behavior; no TA internals |
| O4 / public search | No public O4-specific TA writeup found | No public O4-specific TA writeup found | CYD has unrelated AeroScope/CrystalSky advisories | Gap for Track D |
| Hasselblad bodies / cim-diffs-public | `libfw_util_ca.so` present across models; some versions changed | `libamt_util.so` present; some versions changed | — | Diff-level only; no TA analysis; no license |

**N3/WA151 fingerprint caution:** WA151 0200 `e91` container is 284,384 B and
hashes to `80f909a0…`, mapping in that repo to plaintext AMT ELF
`3310f03f…` (283,424 B). The N3 0600 container documented by shramko is also
284,384 B but hashes to `71159733…`. Full container digest (or header/payload
digest) must be compared before transferring any version-specific bug or
plaintext assumption.

---

## 3. Applicability to our N3/G2/G3/O4 TA oracles

1. **Our fw_util TA (`09db…`) has the exact UUID and command range (0–6)
   analyzed in the public Mavic 3 writeup.** The public writeup supplies
   concrete static hypotheses for Track A: cmd 2 name-field stack overflow
   before signature verification; cmd 4 `header_size` double-fetch into a fixed
   verify context; cmd 6 unvalidated key-name memrefs; systemic in-place
   shared-memory parsing. If our build shares any of these code paths, the
   implications are stronger than the Mini 4 Pro CVE-2026-133718 decrypt
   oracle: cmd 2 is described as unauthenticated and pre-signature. However,
   **the public binary is a different model/version** (Mavic 3 ELF 202,352 B
   vs our N3 container 203,296 B; WA151 ELF 210,632 B), so presence is a
   hypothesis to confirm statically, not a result to assume or probe live.
2. **Mini 4 Pro CVE-2026-133718 confirms the in-place header TOCTOU class in a
   newer product**, matching the taemu “systemic” root cause. The CYD wording
   specifically targets the wrapped image key and requires a signed carrier
   and race; the taemu cmd 4 bug targets an oversized `header_size` copy and
   needs a signed image plus race. They are related by root cause but are not
   shown to be the same bug/version. The CVE says the oracle covers firmware
   **and TA images** protected by keys available to the device — directly
   relevant to the missing “plaintext TA image” step on our side.
3. **Our e91/AMT+keyrepo mapping conflicts with the Mavic 3 public writeup.**
   We mapped N3 `teeta` (`e91…`) commands `0x40–0x43` for keyrepo, plus
   N3 0600 docs listing commands 2/5/0x20; taemu's Mavic 3 writeup maps
   `0x26–0x2e` SSD handlers and says `09db` owns the key repository/derived
   keys. The UUID is reused across models/builds with substantially different
   code (202,352/237,744 B Mavic 3 ELFs vs 284,384 B N3 containers; 283,424 B
   WA151 0200 ELF). Treat command IDs, offsets and bug locations as
   version-specific until our exact TA version is fingerprinted.
4. **Oracle scope remains the same.** The current legitimate on-device
   `dji_fw_verify` oracle unwraps signed `PRAK`/`UFIE` application/OTA
   containers; boot-chain `TBIE` targets still return `0xffff000a`/zeros.
   None of the public sources changes that. The public bugs require either a
   signed carrier image and a race (cmd 4 / CVE-2026-133718) or malformed TA
   commands/stack corruption (cmd 2, e91 SSD cmds), which are **explicitly
   forbidden live probes under the work plan** because they can panic/reset
   or corrupt secure state.
5. **Roots-of-trust direction:** NIST #4352 confirms OTP/eFuse root key
   (`Kdr`) and OTP-stored boot-key hash for the H6/Eagle-1E generation;
   o-gs confirms OP-TEE/CryptoCell and boot ROM keys for older platforms; the
   40C3 abstract says Eagle 3+ moved update/boot encryption to a hardware
   key-slot RoT that does not expose the key. If our N3/G3 E3T family (identity
   string `E3T ZV300`; community mappings associate E3T and Mini 4 Pro's
   video/AP side with Eagle 3) uses that key-slot design, then:
   - leaked universal `UFIE`/`TBIE` keys from older generations will not
     decrypt newer firmware/boot images (consistent with our failed key
     search and with N3/G2 container differences);
   - the viable path to TA plaintext is likely the on-device TA oracle /
     TA-internal memory bug, not offline key derivation;
   - TA code execution confined to S-EL0 still does not imply EL3/eFuse/HUK
     or signing-key access.
6. **SELinux `/dev/mem` path is Track E, not a TA primitive.** The klecko
   bypass-1 write is only the final byte write; the DJI-specific enabler is
   the vendor policy/kernel config. Our N3/G3 configs and live observations
   differ from Mini 4 Pro; do not assume CVE-2026-133717 works.
7. **Cross-device inventory leverage:** WA151/Lito X1 and Mavic 3 public tables
   give UUIDs, roles, sizes and SHA-256 fingerprints for the same four TA
   UUIDs (FW Verify, AMT, NFZ, ADS-B). Comparing our container metadata
   (`plain_cksum`, `plain_size`, IMaH name/date/container digest) against
   those tables is an offline, read-only way to prioritize which builds might
   match a publicly analyzed TA version. Note WA151 docs publish plaintext
   ELF digests for FW Verify/AMT but only ship the ADS-B ELF in the checkout;
   taemu ships plaintext Mavic 3 FW Verify/AMT ELFs with unclear redistribution
   rights — use hashes/comparison only and do not vendor binaries.

---

## 4. Gaps and conflicts

- **Source identity:** Black Alps transcript says “Hex-Rays … Temu”; identified
  as EPFL **HexHive** / **TÄMU (taemu)**, not Hex-Rays. Confidence high, but
  the automatic transcript should not be quoted verbatim as fact.
- **No primary exploit artifacts for Mini 4 Pro:** advisories are summaries;
  talk has no published slides/thesis/PoC. The CYD CVE-2026-133718 description
  mentions IMAH header/re-read wrapped image key; the public taemu writeup has
  a different sink (`header_size` memcpy) and model. Exact Mini 4 Pro TA code
  is not public.
- **Keyrepo ownership conflict:** taemu says `09db` owns key repository +
  derived keys and calls it `TA_KeyDerivation`; our work plan maps keyrepo/AMT
  commands `0x40–0x43` to `e91`. Possible model/version divergence, or the
  writeup conflating TA roles from cross-TA calls. Must resolve by comparing
  exact TA builds.
- **e91 command surface conflict:** Mavic 3 public writeup covers SSD
  `0x26–0x2e`; N3 0600 docs list commands 2/5/0x20; our N3 0900 mapping lists
  `0x40–0x43`. Same UUID across generations; cannot port command IDs/offsets
  without fingerprint match. Public e91 writeup also says ~30 handlers were
  not swept.
- **Hardware key-slot vs decrypt oracle:** 40C3 abstract says Eagle 3+
  hardware key-slot RoT moved firmware update/boot encryption away from
  derivable universal keys; CYD reports a Mini 4 Pro FW Verify TA decrypt
  oracle using device-available keys. These are compatible if the oracle
  abuses the TA's device-bound key use without exposing the root key, but the
  exact chip family of Mini 4 Pro and our N3/G3/O4 is not stated in the
  advisories/abstract. Resolve after 40C3 slides/video and static device-string
  mapping.
- **CVE-2026-133717 portability:** klecko bypass 1 requires an arbitrary kernel
  write and `CONFIG_SECURITY_SELINUX_DEVELOP`; CYD's `/dev/mem` path requires
  vendor policy allow + no `CONFIG_STRICT_DEVMEM`. N3/G3 have hardening
  configs/live differences; O4 policy unknown in this track. Not portable by
  assumption.
- **Talk closing claim:** “disabled integrity using code execution in the
  TEEs” is broader than the advisory record; no public demonstration of
  dm-verity/verified-boot bypass, HUK/signing-key recovery or TEE OS escape.
- **No modern DJI bootloader unlock:** no public technical writeup, slides,
  CVE or repo found that unlocks the bootloader or recovers the signing key/HUK
  for Mini 4 Pro or modern OP-TEE DJI devices. Commercial unlock services
  mentioned in the talk have no public technical detail. 40C3 abstract has no
  unlock claim. RC2 report is QSEE/Qualcomm and low confidence; eFuse tamper is
  destructive.
- **No public O4-specific TA research** found; O4 remains a gap for Track D.
- **Publication/licensing ambiguity:** `HexHive/taemu`, `GlobalConfusion`,
  `spill_the_tea`, `ggurov/dji-goggles3-display-unit`, `whitelewi1-ctrl` and
  `scanfsec/cim-diffs-public` have **no top-level license**; taemu hosts
  third-party DJI TA binaries; `AndriiShramko`/`E420Z` are AGPL-3.0;
  `o-gs`/`fvantienen` are GPL-3.0; `lmdegreeds` is MIT for project work only;
  NIST policy permits only unmodified full reproduction. License hygiene is
  therefore a hard boundary for any reuse.
- **Date/freshness:** 40C3 talk is scheduled 2026-12-28 (after this cutoff);
  its abstract is the only available primary text. ETH thesis PDF and CYD
  publication detail may appear later. `whitelewi1-ctrl` is unverified and
  undated beyond repo metadata.

---

## 5. Safe next steps

1. **Offline fingerprinting only (no device probes):** build a table of every
   N3/G2/G3/O4 `/vendor/ta/*.ta` container from existing artifacts: UUID,
   IMaH chunk name/date/`plain_size`/`plain_cksum`, container size and SHA-256.
   Compare against public Mavic 3 ELF sizes/hashes (taemu), WA151 0200/0600
   container and ELF digests, and N3 0600 digests. Flag exact matches to
   prioritize Track A/B; do not infer from size alone (N3 0600 vs WA151 0200
   e91 example).
2. **Collect 40C3 results after 2026-12-28:** media.ccc.de recording/slides
   and any speaker repository/paper for “From Silicon to Spectrum”. Verify
   Eagle-family mapping for E3T/ZV300 (N3/G3), Mini 4 Pro, G2 and O4; clarify
   CryptoCell vs hardware key-slot RoT and consequences for offline decryption
   vs TA oracle. Add to Track C/D.
3. **Watch for follow-up disclosures:** ETH SysSec/CYD thesis PDF or Black Alps
   slides/repo for Binică; ETH SysSec “Security Analysis of the DJI RC 2 Remote
   Controller” thesis; CYD publication list; any DJI response/EOL advisories.
4. **Static confirmation before any TA probe:** turn the public structural
   hypotheses into a static checklist (cmd 2 name copy before signature check;
   cmd 4 `header_size` re-fetch; cmd 6 unvalidated key-name memrefs; e91 SSD
   slot-index bounds). Only examine our own TA plaintext if it is obtained
   through a lawful, owner-approved route (e.g. verified-backed-up bench
   oracle within the work plan); do not run public PoCs or malformed commands
   against devices.
5. **Do not use taemu PoCs as live probes:** the public cmd 2/4/`0x26`/`0x27`
   PoCs explicitly cause stack/BSS overflow, secure-world data abort, panic or
   state corruption. The work plan forbids `fw_util_load`/DSP load, malformed
   TA commands and keyrepo writes without a new owner gate; preserve that gate.
6. **If any emulator work is considered:** write clean-room harness code from
   documented GP/OP-TEE interfaces (OP-TEE headers BSD-2-Clause); do not copy
   taemu code or its DJI TA binaries (no top-level license, third-party
   binaries, Qiling/Unicorn GPL-2.0). Cite public facts/offsets only.
7. **Bootloader/eFuse boundary:** keep research read-only. NIST/o-gs/40C3
   evidence points to OTP/eFuse root material and hardware key slots; TA
   code-exec classes do not reach EL3/eFuse/HUK. Avoid any fastboot
   unlock/OEM-unlock or eFuse experiment (RC2 report shows permanent tamper
   effects). No bootloader-unlock claim should be made without an EL3/boot
   ROM/fuse weakness or signing-key leak.
8. **License discipline:** cite and link public writeups/digests; do not copy
   GPL-3.0 `o-gs`/`dji_rev` code, AGPL N3 docs/code, unlicensed taemu/ggurov
   text/code or any vendor TA ELF into this MIT repository. Reimplement only
   from facts and formats needed for our own tooling.
