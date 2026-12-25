# TA / oracle and bootloader-key work plan

[Boot and recovery](README.md) · [Mini 4 Pro TEE chain](mini4pro-tee-and-bootloader.md) · [On-device fw_verify oracle](on-device-fw-verify-oracle.md) · [Crypto containers](crypto-and-containers.md)

**Status:** active work plan (2026-12-25). Owned-hardware, read-only/volatile
first. No flashing, OTP/efuse/RPMB writes, keyrepo writes or blind TA calls.
G3 and N3 live read-only/oracle/keyrepo baselines are now recorded; existing
baseline and public context are in
[`mini4pro-tee-and-bootloader.md`](mini4pro-tee-and-bootloader.md),
[`on-device-fw-verify-oracle.md`](on-device-fw-verify-oracle.md) and
[`../firmware/zv300-post-closeout-deep-dives.md`](../firmware/zv300-post-closeout-deep-dives.md).

---

## 1. Where we are

- Root/ADB and TEE device nodes (`/dev/tee0`, `/dev/teepriv0`, `/dev/tzasc`,
  `/dev/tzlog`, `/dev/ion`, `tee-supplicant`) are mapped on G2/G3/N3 and O4
  Air Unit. G2 `19109` matches static `01.12` live; G3 `38460` matches static
  `1600`; N3 `1300` build `38448` matches static `1300` exactly; O4 Air Unit
  `29696` live (USB-only Charger mode, no battery) has four `/vendor/ta` files
  (`09db…`, `e91c…`, `789463d1…`, `ad09a153…`) with full UUID/size/SHA-256
  recorded in Track D, OP-TEE 3.2.0/anti-rollback `0xdc610101`, and no keyrepo
  image.
- Stock `dji_fw_verify` already works as a **legitimate decrypt oracle** for
  signed `PRAK`/`UFIE` images (G2 own `cfg.sig`/`2803`/`2805` live 2026-12-25
  plus all 15 `2805`, N3 `1100`/`1300` and N3 build `38448` own
  `1403`/`cfg.sig`/`2805`, G3 `1403` + `2803` + own `cfg.sig` live
  2026-12-25, O4 `za530.cfg.sig` live 2026-12-25; O4 full `0802` oracle
  blocked on free scratch storage on the USB-only unit).
- G2 live keyrepo `0x41` returned rc `0` / **pack version `1`** (stock
  `amt_util_factory keyrepo read_version` agrees); `0x43` candidate names
  returned `0xffffffff` origin 4, so no key lengths/material were read. G3,
  N3 and O4 keyrepo `0x41` (plus N3/O4 `0x43`) returned `0xffffffff` origin 4
  (no keyrepo image); all units stayed alive with unchanged `boot_id`.
- TA client protocols are mapped:
  - fw_util TA `09db16c0-873b-4fed-b87ea5d2b86293a2` (`djita`) commands `0..6`;
  - keyrepo/AMT TA `e91c9402-64a0-470f-88e7bf5d3c606b6a` (`teeta`) commands
    `0x40..0x43`.
- Negative baseline: `TBIE` targets rejected (`0xffff000a`/zeros), keyrepo
  absent (`0xffffffff`), explicit key/version flags fail (`0xffff0006`),
  320 candidate keys / 1,280 attempts = 0 pass; `fw_util_load` on `ss_dsp0`
  caused an OP-TEE panic/reset and is not an allowed probe.
- Mini 4 Pro CVE-2026-133716..19 supplies a public comparison chain:
  root in `dji_services` → `/dev/mem` SELinux permissive (not portable by
  default: N3/G3 have `DJI_STRICT_MEM`/`DEVMEM_ADDR_LIMIT`) → FW Verify TA
  TOCTOU decrypt oracle → AMT TA OOB/stack bug + `derive_key` (TA code exec).
  Bootloader/verified boot/signing key were **not** unlocked.

**Goal:** determine whether our N3/G2/G3/O4 TA versions expose equivalent
memory-safety/TOCTOU/key-derivation primitives, turn that into plaintext TA
images or keys where possible, and establish what remains before a bootloader
or verified-boot unlock.

---

## 2. Tracks

| Track | Question | Output | Primary method |
|---|---|---|---|
| **A. FW Verify TA TOCTOU** | Does our `dji_fw_verify`/`libfw_util_ca` TA verify a header in shared memory then re-read caller-writable fields like CVE-2026-133718? What are the exact command 0–6 buffer layouts and races? | [`fw-verify-ta-toctou-analysis.md`](fw-verify-ta-toctou-analysis.md) | Static decompile + controlled read-only/volatile bench design |
| **B. AMT / keyrepo TA** | What does `teeta`/`libamt_util` expose (`0x40..0x43`), who may call it, how are key names/versions parsed, and is there an OOB/stack/`derive_key`-like primitive? | [`amt-keyrepo-ta-analysis.md`](amt-keyrepo-ta-analysis.md) | Static decompile of client/TA callers, key-name/version fuzzing plan |
| **C. TA → bootloader boundary** | Which keys/fuses still gate bootloader/verified boot after TA code exec? Can `derive_key` reach signing/root keys? What is the EL3/LK/TZASC/eFuse map? | [`ta-to-bootloader-key-hierarchy.md`](ta-to-bootloader-key-hierarchy.md) | Existing docs + static bootchain/key-hierarchy synthesis |
| **D. Cross-device TA inventory** | Do G2, G3, N3 and O4 Air Unit carry the same TAs/UUIDs/commands/versions? Which live nodes are readable? | [`ta-inventory-cross-device.md`](ta-inventory-cross-device.md) | Static artifact inventory + read-only G2 live probe |
| **E. CVE portability** | How do CVE-2026-133716/133717 (`dji_blackbox` path injection, `/dev/mem` SELinux bypass) map to our builds? | [`mini4pro-cves-portability.md`](mini4pro-cves-portability.md) | Source/config/policy comparison + read-only G2 check |
| **F. Public TEE research** | What details exist on Hex-Rays/Mavic 3 TEE work, klecko SELinux bypass, CYD advisories and any TA tooling? | [`tee-public-research.md`](tee-public-research.md) | Web/GitHub/FCC/public-disclosure research |

## 3. Execution rules

1. **Owned hardware only; bench props off, no flight controllers.**
2. **Read-only first.** Dynamic hardware probes limited to `id`, `getprop`,
   `ls`, `stat`, `sha256sum`, `cat` of non-secret config/logs, `/dev/tee*`
   existence, and official `dji_fw_verify` default-path oracle runs with
   scratch output on a verified-backed-up bench unit.
3. **Forbidden without a new explicit owner gate:** `fw_util_load`/DSP load,
   malformed TA commands, keyrepo writes, `/dev/mem` or `/dev/fmem` writes,
   partition/OTA/reboot/slot changes, OTP/efuse/RPMB, stopping DJI services,
   installing modules, or changing SELinux.
4. **One variable at a time.** Record exact TA UUID, command id, payload,
   return code (`0xffff...`), output size/hash and device health before/after.
   Stop immediately on OP-TEE panic/reset, `SW OPTEE panic`, or USB loss.
5. **No vendor binaries/keys/serials in the repo.** Cite hashes/UUIDs/offsets
   only; use local scratch for pulls.
6. Each track writes one document and reports open questions/next gate.

## 4. Acceptance / decision points

- **A positive:** a documented command/buffer sequence where a caller-writable
  shared-memory header is re-read after verification, with a bounded bench test
  that returns a known target image/TA plaintext or a clear reproducible oracle
  behavior without bricking the unit.
- **B positive:** a caller-reachable TA command with missing bounds/identity
  check or a key-derivation interface that can be invoked/leaked within the TA;
  otherwise document the negative and exact validation surface.
- **C output:** explicit key hierarchy: which key unlocks bootloader verified
  boot, where it lives (eFuse/TEE/OTP), and whether any TA-oracle path reaches
  it; a clear yes/no on whether TA code exec implies bootloader unlock.
- **D output:** per-device TA UUID/hash/interface matrix and live accessibility.
- **E output:** per-device verdict on `/dev/mem` policy/config and `dji_blackbox`
  path sanitization.
- **F output:** cited public evidence with confidence and safe reuse boundary.
