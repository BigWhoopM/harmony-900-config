# Logitech Harmony 900: Configuration Format Specification

As of: 2026-12-07 · Project: `~/harmony-re` · Source: Independent analysis
(Device probing via USBNET, libconcord source code, binary/XML analysis of the 1.4-MB configuration)

> Safety context: All analyses were performed read-only (backup copies).
> No write/flash/update commands were sent to the device.

---

## 1. Device & Architecture

| Property | Value | Source |
|---|---|---|
| Model | Harmony 900 (architecture "Z", arch 15) | sysinfo (0x61) |
| Firmware | 2.5 | sysinfo |
| VID:PID | 0x046D : 0xc11f (Logitech) | sysinfo |
| Controller type (internal) | "Harmony 1000-ish" | UserConfiguration.xml `<Controller>` |
| Transport | USB network interface, TCP 3074 (device 169.254.1.2) | libconcord `remote_z.cpp` |
| Web server | HTTP port 80 (`/xmluserrfsetting` etc.) | observation |
| Configuration | ZIP package in flash region 01 (688 128 B) | Region dump |
| Configuration format | `.version` = v4 (ASCII `0x04 0x00 0x00 0x00`) | ZIP entry `.version` |

## 2. Transport Protocol (USBNET/TCP)

### Frame Layout (Request)
```
[msn:1][cmd:1][0x80:1][numparams:1] ([lenbyte:1][data:lenbyte])...
```
- `msn`: packet-local sequence counter (client starts at 0x20, increments per packet)
- `0x80` = request type (response: `0x01`; cf. `TYPE_TCP_SYN 0x80` in `protocol_z.h`)
- Length byte scaling (bits 7 to 6 = scale, bits 5 to 0 = base):
  - `0x00-0x3F` → ×1, `0x40-0x7F` → ×4, `0xC0-0xFF` → ×512
  - Example: `0xC2` = 512·2 = 1024
- Integers big-endian (`GetWord`/`GetWord32` in libconcord)

### Relevant Commands (all used read-only)
| Cmd | Name | Meaning |
|---|---|---|
| 0x61 | SYSTEM_INFO | VID/PID/Arch/FW/Skin/HW |
| 0x67 | GUID | Device GUID |
| 0x62 | IFACE_LIST | Interfaces |
| 0x6e | REGION_IDS | List of flash regions |
| 0x6f | REGION_VERSION | Version of a region |
| 0x47 | READ_REGION | Query region size |
| 0x48 | READ_REGION_DATA | Read region chunkwise |
| 0x49 | READ_REGION_DONE | Finish read operation |
| 0x89/0x87 | HOME_ID/NODE_ID | (cosmetic) |
| 0x14 | TCP_PING | Handshake ("HarmonyUSB") |
| 0x1b | Z_RESET | Device restart (not sent) |

### Status Codes (`protocol_z.h`)
`0x01 OK · 0x02 BUSY · 0x03 BAD_VERSION · 0x04 UNKNOWN_HANDLE · 0x05 UNKNOWN_ACTION ·
0x07 NO_MORE_DATA · 0x0B BAD_REGION · 0x0C INVALID_ARGUMENT/BAD_PACKET · 0x0D DEVICE_NOT_READY`

### Error Responses
For rejected commands, the device responds with
`[0x0f][0x00 COMMAND_INVALID][status][numparams=1][len=4][BE32 subcode]`
(fixed msn 0x0f, no echo of the request msn). Observed: `STATUS_UNKNOWN_HANDLE`
with subcode `0x00000016` for region commands, while 0x61/HTTP keeps working
(app-side partial service failed/LOCK, see PROGRESS.md).

## 3. Flash Regions

| Region | Size | Content | Status |
|---|---|---|---|
| 00 | ? | (presumably bootloader) | READ → `BAD_REGION` |
| 01 | 688 128 B | Configuration ZIP | dumped (`work/regions/region_01.bin`) |
| 02 | 655 360 B (0xA0000) | presumably firmware/resources | Size ok, Data rejected by device |
| 03-07 | ? | ? | rejected by device (UNKNOWN_HANDLE state) |

Region size response (0x47): `[msn][0x47][0x01][numparams=1][0x04][BE32 size]`.

## 4. Configuration ZIP (Region 01)

Standard ZIP (`PK`), 45 entries, no signature (`META-INF/MANIFEST.MF` = 2 B, empty).
All entries verify against standard CRC32 (`zipfile.testzip()` → OK).

```
.version                       ASCII "0x04 0x00 0x00 0x00\r\n"  (format v4)
.preinstall / .postinstall     sh scripts (CONFIGHOME=/usr/data; preinstall deletes userconfig)
META-INF/MANIFEST.MF           empty
platformconfig/
  XmlUserRfSetting.xml(.backup)  RemoteInfo/Controller (GUID, FW, Label, Status)
  *.crc (1 B)                     CRC-8 over corresponding file (see §6.2)
  help.db(.backup)                Lua syntax, usage statistics ("return {{{2}...")
  batt_lvls.dat                   ADC→battery level LUT (3216:1 … 4043:8)
  sleepcfg.dat                    "4\n2000" (sleep parameters)
  pmiccfg.dat, tiltcfg.dat        Power management / tilt
  system_*.dat                    Key-value flags (text: true/false/numbers)
  system_statetracker.dat         URL-encoded usage timestamps
userconfig/
  UserConfiguration.xml  (56 492 B)   Devices/actions/commands/IR codes
  ActionLists.xml       (34 666 B)    Button→command bindings + protocol hash
  IrProto.bin           (134 B)       Protocol timing DB (see §7)
  SsIr.bin              (8 B)         Stub: `01 01 05 00 00 01 00 00`
                                 (first 6 B = payload start of IrProto.bin)
  image/*.png                     Device icons (filename = icon ID)
```

### 4.1 EZHex-Container (`.EZHex`, the dump format on the device)

`concordance -c` writes `.EZHex` = XML header + raw ZIP, without separate
signature end; the ZIP starts at the first `PK\x03\x04`:

```xml
<?xml version="1.0"?>
<INFORMATION>
  <USERMESSAGES>…</USERMESSAGES>
  <VERSIONS><VERSION>
    <PROTOCOL>15</PROTOCOL>          <!-- remote architecture/protocol -->
    <SKIN>61</SKIN>                  <!-- UI skin -->
    <FLASH>0x01:0x49</FLASH>         <!-- flash manufacturer:ID -->
    <BOARD>0.0.0</BOARD>             <!-- BoardRevision -->
    <SOFTWARETYPE>0</SOFTWARETYPE>
  </VERSION><!-- … second VERSION block identical … --></VERSIONS>
  <INTENDEDVERSION><!-- same 5 fields, second block --></INTENDEDVERSION>
  <COMPLETEPOSTOPTIONS><!-- Cookie/UserId --></COMPLETEPOSTOPTIONS>
  <BINARYDATASIZE>64938</BINARYDATASIZE>   <!-- length of ZIP data -->
  <CHECKSUM>224</CHECKSUM>                  <!-- XOR over ZIP, seed 0x69 (§6.4) -->
</INFORMATION>
```

- Header: 3156 B, CRLF (`\r\n`) line endings. Template 1:1 from libconcord
  `src/libconcord/xml_headers.h` (`config_header`), escape-aware from C-string literals
  extracted (6 literals, line-splicing + `\r\n`/`\"` escapes decoded).
- 16 placeholders in order: 2 × (PROTOCOL, SKIN, FLASH_MFG, FLASH_ID,
  HW_MAJOR, HW_MINOR, SOFTWARETYPE) + BINARYDATASIZE + CHECKSUM.
  Board format in template: `%d.%d.0` (third field literal 0).
- RI values of this remote: PROTOCOL=15, SKIN=61, FLASH=0x01:0x49, BOARD=0.0.0,
  SOFTWARETYPE=0.
- Verification (2026-12-07): template + `dump_1.bin` → byte-identical to
  `dump_1.ezhex` (3156 + 64938 = 68094 B). `harmony_tool.py to-ezhex` reproduces
  the container completely from the pure ZIP.
- `harmony_tool.py` reads `.EZHex` directly everywhere (header is discarded, ZIP
  extracted; size + checksum are validated in the process).

## 5. UserConfiguration.xml: Structure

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
        <Button><Label>On/Off</Label><Position>0</Position>
          <ActionId>92248467_PowerToggle_Hold</ActionId></Button>
        ...
      </ControlGroup>
    </Presentation>
    <States><State><Id>Power</Id><Value>Off</Value><Value>On</Value>
      <Delay>8500</Delay>
      <DiscreteActions><SetAction><Action>…SendCommand PowerOff…</Action>
        <Name>Off</Name></SetAction>...</DiscreteActions>
    </State></States>
    <Commands>                                <!-- NESTED IN DEVICE! one group per device,
                                                 one protocol per group (verified) -->
      <Properties>                            <!-- timing parameters of the group -->
        <Property name="PressPreSilence">1000</Property>
        <Property name="PressInterKey">0</Property>
        <Property name="HoldPreSilence">50</Property>
        <Property name="HoldInterKey">100</Property>
      </Properties>
      <Command><Name>PowerToggle</Name>
        <Data><Protocol>0</Protocol>
          <Code>0x0000E80303000100E0E040BF00</Code></Data></Command>
      ...  (125 commands total)
    </Commands>
  </Device>

  <Activity>                                  <!-- ×4 -->
    <Id>-1</Id><Type>PowerOff</Type>
    <Presentation><Label>Off</Label></Presentation>
    <EnterActions><Action><Target>Device</Target>
      <Operation><Name>SetValue</Name>
        <Parameter name="DeviceId">92248467</Parameter>
        <Parameter name="State">Power</Parameter>
        <Parameter name="Value">Off</Parameter></Operation></Action>…</EnterActions>
  </Activity>
</Root>
```

ActionLists.xml: 125 `<ActionList name="<DeviceId>_<Command>_<Modifier>">`, each with one
`<Action><Target>Device</Target><Operation><Name>SendCommand</Name>` with parameters
`DeviceId`, `Command`, `Modifier` (in the dump without exception `Hold`; ActionId suffix everywhere
`_Hold`). At the end: `<Protocols><Hash>0x1DEF313C</Hash></Protocols>`.

Reference chain: Button (`ActionId`) → ActionList (`SendCommand`) → Command
(`Protocol`+`Code`) → IR payload → device expands via protocol DB (IrProto.bin/firmware).

## 6. Checksums (verified)

### 6.1 ZIP-CRC32 (standard)
Every ZIP entry carries a normal CRC32. Verification: `zipfile.ZipFile.testzip()`.

### 6.2 platformconfig `*.crc`: CRC-8, poly 0x21
1-byte checksum data, e.g. `XmlUserRfSetting.xml.crc = 0xF3`, `help.db.crc = 0x4C`.
Algorithm (empirical, exhaustive polynomial search over both existing pairs):
CRC-8, MSB-first, poly = 0x21, init = 0x00, no reflect, no final-XOR.

```python
def crc8_platform(data: bytes) -> int:
    """CRC-8 MSB-first, poly=0x21, init=0, verified for XmlUserRfSetting.xml (0xF3)
    and help.db (0x4C). Only 2 samples; cross-check with more data."""
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            c = ((c << 1) ^ 0x21) & 0xFF if c & 0x80 else (c << 1) & 0xFF
    return c
```

### 6.3 IrProto.bin: CRC32 over payload
Structure: `[CRC32 LE32][length LE32][payload]`. The CRC32 over `ip[8:]` yields exactly
`0x1DEF313C`, this value appears identically as `ProtocolCacheHash` in
UserConfiguration.xml and as `<Protocols><Hash>` in ActionLists.xml.

```python
import zlib, struct
def irproto_hash(ip: bytes) -> int:
    """CRC32 (LE32 encoding in ip[0:4]) over the payload from ip[8:]."""
    stored = struct.unpack('<I', ip[0:4])[0]
    calc = zlib.crc32(ip[8:]) & 0xFFFFFFFF
    return stored, calc   # verified: both == 0x1DEF313C
```

Consequence for inject-device: If you change IrProto.bin (new protocol), you must
reset the CRC32 in IrProto.bin and `ProtocolCacheHash`/`<Hash>` in both XMLs.

### 6.4 EZHex `<CHECKSUM>`: XOR over the ZIP data (seed 0x69)

```python
def ezhex_checksum(data: bytes, seed: int = 0x69) -> int:
    """XOR over ALL ZIP bytes of a .EZHex file (from the first PK\\x03\\x04 to EOF),
    not over the XML header. Verified: dump_1.ezhex → 224 = <CHECKSUM>."""
    c = seed
    for b in data:
        c ^= b
    return c
```

- Coverage (empirically unambiguous): only the bytes after the XML header.
  `XOR(dump_1.zip, 0x69) = 224` ✓. All header variants (whole header, header up to
  CHECKSUM field, header with CHECKSUM=0, header+ZIP) yield different values,
  thus ruled out. Seed variation (0x00/0x69/0xFF) only matches 0x69.
- `<BINARYDATASIZE>` = ZIP length (64938), independently checkable.
- Both values computed by `harmony_tool.py write_ezhex()` from the template,
  output is container-correct (read-back verification in `to-ezhex`/`--ezhex`).
- Negative test: 1 byte corrupted in ZIP → `read_ezhex()` detects it
  (`CHECKSUM wrong: stored=224 calc=31`) ✓.

## 7. IrProto.bin: Protocol timing DB (134 B)

```
[0:4]   CRC32 LE32 = 0x1DEF313C  (over ip[8:], see §6.3)
[4:8]   length LE32 = 126          (= 134 - 8)
[8:134] payload with protocol entries
```

Values verified in the payload (LE16, µs):
- Offset 48: `4500`: Samsung header mark
- Offset 55/56: `560`: Samsung bit mark
- Offset 59: `1690`: Samsung "1" space
- Offset 22: `103` (0x67): Pronto carrier word 38 kHz

Two protocol entries recognizable (Proto 0 = Samsung, Proto 1 = "AAA Generic");
the exact field layout is only partially decoded (open item); further
mystery values: `30 82`/`38 82` fields, `1e a3`, `94 91`.

Meaning: The IR codes in the config are not raw pulse sequences, but
`protocol + compact payload data`; the device expands them via this timing DB
(or the firmware protocol database). For new devices/IR codes with an existing
protocol, IrProto.bin is to be carried over unchanged.

## 8. IR code format (the core piece)

`<Code>0x…</Code>` = hex bytes. Structure (constant per protocol, verified over
all 73 resp. 52 codes of the two devices):

```
[0]      protocol no. (0 = Samsung, 1 = "AAA Generic" NEC-like)
[1]      0x00
[2:4]    PressPreSilence, LE16  (= <Commands><Properties> of the group: 1000 resp. 500)
[4]      0x03  (both protocols)
[5:7]    protocol-specific (Proto0: 00 01 · Proto1: 01 00), semantics open
[7]      0x00
[8:…]    payload (device-specific, see below)
[…:end]  trailer (protocol-specific, constant per protocol)
```

### Protocol 0: Samsung32 (73 codes, length 13 B), mapping verified
```
Prefix (7 B, constant): 00 00 E8 03 03 00 01
[7]                    00
Payload (4 B):         E0 E0 | cmd_tx | ~cmd_tx   <- on-air bytes (send order!)
Trailer (1 B):         00
```
Canonical Samsung32 (home-assistant-libs/infrared-protocols `Samsung32Command`,
Flipper/LIRC-compatible): `data = addr | addr<<8 | cmd<<16 | ~cmd<<24`, for addr≤0xFF
the address byte is sent twice (standard), for addr>0xFF = 16-bit address
(low/high). Send order LSB-first (first sent bit = bit 0).
Harmony payload = on-air bytes = `bitrev8()` of each data byte in LSB-first order:

```python
def bitrev8(b): return int(format(b, '08b')[::-1], 2)

def samsung32_payload(addr, cmd):        # -> 4-B payload for Harmony proto 0
    if addr <= 0xFF:
        a_lo = a_hi = addr & 0xFF        # standard: address doubled
    else:
        a_lo, a_hi = addr & 0xFF, (addr >> 8) & 0xFF
    data = a_lo | (a_hi << 8) | ((cmd & 0xFF) << 16) | ((~cmd & 0xFF) << 24)
    return bytes(bitrev8((data >> (8 * k)) & 0xFF) for k in range(4))
```

Example Power (addr=0x07, cmd=0x02): data=0xFD020707 → payload `E0E040BF`
= PowerToggle in the dump ✓. Reverse conversion via `bitrev8` per byte → `samsung32_from_payload`.

Examples (canonical cmd → payload, verified): `02`→`E0E040BF` (Power),
`04`→`E0E020DF` (1), `07`→`E0E0E01F` (Vol+), `0F`→`E0E0F00F` (Mute),
`60`→`E0E006F9` (Up) … All 73 codes inv-consistent and mappable to the canonical
table (POWER=02, VOL_UP=07, VOL_DOWN=0B, MUTE=0F, NAV_UP=60, OK=68,
SETTINGS=1A, EXIT=2D, HOME=79, NUM_0..9=11,04,05,06,08,09,0A,0C,0D,0E, …).

End-to-end test (Flipper-IRDB, `convert-flipper`): `TVs/Samsung/Samsung.ir`
→ 27/27 buttons byte-identical with existing dump commands;
`Samsung_BN59-01179A.ir` → 43/51 (rest: functions not in dump).

### Protocol 1: "AAA Generic SERVEFTP" (52 codes, length 14 B)
```
Prefix (7 B, constant): 01 00 F4 01 03 01 00
[7]                    00
Payload (3 B):         FF | cmd | ~cmd        <- NEC-like: 8-bit address + command + inverse
Trailer (3 B):         01 01 00
```
Examples: `0` → `FFD02F` (0xD0^0xFF=0x2F ✓), `*` → `FF906F`, `PowerToggle` → `FF08F7`.

### Expandability
- New device with a known protocol: take over the prefix+trailer of the protocol's codes,
  set payload (Samsung: `samsung32_payload(addr, cmd)`; Generic:
  `[addr][cmd][~cmd]`). → `harmony_tool.py encode-ir` / `convert-flipper`.
- Flipper-.ir conversion: `convert-flipper <file.ir> [--button N] [--dump D]`
  reads `type: parsed` (Samsung32/NEC) and `type: raw` (µs pairs) and generates
  Harmony codes incl. comparison against existing dump commands.
- New protocol: prefix/trailer semantics of bytes [4:7] not clarified
  (only 2 samples); additionally IrProto.bin entry needed. → not supported.

## 9. Open points

1. IrProto.bin: exact field layout of the timing entries (only partial values verified).
2. IR code bytes [4:7] + trailer semantics (only 2 protocol samples available).
   Proto-1 ("AAA Generic") is structurally NEC-like, but the on-air format is not
   verified on the device (address 0xFF atypical for NEC).
3. CRC-8 poly 0x21: only 2 files for verification.
4. Flash regions: 00 (16 KB), 01 (3.36 MB, contains the config ZIP) and 02 (680 KB)
   are dumped and secured (chmod 444). 03/04/12/14/16 as well as 0c/0e/10 (per
   the app-internal region table) not: The device has not responded since 2026-12-07 ~11:24
   to region commands (0x47/0x6f timeouts, reconnect loops).
   Watcher was stopped (my background job). Follow-up with a responsive device:
   `python3 tools/region_watcher.py` (purely read-only, no write commands).
5. Device-side acceptance of a modified ZIP: not tested (would require flash
   explicitly outside the scope). File-level validation (ZIP-CRC32,
   IrProto hash chain, XML well-formedness, code structure) passes however.
6. `inject-device` generates devices without `<States>` (no power-on/off via
   Activities); for activity integration, states/discrete actions would need to be added.

## 10. Tools (this project)

- `tools/usbnet_probe.py`: read-only USBNET client (frame codec, msn matching)
- `tools/analyze_config.py`: XML/code/payload analysis → `work/analysis_findings.json`
- `tools/verify_checksums.py`: checksum verification → `work/checksum_findings.json`
- `tools/harmony_tool.py`: CLI: `inspect` / `extract-ir` / `encode-ir` / `convert-flipper`
  / `inject-device [--ezhex]` / `validate` / `to-ezhex`, reads and writes
  .EZHex containers (header template from libconcord `xml_headers.h`, XOR-0x69 checksum)
- `tools/harmony_add_device.py`: build device from IR codeset (raw SsIr waveforms):
  Pronto→pulse, keycode crosscheck, SsIr dedup/merge, device block + action lists,
  verification suite → README "Add a device"
- `tools/region_watcher.py`: recovery watcher + auto-dump of the regions
- `tools/fb_net_setup.sh`: restore network after config flash (DHCP/169.254)
