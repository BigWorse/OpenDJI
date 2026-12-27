# RC-N3 as FPV RC3 / Motion 3 over radio — offline feasibility and adversarial review

**Date:** 2026-12-27  
**Scope:** offline/static feasibility assessment and adversarial cross-check.
No hardware, USB, ADB, serial, RF, or vendor-device I/O was performed for this
report. No radio transmission, pairing attempt, or firmware change is proposed
as an immediate action.  
**Branch/worktree:** `track/radio-spoof-feasibility` (base `prep/o4-final`),
`/home/lenny/.opendji-safe/rc-n3-live-20261225/tracks/radio-spoof-feasibility`  
**Companion model/tests:** [`tools/controllers/rcn3_radio_model/`](../../tools/controllers/rcn3_radio_model/model.py)

---

## Evidence labels

- **LIVE** — observed on our own unit, with log/date.
- **STATIC** — binary/config/string analysis in the repository.
- **PUBLIC** — vendor/regulatory statement, official product page, or public
  product-code/command table (facts only).
- **EXTERNAL** — third-party reverse-engineering project, capture, bench report,
  or author claim; not independently reproduced here.
- **HYPOTHESIS** — explanatory model or untested inference, not evidence.

---

## 1. Bottom line and recommendation

**Recommendation: DO NOT ATTEMPT RC-N3-as-FPV-RC3/Motion 3 over radio until the
missing evidence exists.** The gap is not a single missing product code or UI
flag. It spans four independent blocked layers — **PHY/radio**, **pairing/keys**,
**attestation/air authentication**, and **air relay/aircraft acceptance** — plus
the lack of any RC-N3 firmware/root/identity path.

What is actually established:

- **LIVE:** RC-N3 identifies on USB as `2ca3:1020` `C5` `bcdDevice 0404` with a
  bottom CDC-ACM DUML port and a top iAP/LogicLink port. Its own strings are
  `rc151b rc ver.a` (target `0x0e`) and `rc151` (target `0x06`), and it exposes a
  Sparrow2 target at `0x0e` (`logs/01-probe.txt:5-28`).
- **STATIC/PUBLIC:** On Goggles 3/N3, controller traffic goes through
  `dji_gfsk_agent` and an nRF52810/`1403` 2.4 GHz GFSK modem; the AP-side
  `gfsk_stick_fwd` forwards 13-byte `0x01/0x02` sticks and 25-byte `0x06/0x05`
  parameter frames based only on stick mode bits, without peer-type or signature
  checks (`n3-gfsk-motion3-re.md:255-341`; `neo2-rc3-spoof.md:18-52`).
- **STATIC:** Goggles UI identity matching is an unanchored `strstr` over DUSS
  `00/FF` device_info: `rc221` → type 5 (Motion 3), `rc171` → type 6. There is no
  signature in that match (`neo2-rc3-spoof.md:54-61`).
- **Not established:** that RC-N3 has the same GFSK PHY/radio as Motion 3 or
  FPV RC3, that RC-N3 can pair/link to goggles, that a cloned `rc171`/SN passes
  air-layer authentication, or that sticks reach the aircraft/FC at all.

Local `strstr` identity matching and rooted-goggles UI/state hooking are **UI/state
proof only**. They do not make RC-N3 transmit GFSK, do not pass pairing/keys, and
do not prove the air relay. The offline gap model
(`tools/controllers/rcn3_radio_model/model.py`) encodes every currently known
fact as still blocked and all 47 offline tests pass (`test-output.txt`).

---

## 2. What must be true for an authentic radio spoof

For "RC-N3 appears as an FPV RC3/Motion 3 controller to goggles or an aircraft
over the air", **all** of the following must be true:

| # | Required condition | Current status | Evidence / gap |
|---:|---|---|---|
| R1 | RC-N3's radio and firmware can emit a PHY accepted by the goggles nRF52810/`1403` GFSK modem (2.4 GHz channel plan, modulation, rate, hopping, sync word, packet framing) | **BLOCKED / UNKNOWN** | RC-N3's RF SoC is unidentified; nRF52810 is established on the goggles side only; RC-N3 FCC ID is ambiguous (`controller-gfsk-public-refs.md:393-404`; `neo2-rc3-spoof.md:18-21`; `spoof-roadmap.md:59-60`) |
| R2 | RC-N3 can pair/link with goggles (DUSS `06/2f` → WL `0x69` `04 00 00 01`/`02`) and any key exchange completes | **BLOCKED / UNPROVEN** | No pairing ever attempted or observed; public goggles combos list Motion 3/FPV RC3, not RC-N3; no root/ADB/firmware access on RC-N3 (`spoof-roadmap.md:33-36,63`; `n3-gfsk-motion3-re.md:356-391`) |
| R3 | Air-layer authentication/attestation either does not exist or can be satisfied (AES-CCM/MAC, cloned SN/type, pair-derived keys) | **BLOCKED / UNVERIFIED** | `1403` contains AES-CCM/ECB code, but whether air frames use it and whether pairing provisions keys is unverified; cloned SN/type acceptance unknown (`neo2-rc3-spoof.md:131-135`; `n3-gfsk-motion3-re.md:719-748`) |
| R4 | RC-N3 can present `rc171` (or `rc221`) identity on DUSS `00/FF` over the radio/link | **BLOCKED for unmodified RC-N3** | No DUML command to change VID/PID/identity string; no firmware patch path; UI `strstr` is not over-air identity and not a signature (`spoof-roadmap.md:49-51,62`; `neo2-rc3-spoof.md:54-61`) |
| R5 | Stick mode/frame matches the intended product (mode 3 → `rc171`, mode 6 → `rc221`; 13-byte `0x01/0x02` plus `0x06/0x05`) | **LOCAL AP PATH KNOWN (STATIC); AIR SOURCE MISSING** | `gfsk_stick_fwd` handles modes 3/4/6 and checks no peer/auth at this layer (`n3-gfsk-motion3-re.md:259-341`); this explains what happens **after** a frame arrives, not how RC-N3 would send it. Mode-3 button bits and a real mode-3 capture are not internally verified |
| R6 | The stick frame reaches the aircraft/FC and is accepted (direct controller→aircraft or via goggles/WLM/Sparrow2 relay; Neo 2 Manual/Custom acceptance) | **BLOCKED / UNPROVEN** | No goggles userspace sender to the aircraft found; direct-vs-relay unresolved; Neo 2 acceptance from a spoofed RC3 state untested (`neo2-rc3-spoof.md:87-98,117-129`; `spoof-roadmap.md:64`) |
| R7 | Owner/regulatory/safety gates permit the experiment | **REQUIRED GATE** | CE/FCC, pairing loss, bricking, flight safety; see §6 |

R5 is the only condition with a partly verified local mechanism, and it is
deliberately **not** sufficient: it is a receiver-side conversion in the goggles'
AP process. All of R1–R4 and R6 are prerequisites for getting a synthetic frame
there over the air and having the rest of the system accept it.

---

## 3. What is known vs unknown, by layer

### 3.1 Identities

| Product | Product code / identity | Status and caveat |
|---|---|---|
| RC-N3 | `RC151B`; live module strings `rc151b rc ver.a`, `rc151` | **PUBLIC** code (`YLabs-FPV/YStreamer`); **LIVE** strings from `0x0e`/`0x06`. `RC151` is RC-N2 in the public table — do not conflate. `spoof-roadmap.md:27,33`; `controller-gfsk-public-refs.md:299-311`; `logs/01-probe.txt:5-9` |
| RC Motion 3 | `RC221`; module string `rc3221` | **PUBLIC** product code; **LIVE/PUBLIC** module string. Goggles match `NAVI rc221 ...` → type 5 (`neo2-rc3-spoof.md:14-17,60-61`) |
| FPV Remote Controller 3 ("FPV RC3" / public "RC 3") | `rc171` identity string | **STATIC only.** It is in the goggles `getFpvRCInfoSync` `strstr` table → type 6. It is **not** a confirmed public product code `RC171`; the YStreamer table has no `rc171` entry and no product called "DJI RC 3" was found. `spoof-roadmap.md:26-27`; `neo2-rc3-spoof.md:67-72` |
| RC 2 | `RC331` | **PUBLIC**; USB `2ca3:1021` is shared with Motion 3, so VID:PID alone is not identity (`controller-gfsk-public-refs.md:89-101`) |
| RC Motion 2 | `RM220` | **PUBLIC**; not a goggle RC3 identity |
| Avata / DJI FPV / O3 Air Unit / Neo / Mini 5 Pro | `WM169`, `WM170`, `WM1695`, `WA521`, `WA150` | **PUBLIC** aircraft/air-unit codes, **not controllers** (`controller-gfsk-public-refs.md:299-313`) |

`match_rc_identity` in the model reproduces the goggles' matching semantics:
case-sensitive, unanchored substring search, no signature. Consequently
`NAVI rc221 20240812|110759` matches type 5, `rc171` matches type 6, and
`rc151b rc ver.a`/`rc151`/`rc3221` match nothing in that table (**STATIC**,
`neo2-rc3-spoof.md:54-61`).

**Notation trap (important):** the `dji_gfsk_agent` peer record `type=6` is
hardcoded for every new GFSK RC peer; the byte logged as `model` is overwritten
with link state (`sta`) on link-up. That is **not** the goggles `rc171` type-6
enum. Motion 3 is selected by stick mode 6 and `rc171` UI identity comes from
the separate `00/FF` device_info string match (`n3-gfsk-motion3-re.md:529-555`).
The model tests assert this separation.

### 3.2 Radio / PHY / GFSK / nRF52810 / `1403`

- **PUBLIC (FCC `SS3-TKMO324`, RC Motion 3):** GFSK, 37 channels × 2 MHz from
  2402 to 2474 MHz, 1 and 2 Mbps, SISO, 0.123 W conducted, 99% occupied BW
  2.05 MHz at 2402 MHz, integral antenna gains 0.99/−0.63 dBi
  (`controller-gfsk-public-refs.md:186-207`).
- **Public gaps:** no hopping sequence/dwell/mode schedule, sync word,
  whitening/FEC, modulation index, packet format, or encryption published by the
  FCC filing or any public decoder (`controller-gfsk-public-refs.md:204-207,384-387`).
- **STATIC:** goggles `gfsk_agent_cfg.json` defines 15 frequency modes; live
  Motion 3 uses mode 14 (2407 MHz/10 MHz + 2469 MHz/8 MHz). CE priority starts
  with mode 14 (`n3-gfsk-motion3-re.md:577-636`; model constants
  `FREQUENCY_MODES`, `AREA_CONFIG`).
- **PUBLIC/STATIC on goggles side:** G3/N3 use an nRF52810-class 2.4 GHz radio
  on SPI `/dev/slave_nrf52810_rx` managed by `dji_gfsk_agent`, plus the `1403`
  modem firmware (`controller-gfsk-public-refs.md:209-256`; `n3-gfsk-motion3-re.md:32-79`).
- **Not proven on controllers:** nRF52810 is established for Goggles 3; no
  public teardown/chip-marking transcription proves Motion 3, FPV RC3, or RC-N3
  uses the same RF SoC (`controller-gfsk-public-refs.md:393-397`). A commenter's
  "nRF52810 is what's used in DJI rc 3" is **EXTERNAL/unverified**.
- **RC-N3-specific gaps:** live target `0x0e` returns Sparrow2/TM identity
  `Sparrow` and `0x06` is the RC target (`logs/01-probe.txt:24-34`), but this
  does not identify the 2.4 GHz controller radio. The RC-N3 FCC ID is ambiguous:
  `SS3-RC1512303` is listed as RC-N2; aggregators claim it covers RC-N3, and no
  standalone RC-N3 filing was found. Do **not** assume RC-N3 air parameters
  equal Motion 3 (`controller-gfsk-public-refs.md:398-404`).
- **`1403` auth:** AES-128/192/256-CCM and ECB code is present in the public
  `1403` image (**PUBLIC/STATIC**), but whether it protects controller air frames
  is explicitly unverified (`neo2-rc3-spoof.md:131-135`;
  `controller-gfsk-public-refs.md:244-250`).

### 3.3 Goggles AP stack: WL/RM/v1, stick forwarding, DUSS frames

**STATIC** (N3 build 38448; `n3-gfsk-motion3-re.md:82-341`):

- **WL `0x69` local frame:** SOF `0x69`, length/flags at `+1`, byte2 `0x56`,
  additive byte checksum at `+3`, payload from `+4`; data types include 4 =
  pair ack and 5 = freq/country. Only an additive checksum is verified at this
  layer; no AEAD/MAC.
- **RM `0x96` remote frame:** SOF `0x96`, u16 total length, u16 additive
  checksum, `data_type` at `+5`, extra/seq at `+6`, body at `+7`. `data_type 2`
  is the ONLY call site of `gfsk_stick_fwd`; expected stick body is 13 bytes.
- **v1/DUSS frame:** `0x55` framing with CRC8 seed `0x77` and CRC16 seed
  `0x3692`; DUSS event id is `(cmd_set << 16) | cmd_id`, so `0x00010002` and
  `0x00060005`.
- **`gfsk_stick_fwd` mode selection:** `mode = (u32 at msg+9 >> 2) & 7` (bits
  2..4 of byte 9). Only modes **3, 4, 6** have handlers:
  - mode 6 → `gfsk_special_stick_fwd_221` (Motion 3 live case), sends 0x0102 to
    both `0x1c06` and `0x1c00` and emits `0x06/0x05` on change/record edges;
  - mode 3 → `gfsk_special_stick_fwd_171` (`rc171`/FPV RC3 identity), 0x0102 to
    `0x1c00` rate-limited to 50 ms, `0x0605` on C1/C2/record change;
  - mode 4 → `gfsk_special_stick_fwd_1695` (controller product not identified;
    `WM1695` is also O3 Air Unit, do not conflate).
  No peer-type, status, or authentication check exists on these paths; there is
  no neutral frame on missing peer/timeout.
- **DUSS `0x01/0x02` (13 B):** `[0]` flags; `[1..8]` five packed 11-bit LE
  channels at offsets 0/11/22/33/44 (raw 364..1684; neutral 1024); `[9]` bits
  2..4 stick mode; `[10..12]` state/record bits. The channel/bit layout is
  partly **inferred (STATIC/HYPOTHESIS)** and has no public source
  (`neo2-rc3-spoof.md:42-47`; `controller-gfsk-public-refs.md:258-297`).
- **DUSS `0x06/0x05` (25 B):** bytes 0..9 = five LE u16 neutral channels
  (`0x0400`); byte 12 = record/C1/C2 transition byte (`0x00`/`0x40`/`0x80` in
  the agent builder); bytes 13..24 zero. Goggle consumer description also gives
  byte 12 bits for record/C1/C2/mode (`neo2-rc3-spoof.md:48-52`).
- **Consumer gating:** `SpecialManager::specialRemoteControl` rejects any
  length other than 13 and branches on goggle `getRCType()` (type 6 = `rc171`,
  type 5 = `rc221`). `RemoteControlManager::pushParameterCB` rejects if
  `isStandardController()` is true and does not require `isRCTypeValid()`
  (`neo2-rc3-spoof.md:42-52`).

This layer shows why a **rooted-goggles local injection** could exercise UI/DUSS
consumers, but it is below the air interface: it says nothing about RC-N3's
ability to produce or authenticate an air frame.

### 3.4 Pairing, bind, peer cache

**STATIC** (`n3-gfsk-motion3-re.md:356-451`):

- Goggles pairing is DUSS `cmd_set 6 / cmd_id 0x2f`; opcodes `0/4` status
  query, `1/5/6/7` start, `2` cancel, `3` get state.
- Start/cancel writes WL `0x69` data_type 4 payloads `04 00 00 01` /
  `04 00 00 02`, retried every 1 s until a data_type 4 ack. If RF state is 3
  (closed), start returns error `0xdc/{8}`. Pairing can clear KCC cert flag and
  update area/frequency mode.
- The peer record is a 40-byte cache (`sta`, non-crypto hash over SN+`"_0"`,
  hardcoded `type=6`, model/sta overlap, 24-byte SN, flags). The hash is an
  identifier key, **not** a signature (`neo2-rc3-spoof.md:62-72`;
  `n3-gfsk-motion3-re.md:393-450`).
- **Evidence caveat:** the source finding has an internal header-byte
  discrepancy for the pairing WL header (`0x44` in §5.1 vs `payload_len + 4` in
  §3.1); the raw header byte has not been passively verified. The model records
  this discrepancy and tests only the unambiguous payload/checksum constants.

### 3.5 Authentication / attestation / identity

- At the AP/WL/RM/v1 layer, `dji_gfsk_agent` verifies only additive checksums
  and CRC8/CRC16 framing; it does not see an air AEAD key and checks no peer
  type/status for stick forwarding (**STATIC**, `n3-gfsk-motion3-re.md:192-193,320-322`).
- Presence of AES-CCM/ECB code in `1403` is **not** proof it protects RC air
  frames. Whether air frames use it, whether pairing provisions keys, and
  whether a cloned RC3 SN/type is accepted are all **UNVERIFIED**
  (`neo2-rc3-spoof.md:131-135`; `n3-gfsk-motion3-re.md:746-748`).
- UI identity matching (`rc171`→6) has no signature check, but "no signature at
  the UI matcher" must not be confused with "no auth on the air link". These are
  different layers.
- `wlm_product_type_table[6]` / model-1 semantics and mode-4/`1695` mapping are
  missing (`n3-gfsk-motion3-re.md:529-555,719-748`).

### 3.6 Air relay

The inspected N3/G3 userspace binaries contain no goggles sender to the aircraft
for sticks; it is unproven whether RC3/Motion 3 sticks go directly to the
aircraft or through a lower goggles/WLM/Sparrow2 relay, and whether Neo 2
accepts Manual mode from a spoofed RC3 state (`neo2-rc3-spoof.md:87-98,117-129`).
The G3 route map shows RC traffic surfacing at MB host `0x60`/`0x65` and
`gfsk_agent`/`wl_manager`/`sdrs_agent` are one DUML hop away, but that is a
routing observation, not proof RC-N3 pairs to goggles or that injected sticks
reach flight control (`g3-mb-route-map.md:43,85-88,221-223`).

---

## 4. Blocked layers

| Layer | Status | Why it blocks an authentic spoof | What would falsify/unblock it |
|---|---|---|---|
| **Physical/PHY** | BLOCKED | RC-N3 radio SoC unknown; no proof it emits the 2402–2474 MHz GFSK plan or goggles-accepted packet format; hopping/sync/FEC/whitening not public | Passive RF characterization of RC-N3 vs FCC grid or offline firmware evidence showing compatible GFSK radio; if RC-N3 has no such radio, layer remains permanently blocked |
| **Pairing/keys** | BLOCKED | RC-N3 pairing to goggles never observed/demonstrated; no root/ADB/firmware; DUSS `06/2f`/WL `0x69` write path can alter bind/KCC/area state | Owner-gated passive observation of whether goggles ever see an RC-N3 GFSK peer; later shielded bench pairing only with recoverable units |
| **Attestation/auth** | BLOCKED | Whether `1403` AES-CCM/MAC protects air frames, whether pairing provisions keys, and whether cloned `rc171`/SN is accepted are all unverified | Offline `1403` air-protocol analysis or bench capture showing auth mode and key provisioning; if attestation rejects cloned peers, identity spoof alone cannot work |
| **Identity/device access** | BLOCKED (unmodified RC-N3) | No root/ADB/firmware on RC-N3; no DUML command to change `00/FF` identity or USB descriptors; RC-N3 strings are `rc151b`/`rc151` | Offline firmware analysis or a documented, non-destructive read-only identity path; firmware modification is out of scope/risky |
| **Air relay/aircraft acceptance** | BLOCKED | Direct-vs-goggles relay unresolved; no goggles userspace aircraft sender found; Neo 2 Manual acceptance from spoofed RC3 unproven | Props-off bench discrimination (goggles on vs off) and FC acceptance test with neutral watchdog; if FC ignores injected state, spoof ends at UI |

All five layers are blocked in the model's current-evidence evaluation
(`evaluate_gap(CURRENT_EVIDENCE_STATE).feasible is False`,
`blocked_layers == LAYER_ORDER`). The model's hypothetical all-evidence state is
for testing falsifiability only; it is not evidence and explicitly is not an
authorization to transmit.

---

## 5. Falsifiable next experiments (offline/passive or owner-gated bench only)

No experiment below is run by this track. Every RF-adjacent item requires
explicit owner approval and regulatory/safety review. Stop conditions are part
of the experiment.

| ID | Tier | Experiment | Falsifiable prediction / stop |
|---|---|---|---|
| **O1** | Offline (done) | Run `python3 -m unittest discover -s tools/controllers/rcn3_radio_model -p 'test_*.py' -v`; inspect model gap register | Tests pass (47) and all radio layers remain blocked with current evidence. No hardware I/O |
| **O2** | Offline | If user-obtained RC-N3/Motion 3/FPV RC3 firmware/OTA containers become available, analyze read-only offline for RF SoC, GFSK/`1403`, pairing/auth symbols, product tables. No flashing, no loader | Falsifier: RC-N3 firmware shows a different radio path / no GFSK pairing path, or `1403` air auth rejects clones. Never unpack/rewrite on a live unit |
| **P1** | Passive RF (owner/regulatory approved) | Listen-only spectrum/IQ capture near RC-N3 (and real Motion 3/RC3 reference if available) with an external 2.4 GHz SDR, center/sample rate covering 2402–2474 MHz (≥4–8 MSPS per channel); characterize occupied BW/bursts only. No TX, no replay | Falsifier: RC-N3 shows no GFSK bursts on the Motion 3 grid, or occupied BW/timing matches only its drone link. Stop on interference/unauthorized band concerns. Requires shielded/authorized setup |
| **P2** | Passive (rooted goggles, read-only logs) | With owner approval, read `/blackbox/system/system.log` while RC-N3 is powered on and **not** attempting pairing; watch `gfsk_agent` peer events around `gfsk_link_mgr_query_peer_rc_info` (1 s) for any RC-N3 peer/`rc151b` evidence. Do not send `06/2f` or alter props | Falsifier: no GFSK peer event from RC-N3. If a peer appears, record SN/hash/type/status and frequency mode before any further gate |
| **P3** | Owner-gated passive bench | On a dedicated recoverable bench with props off, compare passive SPI/log traces of a genuine Motion 3 vs genuine FPV RC3 through N3/G3; confirm RC3 emits mode-3 13-byte body and correlate buttons. This is genuine-RC3 evidence, **not** RC-N3 | Falsifier: mode-3 frame/bit layout differs from static model, or no relay/FC path is visible. Do not stop `dji_gfsk_agent`/toggle GPIOs/enter DTM on a daily-driver unit |
| **B1** | Owner-gated bench (props off, shielded) | Real FPV RC3 + goggles + Neo 2 on bench: compare aircraft response with goggles powered on vs off to resolve direct-vs-goggles air relay; logs/DUSS capture only. Props off, motor/battery safe state, kill switch | Falsifier: aircraft does not respond to RC3 with goggles off (implies goggle relay) or ignores injected state; stop before any motor test |
| **B2** | Owner-gated shielded RF bench (last gate) | Only if R1–R4 are established: conduct/radiate inside a shielded enclosure with attenuator/antenna coupler, explicit owner + regulatory approval, no over-air radiation; first test local rooted-goggles injection (`SpecialManager::specialRemoteControl` 13-byte mode 3) to observe FC/DUSS acceptance with props off and neutral watchdog | Falsifier: FC ignores injected frames, auth rejects, or any unexpected state/arming; stop immediately. This is not an RC-N3 radio test until RC-N3 PHY/pairing evidence exists |

**Do not run:** firmware/OTA/loader commands (`00/07`, reboot bootloader),
pairing writes (`06/2f`) on live units, unknown command scans, DTM/GPIO
toggling, or any over-air spoof transmission.

---

## 6. Risks and owner gates

| Risk | Why | Gate / rule |
|---|---|---|
| **CE/FCC/radio regulation** | Spoofing/transmitting on 2.4 GHz outside certified behavior or region/frequency mode can violate CE/FCC/SRRC and interfere with others. `gfsk_agent_cfg.json` area/freq modes and KCC clear-by-pairing can change region behavior | No RF TX in this track. Passive SDR is listen-only. Any bench RF must be shielded/conducted with owner + regulatory review; never change region mode casually |
| **Pairing/bind loss** | DUSS `06/2f` / WL `0x69` pairing writes can modify peer cache, KCC cert flag, area/frequency mode; an RC-N3 pairing attempt could drop existing bindings | Owner-gated, dedicated recoverable bench unit, known restore path; no pairing on daily-driver hardware |
| **Bricking / loader / OTA** | `00/07`/loader/reboot-bootloader paths can factory-reset or damage eFuse/firmware state (RC 2 warning precedent); we have no RC-N3 firmware/backup | Forbidden: no loader/OTA/bootloader/ADB reboot probes, no USB composition changes, no firmware writes |
| **Flight safety** | Spoofed or mis-mapped sticks/mode can cause unexpected motor/throttle behavior; spoofed goggles/air-unit states in flight are indefensible | Props off and aircraft off/disconnected for all controller/goggles bench work; physical kill switch; neutral-on-link-loss watchdog for any HID path; no flight until bench gates pass |
| **Warranty/ToS/anti-cheat** | Root/modification/virtual controllers may violate warranty/ToS and be flagged by anti-cheat | Own hardware only; no online/ranked use; document hobby/RE purpose |
| **Unknown-command probing** | RC-N3 firmware is not backed up; unknown DUML commands could change calibration/pairing/state | Read-only allowlisted commands only, each bounded, stop on unexpected response/disconnect |

---

## 7. Cross-check against Track 1–4 assumptions

The tracks sit at distinct boundaries. Only the last row is "real radio"; none of
Tracks 1–4 proves it.

| Track | Assumption / claim | Boundary layer | What it proves | What it does **not** prove |
|---|---|---|---|---|
| **T1** PC joystick / host HID (`rcn3-pc-hid`) | RC-N3 bottom-port DUML can drive a virtual PC joystick/simulator | **Host OS HID** (PC reads RC-N3 USB CDC; virtual device name/VID:PID are host-side) | RC-N3 input is readable and can be remapped to a virtual HID/joystick once 25/45 B (or owner-gated `06/24 01`) mapping is verified | RC-N3 USB identity does not change; no goggles identity, pairing, GFSK, air frame, or air relay. Public 38/58 B mismatch and untested `06/24 01` remain open (Track 1 concern) |
| **T2** Mobile/OTG + BLE-HID bridge (`rcn3-mobile-bridge`) | Android/OTG reads RC-N3 DUML and exposes BLE-HID/app input | **Host OS HID (mobile)** | Portable host-side input bridge; neutral-on-timeout watchdog can make it safe for simulators | Same boundary as T1; no DJI radio protocol, no pairing/auth bypass, no `rc171` radio identity |
| **T3** Rooted goggles + real FPV RC3 bridge (`goggles-rc3-bridge`) | Real RC3 link can be decoded in goggles userspace and exposed as FunctionFS/HID | **Goggles service + host HID** | A genuine RC3's existing paired air link produces 13-byte frames that can be decoded and bridged to PC (public precedent: `Riebart`, `hambats`) | Uses **real RC3 radio**, not RC-N3. Does not prove RC-N3 can pair/speak RC3 GFSK or that an RC-N3 identity spoof is accepted |
| **T4** Rooted goggles UI/state spoof (`goggles-ui-spoof`) | Hook `RCProductTypeManager`/`isRCTypeValid`/`isStandardController`/connection state and inject local 13-byte `0x01/0x02` | **Goggles UI/state + local DUSS consumer** | On rooted goggles, UI/state gates and Manual/Custom UI may open; local DUSS callbacks can be exercised | UI/state is not radio: no RC-N3 pairing, no PHY, no air auth, no proof of WLM/Sparrow2 air relay, no proof Neo 2 FC accepts frames (design is cross-built, not deployed/tested per `neo2-rc3-spoof.md:100-115`) |

**Boundary summary:** host-HID (T1/T2) ends at the PC/phone operating system;
goggles UI/state (T4) ends at the rooted goggles service/UI and local DUSS
injection; rooted real-RC3 bridge (T3) ends at a **genuine RC3** air link. The
real-radio boundary requires RC-N3 PHY + pairing/keys + attestation/auth + air
relay/FC acceptance — all blocked. The model asserts that no track proves any
radio-spoof condition (`track_radio_condition_coverage()` is empty for all four)
and that only T3 uses a real RC3 radio.

---

## 8. Offline artifacts and test result

- Model: `tools/controllers/rcn3_radio_model/model.py`
- Tests: `tools/controllers/rcn3_radio_model/test_model.py`
- Package init: `tools/controllers/rcn3_radio_model/__init__.py`
- Saved test output: `tools/controllers/rcn3_radio_model/test-output.txt`

Run offline:

```sh
python3 -m unittest discover -s tools/controllers/rcn3_radio_model -p 'test_*.py' -v
```

Result at time of writing: **47 tests, OK** (pure CPU, no hardware/USB/serial/ADB/RF).
Tests cover identities and the `rc171` negative assertion, DUSS `strstr`
matching and its lack of signature, 13-byte packing/mode 3/6/4 and drop
condition, DUSS `0x01/0x02`/`0x06/0x05` layouts, WL/RM checksum framing,
pairing `06/2f`/WL `0x69` payloads and state mapping, FCC/nRF52810/`1403` and
frequency-mode facts, auth unknowns, live RC-N3 session negatives (`06/24` not
sent, 25/45 vs 38/58 B), gap-layer blocking, missing-evidence register, and the
Track 1–4 boundary cross-check.

---

## 9. Sources

### Local findings and logs

- `findings/protocol/neo2-rc3-spoof.md` — link architecture, DUSS 13 B/25 B
  layouts, identity `strstr` table, pairing `06/2f`, auth caveats, UI spoof
  design, relay open blocker (`:12-29`, `:42-61`, `:74-98`, `:100-135`, `:147-171`).
- `findings/protocol/n3-gfsk-motion3-re.md` — `dji_gfsk_agent` static RE:
  WL/RM/v1 framing, `gfsk_stick_fwd` modes, `0x0102`/`0x0605`, pairing, peer
  cache, config/frequency modes, AES/auth open question (`:32-79`, `:82-341`,
  `:356-451`, `:529-555`, `:559-636`, `:719-748`).
- `findings/protocol/controller-gfsk-public-refs.md` — public survey and live
  RC-N3 check: USB/DUML, Motion 3 FCC facts, nRF52810/`1403` public sources,
  product codes, RC-N3 FCC ambiguity, notation traps, negative searches
  (`:85-177`, `:186-256`, `:258-313`, `:369-425`, `:494-534`).
- `findings/protocol/g3-mb-route-map.md` — G3 MB host map, RC host `0x60`/`0x65`,
  `gfsk_agent` peer polling and hidden-service logs (`:33-48`, `:85-88`,
  `:200-230`).
- `/home/lenny/.opendji-safe/rc-n3-live-20261225/spoof-roadmap.md` — §2–§7
  (identities, radio blockers, risks, ranked tracks).
- Live logs `/home/lenny/.opendji-safe/rc-n3-live-20261225/logs/`:
  `01-probe.txt:1-38` (bottom-port enumeration, `rc151b rc ver.a`, `rc151`,
  `Sparrow`, 25 B `06/01`, 45 B `06/27`, 6 B `06/1e`, silent `ttyACM1`),
  `02-sticks.txt:1-23` (read-only repeat; no `06/24`), `03-top-passive.txt:1-5`
  (top iAP/LogicLink, 0 passive bytes).

### Public / external sources (cited via local survey and directly)

- FCC `SS3-TKMO324` (DJI RC Motion 3): <https://fccid.io/SS3-TKMO324>
  (**PUBLIC/regulatory**; GFSK, 37×2 MHz, 2402–2474 MHz, 1/2 Mbps, SISO,
  0.123 W, 99% BW 2.05 MHz).
- FCC `SS3-RC1512303` ambiguity (listed as DJI RC-N2; aggregators claim
  RC-N3): <https://fccid.io/SS3-RC1512303> (**PUBLIC/regulatory**, ambiguous).
- DJI Neo 2 / Avata 2 compatibility pages:
  <https://www.dji.com/se/mobile/neo-2>, <https://www.dji.com/se/mobile/avata-2>
  (**PUBLIC/vendor**; controller combinations list Motion 3 / FPV Remote
  Controller 3; no "DJI RC 3" product).
- `YLabs-FPV/YStreamer` product-code table:
  <https://github.com/YLabs-FPV/YStreamer/blob/main/device/backend/src/input/duml/devices.rs>
  (**PUBLIC** table; `RC151B`, `RC221`, `RC331`; no `rc171`).
- `Riebart/dji-fpv-rc-3`:
  <https://github.com/Riebart/dji-fpv-rc-3> (**EXTERNAL**, Goggles 3 GFSK
  capture/decoder via `0x96 0x14`).
- `hambats/dji-fpv-remote3-gamepad`:
  <https://github.com/hambats/dji-fpv-remote3-gamepad> (**EXTERNAL**, real RC3
  13-byte packet/FunctionFS HID via rooted Goggles 3).
- `tinkerglass-org/tinkerglass` issue #137:
  <https://github.com/tinkerglass-org/tinkerglass/issues/137> and
  `tinkerglass-mod-analog` `README.md`/`docs/safety.md`
  (**EXTERNAL**, Goggles 3 nRF52810/SPI/`1403` pins and hardware-validated
  radio claims).
- `LAP87/OpenDJI` `findings/sdr/radio-control-and-telemetry.md`:
  <https://github.com/LAP87/OpenDJI/blob/main/findings/sdr/radio-control-and-telemetry.md>
  (**EXTERNAL**, `1403` `ZV300_GFSK` AES-CCM/ECB code and DTM strings; role
  correction in local survey).
- `DiegoGOD70/dji-neo-pc`:
  <https://github.com/DiegoGOD70/dji-neo-pc> (**EXTERNAL**, RC-N3 upper
  iAP/LogicLink, host-only no video).
- `DengXiaoping8964/dji-rc-gamepad`:
  <https://github.com/DengXiaoping8964/dji-rc-gamepad> and `eraycn/dji-rc-n3`:
  <https://github.com/eraycn/dji-rc-n3>, `gladiusxosmium/DJI-RC-N3-Joystick_MACOS`:
  <https://github.com/gladiusxosmium/DJI-RC-N3-Joystick_MACOS>
  (**EXTERNAL**, RC-N3 USB joystick, `06/24 01`, 38/58 B public layout).
- `MiloGrabie/rc-motion-3-gamepad`:
  <https://github.com/MiloGrabie/rc-motion-3-gamepad> (**EXTERNAL**, Motion 3
  USB `06/F5`/`06/38`/`06/7B`, captures).
- `o-gs/dji-firmware-tools`: <https://github.com/o-gs/dji-firmware-tools>
  (**EXTERNAL**, DUML framing/CRC and command names).
- `whitelewi1-ctrl/dji-rc2-research`:
  <https://github.com/whitelewi1-ctrl/dji-rc2-research> (**EXTERNAL**, RC 2
  loader/reboot-bootloader brick warning).
- `doesthings/FreeFCC-USB`: <https://github.com/doesthings/FreeFCC-USB>
  (**EXTERNAL**, RC-N3 firmware reports/region commands; not radio proof).
- `rusty407/dji-rc2-linux-joystick`:
  <https://github.com/rusty407/dji-rc2-linux-joystick> (**EXTERNAL**, RC 2
  `06/24 01` simulator mode).

---

## 10. Open decision

Keep RC-N3-as-FPV-RC3/Motion 3 over radio as a **blocked hypothesis**. Spend
effort on Track 1/2 host-HID (with owner-gated `06/24 01` only after baseline),
Track 4 rooted-goggles UI/state validation (no aircraft, no TX), and Track 3
real-RC3 bridge if a genuine FPV RC3 is available. Re-open the radio track only
after offline firmware evidence or passive observations answer R1–R3 with
falsifiable data, and then only under an explicit owner/regulatory gate with
props off and shielded RF.
