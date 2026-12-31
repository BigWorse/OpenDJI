# Mini 4 Pro CVE-2026-133716 / CVE-2026-133717 portability to N3, G3, G2 and O4

[Boot and recovery](README.md) · [Mini 4 Pro TEE chain](mini4pro-tee-and-bootloader.md) · [Kernel `/dev/mem` gates](dji-kernel-subsystems.md) · [Runtime permissive surface](runtime-permissive-surface.md) · [N3 root entry](n3-root-and-persistence.md)

**Status:** static/offline comparison plus existing live evidence and external
advisory text; **no new device command was run for this report**. This is Track E
of the [TA/oracle work plan](ta-oracle-workplan.md). Evidence labels:
**STATIC** (offline decompilation/config/policy comparison), **LIVE** (already
recorded on owned hardware in referenced documents), **EXTERNAL** (public
disclosure, not reproduced here), **HYPOTHESIS** (plausible but not proven).

**Answer in one paragraph.** CVE-2026-133716 (`dji_blackbox` log-export path
injection) is **present and live on N3 `0900` and O4 build `29696`**, **closed on
N3 `1000`+ / `1100` / `1300` and G3 `1400`/`1600`** by a path-character
whitelist (`bb_misc_path_char_whitelist_check`), and the **direct caller-string
pattern is absent on G2 build `19109`** (different codebase uses literal
`/vold/sdcard0`, not a caller `%s`), although G2 has an independent DUML SSID
injection root path and a second-order log-filename shell sink remains worth
reviewing. CVE-2026-133717 (`/dev/mem` SELinux permissive) is **blocked on all
N3 builds** by the `CONFIG_DEVMEM_ADDR_LIMIT` System-RAM range gate (policy
allows `dji_services` `/dev/mem`, kernel returns `EPERM`), **live-verified
present on O4 build `29696`**, **not conclusively closed on G3
`1400`/`1600`** (policy allows it; `DEVMEM_ADDR_LIMIT` is absent and
`CONFIG_DJI_STRICT_MEM` only checks the mmap/remap path; the direct write path
was never tested), and on G2 `19109` the exact `dji_services` domain does not
exist but an equivalent `/dev/mem` route is plausible from `su`/`dji_sys`.

---

## 1. Artifact coverage and scope

Local artifacts contain the platforms below. **No Mini 4 Pro, Mini 5 Pro or
Mavic 4 Pro firmware image/rootfs is present in the local archive or extract
trees**; their CVE facts are therefore **EXTERNAL** only. Build-number overlap
with N3 (`0600`..`1100`) does not mean the same product or binary.

| Platform / build | Local source used here | `dji_blackbox` | SELinux CIL | Kernel config |
|---|---|---|---|---|
| Mini 4 Pro `01.00.0600`..`1100`; Mini 5 Pro `0200`/`0600`; Mavic 4 Pro `0200` | external CYD/Black Alps advisory text only | **not present locally** | **not present locally** | **not present locally** |
| N3 `e3t_zv300` `01.00.0900` / `29024` | extracted system/vendor + decompiled `dji_blackbox` + `kheaders.ko` + live records | `569,656 B`, SHA-256 `871171d9e2b7ae812a5c129467839019767d11dff32e3f063f3e43c90a0997ed` | extracted CIL | `kheaders.ko` `autoconf.h` |
| N3 `01.00.1000` / `32056` | extracted system/vendor + decompiled `dji_blackbox` + `kheaders.ko` + live records | `570,832 B`, SHA-256 `b95afb00713aa9a1b0bd7aa0ea32991fc7d947198916052472de08dd33b46e39` | extracted CIL | `kheaders.ko` `autoconf.h` |
| N3 `01.00.1100` / `35808` (supporting) | extracted plaintext tree + Ghidra index | same logic as `1000`/`1300` | byte-identical to `1000` (SELinux set) | same as `0900`/`1000` |
| N3 `01.00.1300` / `38448` | extracted plaintext tree + Ghidra index + `kheaders.ko` + live records | `570,824 B`, SHA-256 `3ecd80c5eed3bc3d9415b89547118252795e01b4bb6e28db8530a6a672ba5c27` | extracted CIL (additive domains only) | `kheaders.ko` `autoconf.h` (identical to `0900`/`1000`/`1100`) |
| G3 `e3t_zv902` `01.00.1400` / `32055` | extracted system/vendor + `kheaders.ko` + live records | `619,488 B`, SHA-256 `db7319b59c73fba838f24a9aac29608a3a15d77806b82a253f29a16caa10bf0a` | extracted CIL (platform same as N3) | `kheaders.ko` `autoconf.h` |
| G3 `01.00.1600` / `38460` | extracted system/vendor + decompiled `dji_blackbox` + `kheaders.ko` + production `Image` cross-check + live records | `619,496 B`, SHA-256 `32af0241e550006842675f2e2442ec03df6ce36268a26653c5ae80df75c3a3dc` | extracted CIL | `kheaders.ko` `autoconf.h` |
| G2 `e3t_zv900` `01.12.0000` / `10.00.81.84` / incremental `19109` | extracted AP system/vendor + Pigeon rootfs + Ghidra index/decompilation + live capture | AP `346,488 B`, SHA-256 `415b79ba903e3d97a5af99d5dc2f3316ec96310889e62bee098c4c6b74d42815` (Pigeon copy differs) | extracted CIL | no `kheaders.ko`/IKCONFIG; static kernel-image/string analysis only |
| O4 Air Unit (`ZA530_LITE`) `e3t_za530` `01.00.0400` / `10.00.17.07` / build `29696` | live observations and static kernel/rootfs summary in existing docs; **no local extracted AP system rootfs/CIL** | **not present locally**; behaviour live-recorded | **policy artifact gap** | kernel summary (`5.4.123-rt59-...ab29696`, `CONFIG_KALLSYMS_ALL=n`) |

**Limitations.** Mini 4 Pro binaries/policies are not local, so no binary-level
sanitization comparison with the Mini 4 Pro handler is possible. O4 build
`29696` has live behavioural evidence but no local AP policy/binary artifact,
and G2 `19109` has no `/proc/config.gz`/`kheaders.ko`/`IKCONFIG`; G2 kernel
conclusions use image strings, `/proc/iomem` capture and external research.

---

## 2. CVE-2026-133716 — `dji_blackbox` log-export command injection

### 2.1 External advisory baseline (EXTERNAL)

CVE-2026-133716 (CWE-78, CVSS 7.0) is an unauthenticated DUML-reachable OS
command injection in the `dji_blackbox` log-export handler: a caller-supplied
filesystem path is embedded unquoted in a `/system/bin/sh` command;
path-existence checks do not neutralise shell metacharacters. A file placed on
the SD card supplies the injected filename/command. The shell runs as root in
`u:r:dji_services:s0`; dm-verity still protects `/system` and `/vendor`.
Reported affected builds: Mini 4 Pro `01.00.0600..01.00.1100`, Mini 5 Pro
`01.00.0200` and `01.00.0600`, Mavic 4 Pro `01.00.0200` (EXTERNAL; not
reproduced in this repository).

### 2.2 Handler, sanitization and call sites across our builds

**N3 `0900` (STATIC + LIVE):** the ext log-export callback
`bb_event_cb_log_export_ext` accepts the new-format message
(`version=2`, `cmd=1`, length byte, caller path) and copies the caller string
without a character check; `bb_exp_ext_log_export_start` copies the special
store path (`param_3 + 4`) into the global used by
`check_sdcard_state`/`export_task` and builds
`busybox df | grep %s` → `system()`. There is no
`bb_misc_path_char_whitelist_check` symbol in the `0900` binary. The same
caller path can also reach the `bb_exp_ext_log_export_pigz` path and
`log_handle_task` / `log_handle_task_for_pigz` command builders
(`busybox tar -cf - %s ...`). **LIVE:** N3 `0900` DUML `0x0a → 0x5d`,
`0x19/0x31`, payload `01 02 00 <len> <client> 00` gives a root shell in
`dji_services` (see [n3-root-and-persistence.md](n3-root-and-persistence.md)).

**N3 `1000`/`1100`/`1300` (STATIC; `1000` LIVE):** the whitelist helper
`bb_misc_path_char_whitelist_check` is present and is called at three gates:

1. parse gate `bb_event_cb_log_export_ext` (after copying the length-prefixed
   caller path);
2. `bb_exp_ext_log_export_start` (before copying the special store path used
   by `df | grep`);
3. `bb_exp_ext_log_export_for_async_resp` (before creating the async log
   handler task).

The helper rejects NULL/empty, `..`, and any character outside
`A-Za-z0-9`, `-`, `.`, `/`, `_` (no shell metacharacters, whitespace, quotes,
`$`, backtick, `;`, `|`, `&`, `(`, `)`, `#`, etc.). N3 `1000`, `1100` and
`1300` share the same helper logic and call-site layout; the `1300` coverage
review found only build-date string differences and no new bypass; `19/31`
remains closed. **LIVE:** N3 `1000` filtered `19/31` (see
[ap-entry-surfaces.md](ap-entry-surfaces.md),
[n3-root-and-persistence.md](n3-root-and-persistence.md),
[zv300-post-closeout-deep-dives.md](../firmware/zv300-post-closeout-deep-dives.md)).

**G3 `1400`/`1600` (STATIC; `1600` LIVE):** the `dji_blackbox` binary contains
the same `bb_misc_path_char_whitelist_check` (same character set and `..`
rejection) and the same three call sites (parse, special store path, async
response); G3 `1400`/`1600` retain the whitelist and G3 `1600` filtered the
handler live compared with O4 `29696` (`19/31` closed on G3; see
[g3-root-and-comparison.md](g3-root-and-comparison.md),
[o4-air-unit-hardware.md](../o4/o4-air-unit-hardware.md)).

**G2 `19109` (STATIC; bench root is a different vector):** the G2 AP
`dji_blackbox` is a different codebase (AP `346,488 B` AArch64, different hash
from G3/N3; a separate 32-bit Pigeon copy exists). `bb_event_cb_log_export_ext`
exists but takes only a fixed command byte; its shell commands are **literal**
`busybox df | grep /vold/sdcard0` (and literal `busybox df -P | grep
/vold/sdcard0 ...`), not a `%s` caller format, and it does not copy a
caller-supplied path into the command. There is no
`bb_misc_path_char_whitelist_check` helper. The CVE-133716 direct
caller-path-in-`df | grep` pattern is therefore **absent / effectively closed
by construction** in G2 `19109` (static; string-level plus decompilation).
The known G2 root vector is instead the separate `dji_network` SSID shell
injection (`07/08`, `/data/enable_uvc`; LIVE/public on `01.05` and the bench
`01.12`/`19109` reference unit), not `dji_blackbox`.

**O4 build `29696` (LIVE; policy/binary not local):** the `dji_blackbox` ext
log-export handler on `dst=0x1D` (from `src=0x0A`) runs
`busybox df | grep <string>` through `system()` as uid 0 and applies **no
character filtering**; `;`, space, `$`, `|`, `(`, `#`, backtick and `&` all
passed, and `foo&` returned success confirming real shell interpretation.
This is the same CVE-133716 pattern and is the documented root entry on O4
`29696` (see [o4-air-unit-hardware.md](../o4/o4-air-unit-hardware.md), which
records the process as root and notes the external `dji-o4-root` reference's
`u:r:dji_services:s0` claim; the local observation is root uid, plain
user/group). No local extracted O4 system rootfs exists to inspect its
binary's whitelist state statically, so the static presence of a whitelist
function is a **GAP**; live behaviour is unfiltered.

**Mini 4 Pro builds (EXTERNAL only):** the public chain says the affected
`dji_blackbox` log-export handler lacks sanitization on
`01.00.0600..01.00.1100`. Because no Mini 4 Pro image is local, this report
does not claim the exact function names, offsets or whether any late build
backported a whitelist; that needs a Mini 4 Pro artifact.

### 2.3 CVE-133716 verdict table

| Target | Direct pattern present? | Whitelist / status | Evidence |
|---|---|---|---|
| Mini 4 Pro `0600..1100` | **YES (advisory)** | absent/unpatched per public advisory; local binary not present | **EXTERNAL** |
| N3 `0900` | **YES** | no helper; unquoted `df \| grep <caller>`; root shell live | **STATIC + LIVE** |
| N3 `1000` / `1100` / `1300` | **NO / closed** | helper + 3 gates (parse, start special path, async); `1000` live filtered; `1300` code unchanged | **STATIC** (`1300`), **LIVE** (`1000`) |
| G3 `1400` / `1600` | **NO / closed** | helper + 3 gates; G3 `1600` live filtered; `1400` static same helper | **STATIC + LIVE** (`1600`) |
| G2 `19109` (AP) | **NO** (fixed `/vold/sdcard0`; no caller `%s`) | no helper needed for direct pattern; separate SSID root vector and second-order filename sink remain | **STATIC** (+ G2 SSID root **LIVE/EXTERNAL**) |
| O4 build `29696` | **YES** | live unfiltered `19/31` root shell; no local binary/policy to inspect helper | **LIVE** (+ **EXTERNAL** reference) |

---

## 3. CVE-2026-133717 — `/dev/mem` SELinux permissive

### 3.1 External advisory baseline (EXTERNAL)

CVE-2026-133717 (CWE-250, CVSS 6.8): vendor SELinux policy grants
`dji_services` read/write on `/dev/mem`; the kernel is built without
`CONFIG_STRICT_DEVMEM`; `/dev/mem` reaches Linux kernel RAM (not secure-world
memory), and writing the SELinux enforcing-state byte switches the system to
Permissive (RAM-only, reverts on reboot). It is the same generic bypass-1
technique class as klecko's write-up. Reported affected: Mini 4 Pro
`0600..1100` only (other builds untested in the public record).

For this technique to carry over, **both** conditions are needed:
(1) the root shell's SELinux domain must have `/dev/mem` read/write/mmap
permission, and (2) the kernel must let the caller read/write the target
System-RAM page (no strict `/dev/mem` and no DJI range gate blocking the
write path).

### 3.2 SELinux policy: `/dev/mem` and `dji_services`

All extracted `plat_file_contexts` label `/dev/mem` as
`u:object_r:kmem_device:s0` (same N3 `0900`/G3 `1400` file context hash
`bdf42056bdb18d8ae76cebf35d323dc92b13fa8e2474fd634d663f64ada7d731`;
G2 `19109` uses the older Android-6-style context set, still `/dev/mem` =
`kmem_device:s0`).

| Build | `dji_services` domain exists? | Explicit `/dev/mem` allow for `dji_services`? | Other relevant `kmem_device` allows | Evidence |
|---|---|---|---|---|
| Mini 4 Pro `0600..1100` | yes (advisory) | **yes, read/write** (advisory) | n/a (not local) | **EXTERNAL** |
| N3 `0900`/`1000`/`1300` | yes | **yes** — `(allow dji_services kmem_device_28_0 (chr_file (ioctl read write getattr lock append map open)))`; unchanged in `1300` (new domains added, no existing allow removed) | `su_28_0` (platform base), `start_dji_camera`, `start_dji_system`; `kmem_device_access_violators` includes `dji_services`, `su_28_0`, `shell_28_0`, `crash_dump_28_0`, `dji_amt` | **STATIC** (`vendor_sepolicy.cil`, `plat_pub_versioned.cil`; `1300` diff) |
| G3 `1400` / `1600` | yes | **yes** — same `(allow dji_services kmem_device_28_0 (...))` rule; platform CIL identical to N3; `1600` vendor CIL differs but rule unchanged | `su_28_0` (platform base), `start_dji_camera`, `start_dji_system` | **STATIC** |
| G2 `19109` | **no** (per-service domains, not `dji_services`) | **no `dji_services` domain at all** | `su_28_0` allowed in `plat_pub_versioned.cil`; `shell_28_0`, `dji_sys`, `dji_media_server`, `dji_ml`, `dji_nn_server`, `dji_perception`, `start_dji_camera`, `start_dji_system` allowed in `vendor_sepolicy.cil`. **`dji_blackbox` is not allowed `/dev/mem`.** | **STATIC** (`vendor_sepolicy.cil`, `plat_pub_versioned.cil`) |
| O4 `29696` | **not present locally** (policy artifact gap); process/root shell exists | **policy CIL not local**; root shell `/dev/mem` write is **LIVE-verified** | not extracted | **LIVE** (`/dev/mem` enforcing-byte flip), **STATIC gap** |

**Key policy conclusion:** N3 and G3 satisfy the SELinux half of
CVE-133717 exactly as Mini 4 Pro does: `dji_services` has explicit read/write/
mmap permission on `/dev/mem`. G2 `19109` does not have the `dji_services`
domain, so the literal Mini 4 Pro `dji_services` path does not exist; however
G2 grants `/dev/mem` to `su_28_0` (root ADB context), `shell_28_0`, `dji_sys`
and several other domains, which gives an equivalent policy half if a raw
memory write is reachable. O4 `29696` live evidence proves `/dev/mem` write
works from its root shell, so the policy precondition is met in practice even
though the CIL is not in the local artifact set.

### 3.3 Kernel config / `/dev/mem` gates

`kheaders.ko` `include/generated/autoconf.h` matrix (N3 and G3):

| Config | N3 `0900`/`1000`/`1100`/`1300` | G3 `1400`/`1600` | G2 `19109` (no kheaders) | O4 `29696` (no local config artifact) |
|---|---|---|---|---|
| `CONFIG_DEVMEM` | `1` | `1` | `/dev/mem` present/readable per external/live capture | `/dev/mem` present and writable at `selinux_state` (LIVE) |
| `CONFIG_DEVMEM_ADDR_LIMIT` | **`1`** (N3-only) | **absent** | no matching string in kernel image | not locally verified; live write at `0x11c5999` proves no effective block for that page |
| `CONFIG_DJI_STRICT_MEM` | **`1`** | **`1`** | no `dji,address_limit`/`remap_pfn_is_allowed` strings in kernel image (static negative) | not locally verified |
| `CONFIG_STRICT_DEVMEM` | **absent** | **absent** | not extractable (no IKCONFIG); external root-shell read of `/dev/mem`/`/dev/fmem` reported | not locally verified; live `/dev/mem` write works |
| `CONFIG_IO_STRICT_DEVMEM` | **absent** | **absent** | not extractable | not locally verified |
| `CONFIG_STRICT_MEM_DJI_DEFERRED_INITCALL` | `1` | `1` | not applicable/not observed | n/a |
| `CONFIG_SECURITY_SELINUX_DEVELOP` / `_DISABLE` | `1` / `1` | `1` / `1` | not extracted; enforcing byte writable if raw write exists | live flip succeeds |
| Related notes | `selinux_state` VA `0xffffffc011780708` (N3 `0900`); `selinux_disable` compiled but post-policy initialized flag gates the selinuxfs disable path; `/dev/fmem` is a separate read-only System-RAM path (`write` = `EINVAL`) | `selinux_state` VA `0xffffffc0117b6648` (phys `0x17b6648`); same `selinux_disable`/writable-hooks config; G3 `1600` production code: `read_mem` calls `valid_phys_addr_range`, no `/soc`/reserved-memory gate; `remap_pfn_is_allowed` callers are `remap_pfn_range`/`vm_insert_page` | G2 `19109` kernel `4.9.130-rt125-gcc9451ce`; `/proc/iomem`: System RAM `00000000-3b9fffff`, Kernel code `00080000-00d5ffff`; `/dev/fmem` also exists per external research | O4 kernel `5.4.123-rt59-...-ab29696`, `CONFIG_KALLSYMS_ALL=n`; `selinux_state` phys `0x11c5998`; byte `+1` at `0x11c5999` is enforcing; `busybox devmem 0x11c5998 32` reads `0x01000100` |

N3/G3 config facts and N3 code semantics are from
[dji-kernel-subsystems.md](dji-kernel-subsystems.md); G3 `1600` init text and
cross-build symbols are in the same document. G2 kernel strings `devmem limit`,
`no-devmem-limit`, `address_limit`, `remap_pfn_is_allowed` are absent from the
`19109` kernel image; only `/dev/mem`, `devmem` and `remap_pfn_range` appear.
The G2 external OpenG2 security notes state the root shell can open/read
`/dev/mem` and `/dev/fmem`, and that a bulk read past the kernel mapping
panicked the unit (do not repeat).

### 3.4 Mechanism check and per-device CVE-133717 verdict

**N3 `0900`/`1000`/`1100`/`1300` — blocked (STATIC + LIVE).**
N3 code checks `read_mem`, `write_mem` and `mmap_mem` against `/soc` ranges
and `reserved-memory` children with `no-devmem-limit`; otherwise
`range_is_soc_allowed` logs and returns `-EPERM`. `CONFIG_DJI_STRICT_MEM`
adds a second gate (`remap_pfn_is_allowed`) to `remap_pfn_range` and
`vm_insert_page` (mmap/insert paths) using DT `dji,address_limit`. Live tests:
N3 root `su` and `dji_services` `/dev/mem` System-RAM reads return `EPERM`;
`dd if=/dev/mem` → `Operation not permitted`; `/dev/fmem` is read-only
(`Invalid argument` on write); even runtime Permissive does not remove the
`/dev/mem` limit. `/dev/fmem` can read System RAM (separate driver) but cannot
write the enforcing byte. **Verdict: CVE-133717 does not apply to N3 as a
permissive-flip primitive.**

**O4 `29696` — present / live-verified (LIVE; policy CIL gap).**
The documented O4 run wrote byte `0x00` at physical `0x11c5999`
(`selinux_state` physical `0x11c5998`), confirmed `getenforce` → Permissive
and `runcon u:r:dji_services:s0 id` succeeding. Caveats recorded live:
build-specific address only (`29696`); stop `dji_sdrs_agent` **before**
clearing or it reverts the byte within ~10 s; RAM-only, reverts on reboot;
`/sys/fs/selinux/enforce` remains `EACCES` for `su:s0`. The O4 attack plan
explicitly says not to repeat this public flip on an unsnapshotted unit
([o4-airunit-attack-plan.md](o4-airunit-attack-plan.md)). **Verdict:
CVE-133717-class primitive is present and already demonstrated on O4 build
`29696`; do not re-run without a new owner gate, exact build verification and
backup.**

**G3 `1400`/`1600` — plausible / not proven closed (HYPOTHESIS).**
SELinux allows `dji_services` read/write/mmap on `/dev/mem`. G3 lacks
`CONFIG_DEVMEM_ADDR_LIMIT`; the analyzed G3 `1600` read path has no
`/soc`/reserved-memory check. `CONFIG_DJI_STRICT_MEM` was attributed to
`remap_pfn_is_allowed` in `remap_pfn_range`/`vm_insert_page` (mmap path), not
to `read_mem`/`write_mem`; on N3 `0900` the `address_limit_init` parser can
leave `addr_limit_num=0` (block list inactive), and whether G3's DT contains
a `dji,address_limit` range covering the `selinux_state` page is unverified.
Live evidence is mixed/incomplete: 4 KiB offset-0 reads of `/dev/mem` and
`/dev/fmem` returned `rc=0` under both Enforcing and Permissive on `1400`/
`1600`, while an earlier surface scan reported `/dev/mem` useful ranges
returning `Bad address`; writes and the exact `selinux_state` page were never
tested. **Verdict: G3 must be treated as potentially susceptible to the
`/dev/mem` enforcing-byte write until a read-only check plus static
`write_mem` audit / authorized bench test proves otherwise.** Do not write the
enforcing byte or arbitrary `/dev/mem` ranges.

**G2 `19109` — exact domain path absent; equivalent via `su` plausible
(HYPOTHESIS).** There is no `dji_services` domain, so the literal Mini 4 Pro
step (root in `dji_services` → `/dev/mem`) is not present. However root ADB is
`u:r:su:s0`, and the G2 platform policy explicitly allows `su_28_0`
read/write/mmap on `/dev/mem` (`(allow su_28_0 kmem_device_28_0 (chr_file
(ioctl read write getattr lock append map open)))`), as well as `shell_28_0`,
`dji_sys`, etc. G2 `19109` kernel `4.9.130` has no DJI strict-mem/range-gate
strings and external/live research reports `/dev/mem` and `/dev/fmem` readable
from the root shell (with panic risk for unmapped/bulk reads). Whether
`write_mem`/mmap writes to System RAM are allowed and the `selinux_state`
address for `19109` remains unproven; the wtfos `0xFBCE78` address is
explicitly unverified for ZV900 and must not be used. **Verdict: not the same
CVE-133717 path, but a generic `/dev/mem` permissive flip from `su` is
plausible; treat as HYPOTHESIS and only test read-only until the kernel
write path and address are derived from the G2 image.**

### 3.5 Safe read-only check (do not run writes)

No device command is needed to establish the first half: **STATIC** policy
inspection (`vendor_sepolicy.cil` / `plat_pub_versioned.cil` for `allow
<domain> kmem_device_28_0`) and kernel config/string inspection
(`kheaders.ko` `autoconf.h`, `DEVMEM_ADDR_LIMIT`/`DJI_STRICT_MEM` strings and
`remap_pfn_is_allowed` callers) is fully read-only.

If a live check is later authorized, keep it non-writing and bounded:

1. Record identity/context first: `id`, `cat /proc/self/attr/current`,
   `getenforce` (where SELinux permits), `ls -lZ /dev/mem /dev/fmem`
   (read-only). Expect SELinux `EACCES`/denial from a domain without the
   allow rule; do not change context or SELinux mode.
2. If needed, test only **opening** `/dev/mem` read-only from the target
   domain (e.g. `exec 3</dev/mem; echo open_rc=$?`), which does not read
   physical memory. A successful open does not prove System-RAM write.
3. Optional one-page read-only probe at a known mapped System-RAM address:
   `/dev/mem` offset `0x80000` (`bs=4096 skip=128 count=1`, the Kernel-code
   start on N3/G3/G2 `/proc/iomem` and O4's kernel mapping) redirected to
   `/dev/null`. This is still a physical read; do **not** use offset `0x0` or
   bulk/`/dev/fmem` reads on G2 (documented panic risk), do not `mmap`
   arbitrary MMIO, and do not touch TZASC/secure reserved ranges. On N3 expect
   `EPERM`; on G3/G2/O4 success only confirms the read path, not write.
4. **Forbidden without a new explicit owner gate:** any `/dev/mem` or
   `/dev/fmem` write, especially `devmem <selinux_state> 8 0`, `mmap` write,
   changing SELinux, or running the public Mini 4 Pro/O4 flip. If ever
   authorized on one exact build, first derive the address from that build's
   kernel image and verify shape with a read-only 32-bit read, back up, and
   restore Enforcing after the test.

---

## 4. Other path/command-injection candidates in DUML / service handlers

This section scopes candidates already noted in the repository; it does not
claim new live tests. "Present" means the code path exists; "gated" states
the observed precondition.

| Candidate | What it does | N3 `0900`/`1000`/`1300` | G3 `1400`/`1600` | G2 `19109` | O4 `29696` | Notes / evidence |
|---|---|---|---|---|---|---|
| `dji_blackbox` `19/31` ext log export | caller path → `busybox df \| grep %s` → `system()` | `0900` **present/live**; `1000`+ **whitelisted/closed** | **whitelisted/closed** (live `1600`) | direct pattern **absent** (literal `/vold/sdcard0`) | **present/live** (unfiltered) | §2; [n3-root-and-persistence.md](n3-root-and-persistence.md), [ap-entry-surfaces.md](ap-entry-surfaces.md), [o4-air-unit-hardware.md](../o4/o4-air-unit-hardware.md) |
| `dji_blackbox` `log_expo_generate_todo_list` / `log_expo_sub_process_task_entry` | log path/filename embedded unquoted in `busybox tar -cf - %s \| pv -f 2>%s \| pigz -p 2 > %s` via `fork`/`execl(sh)` | present `0900`/`1000`/`1300`; whitelist gates `19/31` input but this builder is not itself whitelist-checked | present `1400`/`1600` (same builder in decomp) | **present** (decompiled `log_expo_sub_process_task_entry`, `bb_event_cb_log_export_select`) | not locally verified | **HYPOTHESIS** second-order filename→shell sink; requires ability to influence exported log path/filename (e.g. writable log/SD directory). [zv900-ghidra-pass.md](../firmware/zv900-ghidra-pass.md) labels this G2 `host dji_blackbox` second-order sink. |
| `dji_blackbox` `19/30`-family export start / `bb_event_cb_log_export_start` | unquoted `rm -rf %s`, `mkdir -p %s`, `cp %s %s`; spawns `dji_ftpd` | present; path comes from log-exporter config object, not DUML payload | present | present | not locally verified | **HYPOTHESIS** only if config/JSON path is writable/attacker-controlled; `start dji_ftpd` is root but ftpd login fails (`/etc/ftp.conf` absent). [ap-entry-surfaces.md](ap-entry-surfaces.md) |
| `dji_blackbox` `log_handle_task_for_pigz` / `log_handle_task_for_async_resp` | `busybox tar -cf - %s ...` using log path | `0900` path unvalidated; `1000`+ covered by parse/async whitelist gates | covered by whitelist gates | different codebase (no `log_path` `%s`; todo-list path remains) | not locally verified | **STATIC**; closure relies on whitelist gates and no way to mutate validated global between gate and task. |
| `dji_blackbox` `bb_log_download_element_handler` / `bb_log_copy_element_handler` | unquoted `ftpget`, `cp %s %s`, `rm -rf %s/*`, `tar` from log-download config/list | present all N3 builds | present | present | not locally verified | **HYPOTHESIS** second-order/config-driven; fields not direct DUML caller string in inspected code. |
| `sys_perf_monitor` rotation compressor | unquoted `busybox tar -zvcf %s/%s -C %s %s`; scans `ktop.log.*` in `/blackbox/system/sys_perf/{0..3}` | all N3 builds identical binary (`85bd05f0...`); root hook transport live (`0900`, `1000`, `1300`) | G3 `1400`/`1600` same `c3a570eb...` binary; live `sys_perf` pivot/hook transport | G2 uses `/system/bin/sys_perf_monitor.sh`; 2026-09-05 hooks in dirs 0–2 did not fire while index 4 active | not documented for O4 | **STATIC + LIVE** on N3/G3; arming all 4 dirs survives cold boot on N3; this is a filename→shell sink, not the CVE-133716 caller-string path. [n3-root-and-persistence.md](n3-root-and-persistence.md), [g3-root-and-comparison.md](g3-root-and-comparison.md) |
| `dji_sys` SWARM `0x54/0x30` md-upgrade | unzips `/blackbox/system/md_upgrade.zip` and root-executes `md_upgrade/upgrade_script.sh`; no signature/whitelist | present all N3 builds (sink unchanged `0900`..`1300`) | not independently mapped/verified | unverified | attack-plan candidate (`libeagle_md_up.so` family) | Host-reachability gap already documented; needs planted zip and event trigger. [n3-permaroot-hunt.md](n3-permaroot-hunt.md) |
| `dji_agent` internal script upgrade | `/data/upgrade/temp.zip` → `tar -xvf` → `upgrade.sh` | present and unchanged all N3 builds | not verified | not verified | not verified | Transport/framing gap previously noted; [n3-permaroot-hunt.md](n3-permaroot-hunt.md) |
| `dji_config_store` DCS file server (`0x8e` `msg_send` + `0x50/0x10` subcmd 2/8) | imported tar with `./../../../` path traversal; lands hooks in `/data/dji` + `/blackbox/system/sys_perf` | N3 `1000`/`1300` **LIVE** root path; `0900`/`1100` code present/unchanged (`1100` static only) | not verified | not verified | not verified | Path traversal, not shell metachar injection; [n3-permaroot-hunt.md](n3-permaroot-hunt.md), [selinux-and-injection.md](selinux-and-injection.md) |
| G2 `dji_network` SSID (`07/08`) | SSID interpolated unescaped into shell command in wireless handler; `/data/enable_uvc` persistent root ADB marker | not applicable (different handler/build) | not applicable | **LIVE/public** on `01.05` and bench `01.12`/`19109`; `01.14` reported patched | not applicable | Separate G2 command-injection vector; not `dji_blackbox`. [zv900-goggles2-recon.md](zv900-goggles2-recon.md), [pigeon-zv900-architecture.md](../sdr/pigeon-zv900-architecture.md) |
| `dji_glasses` debug script hook (`debug_open_script` / `gs_debug_trigger_script`) | builds `./bin/<n>.sh` for `n<6` and calls `apputil::system()` | present/unchanged `0900`..`1300`; no `debug_script_*` files in read-only `/system` | present/unchanged | present/analogous | not verified | **HYPOTHESIS** latent; no stock file/host path found. [zv300-1100-1300-plaintext.md](../firmware/zv300-1100-1300-plaintext.md), N3 `1300` coverage |
| `dji_ftpd` (port 21 when started) | root FTP daemon; `build_path` rejects `..`/`//` and confines to `/blackbox`; auth reads `/etc/ftp.conf` | binary present/changed in `1300`; `/etc/ftp.conf` absent → login fails 530 | analogous; not new auth bypass found | not verified | not verified | File/path handler but not a confirmed command injection; `dji_blackbox` can spawn it as root via export-start (`19/30`). [ap-entry-surfaces.md](ap-entry-surfaces.md) |

**Important scoping note:** the whitelist added in N3 `1000`+ / G3 `1400`+
closes the direct `19/31` caller-path injection, but it does **not** replace
the other filename/path sinks above (`sys_perf_monitor`, `log_expo_generate_
todo_list`/`tar` builder, SWARM md-upgrade, DCS tar traversal). Those have
different preconditions (writable `/blackbox` files, sys_perf hook plant,
SWARM trigger, DCS file-server reachability) and should remain separate
findings.

---

## 5. Open gaps and next gates

1. **Mini 4 Pro comparison artifact:** obtain an owned/locally analyzed Mini 4
   Pro `0600..1100` `dji_blackbox` and `vendor_sepolicy.cil` if a binary-level
   comparison is required; today its facts are external-only.
2. **O4 `29696` static artifacts:** extract its AP `system`/`vendor` (policy
   CIL, `dji_blackbox` binary) to replace the live-only whitelist/policy
   observations and confirm the exact root-shell SELinux domain.
3. **G3 `/dev/mem` write-path static check:** disassemble G3 `1400`/`1600`
   `write_mem`/`mmap_mem` and DT `dji,address_limit` ranges to determine
   whether `CONFIG_DJI_STRICT_MEM` covers the direct `write()` path and whether
   `selinux_state` is inside a blocked range; only then consider a bounded
   read-only check. Do not write the enforcing byte.
4. **G2 `/dev/mem` kernel check:** derive `selinux_state`/`write_mem` behavior
   from the G2 `19109` kernel image and validate only with a single bounded
   read if a new gate authorizes it; never use the unverified wtfos address
   `0xFBCE78` or bulk `/dev/mem` copies.
5. **Second-order `tar` sinks:** audit whether any unprivileged/DUML-reachable
   flow can create files with shell metacharacters in the exported log path
   (`log_expo_generate_todo_list` / `sys_perf_monitor`) on G2/G3/N3/O4; if so,
   that is a separate root command-injection class not fixed by the `19/31`
   caller whitelist.

---

## 6. References

- [Mini 4 Pro TEE chain and bootloader boundary](mini4pro-tee-and-bootloader.md) — external CVE-2026-133716..19 baseline and scope limits.
- [DJI kernel subsystems and `/dev/mem` gates](dji-kernel-subsystems.md) — config matrix, `DEVMEM_ADDR_LIMIT`/`DJI_STRICT_MEM` code and G3/N3 cross-check.
- [Runtime SELinux permissive surface](runtime-permissive-surface.md) — N3/G3 live `/dev/mem`, SELinux policy and G3 live applicability.
- [N3 root entry (`dji_blackbox` RCE)](n3-root-and-persistence.md) and [AP entry surfaces](ap-entry-surfaces.md) — `19/31` live and `1000` whitelist.
- [G3 root and comparison](g3-root-and-comparison.md) — G3 `1400`/`1600` sanitization and live root/permissive evidence.
- [O4 Air Unit hardware](../o4/o4-air-unit-hardware.md) and [O4 attack plan](o4-airunit-attack-plan.md) — unfiltered `19/31`, O4 `selinux_state` flip and safety caveats.
- [ZV900 firmware matrix](../firmware/zv900-firmware-matrix.md), [ZV900 Ghidra pass](../firmware/zv900-ghidra-pass.md), [ZV900 recon](zv900-goggles2-recon.md) — G2 `19109` binaries, policy, SSID root vector and second-order log-export sink.
- [ZV300 post-closeout deep dives](../firmware/zv300-post-closeout-deep-dives.md) — N3 fw_verify/TA context and build-specific limits.
