# Harmony-900 Configuration Hierarchy

Status: 2026-12-07 after the Denon flash (device `work/verify_denon.EZHex`, original base `backups/dump_1.ezhex`).
Sources: `userconfig/UserConfiguration.xml` (labels!) + ActionLists.xml + inspect tooling.

Important: The human-readable activity names are only stored in the XML field `Presentation/Label`; the `inspect` tool previously only printed internal types (VirtualDvd & Co.). That is why "Film schauen" (Watch movie) was missing from the first overview.

## Devices (3)

|-ID|Label|Manufacturer/Model|Type|Buttons|
|-|-|-|-|-|
|92248467|TV|Samsung PS63C7790YS|Television|73 (Misc 38 + HardButtons 35)|
|57319129|HTPC|AAA Generic "SERVEFTP"|MediaCenterPC|58 (Misc 23 + HardButtons 35)|
|90942828|Soundbar|Denon DHT-S216|Soundbar|18 (Misc), newly added|

The soundbar is deliberately not yet wired into activities (no roles, not in power sequences), only present as an additional device with its own buttons, ordered as such.

## Activities (4): what controls what

### "Aus" (Off; PowerOff, Id -1)
- Switches OFF: TV + HTPC

### "Film schauen" (Watch movie; VirtualDvd, Id 54487434)
- Power-on when entered: HTPC + TV
- Roles: DEFAULT=HTPC · DISPLAY=TV · VOLUME=TV
- Start page: Transport (playback controls)
- Behavior: PlayOnEnter=True, StopOnExit=True, SmartZoom/SmartMenu on
- Icon: filmstrip (Popcorn + Disc, the one the user saw in the dashboard)

### "Fernsehen" (Television; VirtualTelevisionN, Id 80551818)
- Power-on: TV; power-off when entered: HTPC
- Roles: DEFAULT/DISPLAY/VOLUME = all TV
- Start page: Numbers (digit pad)
- Behavior: channel list on, channel paging page-by-page, Guide button = TunerProgramGuide

### "Chromecast" (VirtualGeneric, Id 80551900)
- Power-on: TV; power-off when entered: HTPC
- Role: PASSTHROUGH = TV
- Start page: Transport
- EnterAction: SetValue TV (92248467) -> Input = HDMI3; the dongle is plugged into the TV's HDMI3 input
- VolumeUp/Down buttons -> TV volume (Hold)
- Background (user-confirmed 2026-12-07): The Chromecast dongle is operated via app and has no remote functions; the activity deliberately only switches the TV input. Intended design, not a relic; do not remove/rebuild.

## Name history "Film schauen"/"Film gucken"

1. Original dump (10:09): activity is named "Film schauen" (icon filmstrip).
2. Test flash (~12:00): renaming to "Film gucken" was the test write ("Test upload mit geänderten Sachen" / "test upload with changed stuff"); the user saw "Film gucken" + Popcorn/Disc in the dashboard. The squirrel icon (work/squirrel_*.png) did not make it into the device ("Das Eichhörnchen war aber nicht da" / "but the squirrel wasn't there").
3. Denon flash (14:4x, built on the original base): "Film gucken" overwritten, "Film schauen" is active again (current device state).

## Next steps (optional)

- Wire the soundbar into activities: reassign the VOLUME role in "Film schauen" (and/or "Fernsehen") to the Denon DHT-S216; then the remote controls the soundbar with the activity's volume/button.
