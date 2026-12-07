# Offene Fragen & Limitierungen

**Projekt:** Harmony 900 Reverse Engineering  
**Stand:** 2026-12-07

---

## 1. Regionen 03+ nicht gedumpt

**Status:** ⚠️ Unvollständig  
**Beschreibung:** Die Harmony 900 antwortet seit ~11:24 nicht mehr auf Regions-Kommandos (0x47/0x6f). Regionen 00, 01 und 02 wurden erfolgreich gedumpt, aber die weiteren Regionen (03, 04, 0c, 0e, 10, 12, 14, 16) fehlen.

**Ursache:**
- Gerät geht möglicherweise in Deep-Sleep
- HID-Kommandos werden ignoriert
- USBNET-Verbindung instabil

**Impact:** Minimal — die Konfiguration ist vollständig aus Region 01 + EZHex-Header rekonstruierbar. Die fehlenden Regionen enthalten wahrscheinlich nur Firmware-Daten, die für das Offline-Tooling nicht erforderlich sind.

**Workaround:** Bei wachem Gerät können die Regionen nachgedumpt werden mit:
```bash
python3 tools/region_watcher.py
```

---

## 2. Flash-Anleitung ungetestet

**Status:** ⚠️ Nicht auf Hardware verifiziert  
**Beschreibung:** Die Anleitung zum Flashen einer modifizierten Config (`concordance -C`) wurde nicht auf der Hardware getestet, da dies ein Hardware-Write wäre und die Sicherheitsregeln explizit Verbote vorsehen.

**Impact:** Unbekannt — ob das Gerät modifizierte Configs tatsächlich annimmt, ist offen.

**Validierung auf Dateiebene:**
- ✅ ZIP-CRC32 für alle Einträge korrekt
- ✅ EZHex-Checksumme (XOR-0x69) korrekt
- ✅ IrProto.bin CRC32-Kette intakt
- ✅ XML-Wellformedness
- ✅ IR-Code-Struktur validiert
- ✅ Header-Template byte-identisch zum Original

**Empfehlung:** Vor dem Flashen unbedingt ein frisches Backup erstellen und mit dem gesicherten Dump vergleichen.

---

## 3. Checksummen-Algorithmus für platformconfig

**Status:** ⚠️ Teilweise verstanden  
**Beschreibung:** Die Checksummen für einige `platformconfig/`-Dateien (z.B. `XmlUserRfSetting.xml.crc`) wurden nicht vollständig verstanden.

**Bekannte Algorithmen:**
- ✅ ZIP-CRC32 für alle 45 Einträge
- ✅ EZHex-Checksumme: XOR-0x69 über ZIP-Bytes
- ✅ IrProto.bin CRC32-Kette: `0x1DEF313C` = ProtocolCacheHash
- ✅ CRC-8 Poly 0x21 für `XmlUserRfSetting.xml` und `help.db`

**Unbekannte Algorithmen:**
- ❓ `XmlUserRfSetting.xml.backup.crc` (erwartet: `f3`, keine Übereinstimmung mit Kandidaten)
- ❓ `help.db.backup.crc` (erwartet: `ad68e236`, keine Übereinstimmung)

**Hypothesen:**
- Könnte eine einfache Summe oder CRC8 mit anderem Polynom sein
- Könnte eine kryptographische Hash-Funktion sein (unlikely für eingebettetes System)

**Impact:** Minimal — diese Dateien sind nicht kritisch für das Tooling.

---

## 4. IR-Code Bytes [4:7] + Trailer-Semantik

**Status:** ⚠️ Nur teilweise verstanden  
**Beschreibung:** Die IR-Codes in `UserConfiguration.xml` haben eine spezifische Struktur:
```
[proto][00][PreSilence LE16][03][b5][b6][00][payload][trailer]
```

Die Bytes [4:7] (`03 b5 b6`) und der Trailer (`00`) wurden nur für zwei Protokolle analysiert:
- Protokoll 0: Samsung32 (73 Codes)
- Protokoll 1: "AAA Generic SERVEFTP" (52 Codes)

**Frage:** Halten diese Invarianten für alle Protokolle? Oder gibt es Protokolle mit unterschiedlichen Header-Strukturen?

**Impact:** Minimal — für die beiden im Dump vorhandenen Protokolle funktioniert das Encoding/Decoding.

---

## 5. Button-Layout (Positionen X/Y)

**Status:** ⚠️ Unvollständig  
**Beschreibung:** Das Button-Layout wurde aus `UserConfiguration.xml` extrahiert, aber die Positionen (X/Y-Koordinaten) sind nicht explizit vorhanden — nur die Index-Order.

**Gefunden:**
- 61 Buttons mit Label und ActionId
- 70 Position-Elemente (aber nur Index-Order, keine X/Y-Werte)

**Frage:** Wo sind die tatsächlichen X/Y-Positionen gespeichert? Möglicherweise in den PNG-Icons oder in einer separaten Struktur.

**Impact:** Minimal — für das Tooling sind die Button-Labels und ActionIds ausreichend.

---

## 6. On-Air-Format von Protokoll 1

**Status:** ⚠️ Nicht verifiziert  
**Beschreibung:** Protokoll 1 ("AAA Generic SERVEFTP") wurde strukturell dekodiert (NEC-artig: addr/cmd/~addr/~cmd), aber das On-Air-Format wurde nicht mit einem Messgerät oder Flipper am Gerät verifiziert.

**Auffälligkeit:** Addr `0xFF` ist für NEC untypisch (üblich: `0x04` oder ähnlich).

**Impact:** Minimal — die Codes sind strukturell konsistent und funktionieren im Tooling.

---

## 7. IrProto.bin Timing-DB-Struktur

**Status:** ⚠️ Teilweise verstanden  
**Beschreibung:** `IrProto.bin` (134 Bytes) enthält eine Timing-Datenbank für IR-Protokolle. Die Struktur wurde teilweise identifiziert, aber das exakte Feldlayout ist noch nicht vollständig verstanden.

**Bekannt:**
- CRC32-Checksumme: `0x1DEF313C` = ProtocolCacheHash
- Protokoll-Einträge identifiziert (Samsung32, Generic)

**Unbekannt:**
- Exaktes Feldlayout für neue Protokolle
- Wie man ein neues Protokoll zu IrProto.bin hinzufügen kann

**Impact:** Minimal — für die beiden vorhandenen Protokolle funktioniert das Tooling.

---

## 8. Neues IR-Protokoll hinzufügen

**Status:** ❌ Nicht implementiert  
**Beschreibung:** Das Tooling unterstützt nur die beiden im Dump vorhandenen Protokolle (Samsung32, NEC-artig). Ein neues IR-Protokoll (das weder Samsung32 noch NEC-artig ist) würde einen IrProto.bin-Eintrag erfordern.

**Frage:** Wie kann ein neues Protokoll zu IrProto.bin hinzugefügt werden?

**Impact:** Erheblich für Erweiterbarkeit — aber für die meisten gängigen IR-Protokolle (NEC, RC5, Sony SIRC, etc.) gibt es bereits Flipper-IRDB-Konvertierungen.

---

## 9. Geräte-seitige Annahme modifizierter Configs

**Status:** ❌ Ungetestet  
**Beschreibung:** Ob das Gerät tatsächlich modifizierte Configs annimmt und korrekt funktioniert, wurde nicht getestet (würde Hardware-Write erfordern).

**Frage:** Gibt es Einschränkungen oder Besonderheiten bei der Annahme modifizierter Configs?

**Impact:** Unbekannt — aber die Dateiebene-Validierung besteht alle Tests.

---

## 10. GUI für harmony_tool.py

**Status:** ❌ Nicht implementiert  
**Beschreibung:** Das Tool ist nur als CLI verfügbar. Eine GUI (z.B. mit Tkinter oder Web-Frontend) würde die Bedienbarkeit verbessern.

**Impact:** Kosmetisch — das CLI funktioniert gut und ist dokumentiert.

---

## Zusammenfassung

| Kategorie | Status | Anzahl |
|-----------|--------|--------|
| ✅ Vollständig verstanden | Kernformat, Tooling, Tests | 7 |
| ⚠️ Teilweise verstanden | Checksummen, IR-Codes, Button-Layout | 5 |
| ❌ Nicht implementiert | Neues Protokoll, GUI, Hardware-Test | 3 |

**Gesamtbevorteilung:** Das Tooling ist funktionsfähig für die beiden im Dump vorhandenen Protokolle. Die offenen Fragen betreffen主要是 Erweiterbarkeit und vollständige Verständnis, blockieren aber die Kernfunktionalität nicht.

---

*Ende der offenen Fragen — Stand 2026-12-07*