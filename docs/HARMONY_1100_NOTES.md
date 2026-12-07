# Harmony 1100 — Unterschiede zur 900 (Recherche 2026-12-07)

**Status:** Desk-Recherche (Presse-Reviews, Logitech-Handbuch, libconcord-Quellcode).
Noch KEIN Device-Dump — die 1100 war leer/lädt. Verifikation mit Dump offen (Checkliste unten).

**Update (abends, gleicher Tag) — Afterglow deckt die 1100 schon ab:** Das Projekt
[harmonic-afterglow/afterglow](https://github.com/harmonic-afterglow/afterglow)
(listet die 1100 als *experimental*: Configs lesen/importieren/bauen/schreiben,
Auto-Backup vor jedem Write) hat echte 1100-Arbeit im Repo:
`tests/test_harmony_1100.py`, `test_harmony_1100_variants.py`,
`test_1100_activity_screens.py`; CHANGELOG-Einträge zu 1100 Remote-Assistant-Setting,
1100-Command-Reparaturen und Holds für Repeat-Codes. Ihre Doku
`docs/harmony_pk/ezhex.md` dokumentiert dasselbe Containerformat (XOR-0x69,
ZIP-Payload für 900/1000/1100). → **Morgen zuerst: 1100 mit Afterglow testen und
gegen ihre 1100-Tests/Doku prüfen — Findings beisteuern statt Parallel-RE.**

## Hardware/UX (mehrere Quellen: Engadget, The Gadgeteer, Nikktech, Logitech-Manual)

- **3,5"-QVGA (320×240) resistiver Touchscreen** — der Großteil der Funktion läuft
  über den Bildschirm: Numeric Entry, Transport-Control, Smart Buttons, Activities,
  Favoriten, Geräte-Auswahl.
- **Nur 6 physische Buttons + 2 Rocker (Lauter/Leiser, Sender) + D-Pad/OK** —
  **keine physischen Zifferntasten** (Zifferneingabe = Onscreen-Keypad).
- Power-Taste oben links; Rocker/Navigation rechts (rechtshandorientiert);
  breiter als lang, gummierte Rückseite.
- Bis 15 Geräte; optionaler **RF Wireless Extender** (bis 8 Komponenten außer
  Sichtlinie).
- Nutzer können **Hintergründe/Screensaver (320×240) und eigene Button-Bilder**
  importieren → Config könnte Zusatzdaten (Bilder) enthalten.

## libconcord (quellenverifiziert, src/concordance/libconcord)

- **Gleiche USB-PID wie die 900:** `046d:c11f` — usb.ids: "Harmony 900/1100 Remote".
- **Transport: USBNET (IP über USB, DHCP/169.254.x).** libconcord.cpp:
  erst `FindRemote` (HID), dann Fallback `FindUsbLanRemote` → `CRemoteZ_USBNET`;
  c11f via HID wird explizit abgelehnt ("that REALLY shouldn't even be possible").
  → **Anschließen identisch zur 900:** Kabel → `tools/fb_net_setup.sh` → `concordance -i`.
- **Arch-11-Struct (1100) == Arch-15-Struct (900):** beide nullen-basiert,
  `config_base = REGION_USER_CONFIG`, identischer Cookie-Hack → Container-/
  Flash-Handling in libconcord identisch.
- `SupportedModels.md`: 1100 unter Linux = **"Working"**.
- `remote_info.h`: Modell-Tabelle enthält "Harmony 1100" (MFG_HAR).

## Zu erwartende Config-Unterschiede (Hypothesen — mit Dump prüfen)

1. **Touchscreen-Layout:** 900er-Config hat ControlGroups mit physischen Buttons;
   1100er braucht pro-Activity-Screen-Definitionen (Custom-Buttons, Icon-Zuordnung).
2. **Zusätzliche ZIP-Entries?** Bilder für Hintergründe/Screensavers/Custom-Buttons?
3. **RF/Blaster-System — zwei unterschiedliche Ökosystem (Logitech-Support):**
   - **900 = "Harmony Blaster"** (+ Mini Blasters, bis 5 Blaster; RF durch
     Schranktür → Blaster wandelt RF→IR). Im 900er-Dump vorhanden:
     `platformconfig/XmlUserRfSetting.xml` — hier: 1 Blaster registriert
     (GUID `00:04:20:e0:00:00:06:0d`, FW 3.3, ControllerStatus 1 aktiv;
     Controller2UserDeviceMap leer → Geräte-Zuordnung woanders/Default).
   - **1100 = "RF Wireless Extender"** (älteres, anderes System; laut Logitech
     NICHT kompatibel: 900↔Blaster nur 900, Extender nur 890/895/890Pro/1000/1100).
   - → Bei morgen: 1100er-Dump nach XmlUserRfSetting.xml + Struktur-Vergleich.
   - **Tool-Note:** `harmony_add_device.py` lässt platformconfig byte-identisch
     → Blaster-/RF-Einstellungen bleiben bei Geräte-Injektion unangetastet.
4. **Zifferntasten:** Commands (Device-Codes) existieren unabhängig vom Button —
   die 1100 hat sie nur als Touch-Command, nicht als Hardware-Taste.
5. **Container (.EZHex):** gleicher PID/Transport/Arch-Struct → vermutlich gleiches
   Format; prüfen mit `harmony_tool.py inspect` + `validate` am Dump.

## Morgen: Checkliste

0. **Afterglow zuerst:** 1100 mit der Afterglow-App lesen (experimental; Auto-Backup
   landet im `Dumps`-Ordner) → prüfen, was läuft (Activity Screens, Remote Assistant,
   Button-Mapping). Ihre `tests/test_1100_*` + `docs/harmony_pk/` als Referenz;
   Lücken lokal dokumentieren — **ob/wie wir sie bei Afterglow melden, nur nach
   Rücksprache mit Stefan** (KI-Bezug ist dort u. U. ungern gesehen; keine
   KI-generierten Codes beisteuern; Befunde ggf. als reine, hardware-verifizierte
   Bug-Reports ohne Code).
1. **900 abziehen** (gleiche PID — sonst Verwechslungsgefahr).
2. 1100 anschließen: aus Ladeschale nehmen, **Mini-USB-Seitenport (links)**,
   USB-A↔Mini-USB **Datenkabel**.
3. `lsusb | grep c11f` → `bash tools/fb_net_setup.sh 120` →
   `LD_LIBRARY_PATH=~/harmony-re/build/lib build/bin/concordance -i`
   (erwartet: "Harmony 1100").
4. `concordance -c work/dump_1100.EZHex` — **read-only**.
5. `python3 tools/harmony_tool.py inspect work/dump_1100.EZHex` + `validate`
   → Container-Check (Header, Checksummen, XML-Struktur).
6. ZIP-Namelist + XML-Struktur gegen 900er-Dump vergleichen
   (Activities, Button-Layout, Zusatz-Entries/Bilder?).
7. Bei Kompatibilität: `harmony_add_device.py` am 1100er-Dump — erst `--dry-run`,
   dann Testgerät (z. B. Denon DHT-S216 aus dem Codeset).
8. **Flash nur nach User-Bestätigung**; vorher frisches Backup (`concordance -c`).

## Offene Fragen

- Wie mappt die 1100er-Config die Touch-Buttons pro Activity? (Dump nötig)
- Lagert die 1100 Nutzer-Bilder (Screensavers) in der Config oder separat?
- Identische SsIr/Roh-IR-Mechanik wie die 900? (Dump nötig)
- FW-Version der 1100 vs. 900 (7.5) — Container-Varianten?
