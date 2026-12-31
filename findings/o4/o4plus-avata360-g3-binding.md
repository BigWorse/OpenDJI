# O4+ / Avata 360 radio variants and Goggles 3 non-binding aircraft

[O4 research](README.md) · [Scope additions](scope-additions.md) · [Link PHY](o4-link-phy.md) · [G3 radio matrix](../firmware/zv902-firmware-matrix.md) · [G3 MB route map](../protocol/g3-mb-route-map.md)

**Status:** public-source survey plus local G3 `01.00.1600` / build `38460` capture
inspection; no new live pairing or RF measurements. Public sources checked
2026-12-25. Vendor binaries and keys were not copied.

---

## 1. Scope

Questions addressed:

1. Why Goggles 3 lists O3 and O4 Air Units but Mini 3 Pro (O3), Mini 5 Pro
   ("O4+") and the Lito series are reported not to bind. Separate product/model
   allowlists, Sparrow2 radio-variant selection, PHY/waveform differences,
   pairing/security state and version gates.
2. What "O4+" means for Avata 360 versus O4 Pro / O4 Lite: public product, FCC,
   firmware and radio-container evidence, and whether Mini 5 Pro's observed
   O4+ waveform can be assumed for Avata 360.
3. Which files/logs on G3 hold or reflect binding/product state, and what
   read-only bench steps distinguish the failure stage.

Terms are kept separate throughout:

- **Marketing link label** — `O3`, `O4`, `O4+` in DJI product documentation.
- **Radio variant / firmware folder** — Sparrow2 directories such as `wa520`,
  `wa530`, `za530_lite`, `za530_pro`, and `universal` / `wa030` on G3 `1600`.
- **FCC model / product code** — e.g. `MT5MFND25`, `DVN3NT`, `DGN12`.
- **DJI internal product type** — `uav_current_product_type` in `us_uav.db`
  (for example `140`, locally linked to Neo 2), distinct from `drone_type` /
  `sdr_id` in `dji.json` `support_type`.

---

## 2. Local evidence

Capture: local G3 SD OS read-only capture (2026-12-24; vendor files and raw pulls not committed)
(live `ro.build.version.incremental=38460`,
`ro.dji.build.version=10.00.67.17`, kernel `ab38460`, Oct 19 2026). The pulled
`pulls/device_info.json` instead reports `ZV902 01.00.14.00` /
`ZV902_E3T 10.00.62.24` (2026-06-09) with backup packages `zv902_2805_*`,
`zv902_1403_*`; this is stale/persisted metadata relative to the live `1600`
properties and should not be used alone as the active build.

### 2.1 G3 multi-type compatibility table

`/system/etc/dji.json` →
`sdrs_agent_service.configuration.multi_type_compatibility` (observed static):

- `status: 1`, `multi_type_default: "wa520"`, `pair_auto_switch: 0`,
  `switch_ap_mask: 0`.
- Firmware/NVRAM roots: `/vendor/modem_firmware/sparrow2/`,
  `/cali/sdr/nvram/`.
- `support_type` has 9 entries (`drone_type`, `sdr_id`, `drone_name`):

| `drone_type` | `sdr_id` | folder / nvram | Public radio-variant match (see §4.3) |
|---:|---|---|---|
| 94 | `0x8801` | `wa520` / `nvram_wa520` | Avata 2 |
| 90 | `0x8001` | `wa233` / `nvram_wa233` | Air 3 |
| 93 | `0x8601` | `wa140` / `nvram_wa140` | Mini 4 Pro |
| 80 | `0x2828` | `wm1695` / `nvram_wm1695` | unresolved publicly |
| 104 | `0xa601` | `wa521` / `nvram_wa521` | Neo |
| 113 | `0xbe01` | `za530_lite` / `nvram_za530_lite` | O4 Air Unit |
| 114 | `0xbc01` | `za530_pro` / `nvram_za530_pro` | O4 Air Unit Pro |
| 124 | `0x9e` | `wa020` / `nvram_wa020` | Neo 2 |
| 127 | `0x9f` | `wa530` / `nvram_wa530` | Avata 360 |

There is no `support_type` entry for Mini 3 Pro, Mini 5 Pro, Lito 1/X1 or
Air 3S. The G3 `1600` radio tree contains 11 variant directories
(`wa020`, `wa030`, `wa140`, `wa233`, `wa520`, `wa521`, `wa530`, `wm1695`,
`za530_lite`, `za530_pro`, `universal`); `dji.json` omits `wa234` (present in
`0300`), `wa030` and `universal`. The static list is therefore not an exhaustive
inventory of shipped radio images. See [G3 radio matrix](../firmware/zv902-firmware-matrix.md)
and [1600 radio analysis](../firmware/zv902-1600-radio.md).

### 2.2 `/data/us_uav.db` and `device_info.json`

`pulls/us_uav.db` (SQLite 3, 16 KiB) has one table:

```sql
CREATE TABLE user_settings_kv(name TEXT PRIMARY KEY, value INTEGER);
-- row: ('uav_current_product_type', 140)
```

Local N3 evidence in [`../protocol/neo2-rc3-spoof.md`](../protocol/neo2-rc3-spoof.md)
links a live Neo 2 link to aircraft identity prefix `UAV-common_UAV-WA020-...`
and `uav_current_product_type = 140`. Treat `140` as **Neo 2 / WA020**, not
Mini 5 Pro, and do not confuse it with `drone_type=124` in `dji.json` (two
different identifiers). The capture retains the last current product type; it
is a state candidate to diff around pairing attempts, not proof that a target
aircraft was recognised.

`pulls/device_info.json` contains module/version and backup-package state
(`CPLD 22.11.11.52`, `ZV902_E3T 10.00.62.24`, `ZV902_GFSK 48.00.00.84`,
backup package names/MD5s). `pulls/device_newest_version.txt` contains
`wm169`/`wm170`/`wm260`/`wa233`/`wa140`/`wa520` etc. version strings. These
look like persisted module/upgrade metadata, not a binding allowlist.

### 2.3 G3 files that may hold or reflect binding/product state

| Path | Observed / documented | Role and confidence |
|---|---|---|
| `/system/etc/dji.json` | Pulled in capture; `multi_type_compatibility` table above | Radio-variant/product compatibility selection; **observed static** |
| `/data/us_uav.db` | `user_settings_kv.uav_current_product_type = 140` | Current/last aircraft product type; **observed static / bench state candidate** |
| `device_info.json` (pulled; exact origin not retained) | Module versions and backup/package list; stale vs live `1600` | Upgrade/module state; **observed but origin unresolved** |
| `/blackbox/system/system.log` | Documented live DUSS48/6C/6F/70/73 streams; DUSS6F RC peer poll, DUSS6C pigeon state | Discovery, pairing, link and radio-switch events; **documented live in prior G3 work** |
| `/blackbox/system/upgrade.log` | Documented live DUSS63 compatible-check and device-register cycle | Version/module compatibility gate; **documented live** |
| `/vendor/modem_firmware/sparrow2/` + `/cali/sdr/nvram/` | Variant directories and hardlinked active root; `dji_sdrs_agent` `sa_switch_multi_firmware` log line | Which Sparrow2 variant becomes active; **documented static/live** |
| `/blackbox/flight*/sdrs/S2Whole-*.log`, `/blackbox/df00/*`, `kmsg.log` | Sparrow2 die logs and kernel/USB events | Radio boot/tune/scan evidence; **documented live** |
| `/data/dji/cfg/` | Capture shows only `debug_log`, `media_created`, `top.cfg` | No binding state observed |
| `us.db`, `nfz.db` | **Not present in this capture** | Names suggest local user-settings / fly-safe SQLite stores, but G3 path and binding relevance are **unresolved**; inventory before relying on them |

---

## 3. Public sources

| Source | Confidence | Relevant claims | License / reuse |
|---|---|---|---|
| [DJI Goggles 3 FAQ](https://www.dji.com/goggles-3/faq) | Primary vendor claim | Products usable with G3: Avata 2, Air 3, Mini 4 Pro, O4 Air Unit Series, O3 Air Unit, Neo. No Mini 3 Pro, Mini 5 Pro or Lito | Proprietary vendor page; linked/cited only |
| [DJI Goggles 3 specs](https://www.dji.com/goggles-3/specs) | Primary vendor claim | Goggles auto-select corresponding firmware to match aircraft video-transmission specification; Avata 2 = O4 | Proprietary |
| [G3 release notes PDF, 2026-12-24](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261224/DJI_Goggles_3_Release_Notes_EN.pdf) | Primary vendor claim | `0300` adds O3 Air Unit; `0400` Neo; `0700` O4 Air Unit / Pro; `1000` Neo 2; `1300` Avata 360; latest `1700` is fixes. No Mini 3 Pro, Mini 5 Pro or Lito entry | Proprietary PDF; cited only |
| [G3 Consumer Drones and Goggles Compatibility Information v1.0](https://dl.djicdn.com/downloads/Compatibility_Information_Goggles_3/20240411/Consumer_Drones_and_Goggles_Compatibility_Information(for_Goggles_3)_EN.pdf) | Primary vendor claim | Compatibility table lists Air 3 and Mini 4 Pro (Avata 2 handled separately); no Mini 3 Pro / Mini 5 Pro / Lito | Proprietary PDF; cited only |
| [DJI Mini 5 Pro specs](https://www.dji.com/mini-5-pro/specs) | Primary vendor claim | Video transmission `O4+`; 4 antennas 2T4R; FCC 20 km; 10 MB/s download with RC-N3 or RC 2 | Proprietary |
| [DJI Mini 5 Pro FAQ](https://www.dji.com/mini-5-pro/faq) and [release notes PDF](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/mini-5-pro/RN/20261216/DJI_Mini_5_Pro_Release_Notes_EN.pdf) | Primary vendor claim | FAQ discusses RC 2; release notes list only RC 2 / RC-N3 / RC-N2 / RC Pro 2, no goggles compatibility | Proprietary |
| [DJI Mini 5 Pro user manual](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/mini_5_pro/UM/DJI_Mini_5_Pro_User_Manual_en.pdf) | Primary vendor claim | Models `MT5MFND` (C0) and `MT5MFNDC` (C1); compatibility section points to website | Proprietary |
| [DJI Avata 360 specs](https://www.dji.com/avata-360/specs) and [FAQ](https://www.dji.com/avata-360/faq) | Primary vendor claim | `O4+`; 4 antennas 2T4R; max communication bandwidth 40 MHz; FCC 20 km; compatible goggles Goggles 3 / Goggles N3 (with Motion 3 or FPV RC 3); one-to-one binding with 20-flight grace for an unbound controller | Proprietary |
| [DJI Avata 360 release notes PDF, 2026-12-24](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/avata-360/RN/20261224/DJI_Avata_360_Release_Notes_EN.pdf) | Primary vendor claim | Lists supported DJI Goggles 3 (`1700` current) and Goggles N3 (`1500` current) firmware alongside aircraft `1000` | Proprietary |
| [DJI Avata 360 user manual](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/avata-360/UM/20260623/DJI_Avata_360_User_Manual_en.pdf) | Primary vendor claim | Models `DVN3NT` / `DVN3XT` | Proprietary |
| [DJI Lito X1 specs](https://www.dji.com/lito-x1/specs), [FAQ](https://www.dji.com/lito-x1/faq), [Lito 1 specs](https://www.dji.com/lito-1/specs), [FAQ](https://www.dji.com/lito-1/faq) | Primary vendor claim | Both are **O4**, not O4+: 2 antennas (1T2R); 15 km IC / 8 km CE / 8 km SRRC/MIC; compatible controllers RC-N3, RC 2, RC-N2; no goggles listed | Proprietary |
| [FCC ID SS3-MT5MFND25](https://fccid.io/SS3-MT5MFND25) (Mini 5 Pro) | Public regulatory record (mirror) | Filing 2025-05-21; SRD 2x2 MIMO bandwidth 10/20/40/60/80 MHz; model MT5MFND25; WLAN 20/40/80 MHz | Public record/mirror; cited only |
| [FCC ID SS3-DVN3NT](https://fccid.io/SS3-DVN3NT) (Avata 360) | Public regulatory record (mirror) | Filing 2025-11-19; composite device; SRD 10/20/40/60/80 MHz (2.4 G grant) / 10/20/40/60/80 MHz (5 G); exhibit filename `Operation Description_WA530` | Public record/mirror |
| [FCC ID SS3-DGN12](https://fccid.io/SS3-DGN12) (Lito 1) | Public regulatory record (mirror) | Grant 2025-12-11; 10/20/40/60 MHz (2.4 G) / 10/20/40/60/80 MHz (5 G) | Public record/mirror |
| [FCC ID SS3-MT3M3VD](https://fccid.io/SS3-MT3M3VD) (Mini 3 Pro) | Public regulatory record (mirror) | Filing 2022-05-12; models `MT3M3VD` / `MT3M3VZ`; 2.4 GHz and 5.8 GHz SDR/WLAN test reports | Public record/mirror |
| [FCC ID SS3-CZ3SCL24](https://fccid.io/SS3-CZ3SCL24) (Air 3S), [SS3-QF3W4K23](https://fccid.io/SS3-QF3W4K23) (Avata 2), [SS3-QFP2AS22](https://fccid.io/SS3-QFP2AS22) (O3 Air Unit), [SS3-DEP125](https://fccid.io/SS3-DEP125) (Neo 2) | Public regulatory record (mirror) | Radio-variant document-text cross-checks (`WA234`, `WA520`, `WA020` respectively; O3 Air Unit page does not expose a variant name) | Public record/mirror |
| [DJI O4 Air Unit / Pro FCC IDs](https://fccid.io/search.php?q=DJI+O4+Air+Unit) | Public regulatory record (mirror) | O4 Air Unit `SS3-DF3L290424`; O4 Air Unit Pro `SS3-DF3P290424` | Public record/mirror |
| [huangjiansheng321-cloud/dji-drone-ocusync-research](https://github.com/huangjiansheng321-cloud/dji-drone-ocusync-research) | Public third-party claim / external capture | Air 2S O3: 30.72 MS/s, FFT 2048, 15 kHz, 1201 active bins, dual 601-ZC comb. Air 3S O4: FFT 1024, 30 kHz, 601 bins, single 601-ZC. Mini 5 Pro O4+: FFT 2048, 15 kHz, 1201 bins, 1201-ZC multi-reference. Explicitly receiver-script working parameters, not DJI spec | No license file observed in repo; README says independent/WIP; no code or data copied |

---

## 4. Findings

### 4.1 Official G3 compatibility gap

Primary vendor sources define a narrow list, not "any O3/O4 aircraft":

- G3 `01.00.0300` says **"Added support for DJI O3 Air Unit"**, not Mini 3
  Pro or "all O3 aircraft". G3 FAQ/compatibility lists include O3 Air Unit but
  exclude Mini 3 Pro.
- G3 supports several O4/O4+ aircraft and units: Avata 2 (`wa520`), Air 3
  (`wa233`), Mini 4 Pro (`wa140`), Neo (`wa521`), Neo 2 (`wa020`), O4 Air
  Unit/Pro (`za530_lite`/`za530_pro`), and Avata 360 (`wa530` from G3 `1300`).
- Mini 5 Pro is marketed as O4+ but has no G3 release-note entry, no G3 FAQ
  listing and no goggles in its own release notes (only RC 2 / RC-N3 / RC-N2 /
  RC Pro 2). Its FCC filing shows a 2x2 MIMO SRD with up to 80 MHz bandwidth
  modes.
- Lito 1 and Lito X1 are **O4**, not O4+, with 2 antennas (1T2R). Their FAQs
  list only RC-N3 / RC 2 / RC-N2, no goggles. "O4" marketing alone therefore
  does not explain their non-binding; product/radio-variant support is the
  differentiator.
- Mini 3 Pro is an O3 aircraft (FCC models `MT3M3VD`/`MT3M3VZ`), but the G3
  O3 entry is explicitly the O3 **Air Unit**. Public docs do not explain the
  air-side difference (chipset/protocol/product identity/allowlist).

**Confidence:** vendor exclusion primary/public; the internal mechanism for
Mini 3 Pro is **unresolved**.

### 4.2 O4+ is not one radio variant or one waveform

- Avata 360 is officially O4+, supported by G3 from `01.00.1300`, and its FCC
  operational-description exhibit is named `Operation Description_WA530`.
  G3 `dji.json` already maps `drone_type=127` / `sdr_id=0x9f` to the `wa530`
  radio folder. G3 `1300` adds `wa530`; G3 `1400` keeps it; G3 `1600` changes
  its AP/CP/CP2/DSP/L1C payloads and adds `L1C3` (shared shape with new
  `universal`/`wa030`). So Avata 360's O4+ maps to a radio variant G3 knows.
- Mini 5 Pro is also officially O4+, but is not in G3's compatibility lists or
  release notes. The only public PHY observation is for Mini 5 Pro:
  15 kHz SCS / 2048 FFT / 1201 active bins / 1201-ZC, versus Air 3S O4
  30 kHz / 1024 FFT / 601 bins / 601-ZC (external receiver-script parameters,
  not vendor spec).
- No public Avata 360 PHY capture was found. Therefore Mini 5 Pro's 15 kHz /
  2048 FFT waveform must **not** be assumed to be the Avata 360 waveform.
  Avata 360 may share the `wa530` radio branch while Mini 5 Pro uses another
  variant/branch; whether "O4+" denotes a PHY generation, a product/region
  branch, or both remains **unresolved**.

### 4.3 Radio-variant mapping from local table + public FCC evidence

| Folder | G3 `drone_type` | Public product match | Evidence confidence |
|---|---:|---|---|
| `wa520` | 94 | Avata 2 | FCC `SS3-QF3W4K23` document text match `WA520`; G3 adds Avata 2 at launch |
| `wa233` | 90 | Air 3 | FCC `SS3-EB3WBC2303` document text match `WA233` |
| `wa140` | 93 | Mini 4 Pro | FCC `SS3-MT4MFVD23` document text match `WA140` |
| `wm1695` | 80 | unresolved | No public FCC document match found; G3 `1600` documents native `wm1695` units |
| `wa521` | 104 | Neo | FCC `SS3-DN1A062624` document text match `WA521` |
| `za530_lite` | 113 | O4 Air Unit | FCC `SS3-DF3L290424`; local live product `ZA530_LITE` |
| `za530_pro` | 114 | O4 Air Unit Pro | FCC `SS3-DF3P290424`; G3 root/`za530_pro` radio identity |
| `wa020` | 124 | Neo 2 | FCC `SS3-DEP125` / `SS3-DEN225` document text match `WA020`; local N3 Neo 2 product type `140` |
| `wa530` | 127 | Avata 360 | FCC `SS3-DVN3NT` exhibit filename `Operation Description_WA530`; G3 `1300` adds Avata 360 and `wa530` |
| `wa234` (0300 only, absent later) | — | Air 3S | FCC `SS3-CZ3SCL24` document text match `WA234` |
| `universal`, `wa030` (1600 only) | — | unresolved | New G3 `1600` variants; not in `dji.json` `support_type`; possible new-aircraft variants but unproven |

FCC document-text matches are public-claim evidence (searched via fccid.io);
they do not prove G3 binds that product unless vendor compatibility and radio
selection also agree.

### 4.4 Product / model / FCC quick matrix

| Product | Link label | FCC ID | Model / product code | Public radio-relevant facts |
|---|---|---|---|---|
| Mini 3 Pro | O3 | `SS3-MT3M3VD`, `SS3-MT3M3VZ` | `MT3M3VD` / `MT3M3VZ` | 2022 filing; not in G3 lists; G3 O3 support names O3 Air Unit only |
| Mini 4 Pro | O4 | `SS3-MT4MFVD23` | `MT4MFVD23` | G3 supported; `wa140` match |
| Mini 5 Pro | O4+ | `SS3-MT5MFND25` | `MT5MFND` / `MT5MFNDC` | 4 antennas 2T4R; FCC SRD 2x2 MIMO 10/20/40/60/80 MHz; no goggles in release notes |
| Air 3 | O4 | `SS3-EB3WBC2303` | `EB3WBC2303` | G3 supported; `wa233` match |
| Air 3S | O4 | `SS3-CZ3SCL24` | `CZ3SCL24` | 2x2 MIMO SRD 10/20/40/60/80 MHz; `wa234` match; not in G3 FAQ |
| Avata 2 | O4 | `SS3-QF3W4K23` | `QF3W4K23` | G3 supported; `wa520` match |
| Neo | O4 | `SS3-DN1A062624` | `DN1A062624` | G3 supported from `0400`; `wa521` match |
| Neo 2 | O4 | `SS3-DEP125` / `SS3-DEN225` | `DEP125` / `DEN225` | G3 supported from `1000`; `wa020`; product type `140` |
| Avata 360 | O4+ | `SS3-DVN3NT` | `DVN3NT` / `DVN3XT` | 4 antennas 2T4R; max 40 MHz comm bandwidth; FCC SRD 10/20/40/60/80 MHz; WA530; G3/N3 supported |
| Lito 1 | O4 | `SS3-DGN12` | `DGN12` | 2 antennas 1T2R; 15 km IC / 8 km CE; FCC bandwidth 10/20/40/60/80 MHz; no goggles listed |
| Lito X1 | O4 | not found on fccid.io at survey time | — | 2 antennas 1T2R; O4; no goggles listed |
| O3 Air Unit | O3 | `SS3-QFP2AS22` | `QFP2AS22` | G3 supported from `0300`; no public radio-folder name exposed in FCC text |
| O4 Air Unit | O4 | `SS3-DF3L290424` | `DF3L290424` | `za530_lite`, `CP2 0xbe01`, modem product `0xb10000`, AP `0xb20000` |
| O4 Air Unit Pro | O4 | `SS3-DF3P290424` | `DF3P290424` | `za530_pro`, `CP2 0xbc01`, G3 root radio identity |

### 4.5 Separating the binding failure hypotheses

Local static evidence supports a **radio-variant/product-compatibility split**
before assuming a security bypass:

1. **Model identity / allowlist + variant selection** — G3 has an explicit
   `drone_type`/`sdr_id` → Sparrow2 folder table, `pair_auto_switch: 0`, and
   vendor documentation says goggles auto-select matching firmware per
   aircraft. Mini 3 Pro, Mini 5 Pro and Lito are absent from vendor G3
   compatibility and from the observed `support_type` table. If the target's
   aircraft identity/radio variant is not accepted, binding can fail before
   any useful link starts.
2. **Radio/PHY/variant** — Lito is O4 but not listed; Mini 5 Pro's observed
   O4+ PHY differs from Air 3S O4; Avata 360's WA530 is already in G3. So
   "O3 vs O4 vs O4+" alone is not a sufficient explanation. Which variant
   Mini 5 Pro or Lito uses is not public.
3. **Pairing/security state** — Avata 360 FAQ documents one-to-one binding and
   a 20-flight unbound-device grace; Mini 5 Pro/Lito/Mini 3 Pro public docs do
   not give equivalent G3 pairing behavior. Not yet isolated by capture.
4. **Version gates** — G3 `upgrade.log` DUSS63 compatibility cycle and module
   IDs must be checked on both sides. G3 `1600` added `universal`/`wa030`
   without naming products; latest G3 `1700` is fixes-only. Do not assume a
   G3 `1600` variant exists for a target simply because a directory exists.

**Caution on `us_uav.db`:** the observed `140` records Neo 2/WA020 per local
N3 evidence; it is not evidence of Mini 5 Pro recognition. Diffing this value
across controlled pairing runs is still useful.

---

## 5. Concrete G3 bench experiments

All steps read-only first; take a verified backup before any G3-side change.
Do not spoof Remote ID or flight-control identity. Keep vendor binaries and
keys out of the repo.

### E0 — Baseline inventory and file location

On rooted G3 (same `38460` build first; repeat later on public `1700` if
available):

- Record live identity: `getprop ro.build.version.incremental`,
  `ro.dji.build.version`, kernel, slot, `dji.goggles.mode`.
- Hash and save `dji.json` (including `multi_type_compatibility`), the pulled
  `device_info.json`, and baseline `/data/us_uav.db`.
- Inventory databases/logs read-only:
  ```sh
  find /data /blackbox /system -maxdepth 4 \
    \( -name '*.db' -o -name 'upgrade.log*' -o -name 'system.log*' \) 2>/dev/null
  ls -la /vendor/modem_firmware/sparrow2 /cali/sdr/nvram
  ```
  Explicitly confirm whether `us.db` and `nfz.db` exist and their paths; this
  capture did not include them.
- Record current log sizes/timestamps (`/blackbox/system/system.log`,
  `/blackbox/system/upgrade.log`) and take read-only copies. Pull
  `/data/us_uav.db` with `adb exec-out cat` (avoid opening SQLite writable on
  device) and inspect with `sqlite3` on host:
  ```sql
  SELECT name, value FROM user_settings_kv;
  ```
- Record `/vendor/modem_firmware/sparrow2` root target/inode relations and
  `dji_sdrs_agent` log lines for `sa_switch_multi_firmware`/multi-type
  switching.

### E1 — Known-supported controls on the same G3 build

Pair/attach controls one at a time, capturing E0 baseline deltas each time:

- Neo 2 (`WA020`; expect `uav_current_product_type=140` in this capture).
- Avata 360 (`WA530`) if available; record whether G3 selects `wa530` and
  which `L1C3`/radio build is active.
- O4 Air Unit (`za530_lite`, `CP2 0xbe01`) and/or O4 Air Unit Pro
  (`za530_pro`, `CP2 0xbc01`).
- Optionally Avata 2 (`wa520`), Air 3 (`wa233`), Mini 4 Pro (`wa140`).

For each, save before/after `us_uav.db`, `system.log` and `upgrade.log` line
windows, and active radio folder. This gives the normal discovery, pairing and
variant-selection signature for comparison.

### E2 — Non-binding target attempts

For Mini 3 Pro, Mini 5 Pro and Lito 1/X1 separately, on the **same G3 build**:

- Props off / bench, aircraft and goggles updated to current public firmware;
  note both builds and device models.
- Capture before/after `us_uav.db`; marker-separated windows of
  `/blackbox/system/system.log` and `upgrade.log` around the attempt, plus
  G3 UI: whether the model appears under aircraft switch/Status, whether
  linking starts, any error/timeout, and whether a live image ever appears.
- Keep DUSS63 (`upgrade.log`) and DUSS48/6C/6F/70/73 (`system.log`) timestamps
  aligned. `tools/controllers/rc_watch.sh` only covers RC/pigeon events; use
  direct read-only log tails/filters for pairing/radio events.
- Record whether `/vendor/modem_firmware/sparrow2` active variant or the
  selected `wa*` folder changes, and whether any `sa_switch_multi_firmware`
  line names a variant for the target.

### E3 — Classify exact failure stage

| Observation | Stage to record |
|---|---|
| Target never appears in aircraft selection/Status and no target peer/radio events in `system.log` | Discovery / model identity before pairing |
| Target selectable, then DUSS63 compatibility/version check rejects | Version / compatible-check gate |
| Pairing starts, then fails in key/security bind exchange | Pairing/security state |
| Pairing/identity accepted but no sustained image, or Sparrow2 variant mismatch/tune fail | Radio variant / PHY |

Do not advance to any G3-side change until the stage is pinned down with both
sides' builds and logs.

### E4 — Passive RF/PHY comparison (no G3 TX)

With existing G3 RXDFE/I/Q tools (read-only capture, no TX):

- Record the target aircraft's band/channel and burst timing in an open/bench
  setup; compare FFT/SCS/ZC structure against the Mini 5 Pro O4+ observation
  (15 kHz / 2048 / 1201-ZC) and Air 3S O4 observation (30 kHz / 1024 / 601-ZC).
- For Avata 360 specifically, capture its O4+ waveform/bandwidth and compare
  with Mini 5 Pro. Do not infer Avata 360 PHY from Mini 5 Pro without this
  capture.
- If an Avata 360 binds to G3, record which G3 `wa*` folder and radio payload
  version is active during the live link.

### E5 — Avata 360 versus O4 Pro/Lite radio metadata

Aircraft-side, metadata only (no binaries or keys copied):

- Record `iProduct`/model, `dji.json` radio fields, module `0802` name/version,
  radio container names/sizes/hashes, CP2 capability ID and whether `L1C3` or
  similar extra chunks are present.
- Compare against known O4 Lite `za530_lite` (`CP2 0xbe01`, modem product
  `0xb10000`, AP product `0xb20000`) and O4 Pro `za530_pro` (`CP2 0xbc01`),
  and G3 `wa530` (`dji.json sdr_id 0x9f`; G3 `1600` adds `L1C3`).
- Decide whether `wa530`/Avata 360 is a relinked/derived O4 generation or a
  distinct CP/L1C generation; record hashes only.

### E6 — Attribute G3 `1600` `universal` and `wa030`

- During E2 attempts, check whether any target causes selection or logging of
  `universal` or `wa030` (or a new `sdr_id`/`drone_type` not in the observed
  nine-entry table).
- Only then compare their static container/function differences (all new
  AP/CP/CP2/DSP/L1C chunks, shared `L1C3` shape) with aircraft-side radio
  metadata if available. Do not label them Mini 5 Pro/Lito by timing alone.

---

## 6. Open questions

1. Which Sparrow2 radio variant does Mini 5 Pro use? Is it `wa030`,
   `universal`, or a variant absent from G3 `1600`? (Unresolved publicly and
   locally.)
2. Which radio variant do Lito 1 and Lito X1 use? They are O4 1T2R, yet not in
   G3 compatibility; is the gap variant selection, product identity or both?
3. Does G3 `1600` `universal` / `wa030` correspond to any named consumer
   aircraft (Lito, Mini 5 Pro, or another product), and why are they absent
   from `dji.json` `support_type`?
4. What air-side difference prevents Mini 3 Pro from using G3's O3 support
   that the O3 Air Unit has? Public docs only scope G3 support to the O3 Air
   Unit.
5. Does Avata 360's O4+ waveform match Mini 5 Pro's 15 kHz / 2048 FFT
   observation, or is O4+ a label spanning multiple radio branches (`wa530`
   versus Mini 5 Pro's unknown variant)?
6. What is the exact failure stage and log signature for each non-binding
   target on G3 build `1600`/`1700`? Are `us.db` / `nfz.db` present on G3 and
   do they carry binding/account/region state?
7. What are the real `drone_type`/product-type IDs for Mini 3 Pro, Mini 5 Pro
   and Lito? `uav_current_product_type=140` is currently evidenced for Neo 2
   (`WA020`), not these targets.
8. Is binding also gated by account/region/firmware compatibility windows
   independent of radio variant (for example the one-to-one binding rule
   documented for Avata 360)?
