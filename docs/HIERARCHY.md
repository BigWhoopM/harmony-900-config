# Harmony-900 Konfigurations-Hierarchie

Stand: 2026-12-07 nach Denon-Flash (Gerät `work/verify_denon.EZHex`, Original-Basis `backups/dump_1.ezhex`).
Quellen: `userconfig/UserConfiguration.xml` (Labels!) + ActionLists.xml + inspect-Tooling.

**Wichtig:** Die menschenlesbaren Aktivitäts-Namen stehen NUR im XML-Feld
`Presentation/Label` — das `inspect`-Tool gab bisher nur interne Typen aus
(VirtualDvd & Co.). Deshalb fehlete "Film schauen" in der ersten Übersicht.

## Geräte (3)

|-ID|Label|Hersteller/Modell|Typ|Buttons|
|-|-|-|-|-|
|92248467|TV|Samsung PS63C7790YS|Television|73 (Misc 38 + HardButtons 35)|
|57319129|HTPC|AAA Generic "SERVEFTP"|MediaCenterPC|58 (Misc 23 + HardButtons 35)|
|90942828|Soundbar|Denon DHT-S216|Soundbar|18 (Misc) — **neu, heute hinzugefügt**|

Die Soundbar ist bewusst noch NICHT in Aktivitäten eingearbeitet
(keine Rollen, nicht in Power-Sequenzen) — nur als zusätzliches Gerät mit
eigenen Tasten, so bestellt.

## Aktivitäten (4) — was steuert was

### "Aus" (PowerOff, Id -1)
- Schaltet AUS: TV + HTPC

### "Film schauen" (VirtualDvd, Id 54487434)
- Power-On beim Betreten: **HTPC + TV**
- Rollen: DEFAULT=HTPC · DISPLAY=TV · VOLUME=TV
- Startseite: Transport (Wiedergabe-Steuerung)
- Verhalten: PlayOnEnter=True, StopOnExit=True, SmartZoom/SmartMenu an
- Icon: filmstrip (Popcorn + Disc — das, was der User im Dashboard sah)

### "Fernsehen" (VirtualTelevisionN, Id 80551818)
- Power-On: **TV**; Power-Off beim Betreten: HTPC
- Rollen: DEFAULT/DISPLAY/VOLUME = alles TV
- Startseite: Numbers (Ziffernblock)
- Verhalten: Kanal-LISTE an, Kanal-Blättern seitenweise, Guide-Button = TunerProgramGuide

### "Chromecast" (VirtualGeneric, Id 80551900)
- Power-On: **TV**; Power-Off beim Betreten: HTPC
- Rolle: PASSTHROUGH = TV
- Startseite: Transport
- **EnterAction: SetValue TV (92248467) → Input = HDMI3** — der Dongel hängt
  am HDMI3-Eingang des TVs
- VolumeUp/Down-Tasten → TV-Lautstärke (Hold)
- Hintergrund (User-bestätigt 2026-12-07): Der Chromecast-Dongel wird per App
  bedient und hat keine FB-Funktionen — die Aktivität schaltet bewusst nur den
  TV-Eingang. Gewolltes Design, KEIN Relikt; nicht entfernen/umbauen.

## Namens-Historie "Film schauen"/"Film gucken"

1. **Original-Dump (10:09):** Aktivität heißt "Film schauen" (Icon filmstrip).
2. **Test-Flash (~12:00):** Umbenennung in "Film gucken" war der Test-Write
   ("Test upload mit geänderten Sachen") — User sah "Film gucken" + Popcorn/Disc
   im Dashboard. Eichhörnchen-Icon (work/squirrel_*.png) schaffte es NICHT ins
   Gerät ("Das Eichhörnchen war aber nicht da").
3. **Denon-Flash (14:4x, auf Original-Basis gebaut):** "Film gucken" überschrieben
   → **"Film schauen" ist wieder aktiv** (aktueller Geräte-Stand).

## Nächste Schritte (optional)

- Soundbar in Aktivitäten einarbeiten: VOLUME-Rolle in "Film schauen" (und/oder
  "Fernsehen") auf Denon DHT-S216 umhängen → dann steuert die FB die Soundbar
  mit Lautstärke/Taste der Aktivität.
