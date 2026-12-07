# Harmony 900: Final Report

Project: Logitech Harmony 900 read out offline, configuration format decrypted,
own offline tooling (new devices/IR codes without Logitech servers).
Date: 2026-12-07 · Status: phases 1-5 complete · Hardware intervention: never done (see safety rules)

---

## 1. Summary

| Result | Status |
|---|---|
| Complete backups (2× byte-identical, sha256-verified, chmod 444) | ✓ |
| Configuration format decrypted (EZHex container, ZIP, XML, IR codes) | ✓, documented in `docs/FORMAT_SPEC.md` |
| All checksums/hashes with verified Python functions | ✓ (ZIP-CRC32, CRC-8/0x21, IrProto-CRC32 chain, EZHex-XOR-0x69) |
| Offline CLI `tools/harmony_tool.py` (7 subcommands) | ✓, all tests green, round-trip byte-identical |
| Flipper-IRDB conversion (Samsung32 parsed/raw, NEC) | ✓ |
| Test device injection incl. device-ready `.EZHex` output | ✓ (end-to-end validated) |
| Flashing to the device | Not performed (task rule); instructions for you in §6 |

Key figures: config ZIP 64 938 B / 45 entries · 2 devices · 125 commands ·
4 activities · 125 action lists · EZHex header 3 156 B · flash regions 00 (16 KB),
01 (3.36 MB, contains config ZIP), 02 (680 KB) dumped.

## 2. Safety rules: compliance

1. No write commands to the hardware: exclusively read-only
   communication occurred (Identity 0x41, region read 0x47/0x43, config dump). `concordance -C`
   (write-config) and `-F` (write-firmware) were never invoked. All tool tests
   ran against copies in `work/`.
2. Backup obligation fulfilled:
   - `backups/dump_1.ezhex` ≡ `backups/dump_2.ezhex`, sha256
     `a4dd9d051270a6ba111dff856a0fe82935bc05043861357a1ed86a6973ac7e68` (both, 68 094 B)
   - `backups/dump_1.bin` (extracted ZIP), sha256
     `538a00e094d440dd9bf3d1421909cbdbe269926f68098714e4f5028847a08c78` (64 938 B)
   - Regions: `work/regions/region_00.bin` (`a5a96198…`), `region_01.bin` (`b99c31f3…`),
     `region_02.bin` (`012488f8…`), all `chmod 444`
   - Firmware dump: Harmony 900 does not provide separate firmware dumps via
     concordance (FW 7.5 resides in the flash regions; region 01 = 3.36 MB is
     largely firmware + contains the config ZIP as region-01 dump).
3. Offline testing: every tool was tested only against `backups/` copies and `work/` artifacts;
   backups remained unchanged throughout the entire project (sha comparison).

Note: The file attachment sent by you as ".bin" contained only the task text
(Signal document), no device dump; all dumps come fresh from the device.

## 3. Format: overview (details: `docs/FORMAT_SPEC.md`)

Container `.EZHex` (= what `concordance -c` writes):
XML header (3 156 B, CRLF) + raw ZIP from the first `PK\x03\x04`.
Header fields: PROTOCOL=15, SKIN=61, FLASH=0x01:0x49 (AMD Am29LV160BB), BOARD=0.0.0,
SOFTWARETYPE=0, BINARYDATASIZE=ZIP length, CHECKSUM=XOR over the ZIP bytes, seed 0x69
(224 in the original dump). Header template 1:1 extracted from libconcord
`src/libconcord/xml_headers.h`, reproduces the original header
byte-identically.

ZIP (45 entries): `userconfig/UserConfiguration.xml` (devices, commands, IR codes),
`userconfig/ActionLists.xml` (button→command bindings, protocol hash),
`userconfig/IrProto.bin` (134 B timing DB), `platformconfig/*` (RemoteInfo, CRC-8 files,
icons, system flags).

IR code (in `UserConfiguration.xml` as `<Code>0x…</Code>`):
`[proto][00][PreSilence LE16][03][b5][b6][00][payload][trailer]`
- Protocol 0 = Samsung32 (73 codes, 13 B): payload 4 B = on-air order,
  `addr|addr<<8|cmd<<16|~cmd<<24` bit-reversed; trailer `00`.
  Verified: addr 0x0007 / cmd 0x02 ↔ `E0E040BF` (PowerToggle in the backup).
- Protocol 1 = "AAA Generic SERVEFTP" (52 codes, 14 B): NEC-like
  (addr/cmd/~addr/~cmd), structurally decoded, on-air not verified on the device.

Hash chain: `CRC32(IrProto payload)` = `0x1DEF313C` = `ProtocolCacheHash`
(UserConfiguration.xml) = `<Protocols><Hash>` (ActionLists.xml). On code changes
the chain remains unchanged (it refers only to IrProto.bin).

Flash regions: ETHANOL container; region 01 (3.36 MB) contains the config ZIP.
Regions 03/04/12/14/16/0c/0e/10 not dumped (device has not responded since 11:24
to region commands; follow-up possible, see §7).

## 4. Toolchain: `tools/harmony_tool.py`

```
inspect       config dump (ZIP or .EZHex) → JSON: devices, commands, activities, hash chain
extract-ir    decode all IR codes (protocol/payload/addr/cmd/inv-check)
encode-ir     build Harmony code: --payload HEX | --addr/--cmd | --pronto HEX,
              prefix/trailer derived from --dump template, collision warning
convert-flipper  Flipper-.ir (parsed Samsung32/NEC + raw µs pairs) → Harmony codes
              + comparison against existing dump codes
inject-device inject test device (JSON) into COPY, repack ZIP, validate;
              --ezhex [--ri-from REF.EZHex] → additionally device-ready .EZHex
validate      ZIP-CRC32 + IrProto hash chain + XML well-formedness + code structure
to-ezhex      ZIP/.bin → .EZHex (header template + BINARYDATASIZE + XOR checksum)
```

All commands accept `.bin` (raw ZIP) and `.EZHex` as input.

Verified tests (2026-12-07):
1. `to-ezhex backups/dump_1.bin --ri-from backups/dump_1.ezhex` → `cmp`
   byte-identical to `backups/dump_1.ezhex` ✓
2. `inspect backups/dump_1.ezhex` → 2 devices, 125 commands, hash chain consistent ✓
3. Samsung32 round-trip: `samsung32_payload(0x0007, 0x02)` = `E0E040BF`,
   reverse conversion identical ✓
4. Negative test: 1 ZIP byte corrupted → `read_ezhex()` reports CHECKSUM error ✓
5. End-to-end: `inject-device … --ezhex` → validate PASS (45 entries, 128 codes,
   hash chain intact, XML wellformed) → .EZHex output read-back OK, injected
   device (Id 90737354, 3 buttons) visible in output ✓

## 5. Workflow: add a new device

### 5.1 Directly via address/command (Samsung32 or NEC-like)

```bash
cd ~/harmony-re
# 1) build code(s), template (prefix/trailer) comes from the backup:
python3 tools/harmony_tool.py encode-ir --protocol 0 --addr 0007 --cmd 45 \
    --dump backups/dump_1.bin          # → 0x0000E80303000100…00  (Samsung32)
# NEC-like (protocol 1): --protocol 1 --addr 04 --cmd 08

# 2) create device JSON (work/my_device.json):
{
  "name": "MyTV", "manufacturer": "Samsung", "model": "QN55Q70",
  "type": "Television", "label": "TV",
  "commands": [
    {"name": "Power",  "protocol": 0, "code": "<code from step 1>"},
    {"name": "VolUp",  "protocol": 0, "code": "<another code>"}
  ]
}

# 3) inject + write device-ready .EZHex:
python3 tools/harmony_tool.py inject-device backups/dump_1.bin \
    --device-json work/my_device.json \
    --out work/my_config.zip --ezhex --ri-from backups/dump_1.ezhex
# → work/my_config.zip + work/my_config.zip.EZHex

# 4) validate:
python3 tools/harmony_tool.py validate work/my_config.zip
python3 tools/harmony_tool.py inspect work/my_config.zip.EZHex | grep -A6 MyTV
```

### 5.2 From Flipper-IRDB files

```bash
git clone --depth 1 https://github.com/Lucaslhm/Flipper-IRDB /tmp/irdb
python3 tools/harmony_tool.py convert-flipper /tmp/irdb/samsung/*.ir \
    --dump backups/dump_1.bin --out work/conv.json     # parsed + raw are decoded
# codes from conv.json into device JSON (§5.1 step 2) → inject-device
```
Already tested: `work/conv_samsung.json`, `work/conv_bn59.json` (BN59-…-remotes).

### 5.3 From Pronto hex (e.g. LCD/RC format, HA snips)

```bash
python3 tools/harmony_tool.py encode-ir --protocol 0 \
    --pronto "0000 0067 0022 0000 0160 0060 0060 0060 …" --dump backups/dump_1.bin
```
(Header 4500/4500 → Samsung32, 9000/4500 → NEC-like; LSB-first, 32 bit.)

### Constraints
- One protocol per device (convention in the original dump; `inject-device` enforces that).
- A new IR protocol (one that is neither Samsung32 nor NEC-like) is rejected;
  for that an IrProto.bin entry would be needed (field layout only partially understood, §7).
- Injected devices have no `<States>` → no power-on/off activities,
  but all buttons work via action lists.

## 6. Flashing to the remote (instructions for you, not performed by me)

> Warning: This is the only step that changes the hardware. It was
> deliberately not tested (task rule + brick risk). The generated `.EZHex`
> passes all file-level validations (ZIP-CRC32, IrProto hash chain, XML,
> code structure, EZHex checksum, byte-identical header template mechanism),
> but whether the device accepts it is open. Do step 1 unconditionally beforehand.

```bash
cd ~/harmony-re

# 0) prerequisite: device on USB (046d:c11f) and awake (press button on remote).
lsusb | grep c11f
concordance -i        # must show Model/FW; otherwise replug USB

# 1) risk step: fresh backup + comparison against our secured one
concordance -c work/backup_before_flash.EZHex
sha256sum work/backup_before_flash.EZHex backups/dump_1.ezhex
# → must yield a4dd9d05… (identical = device unchanged since our dump)

# 2) flash modified config (explicit write mode):
concordance -C work/my_config.zip.EZHex

# 3) check success: read config back and validate against our expectation
concordance -c work/verify.EZHex
python3 tools/harmony_tool.py validate work/verify.EZHex
python3 tools/harmony_tool.py inspect work/verify.EZHex | grep -B2 -A6 '"label": "TV"'
# → new device (MyTV) must appear in the device list

# 4) rollback on problems (device back to original state):
concordance -C work/backup_before_flash.EZHex
```

Notes:
- `concordance` recognizes `.EZHex` in automatic mode (`concordance file.EZHex`)
  on its own as write-config; explicitly, `-C` is however unambiguous.
- If concordance does not find the device: change USB cable/port, check
  `nmcli device` if needed (project experience: stale network-interface states
  caused issues; `nmcli dev disconnect <iface>` helped).
- The device does not necessarily have to be "connected" in the Harmony sense during the write;
  it runs over the local USBNET protocol, no Logitech servers.
- After flashing: restart remote (`concordance -r` = power-cycle) and test
  buttons on the device.

## 7. Limitations & open points

1. IrProto.bin: timing DB structure only partially understood (134 B;
   protocol entries identified, exact field layout open).
2. IR code bytes [4:7] + trailer semantics: only 2 protocol samples in the dump
   (Samsung32, Generic); header invariants (`[03]` at byte 4, `00` at byte 7)
   hold for both; not generalizable for foreign protocols.
3. CRC-8 poly 0x21: induced from only 2 sample files (XmlUserRfSetting.xml,
   help.db), cross-checked with more region-01 data, but samples remain scarce.
4. Flash regions 03/04/12/14/16/0c/0e/10: not dumped; device has not responded
   since ~11:24 to region commands. Follow-up: device wake-up/replug,
   then `python3 tools/region_watcher.py` (read-only; manifest + log in
   `work/regions/`). Not required for the tooling (config is fully
   reconstructible from region 01 + EZHex header).
5. Device-side acceptance of modified configs: unverified (would require flash =
   hardware write; outside the task scope). File-level validation passes.
6. On-air format of protocol 1 (NEC-like, addr 0xFF atypical): structurally
   decoded, not verified with a measurement device/Flipper on the device.
7. The ".bin" file sent by the user was task text, no device dump (no impact).

## 8. Project inventory

```
~/harmony-re/
├── FINAL_REPORT.md          <- this document
├── PROGRESS.md              <- run log of all milestones
├── backups/                 <- read-only (444), sha256-verified
│   ├── dump_1.ezhex  dump_2.ezhex   (identical, a4dd9d05…)
│   └── dump_1.bin                    (ZIP, 538a00e0…)
├── docs/
│   ├── FORMAT_SPEC.md       <- full format specification (§1-§10)
│   └── device_info.txt      <- concordance -i output (model/FW/flash/arch)
├── tools/
│   ├── harmony_tool.py      <- main CLI (7 subcommands, ~43 KB)
│   ├── usbnet_probe.py      <- read-only USBNET client (frame codec)
│   ├── analyze_config.py    <- XML/code analysis -> work/analysis_findings.json
│   ├── verify_checksums.py  <- checksum verification -> work/checksum_findings.json
│   ├── region_watcher.py    <- region recovery watcher (read-only)
│   └── dump_remaining.py    <- batch region dumper (read-only)
├── work/                    <- working copies, test artifacts, findings
│   ├── config_header_template.txt   (libconcord template, 3166 B)
│   ├── regions/               (region_00/01/02.bin + manifest.json)
│   ├── test_device.json, injected_test.zip(.EZHex), conv_*.json
│   └── *.log
├── src/concordance/         <- cloned (jaymzh/concordance)
└── build/                   <- libconcord build (for reference/protocol docs)
```

## 9. Reproducibility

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

End of report, all statements verified by tool output (as of 2026-12-07 11:50).
