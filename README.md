# Harmony 900/1100: config format, reverse engineering & tools

Offline access to the Logitech Harmony remote configurations (`.EZHex`),
decrypted format documentation, and tools to add custom devices, including
raw-waveform devices (soundbars, AVRs), without the discontinued Logitech
software.

Status: format verified against device dumps. A custom Denon DHT-S216 soundbar
device was built with these tools, flashed to a real Harmony 900, and verified
on-device (December 2026). The 900-to-1100 migration is verified on hardware
too: a migrated Harmony 1100 config (activities, screen pages, number pad,
transport) was flashed to a real 1100 and confirmed on the device
(December 2026). The Harmony app ecosystem is end-of-life; this project keeps
the remotes usable.

## Reconfiguring your Harmony? Use Afterglow

The [Afterglow project](https://harmonic-afterglow.github.io/)
(https://github.com/harmonic-afterglow/afterglow) is a maintained tool for this
job: an app for Windows, macOS and Linux that talks to the remote directly over
USB (no Logitech software, no concordance), and reads, builds and writes
configurations. It supports the Harmony 900; the 1100, 650/665/700, One and 800
are experimental. It saves an automatic backup before every write. It documents
the same `.EZHex` format this repo reverse-engineered (XOR-0x69 checksum,
ZIP/GSPM payloads, header details).

This repo's 900-to-1100 migration (`tools/build_1100_from_900.py`) uses
Afterglow's migration API and its 1100 remote model (Afterglow is GPL-3.0,
the same license as this repo), plus post-processing steps for the 1100
screen pages and the volume rocker. The result is verified on a real 1100:
see [docs/MIGRATION_900_TO_1100.md](docs/MIGRATION_900_TO_1100.md).

This repo stays on as a reverse-engineering lab: independent format verification
(byte-identical round-trips, a hardware-tested custom-device injection as a
second opinion), region-level RE dumps, and the config-dump collection below.
That evidence is useful for projects like Afterglow too. For day-to-day
reconfiguration, use Afterglow.

## AI disclosure

This project was developed with AI assistance: a Hermes agent driving a local
LLM (on-prem, no cloud AI). The AI wrote the analysis code and tools; every
format claim was verified against real device data (dumps, checksums, on-device
test flash). Open, unverified questions are listed in
[docs/OPEN-QUESTIONS.md](docs/OPEN-QUESTIONS.md).

## Safety first

- The tools work offline on `.EZHex` files only; they never talk to the remote.
- Before flashing anything, create a fresh backup of the live config
  (`concordance -c`), then flash with `concordance -C <file.ezhex>`.
- After a config write the remote reboots and requests DHCP; on Linux the host
  network must be re-established (`tools/fb_net_setup.sh` documents and
  automates this).

## Tools

| Tool | Purpose |
|---|---|
| `tools/harmony_tool.py` | `inspect`, `extract-ir`, `encode-ir`, `convert-flipper`, `inject-device`, `validate`, `to-ezhex`: read/write `.EZHex` containers (header template from libconcord, XOR-0x69 checksum, read-back verification) |
| `tools/harmony_add_device.py` | Add a device from an IR codeset (raw SsIr waveforms): Pronto to pulses, Panasonic-48 KeyCode cross-check, SsIr dedup/merge (existing entries preserved), device block + ActionLists generation, full verification suite |
| `tools/usbnet_probe.py` | Read-only USBNET client (frame codec, msn matching) |
| `tools/region_watcher.py` | Flash-region recovery watcher (read-only) |
| `tools/analyze_config.py`, `tools/verify_checksums.py` | Format analysis and checksum verification helpers |
| `tools/build_soundbar.py`, `merge_soundbar.py`, `postpatch_soundbar.py` | The original one-off Denon soundbar build (reference for the surgical-merge approach; superseded by `harmony_add_device.py`) |
| `tools/fb_net_setup.sh` | Re-establish host network after a config flash (DHCP/169.254.x, dnsmasq) |
| `tools/build_1100_from_900.py` | 900-to-1100 migration pipeline (Afterglow migrate + 1100 screen pages + volume rocker retarget): flash-ready 1100 config |
| `tools/fix_900_volume_anynet.py` | Surgical fix for a current 900 dump: volume rocker HardButtons TV -> soundbar (Anynet+ overlay fix) |
| `tools/zprobe.py`, `tools/dump_region.py` | Read-only raw Z-protocol probe and region dumper (1100 RE / firmware research) |

## Add a device (workflow)

1. Get codes, either from the [Afterglow](https://github.com/harmonic-afterglow/afterglow)
   archive (its `logitech_archive.py` exports per-device codesets as JSON, incl.
   Pronto hex + KeyCodes), or from a Flipper `.ir` file
   (`harmony_tool.py convert-flipper`).
2. Optionally define button labels/order: JSON mapping command name to display
   label:
   ```json
   {"PowerToggle": "Ein-/Ausschalten", "VolumeUp": "Lauter", "InputTv": "TV"}
   ```
3. Build:
   ```bash
   python3 tools/harmony_add_device.py \
     --config backup.EZHex \
     --codeset denon_dht-s216.json.gz --codeset-key 1404741dc0e62ef5 \
     --type Amplifier --manufacturer Denon --model DHT-S216 --label Soundbar \
     --labels labels.json --order labels \
     --out soundbar.EZHex
   ```
   The tool verifies before writing: ZIP CRC32, IrProto hash chain, original
   commands preserved, KeyCode framing cross-check (Panasonic-48), XML
   well-formedness, SsIr merge integrity (existing waveform entries are kept,
   identical waveforms deduped).
4. Flash: fresh `concordance -c` backup of the live config, then
   `concordance -C soundbar.EZHex`.

Verified end-to-end: rebuilding the Denon DHT-S216 soundbar device from its
dumped config reproduces the flashed artifact byte-identically (device block,
ActionLists, waveforms; only the carrier-period header differs by 25 ns (0.1 %),
derived from the Pronto header instead of a fixed 38 kHz assumption).

## Format documentation

- [docs/FORMAT_SPEC.md](docs/FORMAT_SPEC.md): `.EZHex` container, checksums
  (ZIP CRC32, CRC-8 poly 0x21, IrProto CRC32, XOR-0x69), IR code formats,
  IrProto.bin
- [docs/BUTTON-LAYOUT.md](docs/BUTTON-LAYOUT.md): button/control-group layout
- [docs/HIERARCHY.md](docs/HIERARCHY.md): config reference chain (button to
  ActionList to command to IR payload)
- [docs/OPEN-QUESTIONS.md](docs/OPEN-QUESTIONS.md): what is still unverified
- [docs/MIGRATION_900_TO_1100.md](docs/MIGRATION_900_TO_1100.md): 900-to-1100
  migration pipeline + pitfalls (screen pages, volume HardButtons, format
  differences, flashing)
- [docs/CUSTOM_FIRMWARE_ASSESSMENT.md](docs/CUSTOM_FIRMWARE_ASSESSMENT.md):
  can the 1100 run own firmware? (verdict: the config level is enough)
- `FINAL_REPORT.md`, `PROGRESS.md`: full reverse-engineering project log

## Send us your config dump

Own a Harmony remote? Your config dump helps the format work for all models.
Creating one is read-only and safe (Linux: `sudo apt install concordance`, then
`concordance -c dump.EZHex`; Windows: installer from the
[jaymzh/concordance releases](https://github.com/jaymzh/concordance/releases)).
Full guide incl. privacy rules: [docs/DUMP_GUIDE.md](docs/DUMP_GUIDE.md).
Open an issue with the dump label and attach your `.EZHex`. We never republish
raw dumps, only derived format findings.

## Other Harmony models?

The format work is verified on the Harmony 900, and the 900-to-1100 migration
is verified on a real Harmony 1100 (see
[docs/MIGRATION_900_TO_1100.md](docs/MIGRATION_900_TO_1100.md)). The 1100
shares the USB PID (`046d:c11f`), the USBNET/IP transport and the libconcord
arch structs with the 900, but has a very different UX (3.5" touchscreen,
only 6 physical buttons + 2 rockers, no physical number keys) and extra
config structures (per-activity screens). Details and the verification
checklist: [docs/HARMONY_1100_NOTES.md](docs/HARMONY_1100_NOTES.md).
Dumps for other models (650/665/700, One, 800) are still welcome:
`concordance -c dump.EZHex`, then open an issue.

## License & provenance

GPL-3.0 (see `LICENSE`). Container header template derived from libconcord
(GPL). Several tools use the Afterglow project (GPL-3.0,
https://github.com/harmonic-afterglow/afterglow), which is license-compatible
with this repo: `build_1100_from_900.py`, `build_soundbar.py`,
`merge_soundbar.py` and `postpatch_soundbar.py` import its API (config
builder, migration, SsIr codecs, packer); `harmony_add_device.py` ports its
SsIr codec but runs standalone (no Afterglow, no network). Device IR codesets
originate from the Afterglow project and Flipper/IRDB. No credentials,
personal configs, or device dumps are included in this repository.