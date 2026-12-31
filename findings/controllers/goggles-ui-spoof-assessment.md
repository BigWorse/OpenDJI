# Adversariell bedömning: Goggles UI/state-spoof för RC3/Manual (Track 4)

**Datum:** 2026-12-27 (uppdaterad efter review; mergad från `track/goggles-ui-spoof` till `prep/o4-final`)  
**Uppdatering 2026-12-31 (LIVE/STATUS):** Live-arbetet har flyttat vidare: `0x01/0x02` till host `0x0e00` (Sparrow2 HIGH_TRA) är den live-verifierade Neo 2 O4-vägen (props off, Normal/Sport/Manual); den lokala `SpecialManager`/`0x1c00`-vägen som denna offline-modul modellerar är UI/OSD-only. Den härdade modulen och cage-planen ligger i <https://github.com/LAP87/odji-rc-spoof> (bench-only, ej flight-safe). Denna Tracks offline-simulator och adversariella review är fortfarande användbara för logikgranskning; den gamla live-modulen är **superseded** för live-bruk. Se `findings/controllers/neo2-elrs-rc-bridge-status.md` i integrations-PR #150.  
**Omfattning:** offline/statisk analys och host-tester. Ingen hårdvara, USB, ADB,
`/dev`-öppning, RF eller skrivning till goggles/RC/N3/G2/G3/O4 har använts.
**Etiketter:** **LIVE** = observerat på enhet i tidigare spår; **STATIC** =
binär-/källkod/disassembly i lokala artefakter; **PUBLIC** = publik källa;
**HYPOTHESIS** = förväntan/modell utan bench-bevis.

**Underlag/artefakter (lästa offline, ej kopierade in i repot):**

- N3 `01.00.1300` `libapp_util.so`, full sökväg
  `/home/lenny/.opendji-safe/zv300/plaintext/01.00.1300/extracted/slot2/system/lib64/libapp_util.so`,
  sha256 `25230c0a08a84c1c23b419aad317b5c6d06f75e424c050c4d2b4b9b6bd69f635`.
- G3 `01.00.1600` `libapp_util.so`, full sökväg
  `/home/lenny/.opendji-safe/g3-1600-full/system/lib64/libapp_util.so`,
  sha256 `afe182d6ce84a9dcfa71bc47ae5b90a36f28713b096103f2c9fbfbbf64306d92`.
- Både N3- och G3-`dji_glasses` har `libapp_util.so` som `DT_NEEDED`
  (**STATIC**, `readelf -d`). Själva `dji_glasses` är tunn och exporterar inte
  de hookade getterna; de ligger i `libapp_util.so`.
- Tidigare findings: `findings/protocol/neo2-rc3-spoof.md`,
  `findings/protocol/n3-gfsk-motion3-re.md`, `spoof-roadmap.md` §3c/§5–§7.

## 1. Slutsats

**STATIC/design:** befintlig modul (`mods/mods/neo2-rc-spoof/`, version
`0.3.0-b1`) är en **användarland-UI/state-spoof** i `dji_glasses`: den ljuger
om RC-typ/validitet/standardkontroller/länkstatus/GFSK-state och kan anropa
`SpecialManager::specialRemoteControl` direkt med syntetiska 13-byte
`0x01/0x02`-ramverk. Källkoden innehåller ingen RF-, pairing- eller
air-relay-kod.

**HYPOTHESIS (ej bench-verifierad):** om LD_PRELOAD-interpositionen fungerar i
`dji_glasses` på enheten kan UI/Manual/Custom-gate visa RC3-läge och ta emot
syntetiska stickvärden utan radio/parkoppling/aircraft. Det bevisar **inte**
GFSK-luften, pairing/nycklar, `dji_gfsk_agent`, air-relay eller att Neo 2
accepterar Manual.

**STATIC:** kända risker/begränsningar är nu explicit åtgärdade/dokumenterade:

- **H1 åtgärdad:** ARM-interlocken gatar nu injicerad payload. Oarmad,
  failsafe eller NULL-state ger kontrollneutral frame (roll/pitch/yaw 1024,
  throttle låg 364); live-värden injiceras endast när `armed==1` och
  `failsafe==0`. Golden all-1024 är explicit bench-only
  (`neo2-rc-spoof-bench-neutral`), inte failsafe.
- **H2 åtgärdad i modell/rapport:** `specialRemoteControl`-biverkningar är
  dokumenterade och modellerade: modebyte från annat värde än `0xff` anropar
  `RCConnectionHandler::setRCLinkStatus(false)`; gimbal-effekt och
  callback-vektorer `+0x70/+0x88/+0xa0`; typ 1–6-brancher korrigerade (typ 2
  endast gimbal/FlyCtrl-lock, typ 5 räknarbegränsad push +
  `handleRadioPacketERP`, typ 6 villkorlig gimbal + push/pack).
- **H3 åtgärdad:** modulen loggar symbolresolution, processgate/comm,
  getter-träffar/-värden och frame-räknare; bench-only neutralflagga finns;
  Steg 1–4 nedan är observerbara och skiljer golden 1024 från control-neutral
  364 samt intern persistens.
- **M1–M7/L1–L6:** manifest/Makefile/version synkad, processgate till
  `dji_glasses`, Steg 6 kräver Owner-gate D, tester utökade (40 Python + C),
  fail-closed/loggad symbolfallback, `pthread_join` i `mod_exit`, etiketter och
  claim→evidence-tabell nedan, knappmaskfix (`rc_key_to_mask` 24 unika bitar),
  event-layoutheader `mod_event.h`, `build.sh` exit 2 utan cross-artefakt,
  tmp-städning.

## 2. Inventering: vad `mod_neo2_rc_spoof` faktiskt gör

**STATIC (källkod `neo2_rc_spoof.c`, `rc_core.c`, `mod_event.h`):**

- **Processgate:** `spoof_active()` kräver att `/proc/self/comm` matchar
  `rc_comm_is_ui()` (`dji_glasses`) samt spoof-flagga och ingen `rc-kill`.
  Andra processer som ärver LD_PRELOAD får vidarebefordrad stockgetter.
- **Indata:** scannar `/dev/input/event0..31` efter namn innehållande
  `Bumblebee`; mappar `ABS_X/Y/Z/RX` till roll/pitch/throttle/yaw,
  `ABS_RY` = SF ARM, `ABS_RZ` = SB 3-läge; evdev-knappar via
  `rc_key_to_mask()` (0x130..0x13f → bitar 0..15, 0x2c0..0x2c7 → bitar 16..23,
  inga kollisioner).
- **Flaggor under `/data/local/tmp/odji/`:**
  - `neo2-rc-spoof-spoof`: aktiverar getter-spoof + 20 Hz-injektion.
  - `rc-kill`: inaktiverar getter-spoof; skickar en control-neutral frame om
    injektion pågick.
  - `neo2-rc-spoof-bench-neutral`: **bench-only**; injicerar golden all-1024
    även utan HID (throttle 1024 = mid-throttle; aldrig med aircraft/props).
- **Getter-wrappers (endast aktiva):** `getRCType`→6, `isRCTypeValid`→1,
  `isStandardController`→0, `getRcLinkStatus`→1, `getGfskState`→4.
  Symboler cachas vid init/`resolve_syms()` och loggas. Saknad realsymbol →
  loggad fail-closed fallback (typ/valid/länk/gfsk 0, standard 1) i stället
  för tyst 0.
- **Intern mutation:** `force_identity()` anropar riktig
  `updateRCInfo(6)` ca 1 gång/s via cachad symbol.
- **Injektion:** `inject_stick()` bygger packed `n2_duss_event_t` (33 B:
  `len` u32 vid +0x10, 13-byte payload vid +0x14) och anropar
  `SpecialManager::specialRemoteControl(self, NULL, ev.hdr, NULL)`.
  Event-headerns `cmd_id/cmd_set` ignoreras av callee; `hdr[0]=2` är kosmetisk.
- **H1 safety gate:** `rc_build_stick_payload()` tvingar kontrollneutral
  (1024/1024/364/1024/1024, mode 3) när `!st || st->armed==0 || st->failsafe`;
  endast armerad icke-failsafe state skickar live-spakar. `rc_build_neutral_payload()`
  är all-1024 golden och sätter uttryckligen `armed=1` (bench-bypass).
- **Failsafe/avstängning:** `fd`-fel/ENODEV/poll-hangup eller kill ger
  control-neutral; `mod_exit()` sätter `g_run=0` och `pthread_join`:ar worker
  (om inte anropad från worker-tråden).
- **Loggning:** symbolresolution (`symbols getRCType=... comm_ui=... comm=...`),
  init/version, `diag ... hooks type/valid/std/link/gfsk <last>(<hits>) inject
  ok/fail neutral force last_special_ret`, samt start/disable-meddelanden.
- **Kvarstående begränsning:** SB N/S/M och knappar kodas inte i payloaden;
  `byte[9]=0x0c` (stick mode 3), `byte[10..12]=0`; ingen `0x06/0x05`-injektion.

## 3. Statiskt verifierat i lokala artefakter (claim → evidence)

| Claim | Etikett | Bevis |
|---|---|---|
| `getRCType()` läser `this+0x134` | STATIC | N3 `0x1f6120`: `ldr w0,[x0,#0x134]; ret`; G3 `0x1295ec` samma |
| `isRCTypeValid()` läser byte `this+0x138` | STATIC | N3 `0x1f6150`; G3 `0x129604` |
| `isStandardController()` = produktptr `+0x140`, null→0, kategori `[ptr,#0xc]==3` | STATIC | N3 `0x1f7460`; G3 `0x12a7b8` |
| `getRcLinkStatus()` = mutex + `[this,#0x138]==1`; state 0/1/2/3 | STATIC | N3 `0x1f3220`, `setRCLinkStatus` `0x1f3500`; G3 `0x123b84` |
| `getGfskState()` = rå byte `[this,#0x10]`; värdet 4 = connected ej bevisat | STATIC / HYPOTHESIS | N3 `0x1d8cd0`; G3 `0x20b200`; endast getter, ingen semantic proof |
| `getFpvRCInfoSync()` strstr-ordning `rcjs170`→1, `rcss170`→2, `rcs231`→3, `rm220`→4, `rc221`→5, `rc171`→6 | STATIC | N3 `0x1f4f90`; strängadresser `0xca27c`, `0x11d44b`, `0x10ed1b`, `0xcdd39`, `0xbbb1a`, `0xda815` |
| Gate: uppdatera endast om `(typ==0 \|\| valid==0)` och `getRcLinkStatus()==1` och `isStandardRcOwnFlightAuth()==0` | STATIC | N3 `0x1f544c–0x1f547c` |
| `updateRCInfo(type)`: sätter `[0x134]=typ`, `[0x138]=1`, `pushRCInfo`, fel→tidig retur, annars produkt/callbacks/`[0x12c]`; `[0x130]` endast om typ≠0 | STATIC | N3 `0x1f54b0`; G3 `0x128908` |
| `pushRCInfo()` fel nollställer `[0x138]` och returnerar `-1001` | STATIC | N3 `0x1f4b90` (`0x1f4c04`, `0x1f4c9c`) |
| `onRCLinkStatusChanged(false)` rensar valid/`last_type`, `updateRCProductType(0)`, push, callbacks; `[0x130]` nollställs inte | STATIC | N3 `0x1f4830` |
| `specialRemoteControl`: audience-check, `len==13` vid `event+0x10`, payload `+0x14`, mode `(halfword@payload+9>>2)&7`, PLT-anrop till getters, x1/x3 och header-id ignoreras | STATIC | N3 `0x20b4e0`; G3 `0x186e28` |
| Typbranch-tabell: typ1 `0x20b600`, typ2 `0x20b6d8`, typ3 `0x20b660`, typ4 `0x20b6bc`, typ5 `0x20b72c`, typ6 `0x20b78c` | STATIC | N3 jump table `0x12b592` |
| Typ 1: valid→push+pack, sedan gimbal-check; Typ 2: endast gimbal/FlyCtrl-lock, ingen push/valid; Typ 3: invalid-logg, ingen push; Typ 4: valid→push; Typ 5: räknarbegränsad valid→push + `handleRadioPacketERP` alltid; Typ 6: gimbal-check + valid→push+pack | STATIC | N3 `0x20b600–0x20b7f0`; G3 motsvarande |
| Modebyte-biverkan: efter branch sparas payload/mode; om `mode != [this+0x1e]` och gammal `!=0xff` anropas `setRCLinkStatus(false)`; konstruktor initierar `+0x1d/+0x1e = 0xff` | STATIC | N3 `0x20a510–0x20a558`, `0x20b7f0–0x20b8f8`; G3 `0x187158–0x1871d8` |
| Callback-vektorer `+0x70/+0x88/+0xa0` och gimbal `notifyGimbalVisible` | STATIC | N3 `0x20b8fc–0x20bb54`, `0x20b720`/`0x20b7c4` |
| 13-byte payload: `[1..8]` 5×11-bit LE, `[9]` stick mode 3=`0x0c`, `[10..12]=0`; golden neutral `00 00 04 20 00 01 08 40 00 0c 00 00 00` | STATIC | `rc_core.c` + C/Python golden-tester |
| Modulens symbolnamn/version/manifest | STATIC | NDK r27c-bygge exporterar 5 GLOBAL DEFAULT-getters; `mod.json`/`N2_VERSION`=`0.3.0-b1`; manifest/Makefile-tester |
| UI-spoof påverkar inte radio/air relay i källkoden | STATIC | Källscantest + tripwire-simulator; inga RF-/modem-/agent-anrop i modulen |

## 4. Ogrundade eller felaktiga antaganden (kvar efter fixar)

1. **HYPOTHESIS:** `getGfskState()==4` är "connected/rf-up". Gettern är bara
   en byte-läsning; värdet måste bench-verifieras mot stockloggar.
2. **HYPOTHESIS:** exakt Manual/Custom-gate-predikat. Simulatorns
   `manual_ui_gate` är uttryckligen en **modell**, inte stock-UI-bevis;
   rapporterade tester av modellen bevisar bara modellens logik.
3. **STATIC/HYPOTHESIS:** `force_identity()` muterar riktig intern state och
   kan överleva avstängning samt skriva över Motion 3 (`rc221`). Kvarstår som
   risk; kräver bench-verifiering och omstart/stock-restore.
4. **STATIC:** push-fel ger inkonsistent state (intern valid=0 men hook säger 1).
5. **STATIC:** typ 6/mode 3-kanalordning utöver neutral golden är inte
   verifierad; rörliga spakar/knappar måste bench-mätas.
6. **STATIC/HYPOTHESIS:** SpecialManager-biverkningar kan trigga
   länkstatus-clear/callbacks/gimbal vid modebyte eller kanal 4-rörelse;
   exakt stock-effekt på UI/FC är inte bench-verifierad.
7. **STATIC:** LD_PRELOAD-interposition/`dlsym` i Android-linkern och
   processgate via `/proc/self/comm` är inte testade på enhet.
8. **STATIC:** all-1024 golden är mid-throttle, inte säker låggas; endast
   bench-only flagga och aldrig aircraft/props.

## 5. Vad UI-spoof kan bevisa — och inte bevisa

**Bench-förväntan (HYPOTHESIS) på dedikerad rootad bench-enhet, utan aircraft:**

- Att modulens `symbols ...`-logg visar att alla fem getters,
  `updateRCInfo` och `SpecialManager::specialRemoteControl` resolverades.
- Att processgaten är öppen endast i `dji_glasses` (`comm_ui=1`).
- Att `diag`-loggen visar hook-träffar/-värden (typ 6/valid 1/std 0/link 1/
  gfsk 4) och `inject ok`-räknare ökar.
- Att `SpecialManager` accepterar syntetisk 13-byte `0x01/0x02` med mode 3
  (special_ret=0) och uppdaterar kanal-/flight-record-callbacks.
- Att `rc-kill`/borttagen flagga skickar en control-neutral frame (throttle
  364) och stoppar injektion.
- Att UI kan visa RC3/Manual-läge utan radio.

**Kan inte bevisa (STATIC/HYPOTHESIS):**

- Att goggles sänder RF, att pairing/nycklar fungerar, att `dji_gfsk_agent`/
  aircraft accepterar ramverket, eller att Neo 2 går in i Manual.
- Att rörliga spakvärden/knappar har rätt semantik (endast layout/neutral
  golden verifierad).
- Att stock-UI:s faktiska Manual-predikat är identiskt med simulatorns modell.
- Att beteendet är säkert för flygning eller att stock-processen inte får
  oväntade callbacks/stateändringar.

## 6. Risker

- **Fel UI-läge:** Manual/Custom kan visas utan giltig radio/air-länk.
- **Förväxling med riktig RC3 / persistent state:** `force_identity()` skriver
  typ 6 och kan överleva avstängning; riktig Motion 3 kan döljas/överskrivas.
- **SpecialManager-biverkningar:** modebyte från icke-`0xff` kan anropa
  `setRCLinkStatus(false)` och rensa typ/valid/callbacks; gimbal- och
  callback-anrop kan ge UI-sidoeffekter.
- **Flygsäkerhet:** H1 ARM-gate förhindrar oarmad rörelse i payloaden, men
  Manual/SB/ARM kodas fortfarande inte; all-1024 bench-flagga är mid-throttle
  och får aldrig användas med aircraft/props. Ingen flygning.
- **Tråd-/callbackrisk:** worker-tråd anropar stock-callbacks utan känd
  synkronisering; `pthread_join` vid exit begränsar livstid men mutex/
  reentrancy är obenchtestad.
- **Processtäckning:** processgaten är comm-baserad; verifiera att child-
  processer inte matchar `dji_glasses` och att endast UI-processen påverkas.
- **Regelverk/garanti:** root/LD_PRELOAD/spoof kan bryta garanti/DJI-villkor;
  ingen RF-TX eller air-spoof utan separat gate och licensierad/avskärmad bench.

## 7. Owner-gates

1. **Owner-gate A (rootad goggles, endast UI):** explicit godkännande att
   köra preload-mod på dedikerad N3/G3, aircraft av/bortkopplad, props av,
   motor/batteri säkrat, känd stock-restore/backup, crash-guard/DISABLED-
   återställning och tidsbegränsad session. Modulen måste ligga i LD_PRELOAD
   (inte bara dlopen), `preload=true`/manifest high/default off.
2. **Owner-gate B (aircraft/transceiver på bench, props av):** krävs innan
   goggles kopplas till Neo 2/Digital Transceiver eller air-relay-test.
3. **Owner-gate C (motorer/rigg):** krävs innan motor-/arm-test; fysisk kill
   switch, neutral-vid-timeout, dokumenterad backup, ingen auto-arm.
4. **Owner-gate D (RF/CE/FCC/air-spoof):** separat regulatorisk/RF-gate krävs
   **innan Steg 6** (goggles + transceiver kan sända/parkoppla oberoende av
   UI-spoofen). Förbjud pairing-/bindningskommandon; avskärmad/licensierad
   RF-bench krävs; stoppkriterier för RF-/pairingaktivitet. Ingen TX/flygning
   förrän alla tidigare gates passerat.

## 8. Nästa minimala bench-test (owner-gated, ingen flygning)

**Steg 0 (offline, redan gjort):** kör `tools/controllers/rc_spoof_offline/
run_tests.sh`; förväntat `test_rc_core: OK` + 40 Python-tester OK.

**Steg 1 (rootad goggles, flagga saknas, observe-only):**
Starta `dji_glasses` med modulen i LD_PRELOAD och ingen spoof-flagga.
Observera i `/data/local/tmp/odji/neo2-rc-spoof.log`:
- `symbols getRCType=1 isRCTypeValid=1 isStandardController=1 getRcLinkStatus=1 getGfskState=1 updateRCInfo=1 specialRemoteControl=1 comm_ui=1 comm=dji_glasses`;
- `diag ... hooks ...` visar stockvärden/0 träffar eller minskande träffar utan
  att värden tvingas; `inject ok=0 fail=0`.
Kontrollera också att inga child-processer får spoofade getters (processgate
`comm_ui=0` i deras logg om de laddar modulen). **Stop:** krasch, saknad
symbol, `comm_ui=0` i UI, oväntad UI-/länkförändring.

**Steg 2 (UI-spoof, aircraft av, ingen RC3/Motion3 parkopplad):**
Skapa spoof-flaggan. Förvänta i logg/UI:
- `hooks type=6(...) valid=1(...) std=0(...) link=1(...) gfsk=4(...)` med
  stigande träffräknare;
- `spoof injection started (armed-live|control-neutral-unarmed-or-failsafe,
  special_ret=0)` och `inject ok>0`;
- Manual/Custom-menyns synlighet enligt HYPOTHESIS-modellen.
**Stop:** oväntad pairing-/RF-stateändring, UI-häng/krasch, `special_ret!=0`,
eller att `setRCLinkStatus(false)`-beteende ger oväntad stock-reaktion.

**Steg 3 (neutral injektion, aircraft av/props av):**
Skapa både spoof-flagga och `neo2-rc-spoof-bench-neutral` (bench-only!).
Förvänta `spoof injection started (bench-neutral-all1024, special_ret=0)`,
`inject ok` ökar i ~20 Hz och loggen visar golden all-1024-frame. För att
testa **säker** control-neutral utan HID/armed: använd HID oarmerad eller
failsafe; förvänta throttle 364, inte 1024. **Stop:** någon RF-/pairing-/
air-trafik, eller att kanaler inte är 1024 (bench) / 1024-1024-364-1024-1024
(control-neutral).

**Steg 4 (kill/flagga bort + persistens):**
Ta bort spoof-flaggan respektive skapa `rc-kill`. Förvänta exakt en
control-neutral frame (`inject ok` ökar en gång, `neutral=1`,
`spoof disabled; sent control-neutral ...`) och att injektionen upphör.
Hooks vidarebefordrar nu till **intern state**, som kan vara kvar som typ 6
(`force_identity` effekt); verifiera `diag` efter avstängning och starta om
eller återställ stock innan fortsatta tester. **Stop:** fler än en frame,
ingen neutral frame, fortsatt injektion eller oväntad state.

**Steg 5 (rörliga spakar/knappar, aircraft av):**
Först efter Steg 2–4: arm:a med SF rising edge + throttle låg, mät en axel i
taget mot DUSS-callbacks/telemetri utan RF. Verifiera kanalordning och att
oarmad hög throttle ger control-neutral (364) samt att modebyte inte ger
oväntad länk-clear (logga `link_status_clears`-beteende/stock-reaktion).
**Stop:** rörelse utan armed, oväntade callbacks/länk-clear.

**Steg 6 (endast med Owner-gate B + D):**
Goggles + Neo 2/transceiver på bench, props av, avskärmad/licensierad RF-bench,
inga pairing-/bindningskommandon. Mät om något når air/FC och om Manual
accepteras. **Stop:** oväntad motor-/armrespons, RF-/pairingaktivitet eller
avsaknad av isolering.

## 9. Offline-testresultat och filer

- `mods/mods/neo2-rc-spoof/test_host.sh`: `test_rc_core: OK` (golden, stick
  mode 3, H1 ARM/failsafe-gate, re-arm efter länkförlust, debounce-revert,
  24-bitars knappmask, packed event-layout 33 B, comm-gate, negativa/NULL-args).
- `tools/controllers/rc_spoof_offline/test_rc_spoof_sim.py`: **40 tester OK**
  (strstr/gates, updateRCInfo/push-fel, länkläge/GFSK, getter-fallback,
  processgate, missing-symbol fail-closed/logg, flagga-skapad-sent/kill-utan-
  injektion, ARM-gate, bench-neutral, H2 typ 1–6 + gimbal/callbacks/
  modebyte→setRCLinkStatus(false), gfsk mode 3/4/6/drop/invalid, modell-gate,
  radio-tripwire + källscan, header/manifest/Makefile/version-konsistens).
- Sparad output: `tools/controllers/rc_spoof_offline/test-output.txt`.
- Cross-build med NDK r27c (`aarch64-linux-android28-clang`) via
  `mods/mods/neo2-rc-spoof/build.sh` eller `make mod_neo2_rc_spoof.so`
  (endast lokal kompilering, ingen enhet).
