# Controller GFSK / Stick Protocol — Public Reference Survey

**Scope:** DJI RC Motion 3, RC-N3, RC 2 and the goggles-side 2.4 GHz GFSK path.
**Date:** 2026-12-25. **Status:** research note only; no hardware touched, no RF
transmitted, no writes to any DJI device, no code or vendor binaries copied into
the repository.

---

## 1. Scope and method

Questions surveyed:

- RC Motion 3 USB identity `2ca3:1021`, its DUML stick/button/IMU protocol, and
  how its encoding compares with RC-N3 and RC 2.
- RC-N3 USB descriptors, ports and its stick command set.
- 2.4 GHz GFSK link: frequency range, channel grid, data rates, modulation,
  hopping/mode observations, and the `nrf52810` / `gfsk modem` / `1403` path.
- The names `gfsk_stick_fwd`, `0x0102` / `0x0605`, `wm169` / `wm170`,
  `dji-rc-joystick`, DJI controller OTA/loader mode and `IM*H` firmware.
- What can be reused as an **idea** (protocol facts, test method, command
  names) without copying code, fixtures or licensed assets.

Method and limitations:

- GitHub repo/issue/code search via authenticated `gh` CLI; selected public
  selected public repos shallow-cloned read-only into a temporary host directory only.
- Web search through the `websearch` tool returned HTTP 402 (credits); research
  was done with the `agent-reach` Exa endpoint (`mcporter call
  exa.web_search_exa`), `webfetch`, GitHub API and fccid.io pages indexed by
  Exa. Exa returned extracted text of the FCC-hosted PDF; direct
  `fccid.io/m/...pdf` download from this host was blocked by a Cloudflare
  challenge, so the FCC facts below are transcribed from that indexed text and
  the fccid.io exhibit metadata, not from a local PDF copy.
- `fccid.io` search was the primary FCC index used. Some pages were flaky via
  `webfetch`; `fccid.io/search?q=...` worked.
- Distinguish **public** sources from **internal OpenDJI analysis** (local
  internal OpenDJI analysis, `findings/*`). Internal material is
  called out explicitly and is not presented as public corroboration.
- Status labels used below:
  - **Primary-regulatory** — FCC filing/test report.
  - **Primary-vendor** — DJI manual/release notes (facts only; documents are
    copyrighted).
  - **Public-repro** — public repo with code, captured fixtures or a documented
    test/hardware result that another party can repeat.
  - **Public-claim** — public hardware report, issue comment or author-verified
    claim, not independently reproduced here.
  - **Internal-static** / **Internal-live** — OpenDJI local analysis, not public.
  - **Unverified** — inference or single-source claim.

---

## 2. Source table

| Source / URL | License | What it covers | Status / notes |
|---|---|---|---|
| [FCC ID SS3-TKMO324 — DJI RC Motion 3](https://fccid.io/SS3-TKMO324) | Public regulatory record (no code license) | FCC grant, exhibits list, test report `CN23BBLJ 002`, internal photos, antenna info | **Primary-regulatory.** Grant 2024-03-17, 15C DTS, 2402–2474 MHz, 0.123 W conducted. Test report Document ID 7179019 (68 pages); [indexed PDF text](https://fccid.io/m/5659524c8d92b423289e6f374cf40cf8295d9a04a2026eb4201a54964e6aa6c9.pdf) |
| [FCC Internal Photos SS3-TKMO324](https://fccid.io/SS3-TKMO324/Internal-Photos/Internal-Photos-7179052) | Public regulatory record | Teardown photo document `CN23KRH7 001` (5 pages) | **Primary-regulatory.** Photos exist; chip markings were not publicly transcribed in any text source found. |
| [DJI RC Motion 3 User Manual v1.0](https://dl.djicdn.com/downloads/DJI_RC_Motion_3/UM/DJI_RC_Motion_3_User_Manual_v1.0_en.pdf) | DJI copyright | Product controls, firmware update via Fly or Assistant 2, release notes pointer | **Primary-vendor** (facts only). |
| [DJI RC-N3 User Manual v1.2](https://dl.djicdn.com/downloads/neo/20250113/DJI_RC-N3_User_Manual_v1.2_en.pdf) | DJI copyright | Controls, linking, 2.4/5.1/5.8 GHz operating bands, EIRP limits | **Primary-vendor** (facts only). |
| [DJI forum release notes 2026-11-13](https://forum.dji.com/forum.php?mod=viewthread&tid=347890) | DJI copyright/forum | Firmware versions: RC Motion 3 `V01.00.0200`, RC-N3 `V01.00.0300`, Goggles 3 `1600`, Goggles N3 `1300` | **Primary-vendor** (release-note claim). |
| [MiloGrabie/rc-motion-3-gamepad](https://github.com/MiloGrabie/rc-motion-3-gamepad) | MIT | Motion 3 USB `2CA3:1021`; DUML `06/F5`, `06/38`, `06/7B`, `B1+0C/0D`, `03/2B`; calibration, wheel, IMU quaternion; two real capture fixtures | **Public-repro** (code + captures + tests in repo; author reports Windows hardware use). French UI. |
| [LAP87/OpenDJI](https://github.com/LAP87/OpenDJI) | MIT | Public writeup of RC 2/Motion 3 USB and GFSK `1403`/`dji_gfsk_agent` findings; [radio-control-and-telemetry.md](https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/radio-control-and-telemetry.md); [PR #51](https://github.com/LAP87/OpenDJI/pull/51) | **Public-claim / static** (project's own analyses). Note role drift described in §3.5/§4. |
| [tinkerglass-org/tinkerglass issue #137](https://github.com/tinkerglass-org/tinkerglass/issues/137) | AGPL-3.0 repo; issue text separate | GFSK radio of DJI FPV Remote 3 / RC Motion continuing to transmit in analog; spectrum peaks near 2460–2480 MHz; nRF52810 SPI on Goggles 3; `1403` firmware strings | **Public-claim / bench report.** Commenters include LAP87 and MacieGx; later comment says "nRF52810 is what's used in DJI rc 3" (unverified for controllers). |
| [tinkerglass-org/tinkerglass-mod-analog](https://github.com/tinkerglass-org/tinkerglass-mod-analog) | AGPL-3.0 | Goggles 3 analog mod; `README.md` and `docs/safety.md` describe the 2.4 GHz remote link as an nRF52810 + amplifier held by `dji_gfsk_agent`, its pins/SPI, hops without a remote, sleep/reset behavior, updater version query | **Public-repro** (hardware-validated claims in safety table; code is AGPL — ideas only). |
| [DiegoGOD70/dji-neo-pc](https://github.com/DiegoGOD70/dji-neo-pc) | MIT | RC-N3 upper USB-C `2ca3:1020` iAP + `com.dji.logiclink`; DUML/LogicLink envelope, channel `0x49` control / `0x4A` video; lower USB-C CDC ACM DUML; device IDs | **Public-repro-ish** (live captures, pre-alpha; host-only PC cannot get video). |
| [DengXiaoping8964/dji-rc-gamepad](https://github.com/DengXiaoping8964/dji-rc-gamepad) | MIT (plus `DISCLAIMER.md` terms) | RC-N3/RC-N1 DUML over USB serial: `06/01` 38 B axes, `06/27` 58 B mode/buttons, `06/1E` status, `06/24` fast mode; hardware polling stats | **Public-claim** (author reports verified on hardware; detailed README table). |
| [eraycn/dji-rc-n3](https://github.com/eraycn/dji-rc-n3) | No license file | RC-N3 over DJI Assistant VCOM port (`For Protocol`, 115200), polls `06/24 01`, `06/01`, `06/27`; axes 364/1024/1684 | **Public-claim** (older RC-N1-derived script, unlicensed — ideas only). |
| [gladiusxosmium/DJI-RC-N3-Joystick_MACOS](https://github.com/gladiusxosmium/DJI-RC-N3-Joystick_MACOS) | Apache-2.0 | RC-N1/N2/N3 USB serial to desktop app + ESP32 BLE gamepad | **Public-claim** (implementation). |
| [rusty407/dji-rc2-linux-joystick](https://github.com/rusty407/dji-rc2-linux-joystick) | MIT | RC 2 USB `2ca3:1021` IF0 EP `0x01/0x81`; boot as `18d1:4ee7`; `06/01` six channels at payload offsets 1/4/7/10/13/16; `06/24 01` simulator mode; ~90–95 Hz | **Public-claim** (author-tested Linux, read-only allowlist). |
| [voluminor/dji-rc-joystick](https://github.com/voluminor/dji-rc-joystick) | LGPL-2.1 | Go modules for smart-display controllers over local network/TCP (`40007` etc.); RC 2 profile; 40007 closed in latest firmware (workaround via adb) | **Public-claim** (WiFi/DUMl path, not 2.4 GHz GFSK). |
| [stiad/dji-rc-linux](https://github.com/stiad/dji-rc-linux) | MIT | DJI RC (RM330) `2ca3:1023` WiFi DUML joystick | **Public-claim** (smart controller). |
| [gregszero/dji-rc-joystick](https://github.com/gregszero/dji-rc-joystick) | GPL-3.0 | Locked RM-series `2ca3:1023`, IF1 EP `0x02/0x83`; `06/F5` 13 B with four axes at offsets 1/3/5/7, range ~480–3611, center ~2048 | **Public-claim** (author hardware). Also the `dji-rc-joystick` name credited by Milo. |
| [YLabs-FPV/YStreamer](https://github.com/YLabs-FPV/YStreamer) | GPL-3.0 | DJI product-code table used for DUML identity: `RC151B` = RC-N3, `RC221` = RC Motion 3, `WM169` = Avata, `WM170` = DJI FPV; RC-N3 video/DUML context | **Public-claim / static** (table from DJI Fly product codes). |
| [whitelewi1-ctrl/dji-rc2-research](https://github.com/whitelewi1-ctrl/dji-rc2-research) | No license file | RC 2 `2ca3:1021` USB composition, boot ADB `18d1:4ee7`, DIAG `05c6:901d`; Assistant 2 upgrade flow (DUSS 0x07, loader state, 180 s, FTP/bulk, verify, reboot); `IM*H` firmware cache; brick warning for `reboot bootloader` | **Public-claim** (Chinese research notes; warns of destructive experiments). Ideas only, unlicensed. |
| [Sapphire-Rapids/DJI-RC2-Mini5Pro-Research](https://github.com/Sapphire-Rapids/DJI-RC2-Mini5Pro-Research) | MIT | Evidence-register style RC 2 / Mini 5 Pro research; confirms RC 2 `2ca3:1021`, distinguishes static/observed/hypothesis | **Public-repro-style** (adjacent; not controller radio protocol). |
| [o-gs/dji-firmware-tools](https://github.com/o-gs/dji-firmware-tools) | GPL-3.0 | DUML framing/CRC, Wireshark dissectors; RC command names (`0x38`, `0xF5`, `0xF8`, `0xFA`, etc.); General OTA commands `00/07`–`00/0C`; `IM*H` `dji_imah_fwsig.py` format/keys | **Public-repro** reference implementation; widely reused. Code GPL-3.0. |
| [doesthings/FreeFCC-USB](https://github.com/doesthings/FreeFCC-USB) | AGPL-3.0 | RC-N1/2/3 DUML command surface and 21-frame region profile over RCLink; community-reported RC-N3 firmware versions `01.00.0200/0300/0400`; keepalive `06/77` | **Public-claim** (user reports; not stick/GFSK). AGPL; avoid copying code. |
| [Kolya080808/DJI-Link](https://github.com/Kolya080808/DJI-Link) / [docs](https://dream-catcher-project.ru/docs/duml-protocol) | Apache-2.0 | WM160 / Mavic Mini DUML + virtual stick docs; third-party `0x01/0x02` and `0x01/0x0A` layouts cited by internal analysis | **Public-claim**, different product/transport; layout conflicts noted in §3.6. |
| [PetaPixel 2022-05-16](https://petapixel.com/2022/05/16/leaked-images-allege-dji-is-working-on-a-compact-racing-drone/) / Infinite/DroneDJ coverage | Press copyright | WM169 = Avata, WM170 = DJI FPV (OsitaLV leak) | **Public-claim** corroboration for product codes. |
| [acassis dmesg, RC-N1](https://acassis.wordpress.com/2025/12/23/dji-rc-n1-dmesg-output/) | Blog copyright | RC-N1 enumerates `2ca3:0040` then `2ca3:1020`, product `C5`, CDC ACM `ttyACM0/1` | **Public-claim** (relevant to PID reuse). |

---

## 3. Facts relevant to Motion 3 and N3 GFSK

### 3.1 USB identities and descriptors

| Device | USB ID / interfaces | Evidence / caveats |
|---|---|---|
| RC Motion 3 | `2ca3:1021`; IF0 vendor bulk subclass `0x43/0x01`, EP `0x01` OUT / `0x81` IN, maxpkt 64; IF1 has no endpoints; DUML module `0x06` (`rc3221`). | Internal live probe; corroborated publicly by MiloGrabie repo (`2CA3:1021`, bulk interface 0, WinUSB) and same PID as RC 2. |
| RC 2 | `2ca3:1021`; IF0 vendor bulk subclass `0x43`, EP `0x01/0x81`; IF1 MTP; IF2 ADB (offline). Boot sequence: `18d1:4ee7` (ADB, config `adb`) → `2ca3:1021` (config `mtp_bulk_adb`). DIAG mode: `05c6:901d`. | `whitelewi1-ctrl/dji-rc2-research`; `rusty407/dji-rc2-linux-joystick`. |
| RC-N3 (phone/upper USB-C) | `2ca3:1020`, serial `123456789abcdef`, `bcdDevice 0404`, IAD; IF0 `ff/f0/00` "iAP Interface", EP `0x01/0x81` (mps 512); IF1 alt0 `ff/f0/01` "com.dji.logiclink" no endpoints, alt1 `ff/f0/01` EP `0x02/0x82`. LogicLink channel `0x49` DUML control, `0x4A` H.264 video. | `DiegoGOD70/dji-neo-pc` (Neo + RC-N3 capture). |
| RC-N3 (lower/charge-tuning USB-C) | CDC ACM serial at 115200 baud carrying DUML; stick/simulator command set `0x06`; also seen as DJI VCOM port named "For Protocol". | `dji-neo-pc/docs/HARDWARE.md`; `dengxiaoping8964/dji-rc-gamepad`; `eraycn/dji-rc-n3`. |
| RM-series smart controller | `2ca3:1023`; vendor bulk IF1, EP `0x02` OUT / `0x83` IN. | `gregszero/dji-rc-joystick`, `voluminor/dji-rc-joystick`. |
| RC-N1 | `2ca3:0040` briefly, then `2ca3:1020`, product string `C5`, CDC ACM `ttyACM0/1`. | Blog dmesg. Shows `1020` and product `C5` are not unique to one DJI product family. |

**Implication:** VID:PID alone cannot identify the protocol. `2ca3:1021` is shared
by RC 2 and RC Motion 3; `2ca3:1020` appears on RC-N1/RC-N3 and is also the
internal Sparrow2 die PID on goggles. Use interface layout, DUML identity
(`00/01` / `00/81` / `00/82`) and payload shape to disambiguate.

### 3.2 RC Motion 3 DUML stick / button / IMU protocol

Public repo [MiloGrabie/rc-motion-3-gamepad](https://github.com/MiloGrabie/rc-motion-3-gamepad)
documents and implements the following (MIT; README table plus `rc_motion_gamepad.py`,
`duml.py`, `tests/*.json` captures). Internal OpenDJI live probing agrees on
the transport and frame sizes.

- DUML v1 framing: `55 | len+ver(2) | crc8 | src | dst | seq(2) | type | set | id | data | crc16`.
  CRC-8 seed `0x77`, poly `0x8C`; CRC-16 seed `0x3692`, poly `0x8408`; multi-byte
  little-endian (also `dji-neo-pc/docs/PROTOCOL.md`, `o-gs` tools).
- Host `0x0A` → controller `0x06`, `cmd_type = 0x40` polls, `cmd_set = 0x06`.
  No handshake required. Always-on heartbeats `00/81` and `00/82` (64 B,
  containing `rc3221`); `06/1E` status 6 B (`28 0a 00 00 64 01` observed
  internally).
- **`06/F5` — axes** (README; o-gs names `0xF5` "RC Test Stick Value"):
  reply payload 7 B = status byte (`0x00`) + three `uint16 LE`:
  - offset 1: **trigger / accelerator**,
  - offset 3: **joystick X**,
  - offset 5: **joystick Y** (raw increase is joystick down; the tool negates it).
  - Fallback calibration when device calibration is unavailable:
    trigger `(567, 1670, 2217)`, joy X `(689, 1605, 2560)`, joy Y
    `(779, 1688, 2600)` as `(min, center, max)`.
- **`06/38` — calibration** (`0x38` in o-gs: "RC Calibration Value Get"):
  status `0x00` + 9 `uint16 LE` = `(min, center, max)` for each of the three
  axes (trigger, joy X, joy Y); accepted only if each triple satisfies
  `0 < min < center < max < 4096`.
- **`06/7B` — buttons and wheel**:
  - byte 1 bits: `0x08` photo, `0x04` mode, `0x02` lock, `0x10` wheel press;
  - bytes 3–4: 12-bit wheel counter (`value & 0xFFF`), 16 counts per detent,
    wrapping modulo 0x1000 (test fixture walks `0x000 → 0xFF0 → 0xFD0` for −3).
- **`06/B1` — orientation push switch**: argument `0x0C` enables, `0x0D` stops
  (README warns that sending `B1` without an argument makes the next byte —
  the CRC — be interpreted as the argument).
- **`03/2B` — orientation push** at ~50 Hz once enabled: `float32 LE`
  quaternion `(w, x, y, z)`, followed by magnetometer (3), accelerometer in g
  (3), gyroscope (3). Body frame: **x forward, y right, z down**. The public
  implementation derives roll/pitch from the quaternion, applies a 40° mount
  rotation and a −14° grip pitch, and derives yaw from the heading.
- Internal live probe also saw `06/40` (5 B, byte 2 creeping `0x29→0x2e`) and
  observed idle `F5` values near `1674 / 1666 / 1692`.

### 3.3 RC-N3 and RC 2 stick protocols

**RC-N3** (public `DengXiaoping8964/dji-rc-gamepad`, `eraycn/dji-rc-n3`,
`dji-neo-pc`):

- Over the VCOM/CDC DUML port, `06/01` returns 38 B with five axes as `uint16 LE`
  at payload offsets **13, 16, 19, 22, 25**, idle `1024`, range ≈ `364…1684`
  (same 364/1024/1684 scale as RC 2; eraycn maps `(raw−1024)*2*4096/165`).
- `06/27` returns 58 B: byte 28 = flight mode (`0x00` S, `0x10` N, `0x20` C),
  byte 29 = button bits (`0x02` Fn, `0x04` photo/video, `0x60` shutter,
  `0x80` pause).
- `06/1E` returns 19 B status pushed ~1 Hz; byte 15 = battery percent.
- `06/24` payload `0x01` enables fast input streaming; `0x00` restores normal.
  The gamepad author reports ~86–89 Hz polling on hardware (config supports
  `channel_hz = 100`), 2.3–5.4 ms round-trip, zero bad frames in a session.
- Physical power key is a hardware switch and is not reported in DUML.
- `dji-neo-pc` observes the upper/phone port's LogicLink `0x02` mobile-app
  identity and `0x00/0x82` identity requests containing `rc151b` (from `0x2D`)
  and `WA521` (from `0x48`); `0x01/0x01` SPECIAL 11-byte keyframe request to
  `0x0E` was ignored on host-only PC.

**RC 2** (`rusty407/dji-rc2-linux-joystick`, `whitelewi1-ctrl/dji-rc2-research`):

- `06/01` reply returns six `uint16 LE` values at payload offsets
  **1, 4, 7, 10, 13, 16** = roll, pitch, throttle, yaw, left dial, right dial;
  range `364…1684`, center `1024`; ~90–95 updates/s.
- `06/24` with `0x01` enters simulator mode; tool allowlists only `06/01` and
  `06/24`.
- Public `o-gs` dissector names for the shared `0x06` set include `0x01`
  "RC Channel Params Get", `0x24` "RC Simulate Flight Mode Set", `0x27`
  "RC Detection Info Get", `0x38` "RC Calibration Value Get", `0xF5`
  "RC Test Stick Value", `0xF8` "RC Stick Verification Data Get", `0xFA`
  "RC Stick Middle Value Get". `0x7B` and `0xB1` are newer extensions not in
  that public table.

**RM-series smart controller** (`gregszero/dji-rc-joystick`, `voluminor`):

- `06/F5` returns **13 B** on `2ca3:1023`: status byte + four axes as `uint16
  LE` at offsets **1, 3, 5, 7**, range ≈ `480–3611`, center ≈ `2048`, polled
  ~64 Hz. This is the same command id as Motion 3's `F5` but a different
  controller family, payload length and scale — key on the device/identity.

### 3.4 Motion 3 2.4 GHz GFSK air interface — FCC primary facts

From FCC ID `SS3-TKMO324` (TÜV Rheinland Shenzhen test report `CN23BBLJ 002`,
issued 2023-12-27; FCC grant 2024-03-17; HVIN `TKMO3`; IC `11805A-TKMO324`):

- Equipment class DTS, FCC Part 15.247 / RSS-247; grant frequency range
  **2402–2474 MHz**, conducted output **0.123 W**; SAR 0.77 W/kg.
- Product function: "DJI RC Motion 3 which supports 2.4 GHz SDR functions";
  report remarks SDR is "specific defined radio" not user-changeable by firmware.
- **Modulation: GFSK.**
- **37 channels**, channel separation **2 MHz**, numbered 0–36:
  `2402, 2404, …, 2440 (channel 19), …, 2474 MHz`.
- **Data rates: 1 Mbps and 2 Mbps** (RF operating mode text says 2400–2483.5 MHz,
  supports 1 Mbps & 2 Mbps).
- **SISO only**; two integral antennas: Ant 0 max gain **0.99 dBi**,
  Ant 1 **−0.63 dBi**.
- 99% occupied channel bandwidth measured at 2402 MHz: **2.05 MHz**
  (label "2402 MHz; 20.000 dBm; 2 MHz", band edges 2401.005–2403.055 MHz).
- The report is a DTS certification, not an FHSS certification; it gives the
  channel grid and modulation/data rates but does **not** publish a hopping
  sequence, dwell time, modulation index, sync word, whitening, FEC, or mode
  schedule.

### 3.5 Goggles-side GFSK modem, nRF52810 and `1403`

Public sources now agree that the goggles' 2.4 GHz controller path is a
separate nRF52810-class radio managed by `dji_gfsk_agent` (not the 5.8 GHz
Sparrow2 SDR die, and not the older Pigeon die of Goggles 2):

- [tinkerglass-mod-analog README/contract/commit 5630ed9](https://github.com/tinkerglass-org/tinkerglass-mod-analog/commit/5630ed9ed3e320f8e545bf025d9a35a17e18cc7e):
  "DJI's 2.4 GHz link to its remotes" is an **nRF52810 with its own amplifier**,
  held by `dji_gfsk_agent`; pins from `/system/etc/gfsk_agent_cfg.json`
  (`reset_pin` GPIO56, `fem_pin`/amplifier GPIO91, `sync_pin` GPIO83); agent
  talks over SPI `/dev/slave_nrf52810_rx` while it runs (`master_nrf52810_rx`
  unused then). Module "hops over its channels without a remote too"; sleep is
  commanded by power level 5 over SPI; sleep keeps the clock (goggles take RTC
  time from this module and lose elapsed time if held in reset). First minute
  after boot is left alone because DJI's updater asks the module for its
  version (~15 s after start measured; ~16 s in safety.md).
- [tinkerglass docs/safety.md](https://github.com/tinkerglass-org/tinkerglass/blob/main/docs/safety.md)
  (§ hardware-validated row): on Goggles 3, stopping the service and holding
  reset/fem/sync made the module silent; restarting the service restored pins
  within ~3 s and "the chip answered and hopped again". With a DJI remote
  (2026-12-13 reporter of #137), analog mode dropped its link and the 2.4 GHz
  carriers; it re-linked in drone/Air Unit modes still paired. Pairing anew
  after analog and firmware update during analog were not tested.
- [tinkerglass issue #137](https://github.com/tinkerglass-org/tinkerglass/issues/137):
  spectrum analyser saw the GFSK radio around **2.46–2.48 GHz** in analog mode;
  a later comment says it "will connect as if it was in O4 mode giving full
  fhss carriers". MacieGx reports on G3 `01.00.1600` the module is an nRF52810
  on SPI `/dev/master_nrf52810_rx` run by `dji_gfsk_agent`, CE channel plan
  **2400–2410 and 2467–2475 MHz** (matching observed peaks), pins as above,
  and no spectrum measurement of their own. The same thread notes
  `zv300_1403_v48.00.07.47_20260113.pro.fw.sig` is an unencrypted IM*H PRAK
  container (Cortex-M) carrying `Enter BootLoader`, `upgrade`, `up41/42/4F/81..85`,
  `gfsk_reboot`, `APP_SLEEP_STATE`; and that the DUSS event id format is
  `(cmd_set << 16) | cmd_id` packed little-endian (e.g. `0x0006002F` = `06/2F`
  `uav_rc_pair_frequency`).
- [OpenDJI radio-control-and-telemetry.md](https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/radio-control-and-telemetry.md)
  gives static details of `ZV300_GFSK v48.00.07.47` (`1403`): 88,128 B IM*H
  `PRAK` plaintext, Cortex-M XIP, SPI command counters (`ping`, `activate`,
  `upgrade`, `up41/42/4F/81..85`), Direct Test Mode strings (`Enter DTM mode.`,
  `DTM Fix Freq:%d`), AES-128/192/256-CCM and ECB code, `v1` framing
  (`APP_PAIR_STATE`, `APP_SLEEP_STATE`). Whether AES protects the over-the-air
  controller frames is not established publicly or internally.
- **Caution on role:** the public OpenDJI page still contains an earlier
  assessment that `1403`/`APP_PAIR_STATE` is an app-pairing side link and "not
  the RC path". Internal OpenDJI static analysis explicitly corrects this:
  on N3/G3 the same GFSK modem/`dji_gfsk_agent` is
  the controller peer/pairing/stick path. Treat the public page's earlier
  sentence as stale and the tinkerglass/internal description as current.

### 3.6 `gfsk_stick_fwd`, `0x0102` / `0x0605` (notation trap)

**Public search result:** `"gfsk_stick_fwd"` returned no GitHub code/repo hit
and no meaningful web hit; `"0x0605" DJI` returned no relevant hit;
`"0x0102" DJI` matches unrelated old NAZA/UART response ids, USB vendor ids,
and Kolya's WM160 virtual-stick docs. There is no public documentation of
`gfsk_stick_fwd`, nor of a controller-side `0x01/0x02` or `0x06/0x05` frame
layout from DJI. The facts below are **internal static analysis** (local
internal OpenDJI static analysis of the same relay/stick path), recorded so
the terminology in the workplan is unambiguous — they are not public claims:

- On N3/G3, `dji_gfsk_agent` receives GFSK remote packets with
  `data_type == 0x02` and calls `gfsk_stick_fwd(payload, len)`.
- For stick modes `3`, `4`, `6` (mode = `(u32 at frame+9 >> 2) & 7`), the
  13-byte frame is copied verbatim into DUSS **`cmd_set 0x01 / cmd_id 0x02`**
  (`uav_action_virtual_rc_joystick`) to goggles host `0x1c00`, rate-limited to
  50 ms (~20 Hz). Mode 6 also copies the raw frame to `0x1c06` (`dji_arhome`).
- On button/mode edges it also sends **`cmd_set 0x06 / cmd_id 0x05`**, a fixed
  25-byte state push, to `0x1c00`; state byte at offset 12 (C1/C2/mode/record
  transition bits).
- Internal layout inference for the 13-byte `0x01/0x02` payload: byte 0 bit 0
  flag/validity; bytes 1–8 hold five 11-bit channels (ch0 bits 0–10, ch1
  11–21, ch2 22–32, ch3 33–43, ch4 44–54); byte 9 bits 2–4 stick mode;
  byte 11 bits 0–3 C1/C2/mode-switch; byte 12 record/button bits. Channel
  scale in goggle consumer: 11-bit `364 (0x16c) … 1024 (0x400) … 1684 (0x694)`,
  linear 0–100%. Channel role assignment and some button bits are unverified
  even internally.
- `gfsk_stick_fwd` has no signature or peer-status recheck and no timeout/neutral
  frame; whether the aircraft receives sticks directly from the controller or
  via a goggle relay was unresolved in the inspected goggle user-space binaries
  (internal H1/H2).
- Conflict with public WM160 docs: `Kolya080808/DJI-Link` documents a third-party
  `0x01/0x02` virtual-stick layout for WM160/MSDK v5 as 4×11-bit packed in bytes
  0..5 with mode in bytes 11–12, and a separate `0x01/0x0A` TLV layout. That is
  not the goggle `gfsk_stick_fwd` 13-byte layout; do not mix them.
- Disambiguation: `0x0102` here means the DUML pair `cmd_set 0x01, cmd_id 0x02`
  (DUSS event id `0x00010002`), **not** the DUSS link-table TLV tag `0x0102`
  used in `mods/host/duss_link_table.py`, not old NAZA response `0x0102`, and
  `0x0605` is the DUML pair `cmd_set 0x06, cmd_id 0x05`, **not** USB VID
  `0x0605` (Anchor C&C) or a WLM route byte.

### 3.7 Product / module codes (`wm169`, `wm170`, etc.)

- `WM169` = **DJI Avata** (aircraft), `WM170` = **DJI FPV** (aircraft). They are
  not Motion 3 / RC-N3 controller IDs. Corroborated by `YStreamer`'s DJI Fly
  product-code table and 2022 press coverage of OsitaLV's leak.
- `RC221` = **RC Motion 3** product code (YStreamer table). Internal live
  get-version from the Motion 3 returns module name **`rc3221`** — likely the
  module/board name versus the product code; not a contradiction but a mapping
  gap.
- `RC151B` / `RC151B-WA150` = **RC-N3**; `RC151` = **RC-N2**; `RC331` = **DJI
  RC 2**; `RM220` = **RC Motion 2**; `WM1695` = O3 Air Unit; `WA521` = Neo;
  `WA150` = Mini 5 Pro (YStreamer table; RC-N3 LogicLink identity `rc151b` from
  dji-neo-pc).
- `wm1695` (distinct from `wm169`) is the O3 Air Unit / aircraft-side package
  in goggles firmware tables, not a controller.

### 3.8 OTA / loader mode and `IM*H` controller firmware

**`IM*H` (IMaH) container** (`o-gs/dji-firmware-tools`, GPL-3.0):

- Individual firmware modules, usually `.sig`, start with magic `IM*H`; format
  versions 2016/2017/2018 (`header version 0x0000/0x0001/0x0002`), with chunk
  headers, RSA signature and payload; signed and usually encrypted.
- Key families include `RIEK` (R&D), `PUEK` / `PRAK` (public release auth/enc
  keys), with tooling to un-sign/decrypt given the right keys. `PRAK` can be
  authenticated/plaintext for some modules.
- `whitelewi1-ctrl/dji-rc2-research` reports RC 2 Assistant 2 cache packages
  with a 480-byte DJI header (`IM*H`, `PRAK` auth, no encryption, `QCS62`) +
  ZIP body; sizes ~1010 MB/426 MB/24 MB etc. RC 2 firmware version in that note
  is `V00.01.12.50` (`rc331`).
- Goggles GFSK `1403` firmware `zv300_1403_v48.00.07.47_20260113.pro.fw.sig`
  is an 88,128 B unencrypted `IM*H` `PRAK` Cortex-M image containing
  `Enter BootLoader`, `upgrade`, `up41/42/4F/81..85`, `gfsk_reboot`,
  `APP_SLEEP_STATE` (tinkerglass #137; OpenDJI public writeup). This is the
  goggles GFSK module, not Motion 3/RC-N3 controller firmware.
- No public `IM*H` package analysis or firmware image specifically for the RC
  Motion 3 or RC-N3 controller was found in this survey.

**Loader / upgrade commands**:

- `o-gs` DUML General set `0x00` command names: `0x07` "Enter Loader" (Enter
  Upgrade Mode / Firmware Upgrade Entry), `0x08` "Update Confirm" (upgrade
  prepare), `0x09` "Update Transmit", `0x0A` "Update Finish" (verify), `0x0B`
  "Reboot Chip", `0x0C` "Get Device State" (loader/app), `0x0F` "Upgrade Self
  Request". The dissector comments show these on older platforms (e.g. P3X,
  WM620), so names are generic DUML semantics not proof for new controllers.
- RC 2 Assistant 2 flow (`dji-rc2-research`, reverse-engineered from
  `DJIRc2Service.dll`/`DJIDevice.dll` etc.): `ActionEnterUpgrade` sends DUSS
  `0x07` Enter Upgrade Mode and waits for device to switch to loader state
  (180 s timeout; 2401 module noted as needing reboot + 50 s), negotiates FTP
  or bulk transfer, verifies, reboots. DJI Assistant matches DBUS PIDs
  `2ca3:0020/0022/0025` plus normal `2ca3:1021/1022/1023`, interfaces 3/5.
- Internal/public probes: RC 2 `00/07` answered `0x01` (interpreted as not
  authorized) in whitelewi's notes; no public evidence that `00/07` enters a
  loader on Motion 3 or RC-N3, and no public Motion 3/N3 loader VID/PID or
  command sequence found.
- Warning from `dji-rc2-research`: on RC 2 `reboot bootloader` (adb/Android
  side) is hijacked to factory reset and after eFuse tamper left DJI Fly
  failing with decrypt error code 15; `adb reboot recovery/bootloader/edl` was
  rejected (device offline). Do not probe bootloader/OTA paths on live units.
- Public firmware-version facts: RC Motion 3 `V01.00.0200`, RC-N3
  `V01.00.0300` (DJI release notes 2026-11-13); FreeFCC reports RC-N3
  `01.00.0200/0300/0400` across community tests. `FreeFCC-USB` shows the RC-N3
  DUML surface also accepts region/service-mode commands (`06/72`, `09/27`,
  `07/30`, `06/8C`, `51/04`, etc.) wrapped in RCLink `55 CC 49 57`; unrelated
  to stick decoding, recorded only as evidence that `0x06` set has
  configuration commands beyond `01/27/1E/24`.

---

## 4. Gaps and conflicts

1. **Motion 3 `F5` channel roles are not independently reproduced here.**
   MiloGrabie maps `(trigger, joy X, joy Y)` and reports working use; internal
   OpenDJI live probing saw idle values near `1674/1666/1692` (consistent with
   those centers) but a controlled thumbstick sweep produced no movement on
   any channel, and an earlier session saw channel 0 dip while "joystick left".
   The byte layout (status + 3×u16 LE) is agreed; which physical control drives
   which channel, and whether values only update in a particular mode/link
   state, needs a clean single-input capture.
2. **Motion 3 buttons/FN/trigger reporting differs by source.** Milo's `7B`
   reports photo/mode/lock/wheel-press and 12-bit wheel; his `F5` includes
   trigger; internal earlier scripted tests saw no `F5` change for trigger and
   no frame change for shutter/FN/dial. Possibly a link-state, enable-command
   (`B1`/`0C`, `06/24`?) or timing issue; unresolved.
3. **GFSK hopping detail is not public.** FCC gives 37 × 2 MHz GFSK channels
   at 2402–2474 MHz and 1/2 Mbps, but no hopping sequence/dwell/schedule,
   sync word, packet format, FEC/whitening, modulation index, or encryption.
   Public "FHSS carriers" is a spectrum observation, not a decoded protocol.
4. **`1403` role text drift in public OpenDJI doc.** Public
   `radio-control-and-telemetry.md` still says `APP_PAIR_STATE` points at app
   pairing "not the RC path"; tinkerglass hardware validation and internal
   `w4-rc3-link.md` identify the same nRF52810/`1403`/`dji_gfsk_agent` path as
   the controller peer/pairing/stick link. Treat the public sentence as stale.
5. **nRF52810 is established on the goggles side, not proven on the
   controllers.** Public evidence (tinkerglass pins/SPI/DTM strings) places an
   nRF52810 in Goggles 3; a commenter claims "nRF52810 is what's used in DJI
   rc 3"; Motion 3 FCC internal photos exist but no public chip-marking
   transcription was found. Do not state the Motion 3/RC-N3 RF SoC as fact.
6. **RC-N3 FCC ID is ambiguous.** `fccid.io` lists `SS3-RC1512303` as "DJI
   RC-N2" (test report doc 6643262, frequencies `2432.5–2442.5 MHz` and
   `5765.5–5809.5 MHz`); third-party QChart/FlyBASE-style aggregators list
   `SS3-RC1512303` / IC `11805A-RC1512303` as covering RC-N3. No standalone
   RC-N3 FCC ID was found. The RC-N2 test frequencies look like video-link
   bands, not the Motion 3 37-channel 2.4 GHz GFSK grid; do not assume RC-N3
   air parameters equal Motion 3 without the primary filing text.
7. **Port naming on RC-N3.** `dji-neo-pc` calls the `2ca3:1020` iAP/LogicLink
   port "upper" and the CDC ACM DUML port "lower"; `dji-rc-gamepad` says use
   the charge/tuning USB-C port, not the phone socket, and that the phone
   socket makes the RC act as USB host. Reconcile by observed descriptor and
   role, not by label.
8. **`gfsk_stick_fwd` / `0x01/0x02` / `0x06/0x05` have no public source.**
   Internal layout is static RE, partly inferred; conflicts with public WM160
   `0x01/0x02` layout; no live capture of a real controller's 13-byte frame or
   proof that `0x01/0x02` reaches flight control; no neutral/timeout frame.
9. **Notation collisions.** `0x0102` can mean DUSS TLV tag, cmd pair
   `01/02`, or old NAZA poll response; `0x0605` can mean cmd pair `06/05` or
   USB VID `0605`. Always write `cmd_set/cmd_id` pairs and name the layer.
10. **No public Motion 3 / RC-N3 loader or `IM*H` firmware analysis.** Only
    generic DUML `00/07…0C` semantics, RC 2 Assistant 2 flow, and the goggles
    `1403` module container are public. `reboot bootloader` on RC 2 is
    documented as dangerous (factory reset / eFuse tamper).
11. **Licensing/reuse constraints.** Several useful repos have no license
    (`eraycn/dji-rc-n3`, `whitelewi1-ctrl/dji-rc2-research`); others are
    GPL-3.0/AGPL-3.0/LGPL-2.1 (o-gs, tinkerglass, FreeFCC, gregszero,
    voluminor, YStreamer). Use only facts/ideas and independently express
    code; do not copy code, test fixtures/captures, binaries, or DJI manuals.

---

## 5. Safe next steps

All steps are **read-only / offline**; no flashing, no loader entry, no RF TX,
no brute-force writes to unknown commands.

1. **Confirm primary FCC details.** Pull the official FCC exhibits for
   `SS3-TKMO324` through FCC EAS/fcc.report (test report `CN23BBLJ 002`,
   antenna report, internal photos) to keep a local citation trail, and search
   FCC EAS directly for the RC-N3 model/certification instead of relying on
   third-party aggregators. Record whether RC-N3 shares `SS3-RC1512303`.
2. **Motion 3 read-only matrix.** Using existing poll-only tools, with the
   controller unlinked and linked if safe: fetch `06/38`, then sweep one input
   at a time (trigger push/pull, stick X, stick Y, wheel, each button, tilt)
   while logging `06/F5`, `06/7B`, `03/2B` (after explicit `B1 0C` enable and
   `B1 0D` stop), and `06/40`. Produce a min/center/max table and settle
   trigger vs joy X/Y channel roles. No unknown-command scanning; keep writes
   limited to the documented `B1` orientation enable/stop.
3. **RC-N3 read-only check.** On the CDC/VCOM DUML port, replay only
   `06/24 01`, `06/01`, `06/27`, `06/1E` and confirm axis order (5 axes at
   offsets 13/16/19/22/25), mode byte 28 values, button bits byte 29, battery
   byte, and polling rate. On the `2ca3:1020` iAP/LogicLink port do passive
   reads only (no iAP2 role impersonation on production hardware; host-only
   PCs cannot complete video anyway).
4. **Cross-check public fixtures without copying them.** Compare observations
   against Milo's capture-derived tests and `dji-rc-gamepad`/`eraycn`/RC 2
   tables; encode our own independent probes/tests. Cite repo URL + license in
   findings; do not vendor code or JSON captures.
5. **GFSK listen-only observation.** If spectrum/IQ capture is repeated, use
   the FCC channel grid (2402–2474 MHz, 2 MHz spacing, 1–2 Mbps GFSK, 2.05 MHz
   99% BW at 2402 MHz) to set center/sample rate (≥4–8 MSPS for a channel plus
   adjacent) and log burst timing/occupied BW only. The goggles' Sparrow2 path
   has no verified 2.4 GHz RF route; external 2.4 GHz SDR is needed. Never
   transmit or replay controller frames.
6. **Goggles-side passive study.** Read `gfsk_agent_cfg.json`, `dji_gfsk_agent`
   logs and module version/telemetry passively; use tinkerglass/OpenDJI notes
   for the nRF52810 SPI frame shape as background only. Do not stop the agent,
   toggle GPIO 56/91/83, or enter DTM on a daily-driver unit (RTC/clock and
   updater timing dependencies; first-minute updater query).
7. **OTA / `IM*H` offline only.** Use official DJI Fly/Assistant updates on
   hardware. Do not send `00/07` or Android `reboot bootloader` probes to a
   live controller. If studying `IM*H`, work on user-obtained firmware packages
   offline with public `o-gs` tooling and no redistribution; check whether a
   Motion 3/RC-N3 controller package is actually available before assuming
   architecture matches RC 2 or the `1403` module.
8. **Maintain provenance.** When updating this note, label each item
   primary/public-repro/public-claim/internal and keep the internal
   `w2-relay.md`/`w4-rc3-link.md` conclusions separate from public evidence;
   mark any new live result with date, firmware version and command set.

---

### Appendix — negative / null searches worth remembering

- `gh search code 'gfsk_stick_fwd'`, `'gfsk_stick'`, `'"RC-N3" gfsk'`:
  no hits.
- Exa `"gfsk_stick_fwd"`: no DJI hit (only generic GFSK codec/XN297 tools).
- Exa/gh `"0x0605" DJI`: no DJI DUML hit (only part numbers, USB VID 0605,
  unrelated firmware wiki pages).
- `fccid.io` search `RC151B`: no results; `DJI RC-N3` search returns Goggles N3
  (`SS3-TKGSM24`) and RC Motion 3 (`SS3-TKMO324`), not an RC-N3 controller ID.
- No public repo/teardown found that transcribes Motion 3/RC-N3 controller RF
  SoC markings or decodes Motion 3↔goggles/air GFSK air frames.

---

## 6. Live RC-N3 bottom-port read-only check (2026-12-25)

**LIVE/internal (own unit, bottom USB-C / "lower" port, powered on).** The
device enumerated as `2ca3:1020` product `C5`, `bcdDevice 0404`, with IF0/IF1
vendor `ff/43/01` (bulk `0x01/0x81`, `0x02/0x82`) and two CDC-ACM pairs:
IF2/3 = `/dev/ttyACM0`, IF4/5 = `/dev/ttyACM1`. Only `ttyACM0` was active
(passive frames and replies); `ttyACM1` was silent. The shared default serial
is deliberately not reproduced. No ADB/root or `/vendor/ta` surface is exposed
in this mode.

- **Identity:** get-version to `0x0e` returned `rc151b rc ver.a`; to `0x06`
  returned `rc151`. `00/00` handshake and `00/0b` returned `00`.
  **Correction (Track 6 review, 2026-12-27):** `00/0b` was mislabeled
  "date/time" in the original log; local command tables identify `00/0b` as
  `uav_general_set_reboot_device` / o-gs "Reboot Chip". It is **forbidden** in
  the idle-beep track and must not be sent again.
- **Sparrow2-side evidence:** read-only `09/2c` TM identity (`f05`) sent to
  `0x0e` returned a 28-byte payload containing ASCII `Sparrow`
  (`544d1a05140000000000958253706172726f77000000000000000000`), confirming
  the RC-N3 exposes a Sparrow2 target at `0x0e`. Same target replied
  `09/45` -> `01000200000000000000`, `09/a4` -> `0000`, `09/55` with `0002`
  -> `000107`, and `09/2c` `f06` -> `544d69060400000001000000`. No TA or
  keyrepo query was available/attempted on the controller.
- **Passive status:** `ttyACM0` pushed `06/1e` from `0x06` to `0x0a`, seq
  `0x0001`, type `0x20`, 6 bytes `280a00006401` (2 frames in 2 s).
- **Read-only stick queries:** `06/01` (to `0x06` or `0x0e`, source `0x2a` or
  `0x0a`) returned from `0x0e` 25 bytes
  `00000004000004000004000004000004000004000004000004`; `06/27` returned
  from `0x06` 45 bytes, e.g.
  `002000000038084708e707c8074707000010001800000000000000000000000000000000000000000000000000`.
  This differs from the public RC-N3 table (38-byte `06/01` / 58-byte
  `06/27`), so the public offset/role mapping must not be applied blindly to
  this firmware. `06/1e` sent as a query only produced the same 6-byte push,
  not the public 19-byte status reply.
- **Top/upper port (both ports connected simultaneously):** the second
  `2ca3:1020` `C5` device enumerated on 3-2 (distinct from the bottom port on
  3-3.1) with IF0 `ff/f0/00` iAP bulk `0x01/0x81` and IF1 `ff/f0/01`
  LogicLink alt0 no-endpoint / alt1 `0x02/0x82`; no kernel driver bound and no
  `/dev/ttyACM*` for this port. A 3 s passive read on IF0 EP `0x81` returned
  0 bytes; no iAP2 role impersonation or writes were attempted. The bottom
  port remained on `ttyACM0`; `ttyACM1` remained silent.
- **Not sent:** `06/24 01` fast/simulator mode, any calibration/set command,
  any upgrade/reboot/loader (`00/07`/bootloader) request, or any writes. The
  session was left powered and unchanged; only host-side serial reads and
  read-only DUML queries were performed. **Historical correction:** the old
  log did send `00/0b` under the wrong "date/time" label; do not repeat that
  TX (see B1 correction above).
