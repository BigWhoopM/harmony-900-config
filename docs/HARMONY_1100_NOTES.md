# Harmony 1100: Differences to the 900 (Research 2026-12-07)

Status: Desk research (press reviews, Logitech manual, libconcord source code).
No device dump yet: the 1100 was empty/charging. Verification with a dump is open
(checklist below).

Update (evening, same day): Afterglow already supports the 1100. The project
[harmonic-afterglow/afterglow](https://github.com/harmonic-afterglow/afterglow)
lists the 1100 as "experimental" (reading/importing/building/writing configs,
auto-backup before every write) and has real 1100 work in the repo:
`tests/test_harmony_1100.py`, `test_harmony_1100_variants.py`,
`test_1100_activity_screens.py`; CHANGELOG entries about the 1100 Remote-Assistant
setting, 1100 command repairs, and holds for repeat codes. Their documentation
`docs/harmony_pk/ezhex.md` documents the same container format (XOR-0x69,
ZIP payload for 900/1000/1100). Tomorrow first: test the 1100 with Afterglow and
check against their 1100 tests/docs; document gaps locally (reporting only
after consulting, see checklist).

## Hardware/UX (Sources: Engadget, The Gadgeteer, Nikktech, Logitech manual)

- 3.5-inch QVGA (320x240) resistive touchscreen. Most functionality
  runs over the screen: numeric entry, transport controls, smart buttons,
  activities, favorites, device selection.
- Only 6 physical buttons + 2 rockers (volume, channel) + D-pad/OK; no
  physical number keys (number entry = on-screen keypad).
- Power button top left; rockers/navigation right (right-handed oriented);
  wider than tall, rubberized back.
- Up to 15 devices; optional RF Wireless Extender (up to 8 components out of
  line of sight).
- Users can import backgrounds/screensavers (320x240) and their own button images;
  the config might contain extra data (images).

## libconcord (source-verified, src/concordance/libconcord)

- Same USB PID as the 900: `046d:c11f` (usb.ids: "Harmony 900/1100 Remote").
- Transport: USBNET (IP over USB, DHCP/169.254.x). libconcord.cpp: first
  `FindRemote` (HID), then fallback `FindUsbLanRemote` -> `CRemoteZ_USBNET`;
  c11f via HID is explicitly rejected ("that REALLY shouldn't even be
  possible"). Connecting is identical to the 900: cable -> `tools/fb_net_setup.sh`
  -> `concordance -i`.
- Arch-11 struct (1100) == Arch-15 struct (900): both zero-based,
  `config_base = REGION_USER_CONFIG`, identical cookie hack; container/
  flash handling in libconcord is identical.
- `SupportedModels.md`: 1100 on Linux = "Working".
- `remote_info.h`: model table contains "Harmony 1100" (MFG_HAR).

## Expected config differences (hypotheses, verify with dump)

1. Touchscreen layout: the 900 config has ControlGroups with physical buttons;
   the 1100 needs per-activity screen definitions (custom buttons,
   icon assignment).
2. Additional ZIP entries? Images for backgrounds/screensavers/custom buttons?
3. RF/blaster system: two different ecosystems (Logitech support):
   - 900 = "Harmony Blaster" (+ Mini Blasters, up to 5 blasters; RF through
     cabinet door, blaster converts RF->IR). Present in the 900 dump:
     `platformconfig/XmlUserRfSetting.xml`; here 1 blaster registered
     (GUID `00:04:20:e0:00:00:06:0d`, FW 3.3, ControllerStatus 1 active;
     Controller2UserDeviceMap empty, device assignment elsewhere/default).
   - 1100 = "RF Wireless Extender" (older, different system; according to Logitech
     not compatible: 900<->blaster only 900, extender only
     890/895/890Pro/1000/1100).
   - Tomorrow: 1100 dump, check for XmlUserRfSetting.xml + structure comparison.
   - Tool note: `harmony_add_device.py` keeps platformconfig byte-identical;
     blaster/RF settings stay untouched during device injection.
4. Number keys: commands (device codes) exist independent of the button;
   the 1100 has them only as touch commands, not as hardware keys.
5. Container (.EZHex): same PID/transport/arch struct; presumably same
   format. Verify with `harmony_tool.py inspect` + `validate` on the dump.

## Tomorrow: Checklist

0. Afterglow first: read the 1100 with the Afterglow app (experimental;
   auto-backup lands in the `Dumps` folder); check what works (Activity Screens,
   Remote Assistant, Button-Mapping). Use their `tests/test_1100_*` +
   `docs/harmony_pk/` as reference. Document gaps locally; whether/how we report
   them to Afterglow only after consulting Stefan (AI involvement is possibly
   unwelcome there; do not contribute AI-generated code; findings if applicable
   as pure, hardware-verified bug reports without code).
1. Unplug the 900 (same PID, otherwise risk of confusion).
2. Connect the 1100: take it out of the charging dock, mini-USB side port (left),
   USB-A to mini-USB data cable.
3. `lsusb | grep c11f` -> `bash tools/fb_net_setup.sh 120` ->
   `LD_LIBRARY_PATH=~/harmony-re/build/lib build/bin/concordance -i`
   (expected: "Harmony 1100").
4. `concordance -c work/dump_1100.EZHex` (read-only).
5. `python3 tools/harmony_tool.py inspect work/dump_1100.EZHex` + `validate`
   -> container check (header, checksums, XML structure).
6. Compare ZIP namelist + XML structure against the 900 dump (activities,
   button layout, extra entries/images?).
7. If compatible: `harmony_add_device.py` on the 1100 dump, first
   `--dry-run`, then a test device (e.g. Denon DHT-S216 from the codeset).
8. Flash only after user confirmation; fresh backup beforehand (`concordance -c`).

## Open questions

- How does the 1100 config map the touch buttons per activity? (Dump needed)
- Does the 1100 store user images (screensavers) in the config or separately?
- Identical SsIr/raw IR mechanics as the 900? (Dump needed)
- FW version of the 1100 vs. 900 (7.5); container variants?
