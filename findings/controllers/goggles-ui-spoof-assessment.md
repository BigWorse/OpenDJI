# Adversariell bedömning: Goggles UI/state-spoof för RC3/Manual (Track 4)

**Datum:** 2026-12-27  
**Omfattning:** offline/statisk analys och host-tester. Ingen hårdvara, USB, ADB,
`/dev`-öppning, RF eller skrivning till goggles/RC/N3/G2/G3/O4 har använts.
**Underlag:** `findings/protocol/neo2-rc3-spoof.md`,
`findings/protocol/n3-gfsk-motion3-re.md`,
`safe/.../spoof-roadmap.md` §3c/§5–§7, befintlig modul
`mods/mods/neo2-rc-spoof/` (hämtad från `bc9094a` i denna track-worktree) samt
lokal, orörd vendor-artefakt i scratch (endast läsning/disassembly):
N3 `01.00.1300` `libapp_util.so` (`sha256 25230c0a08a84c1c…`) och G3
`01.00.1600` `libapp_util.so` (`sha256 afe182d6ce84a9dc…`). Både N3- och
G3-`dji_glasses` har `libapp_util.so` som `DT_NEEDED`.

## 1. Slutsats

Befintlig modul är en **ren användarland-UI/state-spoof** i `dji_glasses`:
den ljuger om RC-typ/validitet/standardkontroller/länkstatus/GFSK-state och
trycker in syntetiska 13-byte `0x01/0x02`-stickramverk i
`SpecialManager::specialRemoteControl`. Den kan därför (om LD_PRELOAD-
interpositionen fungerar på enheten) få goggles-UI och Manual/Custom-gate att
visa RC3-läge och ta emot stickvärden **utan radio, utan parkoppling och utan
aircraft**.

Det bevisar **ingenting** om GFSK-luften, pairing/nycklar, `dji_gfsk_agent`,
air-relay eller om Neo 2 accepterar Manual. Dessutom har modulen konkreta
brister/risker: den saknar kodning av SB-läge (N/S/M) och ARM i payloaden,
injicerar aldrig `0x06/0x05`, och `force_identity()` skriver om *riktig*
intern `RCProductTypeManager`-state till typ 6, vilket kan överleva att
spoof-flaggan tas bort (och kan skriva över en riktig Motion 3/`rc221`).

## 2. Inventering: vad `mod_neo2_rc_spoof` faktiskt gör

- **Källa:** `mods/mods/neo2-rc-spoof/{neo2_rc_spoof.c,rc_core.c,rc_core.h}`.
- **Indata:** scannar `/dev/input/event0..31` efter namn innehållande
  `Bumblebee`; mappar `ABS_X/Y/Z/RX` till roll/pitch/throttle/yaw,
  `ABS_RY` = SF ARM, `ABS_RZ` = SB 3-läge; evdev-knappar till bitmask.
- **Aktiveringsvillkor:** `/data/local/tmp/odji/neo2-rc-spoof-spoof` finns och
  `/data/local/tmp/odji/rc-kill` saknas.
- **Interponerade getters (endast när aktiv):**
  - `_ZN20RCProductTypeManager9getRCTypeEv` → `6`
  - `_ZN20RCProductTypeManager13isRCTypeValidEv` → `1`
  - `_ZN20RCProductTypeManager20isStandardControllerEv` → `0`
  - `_ZN19RCConnectionHandler15getRcLinkStatusEv` → `1`
  - `_ZNK11GfskManager12getGfskStateEv` → `4`
  - Inaktiv: vidarebefordrar via `dlsym(RTLD_NEXT, sym)`, fallback 0.
- **Intern mutation:** `force_identity()` anropar `dlsym(RTLD_DEFAULT,
  "_ZN20RCProductTypeManager12updateRCInfoE7RC_TYPE")` med `6` ca 1 gång/s.
- **Injektion:** `inject_stick()` bygger en 33-byte packed event-struktur:
  20-byte header (endast `hdr[0]=2`, `hdr[0x10]=13`) + 13-byte payload, och
  anropar `SpecialManager::specialRemoteControl(self, NULL, ev, NULL)` direkt
  var 50 ms (≈20 Hz) medan HID-länken är öppen eller injektionen redan
  startat.
- **Fallback:** vid `fd`-fel/ENODEV/poll-hangup → `link_ok=0` → `rc_core`
  failsafe; fortsatta injektioner skickar nollställd state (roll/pitch/yaw
  centrerade, throttle `364`, ej alla-1024). När flagga/kill stänger av
  spoofen skickas **en** sådan frame och injektionen stannar.
- **Payload:** 5×11-bit LE kanaler i byte 1..8 (bitoffset 0/11/22/33/44),
  `byte[9]=0x0c` (stick mode 3 = RC3), `byte[10..12]=0`. Golden neutral:
  `00 00 04 20 00 01 08 40 00 0c 00 00 00`.
- **Kodningsgap:** `rc_core` debouncar SB N/S/M i `rc_state_t.mode`, men
  `rc_build_stick_payload()` använder aldrig `st->mode`, `st->armed` eller
  `st->buttons`; payloaden är identisk för NORMAL/SPORT/MANUAL och ARM.
  Modulen injicerar inte heller `0x06/0x05` (25-byte knapp/läge-rapport).

## 3. Statiskt verifierat i lokala artefakter

Allt nedan är läst/disassemblerat offline; inga vendor-filer är kopierade in i
repot.

### 3.1 N3 01.00.1300 — `libapp_util.so` (`sha256 25230c0a…`)

| Symbol | Adress | Verifierat beteende |
|---|---:|---|
| `RCProductTypeManager::getRCType()` | `0x1f6120` | `ldr w0,[x0,#0x134]; ret` |
| `getLastRCType()` / `getLastConnectedRCType()` | `0x1f6130` / `0x1f6140` | `[x0,#0x12c]` / `[x0,#0x130]` |
| `isRCTypeValid()` | `0x1f6150` | `ldrb w0,[x0,#0x138]; ret` |
| `isStandardController()` | `0x1f7460` | product-ptr `[x0,#0x140]`; null→0; annars kategori `[ptr,#0xc]==3` |
| `updateRCInfo(RC_TYPE)` | `0x1f54b0` | skriver `[0x134]=typ`, `[0x138]=1`; `pushRCInfo()`; vid fel retur utan produktuppdatering/callbacks; annars `updateRCProductType()`, callbacks, `[0x12c]/[0x130]` |
| `pushRCInfo()` | `0x1f4b90` | PushManager-callback; **fel nollställer `[0x138]=0`** |
| `getFpvRCInfoSync()` | `0x1f4f90` | skickar `device_info`, kör `strstr` i ordning: `rcjs170`→1, `rcss170`→2, `rcs231`→3, `rm220`→4, `rc221`→5, `rc171`→6; uppdaterar endast om `(typ==0 || valid==0)` och `getRcLinkStatus()` sann och `FlightAuthManager::isStandardRcOwnFlightAuth()` falsk |
| `onRCLinkStatusChanged(up=false)` | `0x1f4830` | nollställer valid/`last_type`, `updateRCProductType(0)`, `pushRCInfo`, callbacks |
| `RCConnectionHandler::getRcLinkStatus()` | `0x1f3220` | mutex, returnerar `[this,#0x138]==1`; `setRCLinkStatus()` har states 0/1/2/3 |
| `GfskManager::getGfskState()` | `0x1d8cd0` | `ldrb w0,[x0,#0x10]; ret` (rå byte; innebörden av värde 4 är inte bevisad härifrån) |
| `SpecialManager::specialRemoteControl(client,event,void*)` | `0x20b4e0` | avvisar `HdvtManager::getIsInAudience()==1`; läser `len` som u32 vid `event+0x10`, kräver `len==13`; payload vid `event+0x14`; stick mode = `(halfword@payload+9 >> 2)&7`; anropar `getRCType()`/`isRCTypeValid()` via **PLT**; jump table typ 1..6; typ 6 → `0x20b78c` (kräver `isRCTypeValid()` innan `specialPushChannelsValueToEw` + `speciaPackRcParamToFlightRecord`). Argument x1/x3 och event-header `cmd_id/cmd_set` läses inte. |

### 3.2 G3 01.00.1600 — `libapp_util.so` (`sha256 afe182d6…`)

Samma ABI/semantik för de hookade getterna verifierad, men adresserna skiljer
sig: `getRCType` `0x1295ec` (`[x0,#0x134]`), `isRCTypeValid` `0x129604`
(`[x0,#0x138]`), `isStandardController` `0x12a7b8` (kategori 3),
`updateRCInfo` `0x128908`, `getRcLinkStatus` `0x123b84`, `getGfskState`
`0x20b200` (`[x0,#0x10]`), `specialRemoteControl` `0x186e28` (samma
`event+0x10 == 13`, payload `+0x14`, mode-bits, typ 6-väg).

**Konsekvens för modulen:** modulen använder inte hårdkodade adresser utan
manglade symbolnamn + `dlsym`/LD_PRELOAD. Det är rätt design för att tåla
adressdrift mellan N3/G3, men själva interpositionen och `dlsym(RTLD_DEFAULT/-
NEXT)` i Android-linkern är fortfarande **obenchtestad**.

## 4. Ogrundade eller felaktiga antaganden

1. **”Spoofar FPV RC3 och injicerar Manual/Acro-sticks”** — överdrift.
   Modulen skriver bara RC3 *stick mode* 3 i payloaden. SB N/S/M och ARM
   kodas inte alls; inget `0x06/0x05`; ingen Manual-parameter (`0x03/F9`)
   eller FC-kommando skickas. UI-gaten kan visa Manual, men payloaden bär
   inte det läget.
2. **`getGfskState() == 4` = ”connected/rf-up”** är inte bevisat från
   artefakten; funktionen är bara en byte-läsning. Värde 4 kan ha annan
   semantik i state-maskinen och bör verifieras mot loggar/stock-beteende.
3. **Exakt Manual/UI-gate-formel** är inte fullt härledd. Vår simulator
   använder en konservativ modell (`valid && type==6 && !standard && link &&
   gfsk==4`), men stock-UI kan läsa andra fält/direkt interna värden eller
   kräva fler villkor.
4. **`force_identity()` är inte bara en overlay.** Den anropar riktig
   `updateRCInfo(6)` och skriver `[0x134]=6`, `[0x138]=1`, uppdaterar
   produktobjekt och callbacks. Efter att spoof-flaggan/kill tas bort
   fortsätter den interna typen vara 6 (och `getFpvRCInfoSync` hoppar över
   ny query eftersom typ≠0 och valid=1) tills länkförlust/omstart återställer.
   En riktig Motion 3 (`rc221`=5) kan därmed skrivas över.
5. **Push-fel ger inkonsistent state:** `updateRCInfo(6)` sätter typ/valid,
   men `pushRCInfo()`-fel nollställer valid och hoppar över
   produktuppdatering/callbacks. Getter-hooken rapporterar ändå valid=1/typ=6;
   kod som läser fälten direkt eller produktobjektet ser något annat.
6. **`specialRemoteControl` accepterar typ 6 utan intern valid** när
   getter-hooken är aktiv, eftersom dess `getRCType()`/`isRCTypeValid()`
   går via PLT och därmed träffar preload-wrappern. Det gör UI-injektionen
   möjlig trots trasig intern state, men också att UI och interna konsumenter
   kan vara oense.
7. **Header-fälten i eventet ignoreras av `specialRemoteControl`** (verifierat
   i N3/G3-disassemblering). Modulens `hdr[0]=2` utan `cmd_set` fungerar för
   direktanropet, men kringgår DUSS-eventlagrets normala validering/dispatch.
8. **Kanalordning/knappbitar för typ 6/mode 3** är inte verifierad utöver
   neutral golden. `specialRemoteControl` har olika kanalavkodning för
   mode 6 kontra övriga modes; rörliga spakvärden och knappar måste bench-
   verifieras innan de kan påstås betyda roll/pitch/throttle/yaw.
9. **Neutral-definition:** all-1024 golden (`rc_build_neutral_payload`) skiljs
   från failsafe/avstängnings-frame (throttle `364`). README/kommentarer bör
   inte kalla dessa samma sak; båda är testade nu.
10. **Ingen RF/air-relay:** modulen rör varken `dji_gfsk_agent`, SPI/modem,
    pairing eller air-unit. Att `SpecialManager` tar emot en frame betyder bara
    att goggles UI-lager accepterade den.

## 5. Vad UI-spoof kan bevisa — och inte bevisa

**Kan bevisa (på dedikerad rootad bench-enhet, utan aircraft):**

- Att LD_PRELOAD-interposition av de fem `libapp_util.so`-getterna fungerar i
  `dji_glasses` och ändrar vad UI/gate-anropare ser.
- Att `SpecialManager::specialRemoteControl` accepterar syntetisk 13-byte
  `0x01/0x02` med mode 3 och uppdaterar kanal-/flight-record-callbacks.
- Att flagga/kill ger fallback och att `rc-kill` skickar en neutral frame.
- Att UI kan visa RC3/Manual-läge utan radio.

**Kan inte bevisa:**

- Att goggles sänder något över GFSK, att pairing/nycklar fungerar, att
  `dji_gfsk_agent`/aircraft accepterar ramverket, eller att Neo 2 går in i
  Manual.
- Att rörliga spakvärden/knappar har rätt semantik (endast neutral golden är
  verifierad).
- Att beteendet är säkert för flygning eller ens att stock-processen inte
  kraschar/byter state oväntat.

## 6. Risker

- **Fel UI-läge:** Manual/Custom kan visas trots att ingen giltig radiokontroll
  eller air-länk finns; användaren kan tro att Manual är aktivt.
- **Förväxling med riktig RC3 / persistent state:** `force_identity()` skriver
  om intern typ till 6 och kan överleva avstängning; en riktig Motion 3 kan
  döljas/överskrivas. Loggar och UI kan visa rc171 även när hårdvaran är
  rc221 eller inget är parkopplat.
- **Flygsäkerhet:** om en framtida air-relay skulle existera kan syntetiska
  stickvärden nå aircraft. Modulen saknar dessutom verifierad Manual/ARM-
  kodning, har ingen riktig watchdog mot air-länk (endast evdev-fd/kill),
  och kan injicera neutral/fortsatt ström vid HID-förlust medan flaggan är
  kvar. Ingen flygning; props av/motor disabled.
- **State-/crashrisk:** `updateRCInfo`/callbacks och `SpecialManager`-anrop
  från mod-tråden kan interagera med UI-trådar; ABI-/mutex-/callback-beteende
  är inte bench-testat. `access()` i varje getter-hook kan ge overhead.
- **Regelverk/garanti:** root, LD_PRELOAD och spoof kan bryta garanti/DJI-villkor;
  ingen RF-TX eller air-spoof utan separat licensierad/avskärmad bench och
  owner-gate.

## 7. Owner-gates

1. **Owner-gate A (rootad goggles, endast UI):** explicit godkännande att
   köra preload-mod på dedikerad N3/G3, med aircraft av/bortkopplad, props av,
   motor/batteri säkrat, känd stock-restore/backup och tidsbegränsad session.
   Ingen USB/ADB/annat i denna offline-track; detta är nästa Steg.
2. **Owner-gate B (aircraft/transceiver på bench, props av):** krävs innan
   goggles kopplas till Neo 2/Digital Transceiver eller någon air-relay-test.
   Verifiera först att UI-spoof inte påverkar RF/pairing; mät om `0x03/F9`
   eller andra FC-kommandon skickas.
3. **Owner-gate C (motorer/rigg):** krävs innan någon motor-/arm-test; fysisk
   kill switch, neutral-vid-timeout, dokumenterad backup, ingen auto-arm.
4. **Owner-gate D (RF/CE/FCC/air-spoof):** separat regulatorisk och RF-gate;
   ingen TX i denna track. Ingen flygning förrän alla tidigare gates passerat.

## 8. Nästa minimala bench-test (owner-gated, ingen flygning)

1. **Steg 0 (offline, redan gjort):** kör `tools/controllers/rc_spoof_offline/
   run_tests.sh`; verifiera C-kärna + 27 simulator-tester.
2. **Steg 1 (rootad goggles, flagga saknas):** ladda modulen i observe-läge
   (ingen spoof-flagga). Bekräfta i logg att `libapp_util.so`-symbolerna
   hittas och att getters vidarebefordrar stockvärden. Kontrollera att inget
   kraschar och att UI är oförändrat. **Stop:** krasch, ingen symbol, oväntad
   UI-/länkförändring.
3. **Steg 2 (UI-spoof, aircraft av, ingen RC3/Motion3 parkopplad):** skapa
   spoof-flaggan. Verifiera `getRCType=6`, `isRCTypeValid=1`,
   `isStandardController=0`, `getRcLinkStatus=1`, `getGfskState=4` via logg/UI;
   kontrollera Manual/Custom-menyns synlighet och att stock-UI inte visar
   felaktig länkstatus. **Stop:** oväntad pairing-aktivitet, RF-stateändring,
   UI-häng/krasch.
4. **Steg 3 (neutral injektion):** låt modulen injicera endast neutral
   golden-frame i 20 Hz; verifiera att `SpecialManager`-callbacks får 1024 på
   alla kanaler och att inget skickas vidare till RF/aircraft. **Stop:** någon
   RF-/pairing-/air-trafik, eller att kanaler inte är neutrala.
5. **Steg 4 (kill/flagga bort + persistens):** ta bort flaggan respektive
   skapa `rc-kill`; verifiera att exakt en neutral frame skickas och att
   getters återgår. Kontrollera särskilt om intern `getRCType` fortfarande är
   6 efter avstängning; om ja, dokumentera och starta om/återställ innan
   fortsatta tester.
6. **Steg 5 (rörliga spakar/knappar):** först efter steg 2–4, med aircraft av:
   mät en axel i taget mot de DUSS-callbacks/telemetri som goggles exponerar
   (utan RF). Verifiera kanalordning och att SB/ARM inte påstås fungera förrän
   kodning finns.
7. **Steg 6 (endast med Owner-gate B):** goggles + Neo 2/transceiver på bench,
   props av; mät om något alls når air/FC och om Manual accepteras. **Stop:**
   oväntad motor-/armrespons, air-länkändring eller avsaknad av isolering.

## 9. Offline-testresultat och filer

- `mods/mods/neo2-rc-spoof/test_host.sh`: `test_rc_core: OK` (inkl. golden
  neutral, stick mode 3, SB/ARM-kodningsgap, failsafe-throttle 364).
- `tools/controllers/rc_spoof_offline/test_rc_spoof_sim.py`: **27 tester OK**
  (strstr-tabell/ordning/gates, updateRCInfo/push-fel, länkstatus/GFSK,
  getter-fallback, neutral/kill, persistent force_identity, specialRemoteControl
  längd/audience/typ-branch, mode-bits, gfsk_stick_fwd mode 3/4/6/rate-limit/
  drop, UI/Manual-gate, radio/air-relay-isolering).
- Sparad output: `tools/controllers/rc_spoof_offline/test-output.txt`.
- Cross-build med NDK r27c (`aarch64-linux-android28-clang`) via
  `mods/mods/neo2-rc-spoof/build.sh` lyckades (host-validering av byggflödet;
  ingen enhet använd).
