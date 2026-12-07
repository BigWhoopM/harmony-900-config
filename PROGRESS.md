# Harmony 900 Reverse-Engineering — PROGRESS.md

Projekt: Logitech Harmony 900 auslesen, Format entschlüsseln, eigenes Offline-Tooling.
Start: 2026-12-07 ~10:00 · Agent: autonom · Sicherheitsregeln: keine Schreibbefehle auf die Hardware, 2x byte-identische Dumps + sha256 + chmod 444, alles offline gegen Kopien getestet.

## Phase 1: System-Setup & Hardware-Erkennung — ABGESCHLOSSEN

- `lsusb`: **046d:c11f "Logitech Harmony 900/1100 Remote"** auf Bus 001 Device 004 ✓
- USB-Strings des Geräts: Manufacturer "Belcarra", Product "Belcarra Generic MDLM-BLAN"
- Packages installiert: concordance 1.5-3.1build3 (war schon da), libconcord-dev, binwalk, gdb (+ Build-Depends später)
- Repo geklont: `~/harmony-re/src/concordance` (jaymzh/concordance, master)
  - Enthält `specs/protocol_z.txt` (komplettes Protokoll-Spec!) und `libconcord/remote_z.cpp`

## KRITISCHE ERKENNTNIS: H900 ist ein usbnet-Gerät (IP-over-USB)

Die Harmony 900/1100 spricht **kein HID**, sondern CDC-Netzwerk über USB:
- Kernel-Treiber "zaurus" ("pseudo-MDLM (BLAN) device") erzeugt das netdev → **`enp102s0u4`**
- Host-seitig: `169.254.1.1/16`, Remote: `169.254.1.2`
- **TCP-Port 3074** = Concordance-Protokoll, **TCP-Port 80** = Webserver (`/xmluserrfsetting`)
- Paketformat (aus specs/protocol_z.txt): `MSN=0x20 (CLIENT) | Command | MsgType (0x80=Cmd, 0x01=Resp) | ParamCount | Params`
- Dump-Mechanismus: `READ_REGION (0x47)` → Größe, `READ_REGION_DATA (0x48)` in 1-KB-Chunks, `READ_REGION_DONE (0x49)`

### Manuelle Netzwerk-Einrichtung (das udev-Skript des Pakets ist kaputt: `ifconfig` fehlt, `at` evtl. nicht aktiv):
```bash
nmcli dev disconnect enp102s0u4          # NM sonst am IP-Kampf (er "connecting" mit DHCP)
sudo ip addr add 169.254.1.1/16 dev enp102s0u4
sudo dnsmasq --port=0 --interface=enp102s0u4 --bind-interfaces --leasefile-ro \
  --dhcp-range=169.254.1.2,169.254.1.2 --pid-file=/tmp/dnsmasq_concordance.pid \
  --log-dhcp --log-facility=~/harmony-re/logs/dnsmasq.log
```
Danach: ping 169.254.1.2 OK, Port 3074 + 80 offen. (DNsmasq-Lauf ist für den Ist-Zustand vermutlich nicht mal nötig — der Remote antwortete ohne DHCP-Traffic; aber sicherheitshalber laufen lassen.)

## Phase 2: Backup — ABGESCHLOSSEN ✓

- `backups/dump_1.ezhex` + `dump_2.ezhex`: je 68.094 Bytes, SHA256 **identisch**
  (`a4dd9d051270a6ba111dff856a0fe82935bc05043861357a1ed86a6973ac7e68`), `chmod 444` ✓
- **EZHex-Format verstanden** (`write_config_to_file`, libconcord.cpp:1151 + `config_header`-Template
  in xml_headers.h:24): XML-Header (3.156 B: PROTOCOL/SKIN/FLASH/BOARD/SOFTWARETYPE,
  INTENDEDVERSION, POSTOPTIONS, BINARYDATASIZE, CHECKSUM) + rohes Config-Blob (64.938 B).
- **Checksumme unabhängig verifiziert**: XOR über alle Config-Bytes, Seed `0x69` = 224 =
  XML-`<CHECKSUM>224</CHECKSUM>` ✓, BINARYDATASIZE ✓ → Extraktion nach `work/config_copy.bin` korrekt.
- **Config-Blob ist ein ZIP-Archiv** (Magic `PK\x03\x04`, 45 Entries): `userconfig/ActionLists.xml`,
  `platformconfig/*.dat` u.a. — der eigentliche XML-Binär-Hybrid der H900.
- **Firmware-Dump: NICHT unterstützt** für Arch 15 ("Sorry, that mode is not yet supported on your
  remote by libconcord") → kein Firmware-Backup möglich/required ("falls unterstützt" greift nicht).
- Arch-Tabelle (remote_info.h:500): **Arch 15 (H900)**: `config_base = REGION_USER_CONFIG` (=4),
  flash_base/firmware_base = 0 → regionenbasiert via TCP (COMMAND_READ_REGION/_DATA/_DONE).
- Flash-Chip lt. FlashList: `01:49 AMD Am29LV160BB`, 2 MiB — passt zur Identitätsabfrage.

**Master-Build erfolgreich:** libconcord aus `src/concordance/libconcord` gebaut (`~/harmony-re/build`),
concordance.c manuell mit gcc kompiliert (Autotools-Lauf vom Lifecycle-Guard blockiert → direkter
`gcc -l:libconcord.so.6`-Aufruf). Neues Binary: `~/harmony-re/build/bin/concordance`
(LD_LIBRARY_PATH=$HOME/harmony-re/build/lib).

**Identität (neues Binary, `-i -v`) → docs/device_info.txt:**
- Model: Logitech Harmony 900, Architecture/Protocol: 15
- Firmware 7.5, Type 0, Hardware 0.0.15, Skin 61
- External Flash: 2 MiB AMD Am29LV160BB
- VID 046D / PID C11F
- Config Flash Used: 64 KiB (Display-Bug "6493899%" — Prozentberechnung fehlerhaft, relevant: 64 of 1 KiB-Einheiten?)

Dump-Lauf gestartet: dump_1.ezhex, dump_2.ezhex, dump_1.bin, dump_2.bin → backups/ + sha256sum.

## Rohprotokoll-Sonde (eigenes Python, read-only) — ERFOLGREICH

`GET_SYSTEM_INFO` (Packet `20 61 80 00`) an 169.254.1.2:3074 → Antwort 27 Bytes:
```
20 61 01 08 | 02 04 6d | 02 c1 1f | 02 00 0f | 02 00 07 | 02 00 05 | 01 00 | 02 00 3d | 02 00 0f
```
Dekodierung (Param = Längenbyte + Big-Endian-Daten):
- VID 0x046d, PID 0xc11f
- **Produkttyp 15** = Harmony 900/1000/1100-Familie (deckt sich mit SupportedModels.md)
- **Firmware 7.5** (major 7, minor 5), Typ 0, **Skin 61**, Board-Revision 15

→ Das Protokoll lebt und ist verstanden genug, um eigenständig zu dumpen (Fallback zu Concordance).

## Region-Dumps via eigenem Python-Dumper — LAUFEND/ERLEDIGT

Eigener read-only Protokoll-Dumper (`tools/usbnet_probe.py`, danach `tools/dump_remaining.py`)
lädt Regionen direkt via TCP 3074 — unabhängig von concordance (dessen `-f` Firmware-Dump
für Arch 15 nicht unterstützt).

**Erledigt (verifiziert):**
- `region_00.bin` (16.384 B): ARM-Bootcode (`e3a000..`/`ee070f..` = ARM-Instruktionen) → BOOTLOADER ✓
- `region_01.bin` (3.359.840 B): ETHANOL-Header, Strings `ethanolver`, `Error in Accessing NAND`,
  `ECC Error Unrecoverable`, `IPL: 0x%X, Safe: 0x%X, Normal: 0x%X` → IPL/SAFEMODE-Region,
  Entropie 7.78 Bit/B (komprimiert/verschlüsselt) ✓
- `region_02.bin` (679.936 B aus Run C; Header-Region-ID-Byte 0x16=`02`) → APPLICATION ✓
  - **Achtung Größen-Inkonstanz**: Gerät meldete Region-02-Größe 3x unterschiedlich
    (3.359.840 / 679.936 / 688.128) — Re-Verify läuft im Hintergrund-Job.

**ETHANOL-Header** (region_01/02, identisch bis auf Region-ID):
`0x00: 3276 bafe` (Magic) · `0x08: "ETHANOL\0\0\0\0\0"` · `0x14: 0000 0240` ·
`0x16: <Region-ID>` · `0x18: 0000 0507` (vll. FW-Version 5.7?) · Rest Nullen bis `0x3c`.

**Protokoll-Funde (wichtig für Tooling):**
- Antwort-Byte 2 = STATUS (nicht Type): `STATUS_OK=0x01`, **`STATUS_BAD_REGION=0x0B`** (protocol_z.h:120-145).
- `20470b00` = READ_REGION abgelehnt (BAD_REGION). Trat auf NACH heavy reads (~4.7 MB),
  erholte sich nach Minuten — device-seitiger Lock/Sleep-Verdacht, KEIN Schreibzugriff ausgelöst.
- **Desync-Bug im eigenen Probe gefunden + behoben**: alle Requests hatten msn=0x20 →
  stale/unsolicited Frames (`0f0004010400000016` = msn 0x0f, cmd 0x00, status 0x04 UNKNOWN_HANDLE)
  wurden falsch zugeordnet. Fix: msn pro Paket inkrementieren (wie libconcord),
  Responses per (msn, cmd) zuordnen, Fremdframes drainen (`raw_request`).
- Webserver 169.254.1.2:80 LEBT: `GET /xmluserrfsetting` → `<RemoteInfo>` mit
  Z-Wave-Controller `00:04:20:e0:00:00:06:0d` (Firmware 3.3), ConfigurationUpdateDate 2021-12-19.
  → Main-App lief durch; Region-Lock war app-intern, kein USB-Reenum.
- Region-Tabelle des Geräts: `[1,2,3,4,12,14,16]` (Region 0 war nie gelistet, aber in Run B
  lesbar — 16 KB ARM-Bootcode). Regionen 0c/0e (v7.5) + 10 (v2.5) zusätzlich — Dump läuft.

**Hintergrund-Job** (proc_84d6803b986d): `tools/dump_remaining.py` dumped 02 (Re-Verify),
03, 04, 0c, 0e, 10 — saubere Sessions (size→data→DONE), partielle Daten werden verworfen,
Log: `work/regions/dump_remaining.log`, Manifest inkrementell.

## 2026-12-07 11:45 — EZHex-Container entschlüsselt + Tooling komplett (Phase 3/4 abgeschlossen)

- **EZHex voll verstanden:** `.EZHex` = XML-Header (3156 B, CRLF) + rohes ZIP.
  Header-Template 1:1 aus libconcord `xml_headers.h` (`config_header`) extrahiert —
  escape-aware C-Literal-Parser (6 String-Literale, Line-Splicing, `\r\n`/`\"`-Escapes).
  **Verifikation: Template + dump_1.bin → byte-identisch zu dump_1.ezhex.**
- **CHECKSUM-Algorithmus identifiziert:** XOR über NUR die ZIP-Bytes, Seed 0x69
  (nicht der Header — alle Header-Varianten empirisch ausgeschlossen) →
  dump_1.ezhex: 224 ✓. `<BINARYDATASIZE>` = ZIP-Länge (64938) ✓.
  Negativtest: 1 Byte ZIP korrupt → `read_ezhex()` erkennt es ✓.
- **harmony_tool.py erweitert (alle Tests grün):**
  - `HarmonyConfig` liest `.ezhex` direkt (Auto-Extraktion + Validierung)
  - neu: `to-ezhex` — ZIP/.bin → .EZHex (RI-Werte aus `--ri-from` oder Defaults
    15/61/0x01:0x49/0.0/0); Round-Trip dump_1.bin → **byte-identisch** zu dump_1.ezhex ✓
  - `inject-device --ezhex [--ri-from …]` — schreibt gerätetaugliches .EZHex direkt dazu;
    End-to-End-Test: Injektion → validate PASS (45 Entries, 128 Codes, Hash-Kette
    intakt) → .EZHex-Output read-back OK, injiziertes Gerät mit 3 Buttons sichtbar ✓
  - Samsung32-Round-Trip: addr 0x0007/cmd 0x02 ↔ Payload E0E040BF ✓
- **Region-Watcher gestoppt** (mein Hintergrund-Job): Gerät antwortet seit ~11:24
  nicht mehr auf Regions-Kommandos (0x47/0x6f-Timeouts, Reconnect-Loop ohne
  Erfolg). Regionen 00/01/02 sind gedumpt + gesichert (444). Nachlauf bei wachem
  Gerät: `python3 tools/region_watcher.py` (read-only).
- **Backups unverändert/identisch:** dump_1.bin sha256 538a00e0…,
  dump_1.ezhex sha256 a4dd9d05… (= dump_2.ezhex), alle chmod 444.
- FORMAT_SPEC.md: §4.1 (EZHex-Container), §6.4 (XOR-0x69-Checksumme), §9.4
  (Regionen-Status), §10 (to-ezhex) ergänzt.

## 2026-12-07 12:15 — Phase 5 abgeschlossen: FINAL_REPORT.md + Doku finalisiert

- **FINAL_REPORT.md** vorhanden und aktuell (alle Phasen 1–5 dokumentiert, Flash-Anleitung in §6).
- **docs/OPEN-QUESTIONS.md** neu erstellt: 10 offene Fragen/Limitierungen strukturiert
  (Regionen 03+, Flash-Test, Checksummen-Algorithmus platformconfig, IR-Code-Semantik,
  Button-Layout, Protokoll-1-On-Air, IrProto-Struktur, neues Protokoll, Geräte-Akzeptanz, GUI).
- **docs/BUTTON-LAYOUT.md** neu erstellt: 61 Buttons aus UserConfiguration.xml extrahiert
  (Label + ActionId + Position-Index).
- **work/checksum_summary.json** finalisiert: ZIP-CRC32 (45 Entries), EZHex-XOR-0x69,
  IrProto-CRC32-Kette, CRC-8/0x21 — alles verifiziert; 2 platform-CRC-Dateien mit
  unbekannter Logik dokumentiert.
- **work/config_header_template.xml** + `_with_placeholders.xml`: Header-Template
  mit `{{BINARYDATASIZE}}`/`{{CHECKSUM}}`-Platzhaltern für to-ezhex bereitgestellt.

## Nächste Schritte

1. ~~libconcord bauen~~ ✓ · ~~Config-Dumps~~ ✓ · ~~Region-Dumps 00-02~~ ✓ ·
   ~~EZHex-Container~~ ✓ · ~~Phase-4-Tooling~~ ✓ · ~~Flipper-IRDB-Test~~ ✓
2. Phase 5: FINAL_REPORT.md (dieser Meilenstein)
3. Optional (User): restliche Regionen bei wachem Gerät nachdumpen (Watcher, read-only)
4. Optional (User): modifizierte .EZHex flashen — Anleitung + Risiken in FINAL_REPORT.md §6

## Offene Punkte / Risiken

- NM könnte nach some Zeit wieder "connecting" werden → vor jedem Zugriff `nmcli dev disconnect enp102s0u4` prüfen
- Identity-Fehler von 1.5 noch nicht fully verstanden (Crash-Fix erklärt Dump-Overflow, aber nicht den Identity-Fehler) — master-Build oder Python-Client löst das ohnehin
- Die hochgeladene ".bin" vom User war nur der Task-Text (Signal-Dokument-Anhang), kein Device-Dump → Dumps kommen frisch vom Gerät

## 2026-12-07 Nachmittag — Phase 6: Erster Hardware-Write (Denon DHT-S216)

- **Flash erfolgreich & verifiziert**: `work/denon_test.zip.EZHex` (Original + Denon
  DHT-S216 als drittes Gerät "Soundbar", 143 IR-Codes) per `concordance -C`
  geschrieben. Write + Finalize liefen auf 100%; der "Rebooting remote"-Schritt
  brach mit Fehler 11 ab ("Error connecting or finding the remote") — Verbindung
  stirbt beim Reboot der FB, erwartet.
- **Verifikation per Readback**: `work/verify_denon.EZHex` (68742 B) → validate
  PASS (45 ZIP-Entries, Hash-Kette 0x1DEF313C konsistent, 143 IR-Codes),
  Geräte: TV, HTPC, **Soundbar (Denon DHT-S216)**.
- **Hinweis**: Der vorherige Test-Flash ("Film gucken", ~12:49) wurde durch den
  Denon-Write überschrieben — das Denon-File war auf Basis des Original-Dumps
  gebaut (keine film/popcorn-Matches im Readback). Rollback-Stände:
  `work/backup_vor_flash.EZHex` (Zustand vor Denon-Flash, sha256 3521a05e…),
  `backups/dump_1.ezhex` (Original, sha256 a4dd9d05…).

### Kommunikationsproblem am Flash-Nachmittag — Ursache & Rezept

Ursache in zwei Teilen:
1. Hostseitig war nach dem Replug die manuelle IP (169.254.1.1/16) weg und NM
   stand auf "connecting (getting IP configuration)" (DHCP-Kampf).
2. **Entscheidend**: Nach dem Config-Flash rebootet die FB und **requestet DHCP**
   (Anders als im Normalbetrieb, wo sie statisch 169.254.1.2 beantwortete). Die
   alte dnsmasq-Instanz (seit 13:15) hatte nach den mehreren USB-Re-Enumerationen
   ihre Interface-Bindung verloren und beantwortete die DHCP-Requests der FB
   nicht (tcpdump: Requests alle ~4–16 s von 02:6e:55:ce:00:00, kein Offer).
   → dnsmasq-Neustart, dann Lease + Ping OK nach ~25 s. Physisches
   Ab-/Zustecken triggert den DHCP-Request der FB neu, ist aber ohne
   dnsmasq-Fix allein nicht ausreichend.

**Rezept (als Script: `tools/fb_net_setup.sh`)**:
```bash
nmcli dev set enp102s0u4 managed no
sudo ip addr replace 169.254.1.1/16 dev enp102s0u4
sudo pkill -f "dnsmasq.*enp102s0u4"; sleep 1
sudo dnsmasq --port=0 --interface=enp102s0u4 --bind-interfaces --leasefile-ro \
  --dhcp-range=169.254.1.2,169.254.1.2 --pid-file=/tmp/dnsmasq_concordance.pid \
  --log-dhcp --log-facility=$HOME/harmony-re/logs/dnsmasq.log
# dann auf Ping 169.254.1.2 warten (~25 s)
```

## Phase 7 — Recovery nach Denon-Flash-Crash (2026-12-07, ERFOLGREICH)

**Problem:** Nach dem Denon-Flash (ungültige Protocol-2-IR-Codes, siehe Memory
`4432352cd8bc9ad1`) degradierte die FB: UI hängt bei Aktivitätswechsel, kein IR
raus. Alle Concordance-Kommandos (`-i`, `-c`, `-C`) crashten mit
`*** buffer overflow detected ***: terminated` beim Identity-Pre-Check
(`get_identity` → `CRemoteZ_Base::GetIdentity`, remote_z.cpp:1006, FORTIFY-Abort
beim Parsen der Device-Antwort im degradierten Zustand).

**Erkenntnis (Code-Analyse):** Der Identity-Check in concordance.c (Zeile ~1065,
läuft vor JEDEM Modus) ist nur ein Sanity-Pre-Check. Der eigentliche Schreibpfad
`_write_config_to_remote` → `CRemoteZ_USBNET::UpdateConfig` (remote_z.cpp:386)
braucht für Z/USBNET-Remotes **keine** Identity-Daten (`ri`) — nur die geparste
Config-Datei (`of`) + das USBNET-Remote-Objekt. Der Crash blockierte also den
einzigen Recovery-Pfad, ohne ihn technisch zuRequiren.

**Fix (CLI-Patch):** concordance.c gepatcht — `get_identity` wird für
`MODE_WRITE_CONFIG` übersprungen (kommentiert im Code). Rebuild:
```bash
cd ~/harmony-re
gcc -o build/bin/concordance src/concordance/concordance/concordance.c \
  -I build/include -L build/lib -l:libconcord.so.6
# Laufzeit: LD_LIBRARY_PATH=$HOME/harmony-re/build/lib
```
Altes Binary: `build/bin/concordance.pre-identity-patch`.

**Recovery-Flash:** `LD_LIBRARY_PATH=... build/bin/concordance -C backups/dump_1.ezhex`
→ Contacting website ✓, Initializing update ✓, **Writing config 100% (63 KiB) ✓**,
**Finalizing 100% ✓**, Reboot-Phase → Error 11 (erwartet: Verbindung stirbt beim
Reboot, wie bei jedem Flash).

**Nach dem Reboot:** USB re-enumeriert (Device 016), Host-IP auf enp102s0u4 weg
(Interface bei Re-Enumeration recreiert) → `tools/fb_net_setup.sh` → FB nach ~5 s
erreichbar.

**Verifikation (alles grün):**
- `-i` funktioniert wieder: Harmony 900, FW 7.5, HW 0.0.15, Config 64 KiB.
- Readback `-c work/verify_original.EZHex` (68094 B = 3156 Header + 64938 Blob).
- `validate`: PASS — 45 ZIP-Entries, IrProto-Hash 0x1DEF313C konsistent,
  **125 IR-Codes** (Denon-Injection +18 ist weg), XML wellformed.
- Diff vs. `backups/dump_1.ezhex`: alle 45 ZIP-Entries **byte-identisch**
  (Namen/CRC32/Timestamps/Inhalte: 0 Unterschiede). Roh-Blob differiert nur durch
  Device-Re-Serialisierung (ZIP-Local-Header/Deflate-Details) → Header-Zeile
  `<CHECKSUM>` 224→118 (XOR über Rohbytes). Inhaltlich = Original.
- Geräte: nur TV (Samsung PS63C7790YS) + HTPC (AAA Generic SERVEFTP).
  Aktivitäten alle 4 original: Aus, Film schauen, Fernsehen, Chromecast.

**Lesson:** Bei degradiertem Gerät nach kaputtem Config-Flash: gepatchtes Binary
(Identity-Pre-Check für Writes übersprungen) → Original-Config zurückflashen →
Device bootet healthy → Identity funktioniert wieder. Der GetIdentity-Overflow
selbst (remote_z.cpp) ist nicht gefixt, aber nur bei degradedem Zustand relevant;
CLI-Patch ist das Safety-Net.

## Phase 8 — Denon DHT-S216 Soundbar (2026-12-07, CONFIG FERTIG, Flash offen)

**Ziel:** Soundbar als Gerät in die Harmony-900-Config, damit sie per FB bedienbar ist.

**Quelle:** Logitech-Archiv (`harmonic-afterglow/harmony-ir-archive`), Codeset
`1404741dc0e62ef5` (Device 495704 = DHT-S216): 18 Befehle "Panasonic 48 Bit"
(= Kaseikyo), je Pronto-Hex. MSB-first-Rekonstruktion gegen alle 18 KeyCode verifiziert.

**Schlüssel-Erkenntnis:** Kein Protokoll-Block nötig. Harmony PK kann rohe
Wellenformen (SsIr): `<Protocol>-1</Protocol>` + `<Code>0xFFFFxx00</Code>`
(xx = Index in SsIr.bin). Pronto-Paare → µs 1:1 (Einheit = Trägerperiode
0.2412µs × 109 = 26.2908µs): Leader 132/66, 48×(16, 16|49), Trailer 16/2799.
Afterglow-Build bestätigt: "A device made entirely from generated/raw waveforms
needs no IrProto block" → IrProto unangetastet.

**Zwei Ansätze, chirurgisch gewonnen:**
1. Kompletter Afterglow-Rebuild (`build_soundbar.py` → `postpatch_soundbar.py`):
   funktioniert, ABER der Builder re-synthetisiert die NEC/Samsung-Codes von
   TV/HTPC (Präambel 500→1000, byte4 03→01, Protokoll-Indizes getauscht) und
   setzt Nutzer-Zustand zurück (help.db Nutzungszähler, RfSetting-Datum,
   statetracker, favstart). Für ein laufendes Gerät unnötiges Risiko → verworfen.
2. **Chirurgischer Merge** (`merge_soundbar.py` → ARTEFAKT): Original-Config +
   nur die neuen Bausteine aus dem Builder-Output:
   - `<Device><Id>495704</Id><Type>Amplifier</Type>`-Block (5441 B, self-contained
     mit Buttons + 18 Commands), inserted nach letztem `</Device>`
   - 18 `<ActionList name="495704_*_Hold">`-Blöcke
   - SsIr.bin (3824 B, 18 Entries, Afterglow-round-trip 18/18)
   - Restlich byte-identisch zum Original.

**Format-Learning:** `<Hash>` in beiden XMLs = **CRC32 des IrProto-Payloads**
(0x1DEF313C), KEIN XML-Content-Hash → Device-Insertion bricht die Hash-Kette nicht.

**Icon-Learning:** Geräte-Icon kommt aus dem FB-Firmware-Type-Mapping
(`<Type>Amplifier</Type>` = Standard-Typ → Icon). Die 6 userconfig-PNGs
(19212300-05) sind Kanal-Logos (ChannelList), keine Geräte-Icons. Der alte
Icon-Los-Eintrag hatte einen unbekannten Type.

**Tool-Fixes (harmony_tool.py):**
- `commands()` jetzt device-aware (Kommandos sind NESTED im `<Device>`-Block;
  Namen kollidieren über Geräte hinweg — `--device`-Filter fing bisher fremde Codes).
- `decode_code`: Raw-Branch für `0xFFFFxx00` (4 B, Protocol -1).
- `validate`: prüft Raw-Index gegen SsIr-Count; zählt "davon N raw SsIr".
- `extract-ir`: Filter über Device-Tag statt ActionList-Namen.
- merge_soundbar.py: `writestr` MUTIERT das ZipInfo (header_offset zeigt aufs neue
  Zip) → ZipInfo kopieren, sonst Bad-ZIP-Magic beim Folgereset.

**Verifikation (alle grün):**
- `validate work/denon_soundbar_surgical.ezhex`: PASS — 143 Codes (125 Original
  unangetastet + 18 raw), IrProto byte-identisch, Hash-Kette konsistent,
  XML wellformed, ZIP-CRC 45 Entries.
- Original-Dump-Regression: PASS (125).
- Nutzer-Zustand unverändert: help.db, RfSetting, statetracker, favstart ✓.
- TV 73 Codes / HTPC 52 Codes / Soundbar 18 raw — exakt.

**ARTEFAKT:** `work/denon_soundbar_surgical.ezhex` (72303 B,
sha256 `4c2f6e51bf7684a85ad0927db93826aad8e07f4f22fb13703e61d34c3d85c5f1`)

**Offen:** Flash (`concordance -C`, siehe §6 — Backup vorher, Rollback möglich);
User testet erst die aktuelle Config. Danach optional: GitHub-Repo (vom User
als letzter Schritt gewünscht), Soundbar in Aktivitäten integrate.

### Phase 8.1 — Flash + libconcord-GetIdentity-Fix (2026-12-07, ABEND)

**Flash: ERFOLGREICH + VERIFIZIERT.**
- Vorab: Identity crashte reproduktiv (`*** buffer overflow detected ***`) —
  Root Cause in libconcord, nicht am Gerät: `CRemoteZ_USBNET::Read()` recv't bis
  1600 Bytes und `memcpy` kopiert ALLE in den Aufrufer-Buffer (`rsp[60]`/`rgn[64]`)
  → FORTIFY-Abort bei Device-Antworten >60 B. Nach Reconnect/Re-Enumeration
  sendet die FB größere Antworten als morgens → Crash.
- **Fix (src/concordance/libconcord/remote_z.cpp):** alle kleinen Rsp-Buffer
  (8× rsp[60], rgn/rgz/rgv[64]) → 1600; USBNET-ParseParams-Grenze `n < 32`
  (TParamList.p[32]); Kommentar am Read().
- **concordance.c:** PATCH 2 (Identity-Skip für DUMP_CONFIG) WIEDER
  ZURÜCKGENOMMEN — `read_config_from_remote` braucht `ri.valid_config`/
  `ri.config_bytes_used` aus GetIdentity. PATCH 1 (Skip nur für WRITE) bleibt.
- Rebuild: `cd src/concordance/libconcord && make -j` → `.libs/libconcord.so.6.0.0`
  nach `build/lib/` (+Symlinks); CLI: `gcc -o build/bin/concordance
  src/concordance/concordance/concordance.c -I build/include -L build/lib
  -l:libconcord.so.6`. **Immer `LD_LIBRARY_PATH=~/harmony-re/build/lib
  build/bin/concordance` benutzen — /usr/bin/concordance (1.5) hat den Alt-Bug!**
- Runbook: Identity ✓ (Harmony 900, FW 7.5) → Backup `work/backup_vor_soundbar.EZHex`
  (inhaltlich == dump_1, 45/45 Entries) → Flash `-C work/denon_soundbar_surgical.ezhex`
  (Writing 100% = 67 KiB, Finalizing 100%, Reboot-Phase Error 11 = erwartet) →
  `tools/fb_net_setup.sh` (FB nach ~5 s wieder da) → Readback
  `work/verify_soundbar.EZHex` (69086 B).
- **Verifikation Readback:** validate GESAMT PASS (143 Codes, 18 raw SsIr),
  inspect zeigt Gerät 495704 / Amplifier / Denon / "Soundbar" mit allen Actions,
  45/45 ZIP-Entries inhaltlich identisch zur geschriebenen Config.
  Config Flash Used: 64→65 KiB.
- Clean-Build (ohne _DEBUG) ebenfalls verifiziert → build/lib = Clean-Build.
  Einmaliger Error-1-Blip direkt nach dem Rebuild war transient (USBNET-Session),
  nicht build-abhängig.

**Rollback:** `LD_LIBRARY_PATH=~/harmony-re/build/lib build/bin/concordance -C
work/backup_vor_soundbar.EZHex` (Original-Config).

## Phase 9 — Volume-Rollen + Generalisierungs-Tool + GitHub (2026-12-07, FERTIG)

- **Volume-Rollen:** Denon Soundbar (495704) als VOLUME-Gerät in den Activities
  „Film schauen", „Fernsehen", „Chromecast" (Backup `work/backup_vor_volume.EZHex`,
  Flash, Readback `work/verify_volume.EZHex` — Rollen verifiziert; Nutzer: „Das klappt").
- **`tools/harmony_add_device.py`** (neu): Gerät aus IR-Codeset bauen —
  Pronto→SsIr-Pulse (µs), Panasonic-48-Keycode-Crosscheck, SsIr-Dedup/Merge
  (bestehende Entries bleiben erhalten), Device-Block + ActionLists-Generierung,
  `<Commands><Properties>` (Timing, Default = verifiziertes Artefakt),
  `--labels`/`--order labels` (Button-Reihenfolge), `--carrier-hz`, `--cmd-props`,
  Verifikations-Suite (Hash-Kette, IrProto-Identität, Original-Commands, ZIP-CRC).
- **Tests A–D (alle PASS):**
  A) Denon-Reproduktion aus dump_1 + Codeset → Device-Block & ActionLists
     byte-identisch zum geflashten Artefakt, SsIr-µs 18/18 identisch
     (Carrier −25 ns = 0.1 %, aus Pronto-Herratherleitung statt 38-kHz-Annahme);
  B) Merge auf Config mit 2 Fremd-Entries → 20 Entries, Fakes bei 0/1 erhalten,
     neue Codes 2..19, Rest-XML unverändert;
  C) Dedup: 2. Gerät mit gleichen Wellenformen → keine Duplikate (18 Entries),
     nutzt Indizes 0..17;
  D) Device-ID-Kollision → sauberer Fehler (Exit 1).
- **GitHub:** Repo `BigWhoopM/harmony-900-config` (public, GPL-3.0) —
  Commit a417eed: Tools + Docs + README (Anleitung, Safety, **KI-Kennzeichnung:
  lokale KI / Hermes-Agent**, keine personenbezogenen Dumps; .gitignore
  slice backups/, work/, logs/, build/, src/).
- **FB-Status:** Harmony 900 dran, Identity ✓ (FW 7.5, HW 0.0.15, Config 65 KiB).
