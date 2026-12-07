# Logitech Harmony 900 — Konfigurationsformat-Spezifikation

**Stand:** 2026-12-07 · **Projekt:** `~/harmony-re` · **Quelle:** Eigenständige Analyse
(Geräte-Probing via USBNET, libconcord-Quellcode, Binär-/XML-Analyse der 1,4-MB-Konfiguration)

> Sicherheitskontext: Alle Analysen erfolgten **rein lesend** (Backup-Kopien).
> Keine Schreib-/Flash-/Update-Kommandos an das Gerät gesendet.

---

## 1. Gerät & Architektur

| Eigenschaft | Wert | Quelle |
|---|---|---|
| Modell | Harmony 900 (Architektur „Z", arch **15**) | sysinfo (0x61) |
| Firmware | 2.5 | sysinfo |
| VID:PID | 0x046D : 0xc11f (Logitech) | sysinfo |
| Controller-Typ (intern) | „Harmony 1000-ish" | UserConfiguration.xml `<Controller>` |
| Transport | USB-Netzwerkinterface, **TCP 3074** (Gerät 169.254.1.2) | libconcord `remote_z.cpp` |
| Webserver | HTTP port 80 (`/xmluserrfsetting` etc.) | observation |
| Konfiguration | ZIP-Paket in Flash-**Region 01** (688 128 B) | Region-Dump |
| Konfigurationsformat | `.version` = **v4** (ASCII `0x04 0x00 0x00 0x00`) | ZIP-Eintrag `.version` |

## 2. Transport-Protokoll (USBNET/TCP)

### Frame-Layout (Request)
```
[msn:1][cmd:1][0x80:1][numparams:1] ([lenbyte:1][data:lenbyte])...
```
- `msn`: paketlokaler Sequenzzähler (Client startet bei 0x20, hochzählen pro Paket)
- `0x80` = Request-Typ (Antwort: `0x01`; vgl. `TYPE_TCP_SYN 0x80` in `protocol_z.h`)
- **Lenbyte-Skalierung** (Bits 7–6 = Scale, Bits 5–0 = Basis):
  - `0x00–0x3F` → ×1, `0x40–0x7F` → ×4, `0xC0–0xFF` → ×512
  - Beispiel: `0xC2` = 512·2 = 1024
- Ganzzahlen **big-endian** (`GetWord`/`GetWord32` in libconcord)

### Relevante Kommandos (alle read-only verwendet)
| Cmd | Name | Bedeutung |
|---|---|---|
| 0x61 | SYSTEM_INFO | VID/PID/Arch/FW/Skin/HW |
| 0x67 | GUID | Geräte-GUID |
| 0x62 | IFACE_LIST | Schnittstellen |
| 0x6e | REGION_IDS | Liste der Flash-Regionen |
| 0x6f | REGION_VERSION | Version einer Region |
| 0x47 | READ_REGION | Regionsgröße abfragen |
| 0x48 | READ_REGION_DATA | Region chunkweise lesen |
| 0x49 | READ_REGION_DONE | Lesevorgang abschließen |
| 0x89/0x87 | HOME_ID/NODE_ID | (kosmetisch) |
| 0x14 | TCP_PING | Handshake („HarmonyUSB") |
| 0x1b | Z_RESET | Geräteneustart (**nicht gesendet**) |

### Status-Codes (`protocol_z.h`)
`0x01 OK · 0x02 BUSY · 0x03 BAD_VERSION · 0x04 UNKNOWN_HANDLE · 0x05 UNKNOWN_ACTION ·
0x07 NO_MORE_DATA · 0x0B BAD_REGION · 0x0C INVALID_ARGUMENT/BAD_PACKET · 0x0D DEVICE_NOT_READY`

### Fehlerantworten
Bei abgelehnten Kommandos antwortet das Gerät mit
`[0x0f][0x00 COMMAND_INVALID][status][numparams=1][len=4][BE32 subcode]`
(fester msn 0x0f, **kein** Echo des Request-msn). Beobachtet: `STATUS_UNKNOWN_HANDLE`
mit Subcode `0x00000016` für Regions-Kommandos, während 0x61/HTTP weiter funktioniert
(app-seitiger Teilservice ausgefallen/LOCK — siehe PROGRESS.md).

## 3. Flash-Regionen

| Region | Größe | Inhalt | Status |
|---|---|---|---|
| 00 | – | (vermutlich Bootloader) | READ → `BAD_REGION` |
| **01** | **688 128 B** | **Konfigurations-ZIP** | ✅ gedumpt (`work/regions/region_01.bin`) |
| 02 | 655 360 B (0xA0000) | vermutlich Firmware/Ressourcen | Size ok, Data vom Gerät abgelehnt |
| 03–07 | ? | ? | vom Gerät abgelehnt (UNKNOWN_HANDLE-Zustand) |

Region-Größenantwort (0x47): `[msn][0x47][0x01][numparams=1][0x04][BE32 size]`.

## 4. Konfigurations-ZIP (Region 01)

Standard-ZIP (`PK`), **45 Einträge**, keine Signatur (`META-INF/MANIFEST.MF` = 2 B, leer).
Alle Einträge verifizieren gegen Standard-**CRC32** (`zipfile.testzip()` → OK).

```
.version                       ASCII „0x04 0x00 0x00 0x00\r\n"  (Format v4)
.preinstall / .postinstall     sh-Skripte (CONFIGHOME=/usr/data; preinstall löscht userconfig)
META-INF/MANIFEST.MF           leer
platformconfig/
  XmlUserRfSetting.xml(.backup)  RemoteInfo/Controller (GUID, FW, Label, Status)
  *.crc (1 B)                     CRC-8 über zugehörige Datei (siehe §6.2)
  help.db(.backup)                Lua-Syntax, Bedienstatistik („return {{{2}...")
  batt_lvls.dat                   ADC→Batterielevel-LUT (3216:1 … 4043:8)
  sleepcfg.dat                    „4\n2000" (Sleep-Parameter)
  pmiccfg.dat, tiltcfg.dat        Power-Management / Neigung
  system_*.dat                    Key-Value-Flags (Text: true/false/Zahlen)
  system_statetracker.dat         URL-codierte Nutzungs-Timestamps
userconfig/
  UserConfiguration.xml  (56 492 B)   Geräte/Aktionen/Kommandos/IR-Codes
  ActionLists.xml       (34 666 B)    Button→Kommando-Bindungen + Protokoll-Hash
  IrProto.bin           (134 B)       Protokoll-Timing-DB (siehe §7)
  SsIr.bin              (8 B)         Stub: `01 01 05 00 00 01 00 00`
                                 (erste 6 B = Payload-Start von IrProto.bin)
  image/*.png                     Geräte-Icons (Dateiname = Icon-ID)
```

### 4.1 EZHex-Container (`.EZHex` — das Dump-Format auf dem Gerät)

`concordance -c` schreibt `.EZHex` = **XML-Header + rohes ZIP**, ohne separates
Signatur-Ende — das ZIP beginnt am ersten `PK\x03\x04`:

```xml
<?xml version="1.0"?>
<INFORMATION>
  <USERMESSAGES>…</USERMESSAGES>
  <VERSIONS><VERSION>
    <PROTOCOL>15</PROTOCOL>          <!-- Remote-Architektur/Protokoll -->
    <SKIN>61</SKIN>                  <!-- UI-Skin -->
    <FLASH>0x01:0x49</FLASH>         <!-- Flash-Hersteller:ID -->
    <BOARD>0.0.0</BOARD>             <!-- BoardRevision -->
    <SOFTWARETYPE>0</SOFTWARETYPE>
  </VERSION><!-- … zweiter VERSION-Block identisch … --></VERSIONS>
  <INTENDEDVERSION><!-- dieselben 5 Felder, zweiter Block --></INTENDEDVERSION>
  <COMPLETEPOSTOPTIONS><!-- Cookie/UserId --></COMPLETEPOSTOPTIONS>
  <BINARYDATASIZE>64938</BINARYDATASIZE>   <!-- Länge der ZIP-Daten -->
  <CHECKSUM>224</CHECKSUM>                  <!-- XOR über ZIP, Seed 0x69 (§6.4) -->
</INFORMATION>
```

- Header: **3156 B, CRLF** (`\r\n`) Zeenden. Template 1:1 aus libconcord
  `src/libconcord/xml_headers.h` (`config_header`), escape-aware aus C-String-Literalen
  extrahiert (6 Literale, Line-Splicing + `\r\n`/`\"`-Escapes decodiert).
- 16 Platzhalter in Reihenfolge: 2 × (PROTOCOL, SKIN, FLASH_MFG, FLASH_ID,
  HW_MAJOR, HW_MINOR, SOFTWARETYPE) + BINARYDATASIZE + CHECKSUM.
  Board-Format im Template: `%d.%d.0` (drittes Feld literal 0).
- RI-Werte dieses Remotes: PROTOCOL=15, SKIN=61, FLASH=0x01:0x49, BOARD=0.0.0,
  SOFTWARETYPE=0.
- **Verifikation (2026-12-07):** Template + `dump_1.bin` → **byte-identisch** zu
  `dump_1.ezhex` (3156 + 64938 = 68094 B). `harmony_tool.py to-ezhex` reproduziert
  den Container vollständig aus dem reinen ZIP.
- `harmony_tool.py` liest `.EZHex` überall direkt (Header wird verworfen, ZIP
  extrahiert; Größe + Checksumme werden dabei validiert).

## 5. UserConfiguration.xml — Struktur

```xml
<Root>
  <Properties>
    <Property name="version">1.0</Property>
    <Property name="ProtocolCacheHash">0x1DEF313C</Property>   <!-- = CRC32(IrProto-Payload)! -->
    <Property name="LastUpdated">20211219 160242</Property>
  </Properties>
  <User><Id/><Presentation><FirstName/><LastName/></Presentation></User>
  <Controller><Id>0</Id><Type>Protocol Code</Type>
    <Manufacturer>Logitech</Manufacturer><Model>Harmony 1000-ish</Model>...</Controller>

  <Device>                                    <!-- ×2: Samsung PS63C7790YS + AAA Generic SERVEFTP -->
    <Id>92248467</Id>
    <Type>Television</Type>
    <Manufacturer>Samsung</Manufacturer>
    <Model>PS63C7790YS</Model>
    <Presentation>
      <Label>TV</Label>
      <ControlGroup name="Misc">
        <Button><Label>Ein-/Ausschalten</Label><Position>0</Position>
          <ActionId>92248467_PowerToggle_Hold</ActionId></Button>
        ...
      </ControlGroup>
    </Presentation>
    <States><State><Id>Power</Id><Value>Off</Value><Value>On</Value>
      <Delay>8500</Delay>
      <DiscreteActions><SetAction><Action>…SendCommand PowerOff…</Action>
        <Name>Off</Name></SetAction>...</DiscreteActions>
    </State></States>
    <Commands>                                <!-- NESTED IM DEVICE! eine Gruppe pro Gerät,
                                                 ein Protokoll pro Gruppe (verifiziert) -->
      <Properties>                            <!-- Timing-Parameter der Gruppe -->
        <Property name="PressPreSilence">1000</Property>
        <Property name="PressInterKey">0</Property>
        <Property name="HoldPreSilence">50</Property>
        <Property name="HoldInterKey">100</Property>
      </Properties>
      <Command><Name>PowerToggle</Name>
        <Data><Protocol>0</Protocol>
          <Code>0x0000E80303000100E0E040BF00</Code></Data></Command>
      ...  (125 Commands insgesamt)
    </Commands>
  </Device>

  <Activity>                                  <!-- ×4 -->
    <Id>-1</Id><Type>PowerOff</Type>
    <Presentation><Label>Aus</Label></Presentation>
    <EnterActions><Action><Target>Device</Target>
      <Operation><Name>SetValue</Name>
        <Parameter name="DeviceId">92248467</Parameter>
        <Parameter name="State">Power</Parameter>
        <Parameter name="Value">Off</Parameter></Operation></Action>…</EnterActions>
  </Activity>
</Root>
```

**ActionLists.xml**: 125 `<ActionList name="<DeviceId>_<Command>_<Modifier>">`, je ein
`<Action><Target>Device</Target><Operation><Name>SendCommand</Name>` mit Parametern
`DeviceId`, `Command`, `Modifier` (im Dump ausnahmslos `Hold`; ActionId-Suffix überall
`_Hold`). Am Ende: `<Protocols><Hash>0x1DEF313C</Hash></Protocols>`.

**Referenzkette:** Button (`ActionId`) → ActionList (`SendCommand`) → Command
(`Protocol`+`Code`) → IR-Payload → Gerät expandiert via Protokoll-DB (IrProto.bin/Firmware).

## 6. Checksummen (verifiziert!)

### 6.1 ZIP-CRC32 (standard)
Jeder ZIP-Eintrag trägt einen normalen CRC32. Verifikation: `zipfile.ZipFile.testzip()`.

### 6.2 platformconfig `*.crc` — CRC-8, Poly 0x21
1-Byte-Checksummdaten, z. B. `XmlUserRfSetting.xml.crc = 0xF3`, `help.db.crc = 0x4C`.
**Algorithmus (empirisch, exhaustive Polynom-Suche über beide vorhandenen Paare):**
CRC-8, MSB-first, **Poly = 0x21**, Init = 0x00, kein Reflekt, kein Final-XOR.

```python
def crc8_platform(data: bytes) -> int:
    """CRC-8 MSB-first, poly=0x21, init=0 — verifiziert für XmlUserRfSetting.xml (0xF3)
    und help.db (0x4C). Nur 2 Samples — mit mehr Daten gegenlesen prüfen."""
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x21) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c
```

### 6.3 IrProto.bin — CRC32 über Payload
Struktur: `[CRC32 LE32][Länge LE32][Payload]`. Die CRC32 über `ip[8:]` ergibt exakt
`0x1DEF313C` — dieser Wert steht **identisch** als `ProtocolCacheHash` in
UserConfiguration.xml **und** als `<Protocols><Hash>` in ActionLists.xml.

```python
import zlib, struct
def irproto_hash(ip: bytes) -> int:
    """CRC32 (LE32-Kodierung in ip[0:4]) über den Payload ab ip[8:]."""
    stored = struct.unpack('<I', ip[0:4])[0]
    calc = zlib.crc32(ip[8:]) & 0xFFFFFFFF
    return stored, calc   # verifiziert: beide == 0x1DEF313C
```

**Konsequenz für inject-device:** Ändert man IrProto.bin (neues Protokoll), müssen
CRC32 im IrProto.bin **und** `ProtocolCacheHash`/`<Hash>` in beiden XMLs neu gesetzt werden.

### 6.4 EZHex-`<CHECKSUM>` — XOR über die ZIP-Daten (Seed 0x69)

```python
def ezhex_checksum(data: bytes, seed: int = 0x69) -> int:
    """XOR über ALLE ZIP-Bytes einer .EZHex-Datei (ab dem ersten PK\\x03\\x04 bis EOF),
    NICHT über den XML-Header. Verifiziert: dump_1.ezhex → 224 = <CHECKSUM>."""
    c = seed
    for b in data:
        c ^= b
    return c
```

- **Coverage (empirisch eindeutig):** nur die Bytes nach dem XML-Header.
  `XOR(dump_1.zip, 0x69) = 224` ✓. Alle Header-Varianten (ganzer Header, Header bis
  CHECKSUM-Feld, Header mit CHECKSUM=0, Header+ZIP) ergeben andere Werte —
  damit ausgeschlossen. Seed-Variation (0x00/0x69/0xFF) trifft nur 0x69.
- `<BINARYDATASIZE>` = ZIP-Länge (64938), unabhängig prüfbar.
- Beide Werte berechnet `harmony_tool.py write_ezhex()` aus dem Template →
  Output ist container-korrekt (Read-back-Verifikation in `to-ezhex`/`--ezhex`).
- Negativtest: 1 Byte im ZIP korruptiert → `read_ezhex()` erkennt es
  (`CHECKSUM falsch: stored=224 calc=31`) ✓.

## 7. IrProto.bin — Protokoll-Timing-DB (134 B)

```
[0:4]   CRC32 LE32 = 0x1DEF313C  (über ip[8:], s. §6.3)
[4:8]   Länge LE32 = 126          (= 134 − 8)
[8:134] Payload mit Protokoll-Einträgen
```

Im Payload **verifizierte Werte** (LE16, µs):
- Offset 48: `4500` — Samsung-Header-Mark
- Offset 55/56: `560` — Samsung-Bit-Mark
- Offset 59: `1690` — Samsung-„1"-Space
- Offset 22: `103` (0x67) — Pronto-Carrier-Wort 38 kHz

Zwei Protokoll-Einträge erkennbar (Proto 0 = Samsung, Proto 1 = „AAA Generic");
das **exakte Feldlayout ist nur teilweise entschlüsselt** (open item) — weitere
Rätselwerte: `30 82`/`38 82`-Felder, `1e a3`, `94 91`.

**Bedeutung:** Die IR-Codes in der Config sind **keine Roh-Pulsfolgen**, sondern
`Protokoll + kompakte Nutzdaten`; das Gerät expandiert sie via dieser Timing-DB
(bzw. der Firmware-Protokoll-Datenbank). Für neue Geräte/IR-Codes mit *bestehendem*
Protokoll ist IrProto.bin unverändert zu übernehmen.

## 8. IR-Code-Format (das Kernstück)

`<Code>0x…</Code>` = Hex-Bytes. Aufbau (konstant pro Protokoll, verifiziert über
alle 73 bzw. 52 Codes der beiden Geräte):

```
[0]      Protokoll-Nr (0 = Samsung, 1 = „AAA Generic" NEC-artig)
[1]      0x00
[2:4]    PressPreSilence, LE16  (= <Commands><Properties> der Gruppe: 1000 bzw. 500)
[4]      0x03  (beide Protokolle)
[5:7]    protokoll-spezifisch (Proto0: 00 01 · Proto1: 01 00) — Semantik open
[7]      0x00
[8:…]    Payload (gerätesspezifisch, s. unten)
[…:Ende] Trailer (protokoll-spezifisch, Konstante je Protokoll)
```

### Protokoll 0 — Samsung32 (73 Codes, Länge 13 B) — Zuordnung VERIFIZIERT
```
Präfix (7 B, konstant): 00 00 E8 03 03 00 01
[7]                    00
Payload (4 B):         E0 E0 | cmd_tx | ~cmd_tx   ← On-Air-Bytes (Sendeordnung!)
Trailer (1 B):         00
```
**Kanonisches Samsung32** (home-assistant-libs/infrared-protocols `Samsung32Command`,
Flipper/LIRC-kompatibel): `data = addr | addr<<8 | cmd<<16 | ~cmd<<24` — bei addr≤0xFF
wird das Adressbyte DOPPELT gesendet (Standard), bei addr>0xFF = 16-Bit-Adresse
(low/high). Sendeordnung LSB-first (erster Sende-Bit = Bit 0).
**Harmony-Payload = On-Air-Bytes = `bitrev8()` jedes data-Bytes in LSB-first-Ordnung:**

```python
def bitrev8(b): return int(format(b, '08b')[::-1], 2)

def samsung32_payload(addr, cmd):        # → 4-B-Payload für Harmony proto 0
    if addr <= 0xFF:
        a_lo = a_hi = addr & 0xFF        # Standard: Adresse doppelt
    else:
        a_lo, a_hi = addr & 0xFF, (addr >> 8) & 0xFF
    data = a_lo | (a_hi << 8) | ((cmd & 0xFF) << 16) | ((~cmd & 0xFF) << 24)
    return bytes(bitrev8((data >> (8 * k)) & 0xFF) for k in range(4))
```

Beispiel Power (addr=0x07, cmd=0x02): data=0xFD020707 → Payload `E0E040BF`
= PowerToggle im Dump ✓. Rückkonvertierung via `bitrev8` pro Byte → `samsung32_from_payload`.

Beispiele (kanon. cmd → Payload, verifiziert): `02`→`E0E040BF` (Power),
`04`→`E0E020DF` (1), `07`→`E0E0E01F` (Vol+), `0F`→`E0E0F00F` (Mute),
`60`→`E0E006F9` (Up) … Alle 73 Codes inv-konsistent und auf die kanonische
Tabelle mappbar (POWER=02, VOL_UP=07, VOL_DOWN=0B, MUTE=0F, NAV_UP=60, OK=68,
SETTINGS=1A, EXIT=2D, HOME=79, NUM_0..9=11,04,05,06,08,09,0A,0C,0D,0E, …).

**End-to-End-Test (Flipper-IRDB, `convert-flipper`):** `TVs/Samsung/Samsung.ir`
→ 27/27 Buttons byte-identisch mit existierenden Dump-Kommandos;
`Samsung_BN59-01179A.ir` → 43/51 (Rest: Funktionen nicht im Dump).

### Protokoll 1 — „AAA Generic SERVEFTP" (52 Codes, Länge 14 B)
```
Präfix (7 B, konstant): 01 00 F4 01 03 01 00
[7]                    00
Payload (3 B):         FF | cmd | ~cmd        ← NEC-artig: 8-Bit-Adresse + Kommando + Inverse
Trailer (3 B):         01 01 00
```
Beispiele: `0` → `FFD02F` (0xD0^0xFF=0x2F ✓), `*` → `FF906F`, `PowerToggle` → `FF08F7`.

### Expandierbarkeit
- **Neues Gerät mit bekanntem Protokoll:** Präfix+Trailer der Codes des Protokolls
  übernehmen, Payload setzen (Samsung: `samsung32_payload(addr, cmd)`; Generic:
  `[addr][cmd][~cmd]`). → `harmony_tool.py encode-ir` / `convert-flipper`.
- **Flipper-.ir-Konvertierung:** `convert-flipper <file.ir> [--button N] [--dump D]`
  liest `type: parsed` (Samsung32/NEC) und `type: raw` (µs-Paare) und erzeugt
  Harmony-Codes inkl. Abgleich gegen existierende Dump-Kommandos.
- **Neues Protokoll:** Präfix/Trailer-Semantik von Bytes [4:7] nicht geklärt
  (nur 2 Samples); zusätzlich IrProto.bin-Eintrag nötig. → nicht unterstützt.

## 9. Offene Punkte (ehrlich)

1. IrProto.bin: exaktes Feldlayout der Timing-Einträge (nur Teilwerte verifiziert).
2. IR-Code Bytes [4:7] + Trailer-Semantik (nur 2 Protokoll-Samples verfügbar).
   Proto-1 („AAA Generic") ist strukturell NEC-artig, das On-Air-Format aber am
   Gerät nicht verifiziert (Adresse 0xFF untypisch für NEC).
3. CRC-8-Poly 0x21: nur 2 Dateien zur Verifikation.
4. Flash-Regionen: 00 (16 KB), 01 (3,36 MB — enthält das Config-ZIP) und 02 (680 KB)
   sind gedumpt und gesichert (chmod 444). 03/04/12/14/16 sowie 0c/0e/10 (laut
   app-interner Regionstabelle) nicht: Das Gerät antwortet seit 2026-12-07 ~11:24
   nicht mehr auf Regions-Kommandos (0x47/0x6f-Timeouts, Reconnect-Loops).
   Watcher wurde gestoppt (mein Hintergrund-Job). Nachlauf bei wachem Gerät:
   `python3 tools/region_watcher.py` (rein read-only, keine Schreibkommandos).
5. Geräte-Seitige Annahme eines modifizierten ZIPs: **nicht getestet** (würde Flash
   erfordern — explizit außerhalb des Auftrags). File-Level-Validierung (ZIP-CRC32,
   IrProto-Hash-Kette, XML-Wellformedness, Code-Struktur) besteht aber.
6. `inject-device` erzeugt Geräte ohne `<States>` (kein Power-On/Off über
   Activities); für Aktivitäts-Integration wären States/DiscreteActions zu ergänzen.

## 10. Werkzeuge (dieses Projekt)

- `tools/usbnet_probe.py` — read-only USBNET-Client (Frame-Codec, msn-Matching)
- `tools/analyze_config.py` — XML/Code/Payload-Analyse → `work/analysis_findings.json`
- `tools/verify_checksums.py` — Checksummen-Verifikation → `work/checksum_findings.json`
- `tools/harmony_tool.py` — CLI: `inspect` / `extract-ir` / `encode-ir` / `convert-flipper`
  / `inject-device [--ezhex]` / `validate` / `to-ezhex` — liest und schreibt
  .EZHex-Container (Header-Template aus libconcord `xml_headers.h`, XOR-0x69-Checksumme)
- `tools/harmony_add_device.py` — Gerät aus IR-Codeset bauen (raw SsIr-Wellenformen):
  Pronto→Pulse, Keycode-Crosscheck, SsIr-Dedup/Merge, Device-Block + ActionLists,
  Verifikations-Suite → README „Add a device"
- `tools/region_watcher.py` — Erholungs-Watcher + Auto-Dump der Regionen
- `tools/fb_net_setup.sh` — Netzwerk nach Config-Flash wiederherstellen (DHCP/169.254)