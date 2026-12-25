# AMT / keyrepo TA (`e91c9402…`) and `libamt_util.so` analysis (Track B)

[Boot and recovery](README.md) · [TA/oracle work plan](ta-oracle-workplan.md) · [Cross-device TA inventory](ta-inventory-cross-device.md) · [FW Verify TA TOCTOU](fw-verify-ta-toctou-analysis.md) · [Mini 4 Pro TEE chain](mini4pro-tee-and-bootloader.md)

**Status:** Track B static/read-only analysis plus bounded live read-only
`0x41`/`0x43` probes on G3 (`38460`), N3 (`38448`), G2 (`19109`) and O4 Air
Unit (`29696`) on 2026-12-25. No `dji_fw_verify` run, `fw_util_load`, keyrepo
write, `0x40`/`0x42` call, device/service change or hardware probe was
performed for this document. No vendor binaries, keys or serials are
reproduced; only UUIDs, hashes, function/command IDs and offsets are cited.

**Evidence labels:** **STATIC** (decompilation/disassembly/strings of local
artifacts) · **LIVE** (previously recorded owned-hardware observations) ·
**EXTERNAL** (public disclosure) · **HYPOTHESIS** (unproven applicability to
our encrypted target TA) · **NEGATIVE** (checked and not found).

---

## 1. Bottom line

| Question | Finding | Label |
|---|---|---|
| What TA does `libamt_util.so` talk to for keyrepo? | TEEC UUID **`e91c9402-64a0-470f-88e7bf5d3c606b6a`**, `/vendor/ta/e91c…ta` (`teeta` on later N3/G3, `djita` container tag on older builds; `TZTA`, `IM*H` v2 `PRAK`/`TBIE`). Same TA also implements the rest of the AMT/device-security command surface (`0x00..0x73`), not only keyrepo. | **STATIC** |
| What do keyrepo commands do? | `0x40` update pack (verified-image write), `0x41` read pack version, `0x43` get key length, `0x42` read key. Client wrappers are `dji_keyrepo_update_pack @0xd780`, `dji_keyrepo_read_pack_version @0xda20`, `dji_keyrepo_get_key_length @0xdb70`, `dji_keyrepo_read_key @0xdd10`, helper `keyrepo_invoke_load_read_key @0xdf80` (N3 `fw-0500`+ `libamt_util.so`, size 77,344, SHA-256 `d1c587e9…`). | **STATIC** |
| Caller identity / auth checks? | Client opens sessions with `TEEC_LOGIN_PUBLIC` (`login=0`), no login/identity token. The comparator Pigeon 32-bit TA dispatch checks only `paramTypes` per command; no caller-identity/authentication check was found in the keyrepo path. For the encrypted N3/G3/G2 AP AArch64 TA, auth absence is **not** statically proven (TA opaque), but live N3 root probes reached `0x41`/`0x43` without auth or crash. | **STATIC** + **LIVE**; target TA auth **HYPOTHESIS** |
| Keyrepo pack storage | TA-managed **TEE_UNRD / RPMB-backed** secure-storage store under tag `key_repo`; entries are keyed `%s-V%02d` (`<name>-V<version>`). No filesystem keyrepo image was found on N3/G3/G2/O4 (`/data/tee` empty), but **G2 live `0x41` returns pack version `1`** (stock `amt_util_factory keyrepo read_version`: `read key pack_version: 1`), whereas N3/G3/O4 live `0x41` returned `0xffffffff` origin 4 (no image; O4 factory `read_version` RC 255). | **STATIC** + **LIVE** (`G2` pack v1; `N3/G3/O4` absent) |
| Memory-safety / bounds surfaces? | Client has trust/bounds weaknesses: it copies TA-updated memref sizes into caller buffers without validating the 24-byte struct cap or data cap consistency; `update_pack` copies caller-supplied size with sign-extension and no max. Comparator Pigeon 32-bit TA has unchecked packet/name lengths and OOB-read conditions in the `0x40` parser (behind image verification), and no output-size checks in `0x42`. These are in the **older Pigeon 32-bit** TA, not proven for our encrypted N3/G3 AArch64 TA. | **STATIC** comparator; target applicability **HYPOTHESIS** |
| CVE-2026-133719 equivalent? | Our builds expose the same AMT command numbers as the public Mavic 3 `e91c` analysis, including SSD `0x26..0x2f`, and a local prior static note on a different Mavic 3 AArch64 TA describes an unchecked SSD index OOB family. Our G2 Pigeon 32-bit TA also contains `ssd_*` handlers. Our target N3/G3/G2 AP TA binaries are encrypted/opaque, so this is a **hypothesis / comparison**, not a claim of portability. | **EXTERNAL** + **HYPOTHESIS** |
| Reachable from root ADB? | **Yes for session + read-only `0x41`/`0x43`:** all three bench units have `/dev/tee0` (0600 root), `/dev/teepriv0` and the two TAs. G3 `38460` live 2026-12-25: `0x41` returned `TEEC_InvokeCommand failed with code 0xffffffff origin 0x4` / rc `-1`, `out` unchanged, consistent with no keyrepo image; `tee-supplicant` PID 601 and UI stayed alive. N3 `38448` live 2026-12-25 (`01.00.1300`, slot 2, Enforcing): `0x41` and `0x43("odji_probe", 0)` both returned `0xffffffff` origin 4 / rc `-1` / unchanged output; `tee-supplicant` PID 893 and UI stayed alive, `boot_id`/slot unchanged, no OP-TEE panic. G2 `19109` live 2026-12-25 (`01.12.0000`, slot 2): **`0x41` returned rc `0` / pack version `1`** (same as stock `amt_util_factory keyrepo read_version`), and `0x43` for `odji_probe`, `e3t_zv900`, `pigeon_zv900`, `e3t`, `zv900`, `ZV900`, `G2`, `product`, `key_repo` (selectors 0/1) returned `0xffffffff` origin 4 / rc `-1` / unchanged output; no key length or key material returned; `boot_id` unchanged. O4 Air Unit `29696` live 2026-12-25 (USB-only Charger mode): `amt_util_factory keyrepo read_version` -> `0xffffffff` origin 4, `read pack_version failed`, RC 255; helper `0x41` and `0x43("odji_probe", 0)` both returned `0xffffffff` origin 4 / rc `-1` / unchanged output; no key material; `boot_id` unchanged. Malformed calls, `0x40`/`0x42`, and `update_key` were not tested and remain forbidden without a new owner gate. | **LIVE** (G2 `0x41` v1 + `0x43`; N3 `0x41`/`0x43`; G3 `0x41`; O4 `0x41`/`0x43`) + **STATIC** |
| Derived-key interfaces present? | `libamt_util.so` exports `amt_get_derive_log_key` (cmd `0x0d`), `amt_get_derive_adsb_key` (cmd `0x10`) and `dji_export_secondary_key` (cmd `0x0b`). No symbol/string `keymgr` or `derive_key` is exported to normal world; `dji_sys::derive_key_by_uuid` is a normal-world wrapper around `amt_get_derive_adsb_key`. This is **not** the public CVE's internal TA `derive_key` ROP primitive. | **STATIC** |

---

## 2. UUID byte-order note

`libamt_util.so` `.rodata` at file offset `0x2580` carries the raw 16-byte
TEEC UUID bytes:

```text
02 94 1c e9  a0 64  0f 47  88 e7 bf 5d 3c 60 6b 6a
```

Because `TEEC_UUID` stores `timeLow`/`timeMid`/`timeHi` little-endian, this
formats to the canonical UUID **`e91c9402-64a0-470f-88e7bf5d3c606b6a`** and
matches `/vendor/ta/e91c9402-64a0-470f-88e7bf5d3c606b6a.ta`.

There is **no separate `02941ce9…` TA**: the string
`02941ce9-a064-0f47-88e7-bf5d3c606b18` in some earlier notes is a
byte-swapped/misformatted rendering of the same 16 bytes (with a node-byte
transcription error). All `libamt_util.so` functions — keyrepo, UNRD,
anti-rollback/upgrade UNRD, AMT security and SSD — use this same TA UUID
(`STATIC`).

---

## 3. TA versions and client-library variants in scope

TA container facts (**STATIC**; details in
[`ta-inventory-cross-device.md`](ta-inventory-cross-device.md)):

- N3 `0112..0400`: `e91c…ta` `djita`, 288,544 B; encrypted payload tail
  (after the `0xE0` header + `0x180` signature) hash group `4feb46c8…`.
- N3 `0500..1000` and G3 `0900..1400` in the local public artifact set:
  `e91c…ta` `teeta`, 284,384 B; payload tail hash group `4baff1ef…`
  **identical** across those later builds (only header/signature differs).
  Earlier G3 `0029..0300` are 276,192/284,448 B (`djita`) with distinct payload
  groups.
- G2 AP `01.09..01.15` (and live G2 `01.12`): `e91c…ta` `djita`, 263,296 B,
  SHA-256 `aaf3b6dd…`, encrypted/opaque.
- G2 Pigeon rootfs `e91c…ta`: 175,328 B, `djita`, SHA-256 `9791c4af…`; this
  one is *unusually* decryptable with public `TBIE-2020-02` (`plain_cksum`
  `0x3089e709`) and yields a **32-bit ARM** ELF (`853cb442db519709ceb6…`,
  174,516 B). It is an older/different Pigeon TA, **not** the G2 AP/N3/G3
  AArch64 TA; its symbols/offsets are used below only as a **comparative
  implementation sample**.

Client `libamt_util.so` families (**STATIC**):

| Device/tree | Size | SHA-256 | Keyrepo function offsets |
|---|---:|---|---|
| N3 `0112..0400` | 75,984 | `a0cc10cc…` | shifted from later N3; same protocol |
| N3 `0500..1300` | 77,344 | `d1c587e9…` | `update_pack 0xd780`, `fill_char 0xd980`, `read_version 0xda20`, `get_key_length 0xdb70`, `read_key 0xdd10`, `invoke_read_key 0xdf80` |
| G3 `0029..0200` | 68,824 | `dc9e209f…` | same protocol (function layout differs) |
| G3 `0300` / `0900..1600` | 134,360 | `ca41c58d…` / `034268d6…` | `update_pack 0x9d34`, `fill_char 0x9f30`, `read_version 0x9fcc`, `get_key_length 0xa10c`, `read_key 0xa2a8` |
| G2 AP `01.09..01.15` | 68,712 | `b6e9057a…` | `update_pack 0x8530`, `read_version 0x87c8`, `get_key_length 0x8908`, `read_key 0x8aa4` |
| G2 Pigeon rootfs | 46,944 | `b866fd18…` | 32-bit client; same command IDs |

No O4 Air Unit or SDR2 `libamt_util.so`/`e91c…ta` artifact exists in the
scanned local corpus; those remain Track D gaps (`NEGATIVE` for this pass).

---

## 4. `libamt_util.so` keyrepo client protocol (`0x40..0x43`)

N3 `fw-1000`/`zv300-0900` and G3 `fw-1400` decompilation/disassembly agree
(**STATIC**). Parameter types shown are the raw `TEEC_Operation.paramTypes`
passed by the client; OP-TEE converts partial memrefs to TA-side temp memrefs.

| Cmd | Client function | `paramTypes` | Parameters / shared buffers | Behaviour |
|---|---|---|---|---|
| `0x40` | `dji_keyrepo_update_pack(data, size, name)` `0xd780` | `0xdd` (p0 partial input, p1 partial input) | p0 registered data shm, size `(int)size`; p1 registered 32-byte name shm | **Write path.** Allocates data shm with `sxtw size` (`0xd834`), `memcpy`s caller data into it (`0xd878`), validates/name-allocs via `keyrepo_shm_fill_char`, invokes TA `0x40`; no output. |
| `0x41` | `dji_keyrepo_read_pack_version(u32 *out)` `0xda20` | `0x2` (p0 value output) | p0 `value.a` = version | **Read-only status.** Writes returned `u32` to `*out` on rc 0. No input buffer. |
| `0x43` | `dji_keyrepo_get_key_length(name, selector, u32 *out)` `0xdb70` | `0x21d` (p0 partial input, p1 value input, p2 value output) | p0 32-byte name shm; p1 `value.a` = version/selector; p2 `value.a` = length | **Read-only lookup.** Name shm must be NUL-terminated `<32` bytes; returns key data length in `*out`. |
| `0x42` | `dji_keyrepo_read_key(name, selector, out_struct, out_data, *inout_len)` `0xdd10`; helper `keyrepo_invoke_load_read_key` `0xdf80` | `0xee1d` (p0 partial input, p1 value input, p2 partial output, p3 partial output) | p0 32-byte name; p1 selector/value; p2 24-byte struct shm; p3 key-data shm sized from `0x43` | **Read key.** Client first calls `0x43`; rejects if caller `*inout_len < keylen`; allocates `0x18` struct shm + keylen data shm; invokes `0x42`; copies struct + data back and returns `*inout_len = *(u32*)(struct+0x14)`. |

### 4.1 Client-side bounds / hardening observations (**STATIC**)

1. **`dji_keyrepo_update_pack` size handling (`0xd780..0xd8a8`)**
   - `param_2` is a signed `int`; disassembly at `0xd834` uses `sxtw x9, w22`
     before `TEEC_AllocateSharedMemory`, and `memcpy(..., (size_t)param_2)`
     at `0xd878`. A negative length becomes a huge `size_t` (allocation likely
     fails); a too-large length over-reads the caller buffer before the TA
     sees it. The client does not null-check `data`/`name`, does not cap size,
     and does not verify `name` is unchanged between `strlen` and `strncpy`.
   - `keyrepo_shm_fill_char` (`0xd980`) checks `strlen(name) < 0x20` and then
     `strncpy(dst, name, 0x20)` into a 32-byte shared buffer. Normal input of
     0..31 chars is NUL-terminated; if a caller mutates the string between the
     check and copy (or passes a non-NUL buffer with timing), destination may
     have no NUL terminator and the TA-side `strlen`/`strcmp` can read past the
     32-byte shared buffer.

2. **`dji_keyrepo_read_key` trusts TA-updated memref sizes (`0xdd10..0xdf6c`)**
   - `keyrepo_invoke_load_read_key` writes the TA-returned `param2.size` and
     `param3.size` back into the shared-memory descriptors (`0xe024..0xe030`).
   - On return, `dji_keyrepo_read_key` copies the struct with
     `memcpy(param_3, shm_buffer, shm_size)` (`0xdecc`, `ldp x1,x2,[sp,#8]`),
     where `shm_size` is now TA-controlled. There is **no check that it is
     ≤ 24 bytes** and no size argument for `param_3` in the API. A TA returning
     a larger `param2.size` would overflow the caller's 24-byte struct.
   - The subsequent guard `if (*inout_len < *(u32*)(param_3+0x14))` (`0xded8`)
     runs **after** the struct copy. The data copy (`0xdefc`) uses the
     TA-updated key-data shm size; only the struct's `+0x14` field is compared
     to the original caller size. If the TA returns a `param3.size` larger than
     both `get_key_length` and the checked `struct+0x14` value, `param_4` can
     be overrun. This requires a malformed/compromised TA/keyrepo response; it
     is not a normal-world-only overflow, but it is a missing client bound and
     a useful chain element if the TA memory bug below is ever validated.
   - The API returns `0xffffffff` (not a TEEC error) for local "buffer too
     small" failures (`0xdd98..0xddb0`); callers must treat nonzero as failure.
   - `param_3` is expected to be at least 24 bytes, but no size is passed or
     checked; `param_5` starts as the data-buffer capacity only.

3. **No buffer-size validation in `0x41`/`0x43` value slots**
   - `0x41`/`0x43` output `u32` values; `0x43` names 28..31 chars pass the
     client (`<32`) but the Pigeon TA parser enforces `<28` (see §5), so those
     requests are rejected TA-side. Client does not pre-check name length vs
     TA's 27-char bound or selector range (`0..99`).

4. **No session authentication**
   - Every wrapper calls `TEEC_InitializeContext(0, …)` and
     `TEEC_OpenSession(..., login=0, cancel=0, op=NULL, …)` (e.g. `0xda94`,
     `0xdbf0`, `0xddb4` in N3; same pattern in G3/G2 client). `TEEC_LOGIN_PUBLIC`
     is the no-identity login; no caller UUID/PID/identity token is supplied.

---

## 5. Comparator TA-side keyrepo implementation (G2 Pigeon 32-bit ELF)

> **Scope warning:** this is the public-key-decryptable 175,328 B Pigeon
> rootfs TA (`853cb442…`, 32-bit ARM), not the encrypted AArch64 `teeta` used
> by N3/G3/G2 AP. It demonstrates the keyrepo design and parser semantics; do
> not assume identical code, checks or vulnerabilities in our target TA.

### 5.1 Command dispatch and wrappers (**STATIC**)

- Entry point/dispatch at ELF `0x51b0`: `r1` = command ID, `r10` = paramTypes,
  `r11` = params pointer; `cmp r1,#0x49`, `tbh` table at `0x51d2`.
  Cases: `0x40→0x7542`, `0x41→0x754c`, `0x42→0x7556`, `0x43→0x7560`.
  The `paramTypes` constants below are TA-side values after OP-TEE's
  partial→temp memref conversion (`0xdd→0x55`, `0xee1d→0x6615`,
  `0x21d→0x215`).
- `0x40` wrapper `0x4e48` requires paramTypes `0x55` (two memref inputs after
  conversion), mallocs/memcpys `param0` using `param0.size`, calls verify helper
  `0x14644` (passes `"key_repo"` and magic `0x5359454b` `"KEYS"`; on error
  logs `"Fail to keyrepo image verify, res 0x%x"` at string VA `0x1da0f` and
  aborts), then calls core `0x107d4(image, size, name_string)`.
  `param1.size` is **not** checked before core does `strlen`/`strcmp` on
  `param1.buffer`.
- `0x41` wrapper `0x4f40` requires paramTypes `0x2`; calls core `0xffe0` and
  writes a `u32` version into `params[0].value.a`. No input buffer.
- `0x43` wrapper `0x4fb4` requires paramTypes `0x215`; calls core `0x103cc`
  with `name` and version selector and writes `u32` length to param2.
- `0x42` wrapper `0x5034` requires paramTypes `0x6615`; calls `0x103cc` to get
  length, `malloc(length)`, then core `0x10548` to decrypt/read into that
  heap buffer. It tests bit 2 of returned header byte `+2` (`ldrb r3,[sp,#0x16];
  lsls r0,r3,#0x1d; bmi`, `0x5112..0x5118`; string `0x1dafa`
  `"key attr is not export_allowed:%d"`). On success it copies 24 bytes from
  header and `length` bytes from heap into the caller's `param2`/`param3`
  buffers and writes back `param2.size=0x18`, `param3.size=length`
  (`0x5142..0x5154`). **It never checks caller-supplied `param2.size` or
  `param3.size` before writing.**

### 5.2 Name / version parsers and record lookup (**STATIC**)

Core get-length/lookup `0x103cc` (`keyrepo_get_value`/latest path):

1. Opens TEE_UNRD handle and retrieves binary under tag `"key_repo"`.
2. Checks `strlen(name) <= 0x1b` (27 chars); otherwise logs
   `"name length %d out of size"` (`0x1043c..0x10458`).
3. If selector is `0xffffffff`, calls helper `0x10234` to find the latest
   version by scanning the `key_repo` tag list for `%s-V%02d`; otherwise uses
   the supplied selector. Checks version `<= 0x63` (99)
   (`0x1048a..0x104ac`).
4. Formats the tag with `snprintf(buf, 0x20, "%s-V%02d", name, version)`
   (`0x104ae..0x104ba`; format string `0x200bf`); `TEE_UNRD_Get_Binary` returns
   stored record length.
5. Returns `stored_length - 0x18` as key length (`0x104ea..0x104ee`:
   `subs r3, #0x18`). **No underflow check** for a stored record shorter than
   24 bytes.

Core read-key `0x10548` repeats the name `<= 0x1b` and version `<= 0x63`
checks, formats `%s-V%02d`, fetches the UNRD record, allocates the record
length, decrypts using helper `0xfe64` (derives a TEE key from the string
`"ROOT KEY"` at `0xffb4` and runs `TEE_Cipher*`), checks CRC at record `+0x10`
(`0x10728..0x10736`; error string `"keyrepo read key crc error"`), writes
length from record `+0x14`, copies 24-byte header and `length` bytes of key
data. Output size is not validated against caller memref sizes (see §5.1).

### 5.3 Keyrepo update-pack parser (`0x107d4`) and bounds observations (**STATIC**)

Header/record checks in the core after wrapper image verification:

- `image+0x10`: product/device name string, `strlen <= 0x1f`, compared with
  the command-supplied product name (`0x10860..0x1089a`; error
  `"device name mismatch, pakage is %s, device is %s"`).
- `image+0x0c`: little-endian `u32` anti-rollback version compared against
  TEE_UNRD anti value (`0x10914..0x1094a`; rejects if current > package).
- `image+0x32`: `u16` must be `0` (`0x10964..0x10970`; otherwise
  `"keyrepo is not full update mode"`).
- `image+0x30`: `u16` key count. Entries begin at offset `0x34`; each entry
  header is `0x34` bytes (name at `+0`, name `strlen <= 0x1b`, version byte at
  `+0x20 <= 0x63`, data length `u16` at `+0x32`), followed by key-data bytes.
  For each entry: allocate `0x18 + data_len`, transform key data with
  `0xfe64`, format `%s-V%02d`, store via TEE_UNRD (`0x1442c`), flush, then
  verify each stored key (`"check each key after flush failed"` strings).

Static bounds weaknesses in this Pigeon parser (comparator only):

- `param0.size` is not checked before core reads the fixed header fields at
  `image+0x0c..0x33`; if the client passes a short memref, the TA heap copy is
  over-read.
- `param1.size` is not checked before `strlen`/`strcmp` on `param1.buffer`.
- Entry loop checks only `entry_offset < image_len` before copying `0x34`
  bytes (`0x10bf2..0x10c12` in first pass; `0x10fe8..0x11010` in second pass).
  It does **not** require `entry_offset + 0x34 <= image_len`; an image length
  just past an entry offset causes an out-of-bounds read from the heap copy.
- Data range is not checked against `image_len` before `0xfe64` reads
  `data_len` bytes from `image + entry_offset + 0x34`; `data_len` is a
  caller-controlled `u16` (up to 65,535).
- These paths are behind `0x40` image verification (`0x14644`), are a write
  command, and are **not** to be tested; they are static candidates to compare
  if the target AArch64 TA is ever recovered.

### 5.4 Keyrepo storage model and baseline (**STATIC** + **LIVE**)

- Pigeon TA strings and code show `TEE_UNRD_Open/Alloc_Handle/Get_Binary/
  Set_Binary/Flush/Delete` (plus internal `keyrepo_set_value`) with tag
  **`key_repo`**; key entries use
  tag format **`%s-V%02d`**. The stored record is `0x18` bytes header + key
  data; header carries length at `+0x14`, CRC at `+0x10`, attributes including
  `export_allowed` (bit 2 of header byte `+2`).
- The update image is an externally supplied signed/verified keyrepo pack, not
  a normal filesystem file; `keyrepo_upgrade.sh` passes its path plus
  `ro.build.product` to `/system/bin/amt_util_factory keyrepo update_key`.
- **No keyrepo image/pack exists in any inspected N3/G3/G2 rootfs, backup
  partition, raw UNRD store, OTA archive or local artifact**; `dji_sec` logs
  `[SYS common] there is no keyrepo image` and N3 live `0x41` returned
  `0xffffffff` origin 4 (`LIVE`, existing N3 probe; `NEGATIVE` for filesystem
  search).
- Pigeon TA `read_version`/`get_length` return error when the UNRD tag is
  absent; there is no normal-world fallback key file.

---

## 6. Caller map in DJI binaries, configs and scripts

### 6.1 Direct keyrepo callers (**STATIC**)

| Consumer | Keyrepo APIs imported/called | Details |
|---|---|---|
| `dji_sec` (N3/G3/G2 AP) | `dji_keyrepo_read_pack_version` only | `sys_common_dev_ver_get_handler` (N3 `dji_sec` decomp ~`0x109510`) calls `dji_keyrepo_read_pack_version(&ver)`; on error logs `[SYS common] there is no keyrepo image`; on success logs `current keyrepo version is %02d.%02d.%04d`. No `read_key`/`update_pack`. Also imports `amt_get_uuid` and `dji_upgrade_get_unrd`. |
| `amt_util_factory` (G2 AP only) | `dji_keyrepo_read_pack_version`, `dji_keyrepo_update_pack` | Present in G2 AP `01.01..01.15` trees (and live `01.12`); **absent** in extracted N3/G3 rootfs (and absent in Pigeon rootfs). Strings/CLI: `keyrepo update_key img_path product_name` and `keyrepo read_version`; main reads the image file (`fopen/fseek/ftell/malloc/fread`) then calls `update_pack`; `keyrepo_test @0x100c64` in the G2 AP binary. No `read_key` import. |
| `keyrepo_upgrade.sh` (N3/G3/G2 AP; all builds) | invokes `amt_util_factory` | `/system/bin/amt_util_factory keyrepo update_key <image> $(getprop ro.build.product)`. Product values: N3 `e3t_zv300`, G3 `e3t_zv902`, G2 AP `e3t_zv900`, Pigeon rootfs `pigeon_zv900`. **Write path; never run.** |

No other binary in the N3/G3/G2 trees imports `dji_keyrepo_read_key`,
`dji_keyrepo_get_key_length` or `dji_keyrepo_update_pack` (`STATIC` symbol/string
sweep; `NEGATIVE`).

### 6.2 Other `libamt_util.so` / AMT TA consumers (**STATIC**)

| Consumer | AMT TA APIs / commands | Notes |
|---|---|---|
| `dji_update_engine`, `libupgrade_upgrade.so` | `dji_upgrade_get_unrd` (`0x23`), `dji_get_unrd`/`dji_set_unrd` (`0x08`/`0x07`) | Anti-rollback/upgrade UNRD reads (same TA UUID, not keyrepo). `dji_update_engine` only `dlopen`s `libamt_util.so` for `dji_upgrade_get_unrd`. |
| `dji_amt` | `amt_get_nonce` (`0x05`), `dji_get_unrd` (`0x08`), `dji_set_unrd` (`0x07`), `dji_upgrade_get_unrd` (`0x23`) | Service triggered by `dji.amt_service` property (`dji_amt.rc`, disabled by default). No keyrepo. |
| `amt_test_cmd` | `dji_upgrade_get_unrd`/`set_unrd`, `amt_efuse_bit_rw` (`0x6f`) | CLI `amt_test_cmd rpmb_rw <iter_num>`; **RPMB/efuse write-capable; do not run.** No keyrepo. |
| `libdji_secure.so` | SSD `0x26..0x2f` (`dji_ssd_verify`, `get_challenge`, `bind`, `unbind`, `get_status`, `get_info`, external variants), secure-debug `0x20..0x22` etc. | Same TA; no keyrepo imports. This is the normal-world broker for the SSD commands that match the public Mavic 3 CVE comparison family. |
| `liblog_util.so`, `dji_ftpd` | `amt_get_derive_log_key` (`0x0d`), `amt_get_randombuffer` (`0x0c`), `dji_get_unrd` | Log key derivation / random buffer; no keyrepo. |
| `dji_sys` | `amt_get_derive_adsb_key` (`0x10`) via wrapper `derive_key_by_uuid`; `dji_get_unrd`/`dji_set_unrd` | `derive_key_by_uuid` calls `amt_get_derive_adsb_key(param2, 8, out, 0x10)` — 8-byte UUID input, 16-byte derived key output. Note: `libamt_util` also exports `dji_export_secondary_key` (`0x0b`, 16-byte output) but no stock binary imports it (`NEGATIVE`). |
| `amt_data_trans.sh`, `/etc/init/dji_amt.rc` | none | `amt_data_trans.sh` is a generic AMT text-format encoder, not keyrepo/TA; `dji_amt.rc` only starts/stops `dji_amt` on a property. No keyrepo config or init trigger. |

---

## 7. Root ADB reachability and read-only safety status

- **G2 live state (`LIVE` 2026-12-25):** root ADB active as `uid=0`
  `u:r:su:s0` (build `19109`/`10.00.81.84`, slot 2, `boot_id`
  `ee45ae06…`); `/dev/tee0` `0600 root:root` (248:0), `/dev/teepriv0`
  (248:16), `/dev/tzasc` (10:53), `/dev/ion` (10:62), `/dev/fmem` (241:1) and
  `/dev/mem` (1:1) present; `/sys/class/tee/tee0`/`teepriv0` present; both
  `09db…ta` and `e91c…ta` in `/vendor/ta` (live `e91c…ta` 263,296 B, SHA-256
  `aaf3b6dd…`, matches static `01.12`). TA sessions opened successfully.
  `/system/bin/amt_util_factory` (`c668aad3…`) `keyrepo read_version` printed
  `read key pack_version: 1` (rc 0), and the minimal `0x41` helper also
  returned rc `0`/version `1`. Read-only `0x43` lookups for benign candidate
  names (`odji_probe`, `e3t_zv900`, `pigeon_zv900`, `e3t`, `zv900`, `ZV900`,
  `G2`, `product`, `key_repo`; selector 0/1) all returned `0xffffffff` origin
  4 / rc `-1` with output unchanged; no `0x42`/`0x40` was called. `boot_id`
  stayed unchanged and `amt_util_factory`/helper scratch files were removed.
  So the G2 has a **factory-provisioned TEE_UNRD/RPMB keyrepo pack version 1**
  even though `/data/tee` is empty; N3/G3/O4 have no keyrepo image.
- **O4 Air Unit live state (`LIVE` 2026-12-25):** USB-only Charger mode
  (`e3t_za530`, build `29696`), session root ADB enabled via `19/31` dst
  `0x1D`/src `0x0A` (script removed afterwards). `/data/tee` empty; four
  `/vendor/ta` files (`09db…`, `e91c…`, `789463d1…`, `ad09a153…`);
  `amt_util_factory keyrepo read_version` and helper `0x41`/`0x43` all
  returned `0xffffffff` origin 4, so no keyrepo image. No key material read;
  `boot_id` unchanged. Re-test after external power (`androidboot.mode=normal`,
  second boot) reproduced the same `0xffffffff` origin 4 / RC 255 result.
- **N3 prior live baseline (`LIVE`):** `tbie_keyprobe.so` linked against
  `libamt_util.so` called `dji_keyrepo_read_pack_version` (cmd `0x41`) and
  `dji_keyrepo_get_key_length` (cmd `0x43`) for a few benign candidate names
  from root; both returned `0xffffffff` origin 4 for all tested names with no
  OP-TEE panic/reset or device loss. No key material was returned/read.
- **Other commands:** client reachability is proven for `0x41`/`0x43` only.
  `0x40` (write/verify path), `0x42` (key read) and malformed/oversized
  requests were **not** executed and remain forbidden without a new explicit
  owner gate (workplan §3). `fw_util_load` panic history is unrelated to this
  TA but remains a hard prohibition.

---

## 8. Comparison with CVE-2026-133719 (hypothesis only)

**Public disclosure (`EXTERNAL`, from
[`mini4pro-tee-and-bootloader.md`](mini4pro-tee-and-bootloader.md) and the
linked CYD advisory):** on Mini 4 Pro `01.00.0600..1100`, the AMT TA
`e91c9402-64a0-470f-88e7bf5d3c606b6a` has an unchecked caller-supplied array
index giving in-TA read/write primitives plus a stack buffer overflow; sessions
open without authentication and no caller-identity check is performed; talk
describes leaking the TA stack canary and ROP-calling an internal `derive_key`
to derive ~26 keys. Scope is confined to the AMT TA; it does not demonstrate
TEE OS-core compromise, HUK disclosure or signing-key recovery. This is
CVSS 8.4.

**What matches in our artifacts (`STATIC` hypothesis inputs):**

- Same canonical TA UUID and same ABI family: `libamt_util.so` implements ~90
  commands on the `e91c…` TA, not just keyrepo, including SSD commands
  `0x26 get_challenge`, `0x27 verify`, `0x28 bind`, `0x29 unbind`,
  `0x2a get_status`, `0x2d verify_external`, `0x2e bind_external`,
  `0x2f get_info`; each is exported by the client library in N3/G3/G2.
- A **prior local static note** (not re-run here) on a *different* Mavic 3
  AArch64 `e91c` TA describes an unchecked 16-bit SSD slot index family in
  commands `0x26`/`0x27` (`ssd_info_ptr_array` / `ssd_nonce_array`), an
  unauthenticated OOB write path, and re-fetched index fields; that is an
  AArch64 TA with different addresses and is not our build.
- The G2 Pigeon 32-bit TA we can actually inspect also contains `ssd_*`
  strings/handlers and the same command numbers (dispatch table `0x51d2`
  targets for `0x26`/`0x27` are `0x67ce`/`0x67da` → functions `0x36f4`/`0x3814`);
  this confirms the SSD interface family spans generations, but not that the
  Mavic 3 bug or a stack overflow is present in our builds.
- Our keyrepo client (`libdji_secure` callers, `libamt_util`) has no login/auth
  token and the Pigeon TA dispatch checks only `paramTypes`; no caller-identity
  property check was found in the comparator.

**What cannot be claimed / still missing:**

- N3/G3/G2 AP `e91c…ta` images are encrypted `PRAK`/`TBIE` containers; no
  plaintext ELF is available for our target, and the Pigeon 32-bit TA is a
  different architecture/size/date. We **cannot statically confirm** an
  unchecked-index or stack-overflow primitive in N3/G3/G2 AP `teeta`.
- No `derive_key` symbol/interface is visible in normal-world clients beyond
  `amt_get_derive_log_key` (`0x0d`), `amt_get_derive_adsb_key` (`0x10`) and
  `dji_export_secondary_key` (`0x0b`); the public talk's internal TA
  `derive_key` ROP target is not directly observed in our target TA.
- We found no stack-buffer overflow in the Pigeon keyrepo `0x40..0x43` paths;
  the identified Pigeon issues are unchecked lengths/OOB reads and missing
  output-size checks, and the `0x40` path is preceded by image verification.
  Do not map CVE-2026-133719 onto our builds without TA plaintext or a
  sacrificial-device validation.

---

## 9. Safe bounded next experiments

### Allowed now (read-only/status only; no malformed TA calls/writes)

1. **Offline static differential (no device):** compare the Pigeon 32-bit TA
   keyrepo/SSD functions against the public Mavic 3 writeup at the command
   ID/ABI level; record exact exported command list for each `libamt_util.so`
   build; look for a plaintext `e91c…ta` only from authorized local artifacts
   (do not decrypt vendor TAs with guessed keys). This can be done on the
   already-public Pigeon ELF without touching hardware.
2. **G2 stock keyrepo read-only status:** on the owned G2 bench unit, from root
   ADB, verify target identity and health, then run only
   `/system/bin/amt_util_factory keyrepo read_version` (read-only CLI wrapper
   for `dji_keyrepo_read_pack_version`, cmd `0x41`). Capture exit code,
   stdout/stderr and TEE error (`0xffffffff` origin 4 expected if no pack).
   Do **not** run `keyrepo update_key`, `keyrepo_upgrade.sh`,
   `amt_test_cmd rpmb_rw`, or `dji_amt`.
3. **G2/N3/G3 read-only version probe via stock client:** where
   `amt_util_factory` is absent, a minimal helper that only calls
   `dji_keyrepo_read_pack_version(&ver)` (same 4-byte output as the prior N3
   probe) with a fixed stack output and `TEEC_LOGIN_PUBLIC` is bounded and
   read-only. One process at a time; check device/USB health before and after;
   stop on any OP-TEE panic/reset or non-`0xffffffff` unexpected state. Do not
   call `0x40`/`0x42` or pass malformed names/sizes.
4. **File/config inventory (`ls`/`stat`/`sha256sum` only):** confirm
   `/vendor/ta/e91c…ta` hash, `/system/lib64/libamt_util.so`,
   `/system/bin/amt_util_factory` presence and `getprop ro.build.product`;
   compare with static build hashes. No writes to `/data`, `/cache`,
   `/blackbox`, `/vendor`, or `/dev/block`.
5. **Keyrepo absence check (read-only):** inspect non-secret config/log paths
   for `dji_sec` keyrepo log lines (`there is no keyrepo image` / version) and
   ensure no keyrepo image was introduced by another process; do not create or
   place any keyrepo image.

### Deferred behind a new explicit owner gate (not part of safe next steps)

- Any call to `0x40` (update_pack), `0x42` (read_key), SSD `0x26..0x2f`, or
  any malformed/oversized/fuzzed command.
- Any keyrepo image write/update, RPMB/UNRD write, `amt_test_cmd rpmb_rw`,
  `dji_amt`/efuse path, or `fw_util_load`.
- Exploitation of the Pigeon parser OOB candidates or CVE-2026-133719
  comparison requires a **sacrificial** unit and explicit gate; never on a
  production/bench unit without a recovery plan. Even then, start with a
  read-only/volatile TA harness that does not corrupt RPMB/UNRD or keyrepo.

---

## 10. Open questions

1. Are the N3/G3/G2 AP AArch64 `e91c…ta` keyrepo `0x40..0x43` handlers
   byte-equivalent to the Pigeon 32-bit parser (same name `<=27`, version
   `<=99`, `%s-V%02d`, `key_repo` UNRD, `0x18` header, CRC/export flag), and
   do they share the same unchecked length/OOB-read surfaces?
2. ~~Does G2 AP `amt_util_factory keyrepo read_version` return `0xffffffff`
   like N3, or does a factory-provisioned pack exist on the G2 bench unit?~~
   **Answered live 2026-12-25:** G2 returns pack version `1`; the key names
   inside that pack remain unknown (tested benign candidates returned
   `0xffffffff`; `0x42` not called).
3. Are the SSD command handlers in our target AArch64 `teeta` affected by the
   public Mavic 3 index/OOB family, and does any stack overflow exist in the
   target build? Only TA plaintext or a sacrificial-device diff can settle
   this.
4. Are there any hidden normal-world callers of `dji_keyrepo_read_key` /
   `get_key_length` / `update_pack` in factory-only images or services not in
   the extracted retail rootfs? Current scope finds none.

---

## 11. Evidence / artifact index

- `libamt_util.so`: N3 `fw-1000`/`zv300-0900` (77,344 B, `d1c587e9…`) and
  G3 `fw-1400zv902` (134,360 B, `034268d6…`); earlier N3/G3/G2 variants listed
  in [`ta-inventory-cross-device.md`](ta-inventory-cross-device.md).
- G2 Pigeon 32-bit decrypted TA ELF (`853cb442…`, 174,516 B): carved from the
  Pigeon rootfs `e91c…ta` (175,328 B, public `TBIE-2020-02`, `plain_cksum`
  `0x3089e709`); used only as comparator in §5–§6.
- Existing live baselines: [`../firmware/zv300-post-closeout-deep-dives.md`](../firmware/zv300-post-closeout-deep-dives.md)
  §3 (N3 keyrepo `0xffffffff`/no image); [`ta-inventory-cross-device.md`](ta-inventory-cross-device.md)
  §6 (G2 live root/TEE/TA hashes).
- Workplan constraints: [`ta-oracle-workplan.md`](ta-oracle-workplan.md) §3
  (forbidden `fw_util_load`, malformed TA calls, keyrepo writes, RPMB/OTP
  writes).
