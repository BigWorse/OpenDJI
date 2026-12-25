# FW Verify TA TOCTOU analysis (Track A)

[Boot and recovery](README.md) · [TA/oracle work plan](ta-oracle-workplan.md) · [On-device `dji_fw_verify` oracle](on-device-fw-verify-oracle.md) · [Mini 4 Pro TEE chain](mini4pro-tee-and-bootloader.md) · [Crypto containers](crypto-and-containers.md) · [Cross-device TA inventory](ta-inventory-cross-device.md)

**Status:** Track A static/read-only analysis (2026-12-25). No live TA
commands, `dji_fw_verify` runs, `fw_util_load` calls, device writes, service
changes or hardware probes were performed for this document. No vendor
binaries, keys or serials are reproduced; only UUIDs, hashes, offsets,
function names/addresses and public-source references are cited.

**Question:** does our `dji_fw_verify` / `libfw_util.so` /
`libfw_util_ca.so` → TEE TA `09db16c0-873b-4fed-b87ea5d2b86293a2` path expose a
CVE-2026-133718-style TOCTOU in which a caller-writable firmware header is
verified and then re-read, and can the existing oracle decrypt TA/TBIE images?

---

## 1. Bottom line

| Question | Finding | Label |
|---|---|---|
| Does the client hand the TA a normal-world-writable buffer containing header, signature and payload? | **Yes.** Commands 0/2/4 register an ION shared-memory fd with `TEEC_RegisterSharedMemoryFileDescriptor`; the client maps the same ION buffer `PROT_READ|PROT_WRITE`, `MAP_SHARED`, fills it with file bytes (`read`), invokes the TA, and leaves the mapping writable during the call. The TA reads the raw `IM*H` header/chunk table/signature/payload in place. | **STATIC** (client decompile/disassembly, N3 and G3) |
| Can a normal-world thread/process mutate those fields between signature verification and later use? | **Architecturally yes.** There is no client-side snapshot/copy to secure memory and no immutability gate on the registered shared pages. A second thread in a custom CA (or another normal-world writer with the fd/process) can rewrite any field while the TA runs. Whether the TA *actually* re-reads a given field after verifying the signature is TA-side behaviour. | **STATIC** precondition; TA-side **EXTERNAL/HYPOTHESIS** |
| Does our TA actually double-fetch like CVE-2026-133718 / the public Mavic 3 `09db` TA? | **Not statically proven for our build.** The on-disk TA is encrypted/signed `IM*H` (`PRAK`/`TBIE`, `TZTA`) and no plaintext ELF is available locally. Public taemu analysis of a Mavic 3 `09db` TA documents a cmd 4 `header_size` double-fetch, a cmd 2 name/chunk_count stack overflow, unvalidated cmd 6 name memrefs, and systemic in-place shared-memory parsing. Our container has the same UUID, command range, `IM*H` field layout and build date family, and N3/G3 TA payload ciphertext is byte-identical across all available builds — strongly suggesting the same code family — but the public ELF is 202,352 B versus our chunk payload 202,680 B, so addresses/fields must not be assumed identical. | **EXTERNAL** (public Mavic 3 writeup) + **HYPOTHESIS** (our encrypted build) |
| Does our existing `dji_fw_verify` oracle already expose TA/TBIE decryption? | **No.** The stock CLI only sends an unmodified file through cmd 3 → cmd 4 → cmd 5. Live N3 tests decrypt `PRAK`/`UFIE` application modules (`1403`, `cfg`, `2805` 1100/1300) but reject/zero-fill encrypted `TBIE` targets (`djita.ta`, `teeta.ta`, `ss_dsp0/1`, boot-chain images); explicit key/version flags fail cmd 6 with `0xffff0006`. No race/mutator is present in the stock CLI. | **LIVE** (existing docs) + **STATIC** |
| Safe test for the race? | A bounded scratch-only bench design exists (§8): stock baseline control, then a custom CA that reproduces only cmd 3/4/5 with exact normal param layouts and races only fixed-size non-length crypto fields (`enc_key`/`scram_key`), never `header_size`, `chunk_count`, `name`, cmd 1/2/6, or `fw_util_load`. Requires a new explicit owner gate before execution. | **HYPOTHESIS / TEST PLAN** |

---

## 2. Exact caller flow (N3 static; G2/G3 client parity)

N3 addresses below are from the byte-identical N3 client set present across
`0112`–`1300` (SHA-256 prefixes `136476ac…` `dji_fw_verify`, `17a17ac5…`
`libfw_util.so`, `e034d4bc…` `libfw_util_ca.so`). G3 uses a larger statically
linked `libfw_util_ca.so`/`libfw_util.so` and a different CLI build
(`913b32cd…`), but the same protocol, TA UUID, command sequence and ION
registration (`STATIC`; see [TA inventory](ta-inventory-cross-device.md)).

### 2.1 CLI: `/system/bin/dji_fw_verify`

`main` at `0x1b00` parses:

- `-n/--name` image name; `-c/--chunk` chunk string converted by `str2id`
  (little-endian FourCC); `-o/--output` output path; `-s/--size` ION size in MB;
- `-v/--pubkey` key1 name; `-V/--pubkey_ver` version integer;
- `-d/--symkey` key2 name; `-D/--symkey_ver` version integer.

It calls `dji_fw_verify_file(input, name, chunk_id, out, size_mb, key1,
key1_ver, key2, key2_ver)`. The CLI/library ABI only passes eight arguments to
`dji_fw_verify_file`; the ninth (`-D`) is not consumed. In
`dji_fw_verify_file` (`0x2970`) both versions are taken from `-V` (`w22`), and
the cmd 6 call at `0x2a38`–`0x2a48` passes the same version for both key
slots. This matches the previously documented `-D`/`-V` bug (`STATIC`).

### 2.2 `libfw_util.so`: streaming verify/decrypt path

`dji_fw_verify_file` (`0x2970`, 1,068 B) is the default CLI path:

1. Opens the input file and obtains its length (`fseek`/`ftell`).
2. Chooses ION buffer size = min(page-rounded file size, cap), where cap is
   `0x2000000` (32 MiB) by default, or `-s << 20` when `-s` is supplied.
3. If **both** key-name arguments are NULL, calls `fw_util_verify_init(name,
   out_path)` (cmd 3) at `0x2a90`; if either `-v` or `-d` is present, calls
   `fw_util_verify_init_ext(name, out_path, key1, -V, key2, -V)` (cmd 6) at
   `0x2a48`. No other mode selects cmd 6.
4. Allocates ION via `ion_create_with_heap_mask(size, 0x10, 4)` (`0x2580`):
   `ion_open("/dev/ion")`, `ion_alloc` (heap mask `0x10`, 4-byte alignment),
   `ion_share` to get a shared fd, and `ion_map(..., prot=3, flags=1)` =
   `PROT_READ|PROT_WRITE`, `MAP_SHARED`. The mapped pointer is stored at
   `ion_handle+0x10`, the shared fd at `+8`.
5. Streams the input file: for each chunk it opens the input file, `lseek`s to
   the chunk offset, `read()`s the bytes into the mapped ION buffer, then calls
   `fw_util_verify_update(ion_fd, ion_map, &chunk_len, chunk_id, out_path, 1)`
   (cmd 4). The first chunk starts at offset 0 and therefore contains the
   `IM*H` header, chunk headers, signature and the first payload bytes.
6. On successful cmd 4, `libfw_util_ca` appends the returned bytes from the
   ION buffer to the output file (`fw_output_file_update`, `0x3770`,
   `fopen(..., "ab+")`, `fwrite`, `fflush`, `fsync`).
7. At end-of-file calls `fw_util_verify_final()` (cmd 5) at `0x38c0`. On
   failure paths it calls cmd 5, releases ION, and `unlink()`s the output path.

Other exported paths (not used by stock CLI default):

- `dji_fw_verify` (`0x2890`): single-shot cmd 0 over a memory buffer.
- `dji_fw_verify_load2mem_with_heap_mask` (`0x2da0`): accepts only `IM*H`
  `size > 0xbf` and `chunk_num` (`header+0x9c`) `< 2`, copies the chunk table
  (`header+0xc0`, `chunk_num << 5`) into a 512-byte stack array, calls
  `fw_util_verify_load2ion` (cmd 2) with name=`header+0x40` and
  chunk_id=first chunk id; client-side rejects multi-chunk containers with
  `0xff000013` (`STATIC`).
- `dji_fw_load` (`0x2f10`) / `dji_fw_load_file` (`0x2fd0`): cmd 1
  `fw_util_load`; this is the path that previously caused OP-TEE panic/reset
  on `ss_dsp0.fw` and is **forbidden** (`LIVE`, existing docs).

### 2.3 `libfw_util_ca.so`: TEEC client details

Every command opens a fresh TEEC context and session and closes them after the
invoke; the TA UUID is passed to `TEEC_OpenSession` with `login=0` and no
shared client data (`STATIC`). Streaming state lives in TA-global memory across
sessions (consistent with the known one-stream-at-a-time rule).

Shared-memory construction per command:

- **ION data buffer** (cmd 0/1/2/4): `TEEC_RegisterSharedMemoryFileDescriptor`
  on the ION shared fd. The client sets `TEEC_SharedMemory.flags = 3`
  (`TEEC_MEM_INPUT|OUTPUT`) for cmd 0/2/4 and `flags = 1` (input only) for
  cmd 1. If the kernel/library page-aligns `shm.size`, the client resets the
  descriptor size to the exact requested chunk length (`local_138`) before
  invoking the command.
- **Name buffers** (cmd 0/1/2/3/6): `TEEC_AllocateSharedMemory` with
  `flags = 1` and size `0x20` (32 bytes), filled with `strncpy(dest, name,
  32)`. No ION is used for names.
- **Arguments**: operation `paramTypes` are client-side `libteec` constants
  (whole/partial memrefs `0x0f`/`0x0d` are normalized by `libteec` to GP
  `MEMREF_*` types `7`/`5` seen by the TA; the public Mavic 3 writeup lists TA
  expected values `0x1157`, `0x1155`, `0x1157`, `0x5`, `0x17`, `0x0`,
  `0x1555` for cmd 0–6, matching our layouts after normalization).

### 2.4 Exact `TEEC_Operation` layout (arm64, 0x68 bytes)

Observed in the N3 disassembly (`fw_util_verify` `0x2570`, `fw_util_verify_update`
`0x34f0`, etc.) and matching libteec's arm64 ABI:

| Offset | Field | Meaning |
|---:|---|---|
| `+0x00` | `u32 started` | zero for normal invoke |
| `+0x04` | `u32 paramTypes` | four 4-bit nibbles, p0 least significant |
| `+0x08 + i*0x18` | param[i] union (24 B) | memref: `parent/buffer` at +0, `size` at +8, `offset` at +16; value: `a` at +0, `b` at +4 |

For registered memrefs the `parent` points to the local `TEEC_SharedMemory`
struct (`buffer`/`size`/`flags`); for the name buffers it points to the
allocated shared-memory struct. The TA can return a new length by updating
param0's `size` field, which libteec writes back to the operation struct; the
client reads it after invoke (`fw_util_verify` at `0x27d0`,
`fw_util_verify_update` at `0x3714`, `fw_util_verify_load2ion` at `0x2f3c`).

---

## 3. Command 0–6 request/response map

Client-side `paramTypes` values are those written to `TEEC_Operation` by
`libfw_util_ca.so`; the TA-side GP values are the normalized public values from
the Mavic 3 writeup (`EXTERNAL`). There is no separate response struct: the
response is the TEEC return code/origin plus, for cmd 0/2/4, the modified
param0 buffer and updated param0 `size`.

| Cmd | Client function (N3 addr) | Client `paramTypes` | TA GP expectation (public) | Request fields | Response / effect |
|---:|---|---:|---:|---|---|
| **0** `fw_util_verify` | `fw_util_verify` `0x2570` | `0x11df` | `0x1157` | p0: registered memref INOUT ION fd, size=len; p1: memref IN 32 B image name; p2: VALUE `{a=chunk_id, b=0}`; p3: VALUE `{a=(out_path!=NULL), b=0}` | TA verifies/decrypts p0 buffer in place; updated length in p0.size; if p3.a=1 client writes buffer to `out_path` (`fw_output_file` `0x28b0`). Stateless; not used by CLI default. |
| **1** `fw_util_load` | `fw_util_load` `0x2a00` | `0x11dd` | `0x1155` | p0: registered memref **IN** ION fd, size=len; p1: memref IN 32 B image name; p2: VALUE `{a=chunk_id, b=0}`; p3: VALUE `{a=base/address, b=0}` | TA load/decrypt path. **Forbidden:** previous cmd 1 on `ss_dsp0.fw` caused OP-TEE panic/reset. Stateless per public writeup. |
| **2** `fw_util_verify_load2ion` | `fw_util_verify_load2ion` `0x2d20` | `0x11df` | `0x1157` | p0: registered memref INOUT ION fd, size=len; p1: memref IN 32 B image name; p2: VALUE `{a=chunk_id, b=0}`; p3: VALUE `{a=1, b=0}` | TA writes plaintext/result into p0 buffer; updated length in p0.size returned to `*param_2`; client copies out. Stateless; called by `dji_fw_verify_load2mem` (single-chunk `<2` only). |
| **3** `fw_util_verify_init` | `fw_util_verify_init` `0x2fc0` | `0x000d` | `0x0005` | p0: memref IN 32 B image name (`TEEC_AllocateSharedMemory`) | Initializes TA verify/decrypt context; rc only. Client also creates/truncates `out_path` locally via `fopen("wb")` before invoke. |
| **4** `fw_util_verify_update` | `fw_util_verify_update` `0x34f0` | `0x001f` | `0x0017` | p0: registered memref INOUT ION fd, size=chunk_len; p1: VALUE `{a=chunk_id, b=1}` (`b=0` when client `mode==2`) | **Main TOCTOU surface.** TA processes the chunk in place; updated length in p0.size; if client `mode==1` and `out_path` set, appends `length` bytes from p0 buffer to output file (`fw_output_file_update` `0x3770`). Streaming state persists in TA-global context across calls. |
| **5** `fw_util_verify_final` | `fw_util_verify_final` `0x38c0` | `0x0000` | `0x0000` | no parameters | Finalizes/validates stream state; rc only; TA zeroizes context per public writeup. |
| **6** `fw_util_verify_init_ext` | `fw_util_verify_init_ext` `0x3220` | `0x1ddd` | `0x1555` | p0: memref IN 32 B image name; p1: memref IN 32 B pubkey/key1 name; p2: memref IN 32 B symkey/key2 name (`fw_shm_fill_name` `0x2840`); p3: VALUE `{a=pubkey_ver(-V), b=symkey_ver(-V)}` (`-D` ignored) | Initializes context with explicit key names/versions; rc only. Client selects cmd 6 only when `-v` or `-d` is given; live N3/G3 explicit key flags fail with `0xffff0006`. |

**Normal CLI path:** cmd 3 (or cmd 6 only with explicit key flags) → repeated
cmd 4 → cmd 5. The default path never invokes cmd 0, 1 or 2.

---

## 4. Where the header, signature and crypto fields live

The TA image itself and all normal firmware/OTA modules use the same `IM*H` v2
container layout (`STATIC` from container bytes and the public firmware-tools
parser; `EXTERNAL` for format documentation):

| Offset | Size | Field | Relevance to a TOCTOU |
|---:|---:|---|---|
| `0x00` | 4 | magic `"IM*H"` | structural check |
| `0x04` | 4 | `header_version` (`2`) | format switch |
| `0x08` | 4 | `size` / total file size | size validation |
| `0x0c` | 4 | reserved (N3 TA has `0x00009500`, G3 `0x00008200`) | signed header padding/product marker |
| `0x10` | 4 | `header_size` (TA: `0xE0` = 192 B header + 1×32 B chunk header) | **public BUG 1:** size-read + copy-length re-read after signature check; can overflow TA verify context |
| `0x14` | 4 | `signature_size` (TA: `0x180` = 384 B, RSA-3072) | bounds signature location/hash span |
| `0x18` | 4 | `payload_size` (TA: `0x317c0` = 202,688 B) | bounds payload/decrypt length |
| `0x1c` | 4 | `target_size` (`0x31a20` = 203,296 B total) | consistency |
| `0x20` | 4 | os/arch/compression/anti_version bytes | policy |
| `0x24` | 4 | `auth_alg` (`0x00040003`) | selects auth algorithm/key policy |
| `0x28` | 4 | `auth_key` (`"PRAK"`) | selects auth key family |
| `0x2c` | 4 | `enc_key` (`"TBIE"` for TA/TBIE images; empty for signed-only) | **CVE-2026-133718 crypto field:** selects key family used after signature check |
| `0x30` | 16 | wrapped `scram_key` (content-key ciphertext) | **CVE-2026-133718 wrapped image key:** controls decryption key after signature check |
| `0x40` | 32 | `name` (`"djita"`, `"2805"`, `"1403"`, …) | **public BUG 4:** `strlen` + `memcpy` name length/contents; crosses `0x9c` |
| `0x60` | 4 | `type` (`"TZTA"`, etc.) | target class policy |
| `0x64` | 4 | `version` (TA: 0) | anti-rollback/version policy |
| `0x68` | 4 | `date` (TA: `0x20230717`; G2: `0x20220513`) | metadata |
| `0x6c` | 4 | `encr_cksum` | encrypted-region/header checksum (TA value differs by header) |
| `0x70` | 32 | reserved2 + userdata | signed header |
| `0x90` | 8 | `entry` | signed header |
| `0x98` | 4 | `plain_cksum` (TA: `0xbfc256a7`) | plaintext checksum |
| `0x9c` | 4 | `chunk_num` (TA: `1`) | **public BUG 4:** double-fetched chunk-count cap / name overlap |
| `0xa0` | 32 | `payload_digest` (TA: SHA-256 of encrypted payload, `c4d2351d…`) | payload integrity |
| `0xc0` | 32×N | chunk headers: `id[4]`, `offset`, `size`, `attrib`, `address`, reserved | chunk sizes/offsets/IDs drive per-chunk verify/decrypt; signed header region |
| `header_size` | `signature_size` | RSA signature over `SHA-256(header + chunk headers)` (`0x00..0xDF` for TA) | verification region |
| `header_size + signature_size` | `payload_size` | encrypted payload (TA: `0x260..`, chunk size `0x317b8` + 8 B pad) | decrypted into caller-writable buffer |

For the TA container: bytes `0x00..0xDF` are the header + one `TZTA` chunk
header; bytes `0xE0..0x25F` are the 384-byte signature (all N3/G3 builds
differ only in these 384 bytes within a given header group); bytes `0x260..`
are the encrypted TA payload. The 32-byte `payload_digest` equals the SHA-256
of the ciphertext payload (`0xc4d2351d…`).

Because the entire container is passed in one caller-writable ION buffer for
cmd 0/2/4, the signature region, chunk table, crypto metadata and payload all
live in the same normal-world mapping. The TA's signature verification hashes
the header/chunk-table region, but the later decrypt/use path reads the same
mapping again.

---

## 5. TOCTOU / race analysis

### 5.1 Why the normal world can mutate between verify and use

**STATIC:** `ion_map(..., prot=3, flags=1)` maps the buffer
`PROT_READ|PROT_WRITE`, `MAP_SHARED` in the normal-world process. The buffer is
not copied by the client; its shared fd is registered with
`TEEC_RegisterSharedMemoryFileDescriptor`. OP-TEE maps the same non-secure
pages for the TA; a second normal-world thread/process with access to the
mapping (custom CA, same-process race thread, or root-level process-memory/fd
access) can write any byte while `TEEC_InvokeCommand` is in flight. The client
does not `mprotect` the buffer, take a snapshot, or revalidate it after the TA
returns. This is exactly the CVE-2026-133718 precondition described by the
advisory: the signature is checked over an `IM*H` header in normal-world shared
memory, then fields are re-read from the same caller-writable buffer.

**Race surface depends on TA implementation (not visible on disk):** a TA that
copies the header into secure memory once before parsing is immune; one that
reads lengths/crypto fields directly from the shared buffer multiple times is
vulnerable. Public taemu analysis of the Mavic 3 `09db` TA says it does the
latter across the verify/load pipeline (`EXTERNAL`). Our on-disk `09db` TA
cannot be decompiled without TBIE plaintext; §6 shows how close our container
is to that public build.

### 5.2 Candidate fields and consequences

| Field(s) | If re-read after signature check | Risk / evidence |
|---|---|---|
| `header_size` (`+0x10`), `signature_size` (`+0x14`), `payload_size` (`+0x18`) | Attacker controls hash/copy/decrypt lengths while the signed header was validated at the original size. Public taemu BUG 1: `header_size` loaded at validation, then re-loaded after signature verification for `memcpy(ctx+0x24, image, header_size)` into a fixed `0x4f8`-byte TA `.bss` context; no upper bound. | **EXTERNAL** (Mavic 3); **HYPOTHESIS** for our build. High risk of TA `.bss`/heap corruption, not just decrypt oracle; avoid racing these in a safe bench test. |
| `enc_key` (`+0x2c`), wrapped `scram_key` (`+0x30..0x3f`), chunk `id`/`offset`/`size` (`+0xc0`), payload region | After signature passes, rewrite header/crypto metadata (and/or payload) so the TA unwraps a different device-protected key or decrypts a different protected image with keys available to the device. | **CVE-2026-133718 class** (**EXTERNAL** advisory). This is the decrypt-oracle primitive for firmware and TA images; root key itself is not disclosed. |
| `name` (`+0x40..0x5f`) and `chunk_num` (`+0x9c`) | Name measured with `strlen` then copied with unbounded `memcpy` into a 32-byte stack buffer; `chunk_num` read once for `<=16` cap and again as name crosses `+0x9c`. Public taemu BUG 4: unauthenticated (pre-signature) stack overflow in cmd 2, and even single-fetch name >32 B overflows. | **EXTERNAL** (Mavic 3); our CLI default does not call cmd 2, but cmd 4 also parses the same header/name; any cmd 4 header parse that copies name is a candidate. Do not race `name`/`chunk_num`. |
| cmd 6 name memrefs | Client passes three fixed 32 B allocated name buffers; public taemu BUG 2 is unvalidated pointer/length when a custom CA supplies zero-length/unterminated buffers. Our stock CLI never exercises this; explicit key flags fail `0xffff0006` (`LIVE`). | **EXTERNAL** / **LIVE** negative; lower priority and forbidden as malformed probe. |

### 5.3 Our client's exposure

- **Default oracle path** (`dji_fw_verify` with no `-v/-d`): cmd 3 → cmd 4
  (repeated) → cmd 5. Cmd 4 is the exact command with the CVE-2026-133718 /
  public BUG 1 surface. The stock CLI itself does not mutate after reading the
  file, so it is not a race exploit by itself; it demonstrates the normal
  shared-memory call shape.
- **Multi-chunk `2805` modules:** each cmd 4 call passes a new chunk in the
  same registered ION fd; the first call contains the header and signature.
  The TA context persists across cmd 4 sessions, so a race on the first update
  is the relevant window.
- **Cmd 0/2** use the same registered ION pattern and whole-buffer shared
  memory; public writeup calls them stateless and signature-gated. Our stock
  CLI does not call them; cmd 2 is only in `dji_fw_verify_load2mem` and is
  limited client-side to single-chunk containers.
- **Cmd 1** is not used by the CLI and must not be probed (`LIVE` panic
  history).

---

## 6. TA file/version hashes and cross-device differences

All values below are **STATIC** from the local extracted artifact corpus unless
noted; full-file hashes are cited in [TA inventory](ta-inventory-cross-device.md)
for all builds. The key new observation from this pass is the decomposition of
`09db…ta` into header/signature/payload.

### 6.1 N3 (`ZV300`) and G3 (`ZV902`) `09db…ta` decomposition

Every N3 and G3 container checked is 203,296 B, `IM*H` v2, `djita`/`TZTA`,
`PRAK`/`TBIE`, 1 chunk, header `0xE0`, signature `0x180`, payload `0x317c0`,
chunk size `0x317b8`, date `0x20230717`. **Encrypted payload SHA-256 is
identical across every N3 and G3 build checked**:
`c4d2351defecd1a0e534a7c0f297b147137857819abf4bed7412e7b30eeef4e5`
(202,688 B, equal to header `payload_digest`). Only header variants and the
384-byte signatures differ.

| Build | Full-file SHA-256 (`09db…ta`) | Header `0x00..0xdf` SHA-256 | Note |
|---|---|---|---|
| N3 `0112`/`0200` | `95ff452ec14c8d78e38f5bbe66a84868237923f4db1c768bb4c48548a7e46c6d` | `ae61fbf4060f941cf034346149e359831135c16c12160f8efd34150e2d6a89f4` | identical file |
| N3 `0300` | `0da6655d6e6a65e8d63efdfc99af69494884f6b54e170b4230b76b7521c0cd45` | same N3 header | signature differs |
| N3 `0400` | `fb16abc9c20458f35ed027f157a42dfbd016405156cadac0cbc393fee2d9544b` | same | signature differs |
| N3 `0500` | `bc8ce64cbadd474f37d6dba16cbd17faf4e40e6a4c30747fc0d0c14311abc056` | same | signature differs |
| N3 `0600` | `0e97a4c59deb3efb4342816e6258a73414258f28e4c2e2329d85b017d8d2bcd2` | same | signature differs |
| **N3 `0900`** | `1bc92808c1edced29e4b2e3a2f796bb61c2136de8d0a8aa2250a594b3b806e6c` | same | MD5 `6bd6e7f45c842f9763878f1a407262ae`; live doc baseline |
| **N3 `1000`** | `17768c13cdc824b99a47b322895a54a8b9a0452fcefaebb4a57b5c2d93039a48` | same | MD5 `c724d1eb13a056c2858ad1d035031608` |
| N3 `1100` | `a852d9e0a24491b60a65cf6aad058c24acd4dccce15e4e3ebc98ef38ce6fe50f` | inventory only | hash from inventory; no raw file in parsed subset |
| **N3 `1300`** | `b3427fa8869779b3dfdfb846603aed7efb47f6324dab290c04b2e439848d8793` | same N3 header | parsed from live 1300 plaintext tree; signature `94d7a0b4…` |
| G3 `0029` | `95590c042db87359e539ea0ada37ae67cac51a8e936ffc47b1d6a917487df8f1` | `f96dd16564c02891ae25aa03dfe6ce24de571a12131377f702f8bc2535efb9f6` | G3 early header variant |
| G3 `0100` | `34cc54c52660c03c1f8c025c942695fe2f5e7c4326bed020bb9cd31fc1e92f02` | same G3 early header | signature differs |
| G3 `0200` | `24fb2d110d773a278d3f4982a3d1ea870c92223ccdd32e045a71d168d5f5f071` | `89c08bb21c3d264ba46e6799d119896984dc8ebc30991ae0981d7b280b18a2e7` | G3 later header |
| G3 `0300` | `24a13869b7fdcd121f8acd126e7b61450022ba43ee45fafe34aad2edd8b77086` | same G3 later header | signature differs |
| **G3 `0900`** | `be931e1230b4c8d430b8edb288845a02efd6f776498f4fcc7839b8f4344bb2b5` | same | signature differs |
| **G3 `1000`** | `a8a346e6511db7a302cac09613f2c0d2beae9d353467b6f21c75667901eba549` | same | signature differs |
| G3 `1300` | `a2a20b305a398ddd81565c5852deb5cfea1e0dae3de5acf678858b6fbd325891` | same | signature differs |
| **G3 `1400`** | `b6addddedc0a099b56bd4b7abb5bba9d29a9620141416d77ef32168bdfd10eaa` | same | signature differs |
| **G3 `1600`** | `65fdeb9af4de591aaec001fc138415f501b64e28093ee1143c57b95599642ea0` | `89c08bb21c3d264ba46e6799d119896984dc8ebc30991ae0981d7b280b18a2e7` | parsed from extracted G3 1600 vendor tree; payload `c4d2351d…` |

**N3/G3 header differences (all signed):** within `0x00..0xdf`, N3 differs
from G3 later builds only at reserved byte `+0x0e` (`0x95` vs `0x82`), the
16-byte wrapped key at `+0x30..0x3f`, and `encr_cksum` at `+0x6c`. G3 early
builds (`0029`/`0100`) differ further at `+0x0e` (`0x00`) and `encr_cksum`.
Payload ciphertext is identical across all parsed N3/G3 builds (`0112`–`1300`
N3 and `0029`–`1600` G3). This is consistent with the same plaintext TA payload
encrypted under a shared content key but wrapped separately per platform key
domain (`HYPOTHESIS`; plaintext equality is not cryptographically proven from
ciphertext alone, but the identical payload digest/ciphertext and structure
strongly indicate the same TA build). If true, one plaintext `09db` TA analysis
applies to all N3 `0112`–`1300` and G3 `0029`–`1600` builds, but **not** to G2
whose payload ciphertext differs (`5e0541d2…`).

### 6.2 G2 (`ZV900`) and O4

- **G2:** `09db…ta` is also 203,296 B, `djita`/`TZTA`, `PRAK`/`TBIE`, one
  chunk, header `0xE0`, signature `0x180`, payload `0x317c0`, but dated
  `0x20220513` (older than N3/G3 `0x20230717`) and it is a **different build**,
  not just a different signature: parsed G2 `01.12` (`84d83db5…`) has header
  SHA-256 `43219844484e2e779da1635ba0e645e45fcbef9103f5ec9d8f42466cc3424df2`,
  reserved `0x00001800`, and payload ciphertext SHA-256
  `5e0541d2b9986408be9fcbbabce4cc1bd64d7fe19da7f79e5fdfc85decb2f0ed`
  (vs N3/G3 payload `c4d2351d…`). Full-file SHA-256 differs per build
  (`01.01` `6c977973…`, `01.10`/slot1 `b99158ba…`, `01.12` `84d83db5…`,
  `01.15` `a7a3a41f…`; live G2 `01.12` confirmed exact `84d83db5…`;
  **STATIC + LIVE** via [TA inventory](ta-inventory-cross-device.md)).
  G2 `01.10` and `01.12` share the same header and payload hash with only the
  384-byte signature differing (matching the existing live oracle doc,
  **LIVE**). Do not port N3/G3 TA-code conclusions to G2: its payload
  ciphertext/header differ, indicating a distinct encrypted TA payload/build;
  plaintext equality cannot be inferred from ciphertext hashes alone and needs
  G2 plaintext/emulator comparison (`STATIC` hash difference).
- **G2 Pigeon rootfs:** no `09db…ta` file was present in the extracted Pigeon
  `vendor/ta` directory (only an alternate `e91c…ta`); AP G2 carries `09db…ta`.
- **O4 Air Unit / O4 Pro:** no extracted `/vendor/ta` files, hashes or client
  libraries are in the local artifact corpus; prior O4 live hardware work
  reports four OP-TEE TAs but no names/UUIDs/hashes. O4 `0802` is
  `PRAK`/`UFIE` encrypted and has no local extractor. **No O4 TOCTOU assessment
  is possible offline**; a read-only inventory probe is Track D's gap.

### 6.3 Client differences

- **N3:** `dji_fw_verify`, `libfw_util.so`, `libfw_util_ca.so` are byte-identical
  across all public/live builds including `1100`/`1300` (`STATIC`, hashes in
  [TA inventory](ta-inventory-cross-device.md)).
- **G3:** CLI identical across all builds; `libfw_util_ca.so` changed at
  `0900` (only `fw_util_load` retry flow changes; verify/update/init/final
  layouts and paramTypes are the same; `STATIC`).
- **G2:** client set identical across all 15 public builds (`STATIC` +
  `LIVE`).
- All three families use the same ION-registered shared-memory streaming
  protocol and the same cmd 3/4/5 default sequence, so the TOCTOU
  architectural precondition is shared; only the TA implementation/key policy
  and build age differ.

---

## 7. What the existing `dji_fw_verify` oracle exposes (and does not)

- **Exposes:** legitimate on-device decryption of signed `PRAK`/`UFIE`
  application/OTA modules and small modules (`2805`, `2803`, `1403`, `cfg`)
  through the unmodified cmd 3 → 4 → 5 path; live-verified on G2 `2803`/all
  `2805` and N3 `1100`/`1300` `2805` (`LIVE`, existing docs). The output is
  plaintext application/module data, not TA plaintext.
- **Does not expose TA/TBIE plaintext:** on N3 `0900` live probes, feeding
  `djita.ta`/`teeta.ta` without `-c` returned `verify pass` rc 0 but an
  all-zero output (202,680 B / 283,752 B); with `-c TZTA`, cmd 4 returned
  `0xffff000a` and wiped the buffer. `ss_dsp0/1.fw` and boot-chain `normal`,
  `tos`, `scp`, `bootarea` targets gave `0xffff000a` or zero-filled output.
  Explicit `-v/-V/-d/-D` failed cmd 6 with `0xffff0006` (`LIVE`, existing
  docs). G3 independent measurements similarly note accepted modem/boot-chain
  containers produce all-zero output (`EXTERNAL` reference doc); exit 0 alone
  is not plaintext success.
- **No equivalent gap in the stock CLI:** it does not race or rewrite the
  shared header; it only reads the file into ION and invokes the normal
  commands. The oracle is the *same TA interface* that a CVE-2026-133718-style
  race would target, not an existing implementation of that race. The
  previously observed cmd 1 panic (`fw_util_load` on `ss_dsp0.fw`) is a
  separate forbidden path and is not triggered by the stock CLI default.
- **Open prerequisite:** to confirm whether our exact TA build has a
  double-fetch (and whether its key policy allows unwrapping TA/TBIE keys)
  we need either plaintext `09db` TA (currently blocked by missing TBIE key/
  keyrepo image; 320 candidates / 1,280 attempts = 0 pass, `LIVE` existing
  docs) or a bounded live race experiment under a new gate.

---

## 8. Bounded, safe bench-test design (not executed)

**Gate status:** this is a proposal only. Any execution requires a new explicit
owner gate because it uses a custom normal-world CA/race thread rather than the
stock CLI default path. It must follow the existing execution rules: owned
bench hardware, verified backup, props off, one stream at a time, scratch
output only, no flight controller.

### 8.1 Prohibited in this test

- No `fw_util_load` / cmd 1 (panic history on `ss_dsp0.fw`).
- No cmd 6 or malformed TEEC param types/sizes; no zero-length/unterminated
  name memrefs; no cmd 2 (public unauthenticated stack-overflow surface).
- No `header_size`, `signature_size`, `payload_size`, `chunk_num`, `name`,
  `type`, or chunk-table size/offset mutation during the race; never race a
  length into a large value (avoids public BUG 1/4 memory corruption).
- No partition/block/OTA/recovery/slot/reboot/service changes; no `/dev/mem`
  or `/dev/fmem`; no `/cache/ota.zip`, `/cache/recovery`, `/blackbox/upgrade`
  or `/data/upgrade`; no `keyrepo`/`amt_util_factory` calls; no concurrent
  `dji_fw_verify` streams; no other ADB devices/owners.

### 8.2 Stage 0 — stock baseline control (allowed read-only/scratch oracle)

On the owned bench unit, use the already-proven default-path oracle form with
a **small** signed N3 module (e.g. the `1403` GFSK module, 87,512 B plaintext,
or `zv300.cfg.sig`, 2,752 B XML) and a unique scratch directory on a partition
with enough free space:

1. Record exact device build/slot, `/vendor/ta/09db…ta` SHA-256 and client
   hashes (read-only), `/dev/tee0`/`/dev/ion` existence, `tee-supplicant`
   state, and `dmesg` OP-TEE lines before starting.
2. Run stock `dji_fw_verify` default path (`-n <id> -c <id> -o
   <scratch>/out <scratch>/module.fw.sig`), no `-v/-d/-V/-D`.
3. Verify output size/hash/sum32 against the known expected value (e.g.
   `1403`: 87,512 B, MD5 `9e2d3733e01957b48de0023076f7d69e`, sum32
   `0x1a0abfdc`; `cfg`: 2,752 B, MD5 `8e62715e729c76249ba5ef08e1069225`,
   sum32 `0x4d41a548`), confirm output is not all-zero, then delete scratch
   input/output. Stop immediately on any OP-TEE panic/reset/USB loss and do not
   retry.

### 8.3 Stage 1 — bounded custom-CA control (no race)

Build a scratch-only harness (not committed) that links libteec/`libfw_util_ca`
or reproduces the same `TEEC_Operation` structs for **only cmd 3, cmd 4, cmd 5**
on one small signed carrier. It uses an ION fd, `PROT_READ|PROT_WRITE`
`MAP_SHARED` mapping, `TEEC_RegisterSharedMemoryFileDescriptor`, exact
production paramTypes (`0x000d`, `0x001f`, `0x0000`), exact 32 B name buffer,
and `mode=1`. With the race thread disabled, its scratch output must be
byte-identical to Stage 0. This proves the harness has not altered the protocol
or invoked malformed TA commands.

### 8.4 Stage 2 — safe fixed-size field race (only under new owner gate)

Goal: detect whether the TA re-reads header fields after signature verification
without touching any length/count/name/pointer field.

- **Mutated bytes:** only fixed-size cryptographic metadata:
  - `enc_key` FourCC at `0x2c..0x2f` (4 bytes), and/or
  - `scram_key` 16 bytes at `0x30..0x3f`.
  Leave `0x00..0x2b`, `0x40..0xbf`, chunk headers `0xc0..0xdf`, signature
  `0xe0..0x25f`, and payload untouched for the first test; in particular keep
  `header_size`, `signature_size`, `payload_size`, `chunk_num`, `name` and
  `type` constant at the signed carrier's values.
- **Values:** use only a known same-length key-family identifier/wrapped-key
  block from a device-supported container (or a single-bit/known-value
  perturbation of the signed carrier's own field) — never arbitrary long
  strings, unknown pointers, or length-affecting values. For an initial
  no-crypto sentinel, a fixed 4-byte checksum field perturbation (`encr_cksum`
  at `0x6c` or `plain_cksum` at `0x98`) can be used first because those fields
  cannot affect memory bounds; any difference in TA return/output versus the
  Stage 1 control is evidence of post-signature re-read (`HYPOTHESIS` depends on
  the TA actually checking them).
- **Timing:** one single transition per run from signed value to probe value
  using a short delay sweep relative to `TEEC_InvokeCommand` entry; retry up to
  a small fixed cap (e.g. 50–200 runs) because the race is retryable, with
  cmd 5 cleanup and a fresh session after each run. Do not run concurrent
  streams. A failed signature (TA returns error) is an expected safe outcome;
  only a run where the TA returns 0 and output differs from the Stage 1
  baseline, or an unexpected TA error after a known signature-passing control,
  counts as a positive signal.
- **Safety bounds:** only one small carrier in one chunk; no multi-chunk
  streaming; one attempt at a time; capture exact TEEC return/origin, output
  size/hash, client log lines, and `dmesg` after each run. Stop immediately on
  any OP-TEE panic/reset, USB loss, unexpected zero/truncated output, or
  repeatable non-control error; do not retry after an anomaly. After the run,
  remove scratch files and re-run the Stage 0 stock baseline to confirm the
  device/TA is healthy.
- **Out of scope until Stage 2 positive and a separate gate:** swapping
  `header_size`/chunk table/payload to decrypt `09db…ta` or another TA/TBIE
  image (**HYPOTHESIS** only; public BUG 1 shows length fields can cause
  secure-world overflow, so a decrypt-oracle test must be designed separately
  with strict size bounds and a signed carrier of same geometry).

### 8.5 What a positive/negative result means

- **Stage 2 positive (safe field only):** our TA re-reads post-verification
  header crypto metadata; this confirms the CVE-2026-133718 root cause exists
  in our `09db` build family and justifies a separately gated TA/TBIE decrypt
  oracle test (bounded to `header_size`/payload geometry that cannot overflow)
  and, if successful, plaintext `09db` TA analysis for the exact handler
  addresses/double-fetch sites.
- **Stage 2 negative only:** the safe field may simply not be re-read or not
  checked; it does not rule out the public `header_size` double-fetch or cmd 2
  bug. Do not escalate to length-field races without a new risk review;
  alternatively pursue plaintext TA via keyrepo/TBIE derivation (Track B) or
  emulator/static comparison.
- **G2/O4 remain separate:** G2's 2022 TA build and O4's unextracted TAs need
  their own hash/payload/plaintext or live-gated assessment; do not transfer
  N3/G3 results across device generations.

---

## 9. Open questions / next gates

1. **Plaintext `09db` TA:** recover or derive N3/G3 TBIE/TZTA key via Track B
   (`e91c`/keyrepo/AMT) or a gated decrypt-oracle path; once available, verify
   whether our handler disassembly matches public taemu BUG 1/2/4 sites and
   whether the verify context holds the plaintext scramble key at the public
   offset.
2. **TA vs carrier geometry:** establish whether our build's cmd 4 header copy
   uses the same `header_size` double-fetch and fixed context size; compare
   container payload size (202,680 B chunk) with public Mavic 3 ELF (202,352 B)
   only after plaintext is available (no vendor binary copying).
3. **G2 TA build difference:** parsed G2 `09db…ta` has header
   `43219844…`/date `0x20220513` and payload ciphertext `5e0541d2…`, distinct
   from N3/G3 (`c4d2351d…`/`0x20230717`); G2 `01.10`/`01.12` share the same
   header/payload with signature-only differences. Its cmd 4 bug status must
   be assessed from its own plaintext/emulator or gated test; do not transfer
   N3/G3 results.
4. **O4 inventory:** read-only `ls`/`sha256sum` of `/vendor/ta` and
   `libfw_util*.so`/`dji_fw_verify` on owned O4 hardware (Track D) before any
   O4 TOCTOU claim.
5. **Bench gate:** if the owner approves, run Stage 0 + Stage 1 first; Stage 2
   only with the fixed-size field constraints and stop rules above. Never
   repeat `fw_util_load`/cmd 1 or malformed TA calls.

---

## 10. Evidence index

- **STATIC:** N3 `dji_fw_verify` `0x1b00`; `libfw_util.so` `dji_fw_verify_file`
  `0x2970`, `ion_create_with_heap_mask` `0x2580`, `dji_fw_verify_load2mem`
  `0x2da0`; `libfw_util_ca.so` `fw_util_verify` `0x2570`, `fw_util_load`
  `0x2a00`, `fw_util_verify_load2ion` `0x2d20`, `fw_util_verify_init` `0x2fc0`,
  `fw_util_verify_init_ext` `0x3220`, `fw_util_verify_update` `0x34f0`,
  `fw_util_verify_final` `0x38c0`; G3 `libfw_util_ca.so` same functions at
  different addresses with identical paramTypes/command layout; `09db…ta`
  container headers/signatures/payload hashes from N3/G3 extracted files; TA
  inventory hashes.
- **LIVE (existing, not repeated here):** [on-device oracle](on-device-fw-verify-oracle.md)
  G2 `2803`/all `2805` and N3 `1100`/`1300`; [post-closeout deep dives](../firmware/zv300-post-closeout-deep-dives.md)
  §3 N3 TBIE/TA negatives (`0xffff000a`/zeros, explicit keys `0xffff0006`,
  cmd 1 panic) and G3 cross-model rejection; [TA inventory](ta-inventory-cross-device.md)
  live G2 hashes and nodes.
- **EXTERNAL:** CYD [CVE-2026-133718](https://cyber-defence-campus.github.io/projects/vulnerabilities/CVE-2026-133718/)
  advisory (IM*H header signature in shared memory re-read; crypto/wrapped-key
  fields; decrypt oracle for firmware and TA images; root required; race
  retryable); Black Alps 2026 / [CVE chain summary](mini4pro-tee-and-bootloader.md);
  HexHive taemu `09db` writeup (Mavic 3 ELF 202,352 B; cmd 4 `header_size`
  double-fetch/BSS overflow; cmd 2 name/chunk_count stack overflow; cmd 6
  unvalidated name memrefs; systemic in-place shared-memory parsing),
  summarized in [public research](tee-public-research.md) §2.3; public
  `dji_imah_fwsig.py` IM*H header/chunk layout; independent G3 `dji_fw_verify`
  zero-output observations in the referenced Goggles 3 container notes.
- **HYPOTHESIS:** N3/G3 identical payload ciphertext implies same plaintext TA
  build across N3/G3; our encrypted TA shares the public Mavic 3 code paths
  despite the 202,680 vs 202,352 B size difference; G2/O4 may differ; Stage 2
  safe field perturbation will reveal a post-signature re-read.
