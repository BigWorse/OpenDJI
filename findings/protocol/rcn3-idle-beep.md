# RC-N3 (RC151B) inaktivitets-beepp — offline mätverktyg, testplan och status

**Datum:** 2026-12-27  
**Spår:** Track 6 — RC-N3 inaktivitets-beepp/mute (offline/statiskt)  
**Branch/worktree:** `track/rcn3-idle-beep` (baserad på `prep/o4-final`)  
**Status:** offline/statisk. Kontrollern är avstängd och urkopplad. Inga hårdvaruoperationer, ingen USB/ADB/serial/pyusb-öppning, inga skrivningar mot RC-N3/G2/G3/N3/O4 har gjorts i detta spår. Endast lästa lokala findings/loggar och ny offline-kod/tester i denna worktree.  
**Etiketter:** `LIVE` = egen live-log från tidigare session (2026-12-25); `STATIC` = lokal statisk analys/kommandotabell; `PUBLIC/EXTERNAL` = publik manual/forum/artikel/teardown/FCC; `HYPOTHESIS` = inte verifierat för RC-N3.

---

## 1. Kort svar

Det finns **ingen verifierad mjukvaruväg** att stänga av RC-N3:s inaktivitets-beepp. Det som är dokumenterat och fler-källbekräftat är att larmet är en **inbyggd hårdvarubuzzer-varning** i kontrollern, att det avbryts genom att **flytta stickorna eller trycka på valfri knapp**, och att RC-N1/RC-N2-familjen har **5 min larm / 6 min auto-off** (`PUBLIC/EXTERNAL`; exakta minuter för RC-N3 är `HYPOTHESIS`). RC-N3-manualen dokumenterar ingen mute-/volym-/inaktivitetsinställning, och DJI Fly 404-command-tabellen saknar ett verifierat RC-buzzer/mute-kommando.

I detta spår har vi byggt ett säkert offline-verktyg och offline-tester samt en read-only testplan för nästa gång kontrollern är på. Hårdvarumod är sista utvägen och kräver ägarens uttryckliga beslut.

---

## 2. Verifierade fakta (manual, buzzer, familjeanalogi)

### 2.1 Inaktivitetslarm och avbrytning — `PUBLIC/EXTERNAL`

DJI RC-N3 User Manual v1.2 (2025.01), §6 "Remote Controller Alert":

> “There will be an alert if the remote controller is not used for a period while it is powered on but is not connected to the aircraft or the DJI Fly app on the mobile device. The remote controller will automatically power off after the alert stops. Move the control sticks or press any button to cancel the alert.”

Källa: https://dl.djicdn.com/downloads/neo/20250113/DJI_RC-N3_User_Manual_v1.2_en.pdf (v1.0: https://dl.djicdn.com/downloads/neo/20240905/DJI_RC-N3_User_Manual_v1.0_en.pdf)

- Larmet genereras alltså av **kontrollern**, inte av DJI Fly/telefonen.
- Villkoret är "powered on but not connected to the aircraft or the DJI Fly app", och larmet följs av automatisk avstängning.
- Användaren kan avbryta pågående larm med sticka eller valfri knapp. Det är en avbrytning/uppskjutning, inte en permanent mute.
- Manualen anger **inga exakta minuter** för RC-N3 och ingen meny för Beep/Alert/Inactivity/Auto Power Off/volym.

### 2.2 Hårdvarubuzzer — `PUBLIC/EXTERNAL` + `HYPOTHESIS` för exakt RC-N3-transduktor

- `PUBLIC/EXTERNAL` — Sammanställning av DJI-fjärrkontroller (2026-03-12) skiljer på hårdvarualarm i kontrollern (inbyggd buzzer) och DJI Fly-appljud i telefonens högtalare. Den uppger att hårdvarubuzzern på RC-N1/N2/N3 är inbyggd och inte kan stängas av mjukvarumässigt; inaktivitetsvarningen kan avbrytas med sticka/knapp. Källa: https://www.skyzr.com/professioneller-drohnenbetrieb/dji-fernsteuerung-ton-ausschalten/
- `PUBLIC/EXTERNAL` — DJI-forum (RC-N1, 2023-12-04): DJI-admin svarar att långvarig inaktivitet är en orsak och "short press any button on the remote control to eliminate the sound". https://forum.dji.com/forum.php?mod=viewthread&tid=302803
- `PUBLIC/EXTERNAL` — DJI-forum (RC-N2, 2023-12-09): DJI-admin bekräftar att larmtonen för RTH/låg batterinivå inte kan avbrytas/justeras (vissa låg-batteri-larm kan avbrytas med power-knappen; <5 % kan inte). https://forum.dji.com/forum.php?mod=viewthread&tid=303075
- `PUBLIC/EXTERNAL` — MavicPilots (RC-N1, 2023-07): användare beskriver inbyggd buzzer, ingen volyminställning i Fly; hårdvarumod/tejpning/ljudisolering diskuteras. https://mavicpilots.com/threads/lower-the-sound-of-the-controller.138896/
- `LIVE`/`STATIC` — Vår egen RC-N3 exponerar bara vendor-bulk + CDC-ACM på bottenporten (ingen USB-audio-klass), se `logs/01-probe.txt` och `findings/protocol/controller-gfsk-public-refs.md:494-533`.
- `PUBLIC/EXTERNAL` — RC-N3-teardown (How-FixIT, 2026-06-08) beskriver moduler men namnger inte buzzer/piezo/högtalare i transkriptet: https://www.youtube.com/watch?v=dBCSGRGwhxI
- `HYPOTHESIS` — Exakt transduktor och placering på RC-N3 är inte offentligt verifierad. Att RC-N3:s inaktivitetsvarning drivs av RC-firmware/MCU mot en inbyggd buzzer (utan UAC/audio-kodare) är en stark hypotes, inte en primärverifierad komponentanalys. N3-goggles PWM-buzzer (`findings/mods-and-ui/display-compositor-and-ui.md:30`) är bara en analogi för en annan produkt.

### 2.3 Familjeanalogi 5 min / 6 min — `PUBLIC/EXTERNAL` för RC-N1/N2, `HYPOTHESIS` för RC-N3

- RC-N1 och RC-N2 manualer anger exakt: “If the remote controller is powered on and not in use for five minutes, an alert will sound. After six minutes, the remote controller automatically powers off. Move the control sticks or press any button to cancel the alert.” (RC-N2: https://media.dustin.eu/media/d2000010011017873/air-3-dji-rc-n2-user-manual.pdf ; RC-N1: https://manuals.plus/dji/rc-n1-remote-controller-manual)
- RC-N3-manualen anger inte exakta minuter. 5 min larm / 6 min auto-off för RC-N3 är därför **familjeanalogi/secondary claim = HYPOTHESIS** tills det uppmätts read-only på vår enhet (se §5). Sekundära sidor uppger samma familjemönster/“after a while”: https://djirepairs.com.au/blog/dji-remote-controller-problems-fix/ , https://hiredronepilot.uk/drones/dji-neo/dji-neo-controller-connection/

### 2.4 Ingen känd mjukvaru-mute — `STATIC`/`PUBLIC/EXTERNAL`

- RC-N3-manualen dokumenterar ingen meny eller knappkombination för mute. Känd knappkombination (Customizable + Photo/Video + Shutter/Record ~2 s → 3 beep) är för länkning/parning: https://forum.dji.com/forum.php?mod=viewthread&tid=322447
- DJI Fly 1.21.8:s 404-command-tabell (`findings/protocol/duml-commands-reference.md`) innehåller inget RC-buzzer/beep/sound-kommando. Närliggande är `00/8D sleep negotiate`, `00/B2 get_low_power_action`, `02/9F`/`02/A0` kamera-audio, `06/48 uav_rc_param` (okänt schema), `06/E5`/`06/79` GET, `06/24` (simulator/fast mode enligt publik claim), `06/77` (keepalive i FreeFCC-USB).
- o-gs DUML-dissector namnger `06/F7 = RC Push Buzzer To MCU`, `00/5A Play Sound`, `00/45 Sleep Control`, men saknar payload-dissector/schema/exempel. Dessa är **inte** verifierade på RC-N3 och får inte skickas blint (se §6).
- Firmware-release notes för RC-N3 V01.00.0100/0200/0300 nämner inget om att stänga av/ändra inaktivitetslarmet: https://bbs.dji.com/pro/detail?tid=573506 , https://forum.dji.com/forum.php?mod=viewthread&tid=347890

---

## 3. Vad som saknas

1. **Faktisk RC-N3-timing:** exakt tid från senaste användning/påslag till larmstart och auto-off är inte uppmätt på vår enhet. 5/6 min är familjeanalogi.
2. **Räknas USB-host/passiv lyssning som användning?** `LIVE`: vår RC-N3 skickade `06/1e`-pushar på bottenporten mot PC utan aircraft/DJI Fly, men det visar bara att DUML fungerar, inte att host-anslutning påverkar idle-timern. `HYPOTHESIS`: USB-host ensam förhindrar inte larmet.
3. **Räknas DJI Fly-app utan aircraft?** Manualens villkor säger "not connected to the aircraft or the DJI Fly app"; om telefon med DJI Fly ansluten till RC-N3 (utan aircraft) räknas som "connected to the DJI Fly app" är `HYPOTHESIS` och inte testat.
4. **Om Tier A-DUML-polling (`06/01`/`06/27`/`06/1e`) räknas som användning** är `HYPOTHESIS`; måste mätas read-only.
5. **Fysisk återställning av timern:** manualen säger att sticka/knapp avbryter larmet; exakt hur mycket en knapptryckning/sticknudge före larmet skjuter upp timern är inte kvantifierat på RC-N3.
6. **Buzzer-komponent/placering/revision:** inte verifierad på RC-N3; teardown-transkriptet namnger den inte.
7. **Eventuellt säkert mute-kommando:** inget dokumenterat payloadschema för `06/F7`/`00/5A`/`00/45`/`06/48`; ingen root/ADB/firmware-dump/loader på RC-N3 (`findings/protocol/controller-gfsk-public-refs.md:315-365,417-420`).
8. **Wall-clock-tidsstämplar i gamla live-loggar:** `logs/01-probe.txt`/`02-sticks.txt` saknar tidsstämplar. Offline-verktyget markerar därför deras intervall som syntetiska (radordning), inte som riktig tid. Nästa live-logg måste ha tidsstämplar.

---

## 4. Levererat offline-verktyg och tester

### 4.1 Filer (endast nya filer i denna worktree)

- `tools/controllers/rcn3_idle/core.py` — policy, DUML-logg/bytes-parser, `06/1e`-intervallmätning, TX-audit, tidsmodell och stoppvillkor. Ren stdlib + repots `tools/duml/duml/frame.py`; ingen serial/USB-import, ingen TX-/write-funktion.
- `tools/controllers/rcn3_idle/rcn3_idle_probe.py` — CLI: `--replay <log>`, `--dry-run`, `--json`, `--list-policy`, `--print-tier-a`, `--family-json`, `--synthetic-step`, `--elapsed-offset`, `--max-malformed`. Guarded passiv live-skiss: `--passive-serial <dev>` kräver **både** det och `--yes-passive-readonly`; öppnar `os.O_RDONLY` och anropar bara `os.read` (ingen TX/mute/write-kod finns).
- `tools/controllers/rcn3_idle/tests/test_rcn3_idle.py` — 29 offline-tester (unittest/stdlib).
- `tools/controllers/rcn3_idle/tests/fixtures/{01-probe,02-sticks,03-top-passive}.txt` — kopior av våra live-loggar för reproducerbara tester.
- `tools/controllers/rcn3_idle/README.md`, `tools/controllers/rcn3_idle/test-results.txt` — dokumentation och sparad testoutput.
- Denna rapport: `findings/protocol/rcn3-idle-beep.md`.

Inga delade filer (`FINDINGS_LOG.md`, root-README etc.) har ändrats.

### 4.2 Vad verktyget gör

- Parsar DUML-bytes/hex och våra strukturerade loggar (`RX`/`TX`/`PUSH`, både rå TX-hex och parentes-formaterade rader), inklusive passiva `06/1e`-pushar med payload `280a00006401`, samt `06/01`- och `06/27`-svar.
- Mäter tidsintervall mellan kanoniska `06/1e`-pushar (min/mean/median/max) när loggen har tidsstämplar; avvisar icke-kanonisk `06/1e`-payload som egen kategori istället för att räkna den som push.
- Föreslår tid till larm/auto-off utifrån en konfigurerbar familjemodell. Default: `alert_seconds=300`, `auto_off_seconds=360`, `sigma=30`, `confidence="HYPOTHESIS"`, källa RC-N1/RC-N2-analogi. Probabilitet via normal-CDF; `--family-json` kan överstyra. Utan riktiga tidsstämplar sätts `reliable_for_wall_clock=false`.
- TX-audit: varje TX i loggen klassificeras som Tier A read-only, observerad legacy read-only (från vår redan bevisade session), owner-gated GET-kandidat, förbjuden owner-gated write eller okänd. Förbjuden/okänd/owner-gated TX eller malformed frames eller stop-event ger `stop.triggered=true` och CLI-exit 2.
- Tillåtna read-only Tier A-frågor (exakt lista): `00/01`, `09/2c`, `06/01`, `06/27`, `06/1e`.
- Uttryckligen listade/blockerade förbjudna oprövade writes (owner-gated/ej verifierade): `06/F7`, `00/5A`, `00/45`, `06/48`, `06/24`, `00/8D`, `06/03`, `06/77`, samt loader/OTA/reboot-intervallet `00/07`, `00/08`, `00/09`, `00/0A`, `00/0C`. (`00/0B` förekom som live-read date/time i vår gamla logg och accepteras endast som observerad legacy-read i replay; det är inte Tier A för nya sändningar.)
- Owner-gated read-only GET-kandidater listas separat men skickas aldrig automatiskt: `06/79`, `06/E5`, `00/B2`, `00/4F`, `06/38` (get).

### 4.3 Offline-replay av våra live-loggar

- `logs/01-probe.txt`: 34 frames (TX 12, RX 22), 11 kanoniska `06/1e`-pushar, `06/01`/`06/27`/`09/2c` parsade, TX-audit safe=True, inga förbjudna writes, inga okända/malformed frames, inga stoppvillkor. Tidsstämplar syntetiska (loggen saknar tid) → ingen wall-clock-slutsats.
- `logs/02-sticks.txt`: 23 frames (TX 10, RX 13), 7 kanoniska `06/1e`-pushar, TX-audit safe=True, inga writes/stopp.
- `logs/03-top-passive.txt`: 0 frames, ingen `06/1e`-push, ingen timing-estimat.

### 4.4 Testresultat

Kommando:

```sh
python3 -m unittest discover -s tools/controllers/rcn3_idle/tests -v
```

Resultat: **29 tester, OK** (sparat i `tools/controllers/rcn3_idle/test-results.txt`). Testen täcker intervallberäkning, tidsstämplar (flera format + syntetiska), konfigurerbar familjemodell/probabilitet, HYPOTHESIS-märkning, live-log-replay, frånvaro av writes i loggar, förbjudna/okända TX-stopp, owner-gated TX-stopp, okända giltiga frames, icke-kanonisk `06/1e`, rå DUML-bytes/resync, malformed-tröskel, stop-events, CLI `--replay`/`--dry-run`/`--json`/exit-koder, explicit flaggkrav för `--passive-serial`, samt statisk kontroll att verktyget saknar `os.write`/`O_RDWR`/serial/pyusb-import och inte innehåller `/dev/ttyACM`-standard.

---

## 5. Säker read-only testplan nästa gång kontrollern är på

**Förutsättningar för alla sessioner:** ägare närvarande; aircraft avstängd och urkopplad (helst props av); batteri >80 %; bara bottenporten (`/dev/ttyACM0`, `2ca3:1020 C5`) för DUML; topporten lämnas passiv; inga andra DJI-enheter rörs; max ~10 min per session; tidsstämplad logg sparas med nytt filnamn (skriv inte över gamla loggar); ljudobservation via människa och/eller mikrofon med tidsstämplar. Inga writes, ingen kalibrering, ingen loader/OTA, ingen RF-test, ingen USB-kompositionsändring. Kör verktyget offline efter sessionen med `--replay`.

**Loggformat för tidsstämplar:** prefixera varje rad med `[sekunder]`, t.ex. `[12.500] RX ...` / `[300.250] EVENT beep` (verktyget stödjer även `@`, `t=`, ISO och bare sekunder; se README).

### 5.1 Session 1 — endast passiv USB-host (testar USB-host-hypotesen)

1. Anslut bottenporten till PC. Öppna passivt read-only (t.ex. `--passive-serial /dev/ttyACM0 --yes-passive-readonly --duration 600`) eller motsvarande befintlig passiv läsare. **Ingen TX.**
2. Logga alla frames med tidsstämpel i upp till ~10 min (avbryt tidigare vid auto-off/beep enligt observation).
3. Anteckna exakt när ljud startar/stoppar (`EVENT beep`, `EVENT beep-stop`) och när `06/1e`-pushar upphör (`EVENT auto-off`/`EVENT power-off`).
4. Förväntan enligt manual/familjeanalogi: larm efter en period (~5 min, `HYPOTHESIS`), auto-off efter ~6 min (`HYPOTHESIS`). `HYPOTHESIS`: USB-host ensam förhindrar inte larmet.
5. Analysera offline: `rcn3_idle_probe.py --replay <ny logg> --json`; kontrollera intervall, `tail_silence_s`, `last_observed_elapsed_s` och `timing_estimate`.

**Stop:** larm/auto-off är förväntade observationer; avbryt om oväntat pip utanför förväntat fönster, USB-drop/reboot, LED-/strömförändring, malformerade svar eller onormal temperatur/batteri.

### 5.2 Session 2 — host pollar endast Tier A (testar om DUML-polling räknas som användning)

1. Samma uppställning som Session 1, men skicka endast bevisat säkra Tier A-frågor: `06/01` och `06/27` (och ev. `06/1e`) ca 1 Hz, med kända `src`/`dst` (se `logs/01-probe.txt`/`02-sticks.txt`; `src 0x2a`/`0x0a`, `dst 0x06`/`0x0e` enligt bevisad routing). Rör inte stickor/knappar.
2. Logga TX/RX med tidsstämplar. Verifiera efteråt offline att TX-audit är safe och att inga förbjudna writes förekom.
3. Om larmet ändå kommer: host-polling räknas inte som användning. Om kontrollern fortfarande är vaken efter 10 min utan larm: `HYPOTHESIS` att DUML-polling håller den vaken — upprepa en gång och verifiera att inget write skickats.

**Stop:** avbryt vid beep/auto-off eller oväntat svar/USB-drop/reboot.

### 5.3 Session 3 — fysisk knapp/stick (valfritt, bekräftar timer-reset)

1. Aircraft avstängd. Tryck kort på en knapp (eller liten sticknudge) strax innan förväntat larm (t.ex. ~4:30) och observera ytterligare en cykel.
2. Förväntan: larmet avbryts/undviks och timern börjar om. Detta verifierar manualens avbrytbeteende men är inte en mute.

**Stop:** aldrig med aircraft påslagen/armad eller propellers igång; avbryt vid oväntad reaktion.

### 5.4 Session 4 — app-only med DJI Fly (testar app-hypotesen)

1. Anslut telefon med DJI Fly till RC-N3:s **topport** (telefonporten), aircraft avstängd. Låt appen vara öppen men orörd i upp till ~10 min; observatör/mikrofon antecknar larm/auto-off. Passiv lyssning på bottenporten kan göras samtidigt om båda portarna kan vara anslutna enligt tidigare live-erfarenhet.
2. Förväntan: antingen ingen inaktivitetsvarning (om app-anslutning räknas som "connected to the DJI Fly app") eller larm/auto-off som vanligt. Båda utfall är informativa; `HYPOTHESIS` tills mätt.

**Stop:** avbryt om appen försöker uppdatera firmware eller om kontrollern reagerar oväntat; inga app-inställningar ändras, ingen pairing.

### 5.5 Session 5 — owner-gated Tier B read-only GET (endast om ägaren godkänner)

Endast en åt gången, ingen retry-loop, inga payloads: `06/79`, `06/E5`, `00/B2`, `00/4F` (samt ev. `06/38`-get enligt roadmap T3). Förväntat: `0x80`-svar eller tystnad; okänt payload loggas bara. Detta är inte kända mute-kommandon. **Stop:** avbryt omedelbart vid beep, LED-/strömförändring, reboot/USB-drop, oväntat långt svar eller uteblivna svar; koppla ur USB och dokumentera.

### 5.6 Allmänna stoppvillkor (gäller alla sessioner)

- Förbjuden/okänd TX, malformed frames, `EVENT usb-drop`/`reboot`/`unexpected-beep`/`fault`/`overheat` → stoppa och dokumentera (verktyget sätter `stop.triggered=true` och exit 2 i offline-replay).
- Aldrig lämna kontrollern påslagen oövervakad; aldrig skicka okända kommandon "för att se vad som händer"; ingen firmware/loader/OTA/RF-test; koppla ur vid oväntat beteende.

---

## 6. Owner-gates

| Åtgärd | Gate/status |
|---|---|
| Pasiv läsning + Tier A `00/01`, `09/2c`, `06/01`, `06/27`, `06/1e` (Session 1–3) | Tillåten read-only när ägare är närvarande och aircraft är av; inga writes. |
| DJI Fly app-only-test (Session 4) | Ägare närvarande; inga app-inställningar/firmwareuppdateringar; `HYPOTHESIS`-test. |
| Tier B read-only GET (`06/79`, `06/E5`, `00/B2`, `00/4F`, ev. `06/38`-get) | **Owner-gated** en i taget med stopprotokoll; inte Tier A. |
| `06/F7`, `00/5A`, `00/45`, `06/48`, `06/24`, `00/8D`, `06/03`, `06/77`, loader/OTA `00/07`–`00/0C` | **Förbjudna/owner-gated/ej verifierade.** Inga kända payloads/scheman; ingen känd säker mute-väg. Skicka inte i detta spår. `06/24` är dessutom en skrivning (T4 i spoof-roadmap) och kräver egen explicit owner-gate med återställning. |
| Firmware/loader/root-dump-analyse | Owner-gated endast med legitim dump och accepterad risk; saknas idag. RC 2-varning för `reboot bootloader`/factory reset/eFuse gäller som riskanalogi. |
| RF/pairing/goggles-spoof | Utanför detta spår; egen owner-/regulatorisk gate (se `spoof-roadmap.md` §6). |
| Hårdvarumod (tejp/ljudisolering/borttagning av buzzer) | **Sista utvägen, explicit ägarbeslut, revisionsidentifiering först.** |

---

## 7. Varför hårdvarumod är sista utvägen

- **Okänd komponent/placering på RC-N3:** teardown-transkriptet namnger ingen buzzer; exakt transduktor/revision är inte verifierad. Att öppna höljet kan skada clips, stickkablar, batteri eller huvudkort och gör garantin ogiltig.
- **Säkerhetsförlust:** att ta bort/koppla ur buzzern tar bort **alla** larm (RTH, låg batterinivå, länknings-/pairing-larm, avstängningsvarning), inte bara inaktivitetslarmet — en säkerhets- och regulatorisk nackdel.
- **Reversibilitet:** extern tejpning/ljudisolering över en verifierad ljudöppning är mer reversibel än lödning/borttagning, men ljudöppning/komponent är inte verifierad för RC-N3 och tejp kan påverka värme/sensorer eller lossna.
- **Billigare/säkrare alternativ finns först:** stäng av kontrollern när den inte används; håll den "i användning" med knapptryck/sticka före förväntat larm (aircraft av, var medveten om batteridränering: max 3,5 h utan telefonladdning / 1,5 h med enligt manualen); gör de read-only-mätningarna i §5 för att fastställa faktisk timing och om USB/app/polling påverkar timern. Ingen mjukvarumute är bevisad, men hårdvarumod ska inte göras innan den säkra mätningen och owner-beslutet är klara.

---

## 8. Källor och lokala referenser

### Lokala (branch `track/rcn3-idle-beep`, read-only referenser)

- `findings/protocol/controller-gfsk-public-refs.md:494-533` — tidigare LIVE RC-N3 bottenport (`2ca3:1020 C5`, `rc151b rc ver.a`, `rc151`, Sparrow2 `0x0e`, kommandon och vad som inte skickats).
- `findings/protocol/controller-gfsk-public-refs.md:60-61,315-365,417-420` — manualreferens, firmware/loader-gap, `IM*H`/RC2-varningar.
- `findings/protocol/duml-commands-reference.md` — DJI Fly 404-kommandon; inget RC-buzzer/mute-kommando.
- `/home/lenny/.opendji-safe/rc-n3-live-20261225/logs/01-probe.txt`, `02-sticks.txt`, `03-top-passive.txt` — exakta live-hex; kopior i `tools/controllers/rcn3_idle/tests/fixtures/`.
- `/home/lenny/.opendji-safe/rc-n3-live-20261225/idle-beep-track.md`, `spoof-roadmap.md` (§5–§7) — researchunderlag/roadmap.
- `findings/mods-and-ui/display-compositor-and-ui.md:30`, `findings/mods-and-ui/n3-display-vsync-input-dvr.md:154-166` — N3-goggle PWM-buzzer (analogi, annan enhet).
- `findings/protocol/otg-host-and-field-control.md:260`, `findings/root-and-security/n3-root-and-persistence.md:120-135` — keep-awake förhindrar suspend/auto-off men beeppet kan kvarstå (goggles-analogi).
- `tools/controllers/rcn3_idle/` — offline-verktyg, README, tester, fixtures och `test-results.txt`.

### Publika/externa

- DJI RC-N3 User Manual v1.2 (2025.01): https://dl.djicdn.com/downloads/neo/20250113/DJI_RC-N3_User_Manual_v1.2_en.pdf (v1.0: https://dl.djicdn.com/downloads/neo/20240905/DJI_RC-N3_User_Manual_v1.0_en.pdf)
- DJI RC-N2 User Manual: https://media.dustin.eu/media/d2000010011017873/air-3-dji-rc-n2-user-manual.pdf
- DJI RC-N1 User Manual (återgiven): https://manuals.plus/dji/rc-n1-remote-controller-manual
- DJI-forum RC-N1 beeping: https://forum.dji.com/forum.php?mod=viewthread&tid=302803
- DJI-forum RC-N2 volym/larm: https://forum.dji.com/forum.php?mod=viewthread&tid=303075
- DJI-forum RC-N3 länkningsknappkombination: https://forum.dji.com/forum.php?mod=viewthread&tid=322447
- MavicPilots RC-N1 buzzer/ljud: https://mavicpilots.com/threads/lower-the-sound-of-the-controller.138896/
- Skyzr (DE) hårdvarubuzzer vs app-ljud: https://www.skyzr.com/professioneller-drohnenbetrieb/dji-fernsteuerung-ton-ausschalten/
- DJI Fly Control-settings-guide: https://www.pix-pro.com/blog/dji-fly-guide-part2
- RC-N3 teardown-video (How-FixIT): https://www.youtube.com/watch?v=dBCSGRGwhxI
- RC-N3 release notes: https://bbs.dji.com/pro/detail?tid=573506 , https://forum.dji.com/forum.php?mod=viewthread&tid=347890
- Sekundära timing-/felsidor: https://djirepairs.com.au/blog/dji-remote-controller-problems-fix/ , https://hiredronepilot.uk/drones/dji-neo/dji-neo-controller-connection/
- o-gs DUML-dissector: `comm_dissector/wireshark/dji-dumlv1-proto.lua` (`06/F7 RC Push Buzzer To MCU`), `dji-dumlv1-general.lua` (`00/5A Play Sound`, `00/45 Sleep Control`).
