# Migrating a Harmony 900 config to the Harmony 1100

Status: 2026-12-08. Verified on hardware: numbers and transport confirmed on
the 1100 device; both devices flashed and readback byte-identical.

## Overview

The 900 and the 1100 share the Z-protocol and the config format family, but
they are not the same model: the 1100 has a fixed touch-screen model (pages
like Numbers, Transport, Misc), a different ZIP layout and different
ActionLists handling. A straight byte copy does not work. The working path
is the Afterglow migration plus post-processing steps, wrapped in
`tools/build_1100_from_900.py`.

## Pipeline (tools/build_1100_from_900.py)

1. Property rename: 900 project property names to the 1100 vocabulary.
2. Afterglow `migrate()`: 900 project to the 1100 remote model.
3. Screen-model tab flags + ActivityStartPage on every imported activity.
4. Clear `properties_complete` (see pitfall 1).
5. Volume rocker retarget to the soundbar (see pitfall 2).
6. Header identity: `settings.board = 0.5.0` (the original readback value;
   the device hardware reports 0.5.14).

Then flash with concordance (see below) and verify with a readback.

## Pitfalls (all verified)

### 1. properties_complete hides the number pad

The Afterglow importer sets `properties_complete=True` on imported
activities. The builder's `place_defaults()` then returns `{}` and the 1100
gets no Numbers/Transport page ControlGroups. Symptom: the on-screen number
pad is grey and the digits send nothing. Fix: clear the flag before
building (pipeline step 4).

### 2. Volume HardButtons win over the VOLUME role (Anynet+)

The physical volume rocker is driven by the activity's HardButtons, and the
firmware lets them win over the activity's VOLUME role. If the HardButtons
point at the TV, rocker volume goes through the TV; on a Samsung TV with a
soundbar over CEC/ARC that raises the Anynet+ overlay on top of the soundbar
OSD. The original soundbar remote talks IR directly to the soundbar, so no
overlay appears. Fix: retarget the volume HardButtons to the soundbar
(pipeline step 5).

On the 900 the same constellation exists after setting only the VOLUME
role. Use `tools/fix_900_volume_anynet.py` for a surgical fix of a current
900 dump: it rewrites the activity HardButton ActionIds only; the TV
device-block HardButtons stay on the TV (that is device-mode volume,
original behavior).

Note: the 900 resolves ActionIds via a separate
`userconfig/ActionLists.xml`. The soundbar volume entries
(`495704_VolumeUp/VolumeDown/Mute_Hold`) must already exist there, otherwise
that file and `SsIr.bin` need changes too.

### 3. Format differences, 900 vs 1100

- 900: 45 ZIP entries, ActionLists in a separate
  `userconfig/ActionLists.xml`.
- 1100: 24 ZIP entries, actions inline in `UserConfiguration.xml`.
- `tools/harmony_tool.py validate` assumes the 900 layout (it expects
  `userconfig/ActionLists.xml`) and reports a false FAIL on a 1100 readback.
  Verify 1100 configs by readback comparison instead.

### 4. concordance: use the patched build

The system `/usr/bin/concordance` (1.5) crashes with a buffer overflow on
identity. Use the locally built, patched binary:

    LD_LIBRARY_PATH=~/harmony-re/build/lib build/bin/concordance ...

### 5. Error 11 after a config write is normal

concordance reports "Failed with error 11" after the write: the connection
dies while the device reboots. The device is back after about 5 to 25 s.
Run the network setup again, then pull a readback and compare.

### 6. Never connect both remotes at once

The 900 and the 1100 both use 169.254.1.2 (static link-local). Two devices
on the bus at the same time means an IP conflict. One at a time.

## Flashing + verification (worked example)

    # network setup (USB shows up as 046d:c11f)
    bash tools/fb_net_setup.sh 120
    export LD_LIBRARY_PATH=~/harmony-re/build/lib

    # backup first
    build/bin/concordance -c work/backup_before_flash.EZHex

    # flash (error 11 = reboot, normal)
    build/bin/concordance -C work/harmony1100_v7.ezhex

    # wait, network again, readback
    bash tools/fb_net_setup.sh 120
    build/bin/concordance -c work/verify_after_flash.EZHex

Verify: every written ZIP entry byte-identical in the readback. Extra
entries in the readback (firmware-managed device state files such as
`system_remoteassistant.dat`, `system_volume.dat`, help.db, statetracker)
are harmless. Rollback: flash the backup file the same way.

## Related tools

- `tools/build_1100_from_900.py`: the migration pipeline (1100 target).
- `tools/fix_900_volume_anynet.py`: surgical volume fix for a 900 dump.
- `tools/fb_net_setup.sh`: USB network setup for the remote.
- `tools/harmony_add_device.py`, `tools/build_soundbar.py`,
  `tools/merge_soundbar.py`: device and soundbar tooling referenced by the
  pipeline.
- `docs/HARMONY_1100_NOTES.md`: 1100 differences research.
- `docs/CUSTOM_FIRMWARE_ASSESSMENT.md`: why config level is enough (and
  what own firmware would take).
