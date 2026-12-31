# RC-N3 (RC151B) inaktivitets-beepp — offline mätverktyg, testplan och status

**Datum:** 2026-12-27 (uppdaterad efter adversarial review)  
**Spår:** Track 6 — RC-N3 inaktivitets-beepp/mute (offline/statiskt)  
**Branch:** `track/rcn3-idle-beep` mergad in i `prep/o4-final` (historisk worktree `/home/lenny/.opendji-safe/rc-n3-live-20261225/tracks/rcn3-idle-beep`)  
**Status:** offline/statisk. Kontrollern är avstängd och urkopplad. Inga hårdvaruoperationer, ingen USB/ADB/serial/pyusb-öppning, inga skrivningar mot RC-N3/G2/G3/N3/O4 har gjorts i detta spår. Endast lästa lokala findings/loggar och offline-kod/tester i denna katalog (mergad i `prep/o4-final`).  
**Etiketter:** `LIVE` = egen live-log från tidigare session (2026-12-25); `STATIC` = lokal statisk analys/kommandotabell; `PUBLIC/EXTERNAL` = publik manual/forum/artikel/teardown/FCC; `HYPOTHESIS` = inte verifierat för RC-N3.  
**Uppdatering 2026-12-31 (LIVE):** Backup-branchen `archive/n3-premigration-live-20261227` (`5d60f44`, `findings/controllers/rc-n3-and-rc151.md`) dokumenterar att RC-N3:s inaktivitets-beep är bekräftad tyst/suppressed när DJI Fly är ansluten, i linje med manualens villkor (”not connected to the aircraft or the DJI Fly app”). Det ändrar inte slutsatsen att ingen verifierad mjukvarumute finns; uppdatera Session 4-testplanen med detta livefynd.

---

## 1. Kort svar

Det finns **ingen verifierad mjukvaruväg** att stänga av RC-N3:s inaktivitets-beepp. Primärmanualen dokumenterar ett **kontrollergenererat larm** som avbryts genom att **flytta stickorna eller trycka på valfri knapp** och som följs av automatisk avstängning. Att ljudet kommer från en **inbyggd buzzer** är en stark hypotes/sekundär uppgift — exakt transduktor och placering på RC-N3 är **inte verifierad** (`HYPOTHESIS`). RC-N1/RC-N2-familjen anger **5 min larm / 6 min auto-off**; exakta minuter för RC-N3 är också `HYPOTHESIS`. RC-N3-manualen dokumenterar ingen mute-/volym-/inaktivitetsinställning, och DJI Fly 404-command-tabellen saknar ett verifierat RC-buzzer/mute-kommando.

Viktig korrigering efter review: **`00/0B` är INTE en ofarlig läsning.** Lokala källor klassar `00/0B` som `uav_general_set_reboot_device` / o-gs "Reboot Chip". Den tidigare live-loggen skickade `00/0B` under felaktig etiketten "date/time"; den är nu blockerad/owner-gated och verktyget flaggar historiska `01-probe.txt` som stop.

I detta spår finns ett säkert offline-verktyg, tidsstämplad guarded passiv logger, offline-tester och en read-only testplan för nästa gång kontrollern är på. Aktiv Tier A-pollning (Session 2) är **inte** implementerad som TX-kod; den är owner-gated framtida arbete och gamla `probe_rcn3.py` får inte återanvändas (se §5.2 och §6). Hårdvarumod är sista utvägen och kräver ägarens uttryckliga beslut.

---

## 2. Verifierade fakta och källnivåer

### 2.1 Manual: inaktivitetslarm och avbrytning — primär `PUBLIC/EXTERNAL`

DJI RC-N3 User Manual v1.2 (2025.01), §6 "Remote Controller Alert":

> “There will be an alert if the remote controller is not used for a period while it is powered on but is not connected to the aircraft or the DJI Fly app on the mobile device. The remote controller will automatically power off after the alert stops. Move the control sticks or press any button to cancel the alert.”

Källa: https://dl.djicdn.com/downloads/neo/20250113/DJI_RC-N3_User_Manual_v1.2_en.pdf (v1.0: https://dl.djicdn.com/downloads/neo/20240905/DJI_RC-N3_User_Manual_v1.0_en.pdf)

- Larmet genereras av **kontrollern**, inte av DJI Fly/telefonen.
- Villkoret är "powered on but not connected to the aircraft or the DJI Fly app", och larmet följs av automatisk avstängning.
- Användaren kan avbryta pågående larm med sticka eller valfri knapp. Det är en avbrytning/uppskjutning, inte en permanent mute.
- Manualen anger **inga exakta minuter** för RC-N3 och ingen meny för Beep/Alert/Inactivity/Auto Power Off/volym.

### 2.2 Ljudkälla: kontrollergenererat, troligen inbyggd buzzer — primär manual + sekundär/forum

- **Primärt (`PUBLIC/EXTERNAL`):** manualen ovan slår fast att larmet kommer från kontrollern när den är påslagen men oanvänd/ inte ansluten. Det styrker ett kontrollergenererat larm, inte exakt transduktor.
- **Sekundär sajt (`PUBLIC/EXTERNAL`, inte primär för RC-N3-transduktor):** sammanställning av DJI-fjärrkontroller (2026-03-12) skiljer på hårdvarualarm i kontrollern (inbyggd buzzer) och DJI Fly-appljud i telefonens högtalare; den uppger att hårdvarubuzzern på RC-N1/N2/N3 är inbyggd och inte kan stängas av mjukvarumässigt, och att inaktivitetsvarningen kan avbrytas med sticka/knapp. Källa: https://www.skyzr.com/professioneller-drohnenbetrieb/dji-fernsteuerung-ton-ausschalten/
- **Forum (`PUBLIC/EXTERNAL`, anekdotiskt/community):** DJI-forum (RC-N1, 2023-12-04) om långvarig inaktivitet och "short press any button on the remote control to eliminate the sound": https://forum.dji.com/forum.php?mod=viewthread&tid=302803 . DJI-forum (RC-N2, 2023-12-09) handlar om RTH/låg batterinivå (inte specifikt inaktivitetslarmet) och att larmtonen inte kan avbrytas/justeras: https://forum.dji.com/forum.php?mod=viewthread&tid=303075 . MavicPilots (RC-N1, 2023-07) beskriver inbyggd buzzer/ingen volym i Fly och hårdvarumod/tejpning: https://mavicpilots.com/threads/lower-the-sound-of-the-controller.138896/
- `LIVE`/`STATIC` — Vår egen RC-N3 exponerar bara vendor-bulk + CDC-ACM på bottenporten (ingen USB-audio-klass), se `tools/controllers/rcn3_idle/tests/fixtures/01-probe.txt` och `findings/protocol/controller-gfsk-public-refs.md:494-533`.
- **Teardown (`PUBLIC/EXTERNAL`):** How-FixIT (2026-06-08) beskriver moduler men namnger inte buzzer/piezo/högtalare i transkriptet: https://www.youtube.com/watch?v=dBCSGRGwhxI
- **`HYPOTHESIS`:** Exakt transduktor och placering på RC-N3 är inte primärverifierad. Att RC-N3:s inaktivitetsvarning drivs av RC-firmware/MCU mot en inbyggd buzzer (utan UAC/audio-kodare) är en stark hypotes. N3-goggles PWM-buzzer (`findings/mods-and-ui/display-compositor-and-ui.md:30`) är bara en analogi för en annan produkt.

### 2.3 Familjeanalogi 5 min / 6 min — primärt för RC-N1/N2, `HYPOTHESIS` för RC-N3

- RC-N1 och RC-N2 manualer anger exakt: “If the remote controller is powered on and not in use for five minutes, an alert will sound. After six minutes, the remote controller automatically powers off. Move the control sticks or press any button to cancel the alert.” (RC-N2: https://media.dustin.eu/media/d2000010011017873/air-3-dji-rc-n2-user-manual.pdf ; RC-N1: https://manuals.plus/dji/rc-n1-remote-controller-manual)
- RC-N3-manualen anger inte exakta minuter. 5 min larm / 6 min auto-off för RC-N3 är därför **familjeanalogi/secondary claim = HYPOTHESIS** tills det uppmätts read-only på vår enhet (se §5). Sekundära sidor uppger samma familjemönster/“after a while”: https://djirepairs.com.au/blog/dji-remote-controller-problems-fix/ , https://hiredronepilot.uk/drones/dji-neo/dji-neo-controller-connection/

### 2.4 Ingen känd mjukvaru-mute — `STATIC`/`PUBLIC/EXTERNAL`

- RC-N3-manualen dokumenterar ingen meny eller knappkombination för mute. Känd knappkombination (Customizable + Photo/Video + Shutter/Record ~2 s → 3 beep) är för länkning/parning: https://forum.dji.com/forum.php?mod=viewthread&tid=322447
- DJI Fly 1.21.8:s 404-command-tabell (`findings/protocol/duml-commands-reference.md`) innehåller inget RC-buzzer/beep/sound-kommando. Närliggande är `00/8D sleep negotiate`, `00/B2 get_low_power_action`, `02/9F`/`02/A0` kamera-audio, `06/48 uav_rc_param` (okänt schema), `06/E5`/`06/79` GET, `06/24` (simulator/fast mode enligt publik claim), `06/77` (keepalive i FreeFCC-USB). **`00/0B` är `uav_general_set_reboot_device`** (`findings/protocol/duml-commands-reference.md:9`, `findings/protocol/controller-gfsk-public-refs.md:341` "Reboot Chip", `findings/sdr/radio-control-and-telemetry.md:263,304`).
- o-gs DUML-dissector namnger `06/F7 = RC Push Buzzer To MCU`, `00/5A Play Sound`, `00/45 Sleep Control`, men saknar payload-dissector/schema/exempel. Dessa är **inte** verifierade på RC-N3 och får inte skickas blint (se §6). `00/0B` är enligt o-gs och lokala tabeller en reboot/set-rutt, inte läsning.
- Firmware-release notes för RC-N3 V01.00.0100/0200/0300 nämner inget om att stänga av/ändra inaktivitetslarmet: https://bbs.dji.com/pro/detail?tid=573506 , https://forum.dji.com/forum.php?mod=viewthread&tid=347890

---

## 3. Vad som saknas

1. **Faktisk RC-N3-timing:** exakt tid från senaste användning/påslag till larmstart och auto-off är inte uppmätt på vår enhet. 5/6 min är familjeanalogi; `sigma=30 s` och sannolikheter/fönster i verktyget är en godtycklig illustrativ prior, inte kalibrerad.
2. **Räknas USB-host/passiv lyssning som användning?** `LIVE`: vår RC-N3 skickade `06/1e`-statuspushar på bottenporten mot PC utan aircraft/DJI Fly, men det visar bara att DUML fungerar, inte att host-anslutning påverkar idle-timern. `HYPOTHESIS`: USB-host ensam förhindrar inte larmet.
3. **Räknas DJI Fly-app utan aircraft?** Manualens villkor säger "not connected to the aircraft or the DJI Fly app"; om telefon med DJI Fly ansluten till RC-N3 (utan aircraft) räknas som "connected to the DJI Fly app" är `HYPOTHESIS` och inte testat.
4. **Om Tier A-DUML-polling (`06/01`/`06/27`) räknas som användning** är `HYPOTHESIS`; måste mätas med en separat owner-gated Tier A-only poller (se §5.2).
5. **Fysisk återställning av timern:** manualen säger att sticka/knapp avbryter larmet; exakt hur mycket en knapptryckning/sticknudge före larmet skjuter upp timern är inte kvantifierat på RC-N3.
6. **Buzzer-komponent/placering/revision:** inte verifierad på RC-N3; teardown-transkriptet namnger den inte.
7. **Eventuellt säkert mute-kommando:** inget dokumenterat payloadschema för `06/F7`/`00/5A`/`00/45`/`06/48`; ingen root/ADB/firmware-dump/loader på RC-N3 (`findings/protocol/controller-gfsk-public-refs.md:315-365,417-420`).
8. **`06/1e`-semantik:** den kanoniska 6 B-statuspushen är observerad, men verktyget kan inte bevisa att den är en idle-/auto-off-proxy; en query kan ge samma frame. Poll-relaterade pushar taggas och utesluts från passiv timing.
9. **Gamla live-loggar saknar wall-clock-tidsstämplar:** `tools/controllers/rcn3_idle/tests/fixtures/01-probe.txt`/`02-sticks.txt` saknar tidsstämplar. Offline-replay markerar därför deras intervall som syntetiska och sätter sannolikheter/fönster till `null`.

---

## 4. Levererat offline-verktyg och tester (post-review)

### 4.1 Filer (merged i `prep/o4-final`, tidigare `track/rcn3-idle-beep`)

- `tools/controllers/rcn3_idle/core.py` — policy, säker fil-läsning (`stat.S_ISREG` + storleksgräns; avvisar char/block/FIFO/katalog/symlink till sådana före `open`), DUML-logg/bytes-parser, tidsstämplad recorder/inkrementell decoder, `06/1e`-statuspush-mätning med poll-taggning, TX-audit (rutt + typ + src/dst + payload), tidsmodell och stoppvillkor. Ren stdlib + repots `tools/duml/duml/frame.py`; ingen serial/USB-import, ingen DUML-TX-/write-kodväg.
- `tools/controllers/rcn3_idle/rcn3_idle_probe.py` — CLI: `--replay <log>`, `--dry-run`, `--json`, `--list-policy`, `--print-tier-a`, `--family-json`, `--synthetic-step`, `--elapsed-offset`, `--max-malformed`; guarded passiv logger: `--passive-serial <dev>` + `--yes-passive-readonly` + `--passive-log <fil>` (+ valfritt `--passive-events <fil>`), `--duration`.
- `tools/controllers/rcn3_idle/tests/test_rcn3_idle.py` — 51 offline-tester (unittest/stdlib + mocks; inga riktiga enheter öppnas).
- `tools/controllers/rcn3_idle/tests/fixtures/{01-probe,02-sticks,03-top-passive}.txt` — kopior av historiska live-loggar. `01-probe.txt` innehåller historisk `00/0b`-TX under felaktig "date/time"-etikett och replay flaggar den som förbjuden/stop; `02-sticks.txt` och `03-top-passive.txt` är säkra.
- `tools/controllers/rcn3_idle/README.md`, `tools/controllers/rcn3_idle/test-results.txt` — dokumentation och sparad testoutput.
- Denna rapport: `findings/protocol/rcn3-idle-beep.md`.
- Korrigering av källhänvisning: `findings/protocol/controller-gfsk-public-refs.md:505` och `:535` noterar nu att `00/0b` felaktigt kallades date/time och är förbjuden.

Inga ändringar i huvudrepot eller `FINDINGS_LOG.md`/root-README.

### 4.2 Vad verktyget gör

- **Endast reguljära filer** för `--replay`/`--family-json`: `os.stat` + `stat.S_ISREG`, storleksgränser (16 MiB replay, 64 KiB config); `/dev/null`, `/dev/zero`, FIFO, katalog och symlink till char-enhet avvisas innan `open`. Även `--dry-run` kan inte läsa en enhet via `--replay`/`--family-json`.
- **Guard-flaggor valideras före tidiga offline-branchar**: `--passive-serial` kräver `--yes-passive-readonly`, och live-läge kräver `--passive-log`; `--yes-passive-readonly` utan `--passive-serial` avvisas.
- **Tidsstämplad passiv logger**: loggar varje frame som `[mono=... wall=...] RX <frame>` med monoton elapsed + UTC wall-clock per frame/event; stödjer `--passive-events <fil>` där rader som `EVENT beep`, `EVENT auto-off`, `EVENT power-on`, `EVENT user-input` tailas och skrivs med tidsstämpel. Loggen kan replayas med `reliable_for_wall_clock=true` när alla records har explicita monotona tidsstämplar. Recorder skriver ny fil exklusivt (skriver inte över befintlig).
- **Termios-hantering:** passiv live-läsare sparar `termios.tcgetattr` och återställer med `tcsetattr` i `finally`; `tty.setraw` används för host-side line discipline. Det är **read-only data-plane** (inga DUML-TX/writes), men host-side termios/DTR/RTS kan ge USB-kontrollöverföringar beroende på drivrutin — dokumenterat ärligt, inte "enbart os.read".
- **Tidsstämpelvalidering:** blandade explicita/otidsstämplade records ger `mixed_timestamps` + stop, `timestamps_valid=false`, `reliable_for_wall_clock=false` och inga (negativa) intervall; otidsstämplad ISO-rubrik påverkar inte frame-flaggan; icke-monotona explicita tider ger `non_monotonic_timestamps` + stop. Endast kompletta explicita monotona records ger `timestamps.complete_explicit=true` och wall-clock-reliable.
- **Ankare och falsk precision:** tidsestimatet kan ankra på `EVENT power-on`/`user-input`/`last-input` (annars första observerade record) + `--elapsed-offset`; dokumenterar att det inte automatiskt är idle sedan verklig power-on/senaste fysiska input. När `reliable_for_wall_clock=false` sätts sannolikheter/fönster/remaining till `null`; annars märks de som "illustrativ, ej kalibrerad probabilitet" med godtycklig `sigma=30 s`.
- **`06/1e`-statuspush:** heter nu `status_pushes_06_1e` och dokumenteras som observerad kanonisk 6 B-statuspush (`HYPOTHESIS` som idle/auto-off-proxy). Rutt + sender + push-typ + payload `280a00006401` krävs; reply-typer (t.ex. `0xc0`) och icke-kanonisk payload hamnar separat. Pushar inom 3 s efter en `06/1e`-TX taggas `poll_related` och utesluts från passiv intervall/timing.
- **TX-audit:** validerar rutt **och** `cmd_type` (`0x40`), `src` (`0x2a`/`0x0a`), `dst` och payload. Tier A: tom payload utom `09/2c` med endast `544d190500000000`/`544d190600000000`. Avvikande form klassas `unapproved_tx` + stop. `writes_detected`/`non_readonly_tx_detected` är true för all TX som inte är godkänd read-only (förbjuden, owner-gated, unapproved eller okänd); owner-gated dubbelräknas inte i `unclassified_tx`.
- **Tillåtna read-only Tier A-frågor:** `00/01`, `09/2c`, `06/01`, `06/27`, `06/1e`.
- **Förbjudna/owner-gated oprövade writes:** `00/0B` (`set_reboot_device`/Reboot Chip), `06/F7`, `00/5A`, `00/45`, `06/48`, `06/24`, `00/8D`, `06/03`, `06/77`, loader/OTA/reboot `00/07`, `00/08`, `00/09`, `00/0A`, `00/0C`, `00/0F`, `00/44`, `00/72`, `00/96`, `00/A5`, `00/DE`, `00/F4`, samt kända set-/pairing-rutter `06/06`, `06/19`, `06/2D`, `06/2F`, `06/3A`, `06/3D`, `06/46`, `06/54`, `06/59`, `06/72`, `06/8D`, `06/F1`. Owner-gated GET-kandidater listas separat (`06/79`, `06/E5`, `00/B2`, `00/4F`, samt `06/38`-get först efter T2) och skickas aldrig automatiskt.
- **Ruttstatistik:** TX- och RX-ruttstatistik är separerade (`tx_route_counts`, `rx_route_counts`); ingen dubbelräkning med syntetisk `#push`-nyckel.

### 4.3 Offline-replay av historiska live-loggar

- `tools/controllers/rcn3_idle/tests/fixtures/01-probe.txt`: 34 frames (TX 12, RX 22), 11 kanoniska `06/1e`-statuspushar (alla passiva), TX-audit **stop** p.g.a. historisk TX `00/0b` (`forbidden_write_tx:00/0b`, `safe=False`, `writes_detected=True`), övriga 11 TX godkända read-only, inga malformed/okända RX. Tidsstämplar syntetiska → `reliable_for_wall_clock=False`, sannolikheter `null`.
- `tools/controllers/rcn3_idle/tests/fixtures/02-sticks.txt`: 23 frames (TX 10, RX 13), 7 `06/1e`-statuspushar varav 3 poll-relaterade och 4 passiva; TX-audit safe=True, inga writes/förbjudna/unapproved/stopp.
- `tools/controllers/rcn3_idle/tests/fixtures/03-top-passive.txt`: 0 frames, ingen statuspush, ingen timing-estimat.

### 4.4 Testresultat

Kommando:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tools/controllers/rcn3_idle/tests -v
```

Resultat: **51 tester, OK** (sparat i `tools/controllers/rcn3_idle/test-results.txt`). Testerna täcker bl.a. `00/0B`-blockering/stop, 00/0b-historik i `01-probe`, payload-/typ-/dst-validering, okänd/owner-gated TX och `writes_detected`, regular-file-avvisning av `/dev/null`/`/dev/zero`/FIFO/symlink med mockad `open` (ingen öppning), offline-lägen utan fil-/enhetsöppning, blandade/icke-monotona tidsstämplar och ISO-rubrik, `mono+wall`-loggparsning, recorder + `--passive-events`-tailning, replay med `reliable_for_wall_clock=true` och 5 s-intervall, mockad passiv serial-loop (verifierar `O_RDONLY`, ingen `O_RDWR`, termios save/restore, tidsstämplar), termios-mockar, `06/1e`-reply/poll-korrelation, deklarerad payloadlängd, `tail_silence`-semantik, samt AST-baserad kontroll av inga `os.write`/`O_RDWR`/serial/pyusb-importer.

---

## 5. Säker read-only testplan nästa gång kontrollern är på

**Förutsättningar för alla sessioner:** ägare närvarande; aircraft avstängd och urkopplad (helst props av); batteri >80 %; bara bottenporten (`/dev/ttyACM0`, `2ca3:1020 C5`) för DUML; topporten lämnas passiv; inga andra DJI-enheter rörs; max ~10 min per session; tidsstämplad logg sparas med nytt filnamn (skriv inte över gamla loggar); ljudobservation via människa och/eller mikrofon med tidsstämplar. Inga writes, ingen kalibrering, ingen loader/OTA, ingen RF-test, ingen USB-kompositionsändring. Kör verktyget offline efter sessionen med `--replay`.

**Ankare:** starta loggen vid power-on, eller skriv `EVENT power-on` direkt när kontrollern slås på, och `EVENT user-input`/`EVENT last-input` vid varje fysisk knapp-/stickinput. Om loggen börjar senare och känd tid redan förflutit kan `--elapsed-offset <sekunder>` anges; annars är ankaret bara första observerade record och `elapsed` är **inte** samma sak som idle sedan senaste input.

### 5.1 Session 1 — endast passiv USB-host med tidsstämplad logg (testar USB-host-hypotesen)

1. Skapa en tom event-fil (vanlig fil), t.ex. `/tmp/opencode/rcn3-events.txt`.
2. Starta den guardade passiva loggern (kräver alla tre flaggor; RX-only data-plane, inga DUML-TX):
   ```sh
   python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py \
     --passive-serial /dev/ttyACM0 --yes-passive-readonly \
     --passive-log /tmp/opencode/rcn3-passive-s1.log \
     --passive-events /tmp/opencode/rcn3-events.txt \
     --duration 600
   ```
   Loggen skriver `[mono=... wall=...] RX ...` per frame och `EVENT ...` för annotationer. Öppna inte gamla `probe_rcn3.py` (se §5.2 varning).
3. Från annan terminal, skriv observationer till event-filen:
   ```sh
   echo "EVENT power-on" >> /tmp/opencode/rcn3-events.txt
   echo "EVENT beep" >> /tmp/opencode/rcn3-events.txt
   echo "EVENT beep-stop" >> /tmp/opencode/rcn3-events.txt
   echo "EVENT auto-off" >> /tmp/opencode/rcn3-events.txt
   ```
4. Förväntan enligt manual/familjeanalogi: larm efter en period (~5 min, `HYPOTHESIS`), auto-off efter ~6 min (`HYPOTHESIS`). `HYPOTHESIS`: USB-host ensam förhindrar inte larmet.
5. Analysera offline:
   ```sh
   python3 tools/controllers/rcn3_idle/rcn3_idle_probe.py --replay /tmp/opencode/rcn3-passive-s1.log --json
   ```
   Kontrollera `timestamps.complete_explicit`, `reliable_for_wall_clock`, `status_pushes_06_1e`, `events`, `tail_silence_s` och att inga TX finns i loggen (passiv session ska ha `tx=0`, `tx_audit.approved_read_only_tx_count=0`).

**Stop:** larm/auto-off är förväntade observationer; avbryt om oväntat pip utanför förväntat fönster, USB-drop/reboot, LED-/strömförändring, malformerade svar eller onormal temperatur/batteri. Inga `06/1e`-queries i denna session.

### 5.2 Session 2 — aktiv Tier A-polling: owner-gated framtida arbete (INTE körbar med detta offline-verktyg)

**Varning:** återanvänd **inte** gamla `/home/lenny/.opendji-safe/rc-n3-live-20261225/probe_rcn3.py`. Den öppnar porten `O_RDWR`, ändrar termios och skickar själv `00/0B` under etiketten "date/time" (numera känd som `uav_general_set_reboot_device`/Reboot Chip = förbjuden), samt andra icke-Tier-A-frågor. `idle-beep-track.md:130` ("återanvänd befintlig probe-logik") är därför **inte** en säker instruktion för Session 2.

`rcn3_idle` har medvetet **ingen TX-kodväg**; `--print-tier-a` renderar endast offline-exempel. Aktiv Tier A-polling får bara göras efter explicit owner-gate med en separat granskad Tier A-only poller som uppfyller:

- endast `00/01`, `06/01`, `06/27` (uteslut `06/1e` från timing-polling eftersom query kan ge samma 6 B-frame; `09/2c` endast ev. en gång före sessionen, inte i timing-loopen);
- aldrig `00/0B` eller någon annan rutt i förbjuden-listan; inga godtyckliga payloads; `cmd_type=0x40`, kända `src`/`dst`;
- explicit owner-flagga, maxduration, en frame åt gången, ingen retry-loop, loggar varje TX/RX med mono+wall, stoppar omedelbart vid TX-audit-fel/oväntat svar/USB-drop/reboot/beep utanför fönster;
- verifiera efteråt offline med `--replay` att TX-audit är safe.

Design för framtida poller: polla `06/01` och `06/27` ca 1 Hz mot `0x06` (eller `0x0e` enligt bevisad routing; samma `src`/`dst` som i `tools/controllers/rcn3_idle/tests/fixtures/02-sticks.txt`), logga med tidsstämplar och jämför tid till larm/auto-off mot Session 1. Om larmet kommer: polling räknas inte som användning. Om kontrollern är vaken efter 10 min utan larm: `HYPOTHESIS` att Tier A-polling håller den vaken — upprepa en gång med verifierad TX-audit.

### 5.3 Session 3 — fysisk knapp/stick (valfritt, bekräftar timer-reset)

1. Aircraft avstängd. Starta passiv logg som i Session 1. Tryck kort på en knapp (eller liten sticknudge) strax innan förväntat larm (t.ex. ~4:30); skriv `EVENT user-input` i event-filen och observera ytterligare en cykel.
2. Förväntan: larmet avbryts/undviks och timern börjar om. Detta verifierar manualens avbrytbeteende men är inte en mute.

**Stop:** aldrig med aircraft påslagen/armad eller propellers igång; avbryt vid oväntad reaktion.

### 5.4 Session 4 — app-only med DJI Fly (testar app-hypotesen)

1. Anslut telefon med DJI Fly till RC-N3:s **topport** (telefonporten), aircraft avstängd. Starta passiv tidsstämplad logg på bottenporten enligt Session 1 (om båda portarna kan vara anslutna samtidigt enligt tidigare live-erfarenhet). Låt appen vara öppen men orörd i upp till ~10 min; skriv `EVENT beep`/`EVENT auto-off` i event-filen.
2. Förväntan: antingen ingen inaktivitetsvarning (om app-anslutning räknas som "connected to the DJI Fly app") eller larm/auto-off som vanligt. Båda utfall är informativa; `HYPOTHESIS` tills mätt.

**Stop:** avbryt om appen försöker uppdatera firmware eller om kontrollern reagerar oväntat; inga app-inställningar ändras, ingen pairing.

### 5.5 Session 5 — owner-gated Tier B read-only GET (endast om ägaren godkänner)

Endast en åt gången, ingen retry-loop, inga payloads: `06/79`, `06/E5`, `00/B2`, `00/4F` (samt ev. `06/38`-get enligt roadmap T3, först efter T2). Förväntat: `0x80`-svar eller tystnad; okänt payload loggas bara. Detta är inte kända mute-kommandon. **Stop:** avbryt omedelbart vid beep, LED-/strömförändring, reboot/USB-drop, oväntat långt svar eller uteblivna svar; koppla ur USB och dokumentera.

### 5.6 Allmänna stoppvillkor (gäller alla sessioner)

- Förbjuden/owner-gated/unapproved/okänd TX, malformed frames, `mixed_timestamps`/`non_monotonic_timestamps`, `EVENT usb-drop`/`reboot`/`unexpected-beep`/`fault`/`overheat` → stoppa och dokumentera (verktyget sätter `stop.triggered=true` och exit 2 i offline-replay).
- Aldrig lämna kontrollern påslagen oövervakad; aldrig skicka okända kommandon "för att se vad som händer"; ingen firmware/loader/OTA/RF-test; koppla ur vid oväntat beteende.

---

## 6. Owner-gates

| Åtgärd | Gate/status |
|---|---|
| Passiv läsning + Tier A `00/01`, `09/2c`, `06/01`, `06/27`, `06/1e` (Session 1, 3, 4) | Tillåten read-only data-plane när ägare är närvarande och aircraft är av; inga DUML-writes. `06/1e`-query undviks i timing-sessioner. |
| Aktiv Tier A-pollning (Session 2) | **Owner-gated framtida arbete.** Ingen TX-poller finns i `rcn3_idle`; kräver separat granskad Tier A-only poller. **Gamla `probe_rcn3.py` är förbjuden att återanvända** (`O_RDWR`, skickar `00/0B` m.fl.). |
| DJI Fly app-only-test (Session 4) | Ägare närvarande; inga app-inställningar/firmwareuppdateringar; `HYPOTHESIS`-test. |
| Tier B read-only GET (`06/79`, `06/E5`, `00/B2`, `00/4F`, ev. `06/38`-get först efter T2) | **Owner-gated** en i taget med stopprotokoll; inte Tier A. |
| `00/0B` (`set_reboot_device`/Reboot Chip) | **Förbjuden.** Historisk TX i `01-probe.txt` var felmärkt "date/time"; ska inte upprepas. |
| `06/F7`, `00/5A`, `00/45`, `06/48`, `06/24`, `00/8D`, `06/03`, `06/77`, loader/OTA `00/07`–`00/0C`/`00/0F`, `00/DE`, `00/F4`, pairing/USB-mode `06/2F`/`06/3A`, m.fl. | **Förbjudna/owner-gated/ej verifierade.** Inga kända payloads/scheman; ingen känd säker mute-väg. Skicka inte i detta spår. `06/24` är en skrivning (T4 i spoof-roadmap) och kräver egen explicit owner-gate med återställning. |
| Firmware/loader/root-dump-analyse | Owner-gated endast med legitim dump och accepterad risk; saknas idag. RC 2-varning för `reboot bootloader`/factory reset/eFuse gäller som riskanalogi. |
| RF/pairing/goggles-spoof | Utanför detta spår; egen owner-/regulatorisk gate (se `spoof-roadmap.md` §6). |
| Hårdvarumod (tejp/ljudisolering/borttagning av buzzer) | **Sista utvägen, explicit ägarbeslut, revisionsidentifiering först.** |

---

## 7. Varför hårdvarumod är sista utvägen

- **Okänd komponent/placering på RC-N3:** teardown-transkriptet namnger ingen buzzer; exakt transduktor/revision är inte verifierad. Att öppna höljet kan skada clips, stickkablar, batteri eller huvudkort och gör garantin ogiltig.
- **Säkerhetsförlust (`HYPOTHESIS` för RC-N3):** det är rimligt att borttagning/urkoppling av buzzern tar bort **alla** larm (RTH, låg batterinivå, länknings-/pairing-larm, avstängningsvarning), inte bara inaktivitetslarmet — men exakt konsekvens är inte verifierad på RC-N3. Säkerhets- och regulatorisk nackdel kvarstår som risk.
- **Reversibilitet (`HYPOTHESIS` för RC-N3):** extern tejpning/ljudisolering över en verifierad ljudöppning är mer reversibel än lödning/borttagning, men ljudöppning/komponent är inte verifierad för RC-N3; tejpning kan hypotetiskt påverka värme/sensorer eller lossna.
- **Billigare/säkrare alternativ finns först:** stäng av kontrollern när den inte används; håll den "i användning" med knapptryck/sticka före förväntat larm (aircraft av, var medveten om batteridränering: max 3,5 h utan telefonladdning / 1,5 h med enligt manualen); gör de read-only-mätningarna i §5 för att fastställa faktisk timing och om USB/app påverkar timern. Ingen mjukvarumute är bevisad, men hårdvarumod ska inte göras innan den säkra mätningen och owner-beslutet är klara.

---

## 8. Källor och lokala referenser

### Lokala (merged i `prep/o4-final`, tidigare branch `track/rcn3-idle-beep`, read-only referenser)

- `findings/protocol/controller-gfsk-public-refs.md:494-535` — tidigare LIVE RC-N3 bottenport (`2ca3:1020 C5`, `rc151b rc ver.a`, `rc151`, Sparrow2 `0x0e`, kommandon); numera med korrigering att historisk `00/0b` var felmärkt och är förbjuden.
- `findings/protocol/controller-gfsk-public-refs.md:60-61,315-365,417-420` — manualreferens, firmware/loader-gap, `IM*H`/RC2-varningar.
- `findings/protocol/duml-commands-reference.md:9` (`00/0B uav_general_set_reboot_device`), `:213-251` (RC-kommandon, bl.a. `06/2F pair_frequency`, `06/3A set_usb_mode_2014rc`), `:46,52` (`00/DE DEVICE_RESET`, `00/F4 start_test`).
- `findings/sdr/radio-control-and-telemetry.md:263,304` — `0x00/0x0B` reboot-device.
- `/home/lenny/.opendji-safe/rc-n3-live-20261225/idle-beep-track.md`, `spoof-roadmap.md` (§5–§7) — researchunderlag/roadmap. Obs: `idle-beep-track.md:130` hänvisar till gamla `probe_rcn3.py`; den är osäker (se §5.2).
- `/home/lenny/.opendji-safe/rc-n3-live-20261225/logs/01-probe.txt`, `02-sticks.txt`, `03-top-passive.txt` — externa historiska live-loggar; kopior i `tools/controllers/rcn3_idle/tests/fixtures/`.
- `findings/mods-and-ui/display-compositor-and-ui.md:30`, `findings/mods-and-ui/n3-display-vsync-input-dvr.md:154-166` — N3-goggle PWM-buzzer (analogi, annan enhet).
- `findings/protocol/otg-host-and-field-control.md:260`, `findings/root-and-security/n3-root-and-persistence.md:120-135` — keep-awake förhindrar suspend/auto-off men beeppet kan kvarstå (goggles-analogi).
- `tools/controllers/rcn3_idle/` — offline-verktyg, README, tester, fixtures och `test-results.txt`.

### Publika/externa

- DJI RC-N3 User Manual v1.2 (2025.01): https://dl.djicdn.com/downloads/neo/20250113/DJI_RC-N3_User_Manual_v1.2_en.pdf (v1.0: https://dl.djicdn.com/downloads/neo/20240905/DJI_RC-N3_User_Manual_v1.0_en.pdf)
- DJI RC-N2 User Manual: https://media.dustin.eu/media/d2000010011017873/air-3-dji-rc-n2-user-manual.pdf
- DJI RC-N1 User Manual (återgiven): https://manuals.plus/dji/rc-n1-remote-controller-manual
- DJI-forum RC-N1 beeping: https://forum.dji.com/forum.php?mod=viewthread&tid=302803
- DJI-forum RC-N2 volym/larm (RTH/låg batteri): https://forum.dji.com/forum.php?mod=viewthread&tid=303075
- DJI-forum RC-N3 länkningsknappkombination: https://forum.dji.com/forum.php?mod=viewthread&tid=322447
- MavicPilots RC-N1 buzzer/ljud: https://mavicpilots.com/threads/lower-the-sound-of-the-controller.138896/
- Skyzr (DE) hårdvarubuzzer vs app-ljud (sekundär): https://www.skyzr.com/professioneller-drohnenbetrieb/dji-fernsteuerung-ton-ausschalten/
- DJI Fly Control-settings-guide: https://www.pix-pro.com/blog/dji-fly-guide-part2
- RC-N3 teardown-video (How-FixIT): https://www.youtube.com/watch?v=dBCSGRGwhxI
- RC-N3 release notes: https://bbs.dji.com/pro/detail?tid=573506 , https://forum.dji.com/forum.php?mod=viewthread&tid=347890
- Sekundära timing-/felsidor: https://djirepairs.com.au/blog/dji-remote-controller-problems-fix/ , https://hiredronepilot.uk/drones/dji-neo/dji-neo-controller-connection/
- o-gs DUML-dissector: `comm_dissector/wireshark/dji-dumlv1-proto.lua` (`06/F7 RC Push Buzzer To MCU`), `dji-dumlv1-general.lua` (`00/5A Play Sound`, `00/45 Sleep Control`).
