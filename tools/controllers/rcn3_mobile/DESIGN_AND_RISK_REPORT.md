# RC-N3 mobilbrygga — design, protokoll och riskrapport

**Datum:** 2026-12-27  
**Status:** offline/statisk prototyp och tester. Ingen hårdvara, inget USB/ADB/serial, ingen BLE-sändning och inga DUML-writes har körts eller implementerats i detta spår.  
**Område:** Track 2 — RC-N3 via Android USB-OTG + BLE-HID/ESP32-brygga.  
**Katalog:** `tools/controllers/rcn3_mobile/`

Etiketter genomgående: **LIVE** = observerat på vår RC-N3 i live-loggarna 2026-12-25; **PUBLIC_CLAIM** = publikt projekt/author-claim, inte reproducerat på vår enhet; **HYPOTHESIS** = förklaringsmodell som inte är bevisad; **STATIC** = vår egen offline-kod/design i denna katalog.

---

## 1. Vad som byggts

| Fil | Syfte |
|---|---|
| `rcn3_duml.py` | Ren DUML-inputparser för abstraherad CDC-ACM-byteström. Läser/validerar DUML v1 via repo-codec `tools/duml/duml/frame.py`, delar upp strömmen med CRC-baserad resynk och tolkar RC-N3 set `0x06`: `06/01`, `06/27`, `06/1e`. Separerar LIVE-varianter (25/45/6 B) från PUBLIC_CLAIM-varianter (38/58/19 B). **Ingen TX-funktion, inga hårdvaruimporter.** |
| `hid_mapper.py` | Kalibrering/center, HID-reportlayout (6 axlar + knappar + mode + flaggor), watchdog med neutral vid timeout, fail-safe neutral för omappade LIVE-format, `HidReport.pack()/unpack()` samt `MobileBridgeSimulator` som kör råa DUML-bytes → HID-reports offline. |
| `rcn3_hid_protocol.h` | Portabel C-header för ESP32/Android med samma 17-byte-report, flaggor, knappbitar, kalibreringshjälp `rcn3_hid_axis_from_raw()`, `rcn3_hid_pack()/unpack()` och neutral-generator. Endast protokoll/header; ingen BLE/USB-stack och ingen hårdvarukod. |
| `fixtures/build_fixtures.py` | Reproducerbar offline-generator för `fixtures/frames.json`. |
| `fixtures/frames.json` | 9 syntetiska DUML-ramar: 4 LIVE-payloadvarianter + 5 PUBLIC_CLAIM-layouter, alla med giltig CRC och rå payload. |
| `simulate.py` | Offline demo: fixture-ramar → HID-reports (LIVE omappat → neutral; PUBLIC_CLAIM demo-mappning; watchdog → neutral). |
| `tests/test_rcn3_duml.py`, `tests/test_hid_mapper.py`, `tests/hid_header_smoke.c` | 31 offline-tester inklusive C-header-kompilering/smoke-körning. |
| `TEST_RESULTS.txt` | Sparad testkörning (kommando + output + exit-kod). |

Inga delade filer (`FINDINGS_LOG.md`, root-README, `tools/duml/*`, m.m.) har ändrats.

---

## 2. DUML-input: format, flags och försiktighet

### 2.1 LIVE-varianter (observerade 2026-12-25)

Källa: `/home/lenny/.opendji-safe/rc-n3-live-20261225/logs/01-probe.txt`, `02-sticks.txt` och `findings/protocol/controller-gfsk-public-refs.md` §6.

| Route | Längd | LIVE-observation | Parserbeteende |
|---|---|---|---|
| `06/01` | **25 B** | `00` + åtta 3-bytegrupper `00 00 04`; svar från `0x0e` även när `0x06` adresserats | `fmt="live_25"`, `axes=None`, rå payload + `candidate_12bit` (värde `>>8 & 0xfff` = 1024) märkt **HYPOTHESIS**. Publika 38 B-offsets appliceras **inte**. |
| `06/27` | **45 B** | `0x06`/`0x0e` svar; byte 19 varierade `0x17`/`0x18`; inga kontrollerade knapptryckningar finns | `fmt="live_45"`, `mode=None`, `buttons=None`; rå payload bevaras. Publika 58 B-offsets (28/29) appliceras **inte**. |
| `06/1e` | **6 B push** | `06→0a`, seq `0x0001`, typ `0x20`, `280a00006401`, ca 1 Hz; query gav ingen annan statusreply | `fmt="live_6"`, `battery_percent=None`, kandidatfält `{voltage_mv: 2600, percent: 100, status: 1}` märkta **HYPOTHESIS**. Publika 19 B-battery-offset 15 appliceras **inte**. |

**Fail-safe:** Ett LIVE-format utan verifierad mappning ger neutral HID-output (0-axlar/knappar) och flaggorna `AXES_UNMAPPED`/`BUTTONS_UNMAPPED` + timeoutflaggor. Den kan aldrig råka skicka gissade spakvärden. `candidate_12bit` och hypotetiska statusfält är endast metadata för offline-analys.

### 2.2 PUBLIC_CLAIM-varianter

Källa: `findings/protocol/controller-gfsk-public-refs.md` §3.3 (DengXiaoping8964/dji-rc-gamepad, eraycn/dji-rc-n3, gladiusxosmium, rusty407). Dessa är author-claims, inte verifierade på vår firmware.

| Route | Längd | Publik layout (PUBLIC_CLAIM) | Parserbeteende |
|---|---|---|---|
| `06/01` | **38 B** | fem `uint16 LE` på payload-offsets **13, 16, 19, 22, 25**; idle 1024, range ca 364…1684 | `fmt="public_38"`, `axes` i den ordningen, flaggat `PUBLIC_CLAIM`; fysiska axelroller/riktningar är **HYPOTHESIS** tills T2-korrelation. |
| `06/27` | **58 B** | byte 28 = mode (`0x00` S, `0x10` N, `0x20` C); byte 29 = knappar (`0x02` Fn, `0x04` foto/video, `0x60` shutter, `0x80` pause) | `fmt="public_58"`, `mode`, `buttons_raw`, bool-dict; flaggat `PUBLIC_CLAIM`. |
| `06/1e` | **19 B** | byte 15 = batteriprocent | `fmt="public_19"`, `battery_percent` (0…100 annars `None`); flaggat `PUBLIC_CLAIM`. |

Andra längder ger `fmt="unknown_*"` med rå payload och varning. Icke-`0x06`-ramar ignoreras av RC-N3-decodern.

### 2.3 Strömhantering

`DumlStreamParser` tar emot godtyckliga delchunks, tål skräp före/emellan ramar, falska `0x55`-synkar och korrupt CRC (ramen släpps, nästa giltiga ram hittas). Den använder `crc8`/`crc16` och `decode()` från `tools/duml/duml/frame.py`; inga egna CRC-varianter. Testet matar en byte i taget genom alla fixtures.

---

## 3. HID-reportlayout och bryggprotokoll (STATIC)

**17 byte, report ID `0x01`, little-endian.** Samma layout i `hid_mapper.py` och `rcn3_hid_protocol.h`; C-headern packar/unpackar explicit byte-för-byte så struct-padding/endianness inte kan glida.

| Offset | Storlek | Fält |
|---:|---:|---|
| 0 | 1 | `report_id = 0x01` |
| 1 | 12 | `axes[6]` som `int16 LE`: `lx, ly, rx, ry, aux1, aux2`; område `-32767…+32767`, `0` = neutral/center |
| 13 | 2 | `buttons` som `uint16 LE`: bit0 Fn, bit1 photo/video, bit2 shutter, bit3 pause |
| 15 | 1 | `mode`: 0 = S, 1 = N, 2 = C, 3 = okänd/omappad |
| 16 | 1 | `flags`: bit0 axes valid, bit1 axes timeout/neutral, bit2 buttons valid, bit3 buttons timeout/neutral, bit4 axes unmapped, bit5 buttons unmapped |

**Neutral vid timeout/watchdog:** Standard **250 ms** (`WATCHDOG_DEFAULT_S`, `RCN3_HID_WATCHDOG_MS`). Axlar och knappar har separata tidsstämpel/watchdogs; när en källa är äldre än 250 ms blir dess axlar `0` respektive knappar `0`/mode okänd och timeout-flaggan sätts. Om ingen giltig mappad frame någonsin kommit är rapporten också neutral + `AXES_TIMEOUT`/`BUTTONS_TIMEOUT`. `force_neutral()`/`rcn3_hid_make_neutral()` finns för omedelbar nollning vid tappad USB-/BLE-länk. **Både sändare och mottagare (ESP32/Android) ska ha en egen watchdog** så BLE-bortfall aldrig lämnar fastnade spakar.

**Kalibrering/center:** `AxisCalibration(min, center, max, invert, deadzone)` kräver `0 <= min < center < max <= 65535`, mappar linjärt med heltalsavrundning (samma formel i Python och C), stöder invertering och dödgzon. `CalibrationSet.public_rcn3()` använder publika default `364/1024/1684` (**PUBLIC_CLAIM**) och `invert_y=False` eftersom riktning inte är LIVE-verifierad; `with_center()`/`replace()`/`from_triples()` låter en framtida owner-godkänd T2/T3-kalibrering matas in utan att ändra protokollet. `06/38`-get är inte live-verifierat på RC-N3 i vårt spår och inga kalibrerings-setters finns.

**Axelroller:** Publika 38 B-listan säger bara fem offsets, inte vilken fysisk spak/reglage varje offset är. Standardmappningen `axis_0…axis_4 → lx, ly, rx, ry, aux1` är därför **HYPOTHESIS** och ska bekräftas med T2 (en kontroll i taget) innan den används mot simulator. `aux2` är reserverad (0 tills vidare).

**Exempel offline-demo** (se `simulate.py`): PUBLIC_CLAIM 38 B moved ger `lx=32767, ly=-32767, ry=-25419, aux1=25419`; LIVE 25 B/45 B ger neutral med `AXES_UNMAPPED`/`BUTTONS_UNMAPPED`; efter 250 ms watchdog blir allt neutralt.

---

## 4. Android USB-OTG: begränsningar och arkitektur

### 4.1 Platform-/OTG-begränsningar

- **Orootad Android kan normalt inte skapa en global system-HID-enhet.** En vanlig app saknar `uinput`/`uhid`-åtkomst och rättighet att registrera en systembred `InputDevice`. Android har visserligen vissa OEM-/API-beroende Bluetooth-HID-möjligheter, men det är inte en generell, pålitlig väg för en vanlig app att bli en systemgamepad. Därför bygger designen inte på att telefonen själv är HID-enhet.
- **USB-OTG:** telefonen måste ha USB-host-läge (`android.hardware.usb.host`), OTG-adapter och appen måste få USB-behörighet och själv claima rätt interface via Android USB Host API. RC-N3 bottenport är en CDC-ACM-enhet (LIVE Linux-descriptor: `2ca3:1020`, product `C5`, `bcdDevice 0404`, IF0/1 vendor `ff/43/01`, IF2/3 CDC-ACM = `ttyACM0` aktiv, IF4/5 CDC-ACM = `ttyACM1` tyst). Android kan sakna automatisk `cdc_acm`-bindning; en usb-serial-implementation i appen (eller privileged/system-integration) krävs, och exakta IF-nummer ska verifieras från descriptor-trädet på telefonen. Topporten (`ff/f0/00` iAP + `ff/f0/01` LogicLink) ska inte användas eller impersoneras.
- **Ström/latens:** OTG-adaptern kan behöva strömförsörjning/charge-through; RC-N3 är batteridriven men telefonens OTG-budget kan begränsa. 115200 8N1 och 20 Hz pollning är låg bandbredd; BLE-latens/jitter och Android-strömspar kan ändå påverka watchdog-marginalen.
- **Ingen publik direkt RC-N3→Android system-HID-app hittad** (**PUBLIC/EXTERNAL-gap**). Att Android USB-host kan läsa samma DUML är **HYPOTHESIS** tills testats med kända ramar på enhet; offline-delen är därför byggd först.
- **Att samtidigt vara USB-host för RC-N3 och BLE-HOGP-host för en ESP32 på samma telefon** är en **HYPOTHESIS** som måste verifieras per OEM/Android-version (systemets HID-host-stack och appens BLE-anslutning kan krocka). Robustare varianter nedan.

### 4.2 Tre möjliga arkitekturer

1. **Rekommenderad BLE-HID/ESP32-brygga (annan host eller PC/konsole):** Android-telefon = USB-host för RC-N3, läser DUML och skickar 17-byte-report över BLE GATT till ESP32. ESP32 = BLE-HID-enhet (och/eller USB-HID) mot målenheten, med egen watchdog och neutral vid BLE-tapp. Telefonen behöver ingen root/system-HID. Transportens GATT-UUID:er är inte specificerade här (applikationsval, inte en publik claim); endast 17-byte-payloaden är kontraktet.
2. **App-intern input:** Android-appen läser RC-N3 via OTG och använder axlar/knappar direkt i sin egen app/simulator/FPV-klient. Ingen system-HID och ingen ESP32 krävs, men bara appar med egen input-integration fungerar. Kräver owner-gate för appen och flygsäkerhetsregler.
3. **Rootad/privilegierad Android eller OEM-stöd:** `uhid`/FunctionFS/priviligierad systemapp eller tillverkarspecifik HID-väg. Inte antaget, kräver explicit owner-gate och root/privilegier; ingen sådan kod finns här.

---

## 5. Exakta steg (framtida, owner-gated där hårdvara berörs)

### 5.1 Offline nu (inget hårdvarubehov)

```sh
cd /home/lenny/.opendji-safe/rc-n3-live-20261225/tracks/rcn3-mobile-bridge
python3 -m unittest discover -s tools/controllers/rcn3_mobile/tests -v
python3 tools/controllers/rcn3_mobile/simulate.py
# vid behov regenerera fixtures (endast offline):
python3 tools/controllers/rcn3_mobile/fixtures/build_fixtures.py
```

### 5.2 Linux-host (referens, endast efter owner-OK för hårdvara)

1. Säkerhetsförutsättningar: RC-N3 fri från påslagen aircraft, aircraft av/bortkopplad, props av; endast bottenporten för DUML; topporten lämnas passiv; tidsgräns och loggning på varje session.
2. Identifiera enhet: `2ca3:1020`, `C5`, `bcdDevice 0404`, aktiv CDC-ACM (Linux `ttyACM0`; `ttyACM1` tyst). Ingen ADB/root på RC-N3, inga USB-kompositionsbyten.
3. Kör endast passiv lyssning (T1) eller redan bevisade read-only-pollningar `06/01`/`06/27` (T2) med owner-OK; `06/1e` är push. Spela in tid + vilken kontroll som rördes, en kontroll i taget. **Skicka inte `06/24 01`** utan separat explicit owner-gate (T4).
4. Mata den inspelade bytesströmmen genom `DumlStreamParser`/`RcN3Decoder` offline; använd först när en verifierad LIVE-mappning finns (T2/T3). Tills dess är LIVE-format neutrala/omappade.

### 5.3 Android-mobil (framtida app, owner-gated)

1. Förberedelse: OTG-adapter, Android-telefon med USB-host, RC-N3 bottenport (charge/tuning-USB-C enligt publik beskrivning; verifiera via descriptor), aircraft av/bortkopplad, props av, ingen flygning, ingen online/anti-cheat-miljö.
2. Appen begär USB-behörighet, listar descriptors och väljer CDC-ACM-interfaceparet (verifiera IF-nummer på Android; jämför med LIVE Linux IF2/3 aktivt, IF4/5 tyst). Claima endast rätt interface; sätt 115200 8N1; öppna ingen topport/iAP-interface.
3. Appen kör samma DUML-parserlogik (porterad eller via delad spec): resynk på CRC, separera LIVE 25/45/6 B från PUBLIK 38/58/19 B, aldrig gissa offsets.
4. Läs endast (passivt eller read-only-pollningar efter owner-gate). Visa/registrera aldrig `06/24`-anrop i appen utanför en explicit, separat owner-gate; standardvägen är read-only.
5. Mappa endast verifierade axlar/knappar; default kalibrering är PUBLIC_CLAIM. Watchdog 250 ms → neutral; vid USB-disconnect/oväntat svar: `force_neutral()`, stäng porten, inga loopade omförsök.
6. BLE-brygga: skicka 17-byte-report (report ID `0x01`) till ESP32 över applikationsvald GATT-kanal; ESP32 validerar längd/ID och kör egen watchdog. Om målet är samma telefon: välj app-intern input (arkitektur 2) om HOGP-same-phone inte verifierats.

### 5.4 ESP32 (framtida firmware, ingen hårdvarukod här)

1. Inkludera `rcn3_hid_protocol.h`; ta emot 17 byte, anropa `rcn3_hid_unpack()` (avvisa fel ID/längd).
2. Exponera rapporten som BLE-HID-inputreport (eller USB-HID); vid utebliven rapport i `RCN3_HID_WATCHDOG_MS`: `rcn3_hid_make_neutral()` och skicka neutral.
3. Vid BLE-disconnect: skicka neutral omedelbart och släpp gamla värden. Ingen RF mot aircraft, ingen goggles-pairing, ingen flygning; endast bench.

---

## 6. Vad är vad: LIVE vs PUBLIC_CLAIM vs HYPOTHESIS

| Påstående | Etikett | Källa/kommentar |
|---|---|---|
| Bottenport `2ca3:1020` C5 bcd 0404, IF0/1 `ff/43/01`, två CDC-ACM-par; `ttyACM0` aktiv, `ttyACM1` tyst | **LIVE** | logs/01-probe.txt, 02-sticks.txt; findings §6 |
| `00/01` ger `rc151b rc ver.a` från `0x0e` och `rc151` från `0x06`; `09/2c` ger `Sparrow` | **LIVE** | logs/01-probe.txt |
| `06/01` 25 B från `0x0e`: `00` + 8×(3 byte), idle `00 00 04` | **LIVE** | logs/01-probe.txt, 02-sticks.txt |
| `06/27` 45 B från `0x06` (byte 19 `0x17`/`0x18`) | **LIVE** | logs/01-probe.txt, 02-sticks.txt |
| `06/1e` 6 B push `280a00006401` `06→0a` typ `0x20` ~1 Hz; query gav samma push | **LIVE** | logs/01-probe.txt, 02-sticks.txt |
| Topport `ff/f0/00` iAP + `ff/f0/01` LogicLink, 3 s passiv = 0 byte | **LIVE** | logs/03-top-passive.txt |
| Inga writes/`06/24` i live-loggsessionen | **LIVE** | findings §6 |
| RC-N3 `06/01` 38 B med 5 axlar på offsets 13/16/19/22/25, idle 1024, range 364…1684 | **PUBLIC_CLAIM** | DengXiaoping8964, eraycn, gladiusxosmium; ej reproducerat på vår enhet |
| `06/27` 58 B mode byte 28 S/N/C, knappar byte 29 (`0x02` Fn, `0x04` foto/video, `0x60` shutter, `0x80` pause) | **PUBLIC_CLAIM** | samma publika projekt |
| `06/1e` 19 B status, batteri byte 15, ~1 Hz push | **PUBLIC_CLAIM** | samma publika projekt |
| `06/24 01` är simulator/fast-input-mode som ger 38/58/19 B och ~86–89 Hz; `06/24 00` återställer | **PUBLIC_CLAIM** (mekanismen) / **HYPOTHESIS** för vår firmware | publik kod + roadmap H1; ej testat volatilt av oss, owner-gated T4 |
| Publik desktop→ESP32 BLE-gamepad finns (“RCN3 by.GXO”) | **PUBLIC_CLAIM** | gladiusxosmium; ingen publik direkt RC-N3→Android-system-HID-app hittad |
| Live 25 B-grupperna `>>8 & 0xfff` = 1024 är centrumvärden | **HYPOTHESIS** | passerar våra tester som kandidat men styr aldrig HID |
| Live 45 B-fält (inkl. byte 19 variation) är mode/knappar | **HYPOTHESIS/UNMAPPED** | kräver T2-korrelation |
| Live 6 B `0x0a28`=2600 mV, `0x64`=100 %, `0x01`=status | **HYPOTHESIS** | parser flaggar endast som kandidat |
| `06/24 01` förklarar avvikelsen 25/45/6 B vs 38/58/19 B | **HYPOTHESIS** (stark) | roadmap §4.2; kan även bero på target/routing/firmware |
| Android USB-host kan läsa samma DUML-ström | **HYPOTHESIS** | kräver on-device-test; offline-prototypen förbereder parsning |
| Samma Android-telefon kan vara OTG-host + BLE-HOGP-host samtidigt | **HYPOTHESIS** | OEM-/stackberoende; robustare med app-intern input eller separat HID-host |
| 17-byte HID-layout, watchdog 250 ms, neutral vid omappat LIVE-format | **STATIC** | denna prototyp; verifierad av offline-tester |

---

## 7. Risker och owner-gates

| Risk | Varför | Gate / krav |
|---|---|---|
| **`06/24 01`/`00` (simulator/fast mode)** | Första skrivningen till RC-N3; exakt effekt på vår firmware (inkl. radio/pairing/persistens) är inte verifierad | **Owner-gated T4.** Får inte skickas av denna kod eller i detta spår. Endast efter explicit owner-OK, aircraft av/bortkopplad, bottenport enda DUML-väg, baslinje sparad, vänta 200–500 ms, verifiera format, återställ alltid med `06/24 00`, stopp vid disconnect/ingen ACK/utebliven återgång; inga upprepade `01` eller andra payloads. |
| **Pairing/bindning** (`06/2f`, WL `0x69`, goggles-pairing) | Kan skriva peer-cache/KCC/area/frequency mode och tappa bindning | **Owner-gate.** Inga pairing-kommandon mot RC-N3, goggles eller aircraft i denna fas. |
| **RF/CE/FCC** | Fel region/effekt eller spoofad radio bryter mot regler och stör andra | **Owner-gate + regulatorisk bedömning.** Ingen RF-TX från RC-N3 eller ESP32 mot aircraft/goggles i detta spår; lyssnande analys OK. |
| **Loader/OTA/brickning** (`00/07`–`00/0c`, bootloader, ADB, USB-komposition) | Risk för factory reset/eFuse-/uppgraderingsproblem; ingen backup/firmware på RC-N3 | **Förbjudet** i denna fas; inga sådana kommandon i kod/tester. |
| **Kalibrering** (`06/38`) | Get är inte samma sak som setter; fel center/ändlägen kan ge farliga spakvärden | Endast dokumenterad **Get** efter T2 och owner-OK; aldrig setter/okänd payload. Default 364/1024/1684 är PUBLIC_CLAIM och får inte presenteras som live-kalibrering. |
| **Topport/iAP2** | iAP2/MFi-rollimpersonation kan påverka auth/DFU-liknande tillstånd och är onödig | **Förbjudet** att skriva/impersonera; endast passiv lyssning. |
| **Flygsäkerhet / HID-watchdog** | Felmappade eller fastnade spakar kan orsaka olycka; virtuella HID-enheter kan flaggas av anti-cheat | **Ingen flygning.** Aircraft av/bortkopplad, props av. Neutral vid timeout både i Python-mapper och C/ESP32; omappade format ger neutral; använd inte online/ranked. |
| **Android-app/behörigheter** | USB-behörighet, OTG-ström, bakgrunds-/strömspar-policy kan döda länken; appen kan inte bli system-HID utan root/priviligier | **Owner-gate** för app/drivrutiner; verifiera descriptor/interface på enhet; watchdog + `force_neutral()` vid länktapp; använd BLE-HID/ESP32 eller app-intern input. |
| **BLE-HID/ESP32-brygga** | BLE-latens/jitter, tappad anslutning, fel UUID/transportantaganden | **Owner-gate** för hårdvara/parkoppling; endast bench; ESP32 egen watchdog + neutral vid disconnect; inga UUID:n påstås vara standard. |
| **PUBLIC_CLAIM-kalibrering/axlar** | Publika 38/58/19 B är inte verifierade på vår firmware; fel axelroll/riktning kan ge motsatt styrning | Håll LIVE-format omappade tills T2/T3; använd PUBLIC_CLAIM endast i offline-demo/tester; verifiera en kontroll i taget. |

---

## 8. Testtäckning

`TEST_RESULTS.txt` innehåller senaste körningen. Testerna är helt offline och kräver varken hårdvara, pyusb, ADB eller BLE:

- CRC/encode-decode för alla 9 fixtures; LIVE-längder 25/45/6 B och publika 38/58/19 B.
- Strömparser: en byte i taget, skräp/falsk sync-resynk, korrupt CRC + efterföljande giltig ram.
- LIVE 25/45/6 B: inga gissade axlar/knappar/batteri; HYPOTHESIS-flaggor.
- PUBLIC_CLAIM 38/58/19 B: offsets, mode, knappbitar, batteri; PUBLIC_CLAIM-flaggor.
- Kalibrering: center/ändlägen/clamp, invertering, dödgzon, `with_center`, `from_triples`, validering.
- HID-report: 17-byte layout, LE-bytes, pack/unpack, ogiltiga värden.
- Mapper/simulator: PUBLIC_CLAIM-mappning, LIVE omappat → neutral och rensning av tidigare rörelse, watchdog-gräns (250 ms), separata axel-/knapp-watchdogs, återhämtning, `force_neutral`, delade chunks, statusframe.
- C-header: konstanter matchar Python, kompileras med `-std=c11 -Wall -Wextra -Werror` och smoke-testar neutral, axelnormalisering (inkl. invertering/clamp), pack/unpack och avvisad kort rapport.
