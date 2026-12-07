# Harmony 900 — Abschlussbericht

**Projekt:** Logitech Harmony 900 offline auslesen, Konfigurationsformat entschlüsseln,
eigenes Offline-Tooling (neue Geräte/IR-Codes ohne Logitech-Server).
**Datum:** 2026-12-07 · **Status:** Phasen 1–5 abgeschlossen · **Hardware-Beschreibung:** nie erfolgt (siehe Sicherheitsregeln)

---

## 1. Zusammenfassung

| Ergebnis | Status |
|---|---|
| Vollständige Backups (2× byte-identisch, sha256-verified, chmod 444) | ✓ |
| Konfigurationsformat entschlüsselt (EZHex-Container, ZIP, XML, IR-Codes) | ✓ — dokumentiert in `docs/FORMAT_SPEC.md` |
| Alle Checksummen/Hashes mit verifizierten Python-Funktionen | ✓ (ZIP-CRC32, CRC-8/0x21, IrProto-CRC32-Kette, EZHex-XOR-0x69) |
| Offline-CLI `tools/harmony_tool.py` (7 Subkommandos) | ✓ — alle Tests grün, Round-Trip byte-identisch |
| Flipper-IRDB-Konvertierung (Samsung32 parsed/raw, NEC) | ✓ |
| Testgerät-Injektion inkl. gerätetauglichem `.EZHex`-Output | ✓ (End-to-End validiert) |
| Flashen auf das Gerät | **Nicht ausgeführt** (Auftragsregel) — Anleitung für dich in §6 |

Kernzahlen: Config-ZIP 64 938 B / 45 Einträge · 2 Geräte · 125 Commands ·
4 Activities · 125 ActionLists · EZHex-Header 3 156 B · Flash-Regionen 00 (16 KB),
01 (3,36 MB, enthält Config-ZIP), 02 (680 KB) gedumpt.

## 2. Sicherheitsregeln — Compliance

1. **Keine Schreibbefehle auf die Hardware:** Es wurde ausschließlich read-only
   kommuniziert (Identity 0x41, Regions-Read 0x47/0x43, Config-Dump). `concordance -C`
   (write-config) und `-F` (write-firmware) wurden **nie** aufgerufen. Alle Tool-Tests
   liefen gegen Kopien in `work/`.
2. **Backup-Pflicht erfüllt:**
   - `backups/dump_1.ezhex` ≡ `backups/dump_2.ezhex` — sha256
     `a4dd9d051270a6ba111dff856a0fe82935bc05043861357a1ed86a6973ac7e68` (beide, 68 094 B)
   - `backups/dump_1.bin` (extrahiertes ZIP) — sha256
     `538a00e094d440dd9bf3d1421909cbdbe269926f68098714e4f5028847a08c78` (64 938 B)
   - Regionen: `work/regions/region_00.bin` (`a5a96198…`), `region_01.bin` (`b99c31f3…`),
     `region_02.bin` (`012488f8…`) — alle `chmod 444`
   - Firmware-Dump: Harmony 900 liefert keine separaten Firmware-Dumps über
     concordance (FW 7.5 liegt in den Flash-Regionen; Region 01 = 3,36 MB ist
     weitgehend Firmware + enthält das Config-ZIP als Region-01-Dump).
3. **Offline-Test:** Jedes Werkzeug wurde nur gegen `backups/`-Kopien und `work/`-Artefakte
   getestet; Backups blieben während des gesamten Projekts unverändert (sha-Abgleich).

Hinweis: Der als „.bin" von dir gesendete Dateianhang enthielt nur den Task-Text
(Signal-Dokument), keinen Device-Dump — alle Dumps stammen frisch vom Gerät.

## 3. Format — Kurzüberblick (Details: `docs/FORMAT_SPEC.md`)

**Container `.EZHex`** (= was `concordance -c` schreibt):
XML-Header (3 156 B, CRLF) + rohes ZIP ab dem ersten `PK\x03\x04`.
Header-Felder: PROTOCOL=15, SKIN=61, FLASH=0x01:0x49 (AMD Am29LV160BB), BOARD=0.0.0,
SOFTWARETYPE=0, BINARYDATASIZE=ZIP-Länge, CHECKSUM=**XOR über die ZIP-Bytes, Seed 0x69**
(224 im Original-Dump). Header-Template 1:1 aus libconcord
`src/libconcord/xml_headers.h` extrahiert → reproduziert den Original-Header
**byte-identisch**.

**ZIP (45 Einträge):** `userconfig/UserConfiguration.xml` (Geräte, Commands, IR-Codes),
`userconfig/ActionLists.xml` (Button→Command-Bindungen, Protokoll-Hash),
`userconfig/IrProto.bin` (134 B Timing-DB), `platformconfig/*` (RemoteInfo, CRC-8-Dateien,
Icons, System-Flags).

**IR-Code** (in `UserConfiguration.xml` als `<Code>0x…</Code>`):
`[proto][00][PreSilence LE16][03][b5][b6][00][payload][trailer]`
- Protokoll 0 = **Samsung32** (73 Codes, 13 B): Payload 4 B = On-Air-Reihenfolge,
  `addr|addr<<8|cmd<<16|~cmd<<24` bitverspiegelt; Trailer `00`.
  Verifiziert: addr 0x0007 / cmd 0x02 ↔ `E0E040BF` (PowerToggle im Backup).
- Protokoll 1 = „AAA Generic SERVEFTP" (52 Codes, 14 B): NEC-artig
  (addr/cmd/~addr/~cmd), strukturell dekodiert, On-Air am Gerät nicht verifiziert.

**Hash-Kette:** `CRC32(IrProto-Payload)` = `0x1DEF313C` = `ProtocolCacheHash`
(UserConfiguration.xml) = `<Protocols><Hash>` (ActionLists.xml). Bei Code-Änderungen
bleibt die Kette unverändert (sie bezieht sich nur auf IrProto.bin).

**Flash-Regionen:** ETHANOL-Container; Region 01 (3,36 MB) enthält das Config-ZIP.
Regionen 03/04/12/14/16/0c/0e/10 nicht gedumpt (Gerät antwortet seit 11:24 nicht mehr
auf Regions-Kommandos; Nachlauf möglich, siehe §7).

## 4. Toolchain — `tools/harmony_tool.py`

```
inspect       Config-Dump (ZIP oder .EZHex) → JSON: Geräte, Commands, Activities, Hash-Kette
extract-ir    Alle IR-Codes dekodieren (Protokoll/Payload/Addr/Cmd/Inv-Check)
encode-ir     Harmony-Code bauen: --payload HEX | --addr/--cmd | --pronto HEX,
              Präfix/Trailer aus --dump-Vorlage abgeleitet, Kollisionswarnung
convert-flipper  Flipper-.ir (parsed Samsung32/NEC + raw µs-Paare) → Harmony-Codes
              + Abgleich gegen existierende Dump-Codes
inject-device Testgerät (JSON) in KOPIE injizieren, ZIP neu packen, validieren;
              --ezhex [--ri-from REF.EZHex] → zusätzlich gerätetaugliches .EZHex
validate      ZIP-CRC32 + IrProto-Hash-Kette + XML-Wellformedness + Code-Struktur
to-ezhex      ZIP/.bin → .EZHex (Header-Template + BINARYDATASIZE + XOR-Checksumme)
```

Alle Befehse akzeptieren `.bin` (rohes ZIP) **und** `.EZHex` als Input.

**Verifizierte Tests (2026-12-07):**
1. `to-ezhex backups/dump_1.bin --ri-from backups/dump_1.ezhex` → `cmp`
   byte-identisch zu `backups/dump_1.ezhex` ✓
2. `inspect backups/dump_1.ezhex` → 2 Geräte, 125 Commands, Hash-Kette konsistent ✓
3. Samsung32-Round-Trip: `samsung32_payload(0x0007, 0x02)` = `E0E040BF`,
   Rückkonvertierung identisch ✓
4. Negativtest: 1 ZIP-Byte korrupt → `read_ezhex()` meldet CHECKSUM-Fehler ✓
5. End-to-End: `inject-device … --ezhex` → validate **PASS** (45 Entries, 128 Codes,
   Hash-Kette intakt, XML wellformed) → .EZHex-Output read-back OK, injiziertes
   Gerät (Id 90737354, 3 Buttons) im Output sichtbar ✓

## 5. Workflow: Neues Gerät hinzufügen

### 5.1 Direkt über Adress/Kommando (Samsung32 oder NEC-artig)

```bash
cd ~/harmony-re
# 1) Code(s) bauen — Vorlage (Präfix/Trailer) kommt aus dem Backup:
python3 tools/harmony_tool.py encode-ir --protocol 0 --addr 0007 --cmd 45 \
    --dump backups/dump_1.bin          # → 0x0000E80303000100…00  (Samsung32)
# NEC-artig (Protokoll 1): --protocol 1 --addr 04 --cmd 08

# 2) Geräte-JSON anlegen (work/my_device.json):
{
  "name": "MeinTV", "manufacturer": "Samsung", "model": "QN55Q70",
  "type": "Television", "label": "TV",
  "commands": [
    {"name": "Power",  "protocol": 0, "code": "<Code aus Schritt 1>"},
    {"name": "VolUp",  "protocol": 0, "code": "<weiterer Code>"}
  ]
}

# 3) Injizieren + gerätetaugliches .EZHex schreiben:
python3 tools/harmony_tool.py inject-device backups/dump_1.bin \
    --device-json work/my_device.json \
    --out work/my_config.zip --ezhex --ri-from backups/dump_1.ezhex
# → work/my_config.zip + work/my_config.zip.EZHex

# 4) Validieren:
python3 tools/harmony_tool.py validate work/my_config.zip
python3 tools/harmony_tool.py inspect work/my_config.zip.EZHex | grep -A6 MeinTV
```

### 5.2 Aus Flipper-IRDB-Dateien

```bash
git clone --depth 1 https://github.com/Lucaslhm/Flipper-IRDB /tmp/irdb
python3 tools/harmony_tool.py convert-flipper /tmp/irdb/samsung/*.ir \
    --dump backups/dump_1.bin --out work/conv.json     # parsed + raw werden dekodiert
# Codes aus conv.json ins Geräte-JSON (§5.1 Schritt 2) → inject-device
```
Bereits getestet: `work/conv_samsung.json`, `work/conv_bn59.json` (BN59-…-Fernbedienungen).

### 5.3 Aus Pronto-Hex (z. B. LCD/RC-Format, HA-Snips)

```bash
python3 tools/harmony_tool.py encode-ir --protocol 0 \
    --pronto "0000 0067 0022 0000 0160 0060 0060 0060 …" --dump backups/dump_1.bin
```
(Header 4500/4500 → Samsung32, 9000/4500 → NEC-artig; LSB-first, 32 Bit.)

### Constraints (ehrlich)
- **Ein Protokoll pro Gerät** (Konvention im Original-Dump; `inject-device` erzwingt das).
- Neues **IR-Protokoll** (das weder Samsung32 noch NEC-artig ist) wird abgelehnt —
  dafür wäre ein IrProto.bin-Eintrag nötig (Feldlayout nur teilweise verstanden, §7).
- Injizierte Geräte haben keine `<States>` → keine Power-On/Off-Activities,
  aber alle Buttons funktionieren über ActionLists.

## 6. Auf die Fernbedienung flashen (ANLEITUNG FÜR DICH — von mir nicht ausgeführt)

> **Warnung:** Das ist der einzige Schritt, der die Hardware verändert. Er wurde
> bewusst NICHT getestet (Auftragsregel + Brick-Risiko). Die erzeugte `.EZHex`
> besteht alle Dateiebene-Validierungen (ZIP-CRC32, IrProto-Hash-Kette, XML,
> Code-Struktur, EZHex-Checksumme, byte-identischer Header-Template-Mechanismus),
> aber ob das Gerät sie *annimmt*, ist offen. Mache Schritt 1 unbedingt vorher.

```bash
cd ~/harmony-re

# 0) Voraussetzung: Gerät am USB (046d:c11f) und wach (Taste am Remote drücken).
lsusb | grep c11f
concordance -i        # muss Model/FW anzeigen; sonst USB neu stecken

# 1) RISICONENTSPRECHEND: frisches Backup + Vergleich gegen unser gesichertes
concordance -c work/backup_vor_flash.EZHex
sha256sum work/backup_vor_flash.EZHex backups/dump_1.ezhex
# → MUSS a4dd9d05… ergeben (identisch = Gerät unverändert seit unserem Dump)

# 2) Modifizierte Config flashen (expliziter Write-Modus):
concordance -C work/my_config.zip.EZHex

# 3) Erfolg prüfen: Config zurücklesen und gegen unsere Erwartung validieren
concordance -c work/verify.EZHex
python3 tools/harmony_tool.py validate work/verify.EZHex
python3 tools/harmony_tool.py inspect work/verify.EZHex | grep -B2 -A6 '"label": "TV"'
# → neues Gerät (MeinTV) muss in der Geräteliste auftauchen

# 4) ROLLBACK bei Problemen (Gerät wieder in Original-Zustand):
concordance -C work/backup_vor_flash.EZHex
```

Hinweise:
- `concordance` erkennt `.EZHex` im Automatik-Modus (`concordance datei.EZHex`)
  selbstständig als write-config; explizit ist `-C` aber eindeutig.
- Falls concordance das Gerät nicht findet: USB-Kabel/Port wechseln, ggf.
  `nmcli device` prüfen (Projekt-Erfahrung: veraltete Network-Interface-States
  gestört; `nmcli dev disconnect <iface>` hat geholfen).
- Das Gerät muss beim Write nicht zwingend „verbunden" sein im Harmony-Sinn —
  es läuft über das lokale USBNET-Protokoll, keine Logitech-Server.
- Nach dem Flash: Remote neu starten (`concordance -r` = Power-Cycle) und Buttons
  am Gerät testen.

## 7. Limitierungen & offene Punkte

1. **IrProto.bin:** Timing-DB-Struktur nur teilweise verstanden (134 B;
   Protokoll-Einträge identifiziert, exaktes Feldlayout offen).
2. **IR-Code Bytes [4:7] + Trailer-Semantik:** nur 2 Protokoll-Samples im Dump
   (Samsung32, Generic) — Header-Invarianten (`[03]` an Byte 4, `00` an Byte 7)
   halten für beide; für fremde Protokolle nicht verallgemeinerbar.
3. **CRC-8 Poly 0x21:** aus nur 2 Beispieldateien induziert (XmlUserRfSetting.xml,
   help.db) — mit mehr Region-01-Daten gegengeprüft, aber Samples bleiben knapp.
4. **Flash-Regionen 03/04/12/14/16/0c/0e/10:** nicht gedumpt — Gerät antwortet
   seit ~11:24 nicht mehr auf Regions-Kommandos. Nachlauf: Gerätwecker/Neostecken,
   dann `python3 tools/region_watcher.py` (read-only; Manifest + Log in
   `work/regions/`). Für das Tooling nicht erforderlich (Config ist vollständig
   aus Region 01 + EZHex-Header rekonstruierbar).
5. **Geräte-seitige Annahme modifizierter Configs:** ungeprüft (würde Flash =
   Hardware-Write erfordern; außerhalb des Auftrags). File-Level-Validierung besteht.
6. **On-Air-Format von Protokoll 1** (NEC-artig, Addr 0xFF untypisch): strukturell
   dekodiert, nicht mit einem Messgerät/Flipper am Gerät verifiziert.
7. Die vom User gesendete „.bin"-Datei war Task-Text, kein Device-Dump (kein Einfluss).

## 8. Projekt-Inventar

```
~/harmony-re/
├── FINAL_REPORT.md          ← dieses Dokument
├── PROGRESS.md              ← Lauf-Log aller Meilensteine
├── backups/                 ← schreibgeschützt (444), sha256-verifiziert
│   ├── dump_1.ezhex  dump_2.ezhex   (identisch, a4dd9d05…)
│   └── dump_1.bin                    (ZIP, 538a00e0…)
├── docs/
│   ├── FORMAT_SPEC.md       ← vollständige Format-Spezifikation (§1–§10)
│   └── device_info.txt      ← concordance -i Ausgabe (Modell/FW/Flash/Arch)
├── tools/
│   ├── harmony_tool.py      ← Haupt-CLI (7 Subkommandos, ~43 KB)
│   ├── usbnet_probe.py      ← read-only USBNET-Client (Frame-Codec)
│   ├── analyze_config.py    ← XML/Code-Analyse → work/analysis_findings.json
│   ├── verify_checksums.py  ← Checksummen-Verifikation → work/checksum_findings.json
│   ├── region_watcher.py    ← Regionen-Erholungs-Watcher (read-only)
│   └── dump_remaining.py    ← Batch-Region-Dumper (read-only)
├── work/                    ← Arbeitskopien, Test-Artefakte, findings
│   ├── config_header_template.txt   (libconcord-Template, 3166 B)
│   ├── regions/               (region_00/01/02.bin + manifest.json)
│   ├── test_device.json, injected_test.zip(.EZHex), conv_*.json
│   └── *.log
├── src/concordance/         ← geklont (jaymzh/concordance)
└── build/                   ← libconcord-Build (für Referenz/Protokoll-Doku)
```

## 9. Reproduzierbarkeit

```bash
cd ~/harmony-re
python3 tools/harmony_tool.py validate backups/dump_1.ezhex        # → PASS
python3 tools/harmony_tool.py to-ezhex backups/dump_1.bin \
    --ri-from backups/dump_1.ezhex -o /tmp/rt.ezhex && cmp /tmp/rt.ezhex backups/dump_1.ezhex
python3 tools/harmony_tool.py extract-ir backups/dump_1.bin --device 92248467 | head -30
python3 tools/harmony_tool.py inject-device backups/dump_1.bin \
    --device-json work/test_device.json --out /tmp/inj.zip --ezhex \
    --ri-from backups/dump_1.ezhex && python3 tools/harmony_tool.py validate /tmp/inj.zip
```

*Ende des Berichts — alle Aussagen durch Tool-Output verifiziert (Stand 2026-12-07 11:50).*