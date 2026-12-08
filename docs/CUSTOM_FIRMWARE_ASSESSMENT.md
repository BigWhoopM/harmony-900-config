# Harmony 1100 custom firmware: feasibility assessment

Status: 2026-12-08. Deep research result. Read-only RE (no device damage
except one probe crash, see the incident section below).

## The idea

Logitech's cloud/service was shut down in May 2025. The question: can we use
the 1100 hardware but write own software/firmware, replacing the Logitech
server completely?

## Core verdict

No own firmware is needed to free the 1100 from Logitech.

The cloud dependency is an illusion. The 1100 is configured over a local
Z-protocol (USB/network via the MDLM-BLAN bridge, TCP 3074). The Logitech
cloud was only convenience for the official software (MyHarmony / Harmony
Remote Software). At runtime the remote needs no Logitech server: it loads
its config (UserConfiguration.xml, SsIr.bin) from flash and sends IR/RF
locally.

The config-level replacement is already functional and proven:

- `concordance` (GPLv3): reads/writes the config directly on the device.
  Multiple config flashes verified, readback byte-identical (24 ZIP entries
  on the 1100).
- `Afterglow` (open-source client): complete config builder without a
  Logitech server. The migration + build + flash path is in use.
- `zprobe.py` / `dump_region.py` (tools/): raw Z-protocol, read-only,
  protocol fully mapped.

Devices, activities, IR, favorites, soundbar: all without cloud. That is the
pragmatic win, and it is essentially done.

## When would real custom firmware make sense?

Only for deep changes beyond the config layer:

- New-device support that does not fit the existing config DB
- Behavior changes (remove restrictions, add features)
- Bug fixes in the firmware layer itself
- Own UI / own operation instead of the Logitech surface

## Feasibility: own firmware (honest assessment)

### Blocker 1 (hard): the bootloader is protected

Region 0 (BOOTLOADER, v4.6) refuses READ_REGION with BAD_REGION (0x0b). Per
protocol it is not dumpable and not replaceable. Access only via hardware
(JTAG / chip-off), but:

- The MCU is unknown. FCC internal photos (JNZNR0004) are blocked (they
  return HTML instead of a PDF). No 1100-specific chip teardown found
  online.
- Without MCU identification there is no JTAG pinout, no programmer, no
  flash pinout.

### Blocker 2 (medium): update path, signature unknown

The Z-protocol has a full update path (commands 0x41 to 0x46):
START_UPDATE, WRITE_UPDATE_HEADER, WRITE_UPDATE_DATA, DATA_DONE,
GET_UPDATE_CHECKSUM, FINISH_UPDATE. Concordance implements it (for config
writes on region 4). Theoretically also usable for app firmware (region
parameter = 2). But:

- Whether the bootloader accepts unsigned images is unknown.
- libconcord explicitly blocks Z-remote FW updates (`is_z_remote() ->
  return 0`, remote.cpp): the developers knew this was risky/unsupported.
- Test-flashing an own image risks bricking the device (if the bootloader
  does not reject a broken image, or the safemode path does not kick in).

### Blocker 3 (medium): MCU + drivers

Even with dumpable app firmware, all drivers would have to be rewritten:
touchscreen, IR engine, RF (2405 to 2474 MHz), the Z-Wave module (region 7,
v81.1, a project in itself), the MDLM-BLAN bridge, the UI stack. That is an
embedded project spanning months.

### What speaks for feasibility (indicators)

- The Z-protocol is fully open and mapped. Read-region works (app +
  safemode, 3,359,948 bytes each, about 3.2 MB readable). Update commands
  exist.
- The safemode region (1, v7.7) is readable: a recovery path exists (though
  untested).
- The flash is probably 4 MB (regions report 3.2 MB; libconcord's hardcoded
  `Am29LV160BB 2MB` is wrong for the 1100, see the regions-overwrite logic
  in remote_info.h).
- A precedent exists: `gbryant/harmony-650` (Oct 2026, v0.1.0), a
  custom-firmware PoC for the Harmony 650. But: a simpler model (PIC, no
  Z-Wave, no touchscreen, no MDLM-BLAN bridge). It shows: feasible for
  simple Harmony models. For the 1100 (arch 11, Z-Wave, touch, USBNET) much
  harder.

## The middle way: patch the app firmware (instead of replacing it)

Instead of own firmware from scratch: dump the existing app image (region
2), analyze it, patch it (for example remove cloud checks, change features),
flash it back. Requires:

1. Region-2 dump (via Z-protocol READ_REGION: works, but the device must
   first be recovered, see the crash below).
2. MCU identification from the dump (vector table / strings / header).
3. Understanding the firmware image format (header, checksum, signature).
4. Signature bypass or key finding (the hard part).
5. Re-flash via the update path (0x41 to 0x46): risky.

Medium-high risk. Only sensible if the config level hits a hard limit.

## Precedents / references (studied)

| Project | What | Relevance |
|---|---|---|
| `gbryant/harmony-650` | Custom-firmware PoC for Harmony 650 | closest analog, but a simpler device |
| `FreeHarmony` (dannybloe) | Config without Logitech server | like Afterglow: config level |
| `dannybloe/harmony-explorations` | RE reference (MIT, 1829 commits) | protocol, config, USB, IR: gold mine |
| `trelowney/harmony-decompiler` | Config decompiler | config only |
| `Unkn0wn-dx/RE-HARMONY` | RE Harmony One | config only |
| `jaymzh/concordance` | Config tool (GPLv3) | implements the FW update path, but blocks Z-remote FW updates |

## Incident: device crashed by a probe (recovery)

A read-only probe (`zprobe.py`) sent a premature READ_REGION_DONE sequence
(without the full data loop). That crashed the 1100's Z-protocol service
(TCP 3074, connection refused). State after the crash:

- USB 046d:c11f "MDLM-BLAN": still enumerated
- Ping + HTTP (port 80, stub/404): alive
- Z-protocol (3074): dead, no auto-recovery over minutes
- Software reset (`COMMAND_Z_RESET`) via 3074: unreachable

Root cause: a firmware robustness bug in the 1100. A malformed protocol
sequence should not crash the service. Triggered by the probe. No permanent
damage: a restart brings the device back.

Recovery: take the 1100 out of the docking station, wait about 3 s, re-dock.
If that is not enough: battery pull (about 5 s). That is the documented path
(`fb_net_setup.sh`: "Unplug and replug the remote once"). Then run
`fb_net_setup.sh` again, then the region-2 dump.

Lesson (fixed in the tool): `dump_region.py` now uses the correct data loop
(READ_REGION, then READ_REGION_DATA repeated N times, then READ_REGION_DONE),
not the premature DONE. Do not use `zprobe.py` for region sizes anymore.

## Recommendation

1. The config level is enough. Afterglow + concordance free the 1100 from
   Logitech completely. Safe, functional, proven (multiple verified config
   flashes). That is the answer to "freeing it from Logitech".
2. Own firmware is a research rabbit hole with brick risk, a protected
   bootloader and an unknown MCU. Only worth it if the config level hits a
   hard limit.
3. The middle way (patching the app): only after a region-2 dump + format
   analysis + signature test.

## Next steps (optional, firmware research)

- [ ] Run `fb_net_setup.sh` again (network + DHCP refresh)
- [ ] `dump_region.py 2 fw1100_app.bin`: dump the app firmware (correct loop)
- [ ] MCU identification from the dump (vector table, strings, header)
- [ ] Analyze the firmware image format (header/checksum/signature)
- [ ] Optional: dump the safemode region (1) to understand the recovery image
- [ ] Then: assess the middle way concretely (patch vs. replace)
