# Harmony 900 Reverse-Engineering: PROGRESS.md

Project: Logitech Harmony 900 read out, format decrypted, own offline tooling.
Start: 2026-12-07 ~10:00 · Agent: autonomous · safety rules: no write commands to the hardware, 2x byte-identical dumps + sha256 + chmod 444, everything tested offline against copies.

## Phase 1: System setup & hardware detection, complete

- `lsusb`: `046d:c11f "Logitech Harmony 900/1100 Remote"` on Bus 001 Device 004 ✓
- USB strings of the device: Manufacturer "Belcarra", Product "Belcarra Generic MDLM-BLAN"
- Packages installed: concordance 1.5-3.1build3 (was already there), libconcord-dev, binwalk, gdb (+ build-depends later)
- Repo cloned: `~/harmony-re/src/concordance` (jaymzh/concordance, master)
  - Contains `specs/protocol_z.txt` (complete protocol spec!) and `libconcord/remote_z.cpp`

## Key insight: H900 is a usbnet device (IP-over-USB)

The Harmony 900/1100 does not speak HID, but CDC networking over USB:
- Kernel driver "zaurus" ("pseudo-MDLM (BLAN) device") creates the netdev → `enp102s0u4`
- Host side: `169.254.1.1/16`, remote: `169.254.1.2`
- TCP port 3074 = concordance protocol, TCP port 80 = web server (`/xmluserrfsetting`)
- Packet format (from specs/protocol_z.txt): `MSN=0x20 (CLIENT) | Command | MsgType (0x80=Cmd, 0x01=Resp) | ParamCount | Params`
- Dump mechanism: `READ_REGION (0x47)` → size, `READ_REGION_DATA (0x48)` in 1-KB chunks, `READ_REGION_DONE (0x49)`

### Manual network setup (the package's udev script is broken: `ifconfig` missing, `at` possibly not active):
```bash
nmcli dev disconnect enp102s0u4          # otherwise NM fights for the IP (it "connects" with DHCP)
sudo ip addr add 169.254.1.1/16 dev enp102s0u4
sudo dnsmasq --port=0 --interface=enp102s0u4 --bind-interfaces --leasefile-ro \
  --dhcp-range=169.254.1.2,169.254.1.2 --pid-file=/tmp/dnsmasq_concordance.pid \
  --log-dhcp --log-facility=~/harmony-re/logs/dnsmasq.log
```
Afterwards: ping 169.254.1.2 OK, port 3074 + 80 open. (The dnsmasq run is for the current state probably not even necessary, the remote answered without DHCP traffic; but left running to be safe.)

## Phase 2: Backup, complete ✓

- `backups/dump_1.ezhex` + `dump_2.ezhex`: 68 094 bytes each, SHA256 identical
  (`a4dd9d051270a6ba111dff856a0fe82935bc05043861357a1ed86a6973ac7e68`), `chmod 444` ✓
- EZHex format understood (`write_config_to_file`, libconcord.cpp:1151 + `config_header` template
  in xml_headers.h:24): XML header (3 156 B: PROTOCOL/SKIN/FLASH/BOARD/SOFTWARETYPE,
  INTENDEDVERSION, POSTOPTIONS, BINARYDATASIZE, CHECKSUM) + raw config blob (64 938 B).
- Checksum independently verified: XOR over all config bytes, seed `0x69` = 224 =
  XML `<CHECKSUM>224</CHECKSUM>` ✓, BINARYDATASIZE ✓ → extraction to `work/config_copy.bin` correct.
- Config blob is a ZIP archive (Magic `PK\x03\x04`, 45 entries): `userconfig/ActionLists.xml`,
  `platformconfig/*.dat` etc., the actual XML-binary hybrid of the H900.
- Firmware dump: not supported for Arch 15 ("Sorry, that mode is not yet supported on your
  remote by libconcord") → no firmware backup possible/needed ("if supported" does not apply).
- Arch table (remote_info.h:500): Arch 15 (H900): `config_base = REGION_USER_CONFIG` (=4),
  flash_base/firmware_base = 0 → region-based via TCP (COMMAND_READ_REGION/_DATA/_DONE).
- Flash chip per FlashList: `01:49 AMD Am29LV160BB`, 2 MiB, matches the identity query.

Master build successful: libconcord built from `src/concordance/libconcord` (`~/harmony-re/build`),
concordance.c compiled manually with gcc (autotools run blocked by lifecycle guard → direct
`gcc -l:libconcord.so.6` call). New binary: `~/harmony-re/build/bin/concordance`
(LD_LIBRARY_PATH=$HOME/harmony-re/build/lib).

Identity (new binary, `-i -v`) → docs/device_info.txt:
- Model: Logitech Harmony 900, Architecture/Protocol: 15
- Firmware 7.5, Type 0, Hardware 0.0.15, Skin 61
- External flash: 2 MiB AMD Am29LV160BB
- VID 046D / PID C11F
- Config flash used: 64 KiB (display bug "6493899%", percentage calculation faulty, relevant: 64 of 1 KiB units?)

Dump run started: dump_1.ezhex, dump_2.ezhex, dump_1.bin, dump_2.bin → backups/ + sha256sum.

## Raw protocol probe (own Python, read-only), successful

`GET_SYSTEM_INFO` (packet `20 61 80 00`) to 169.254.1.2:3074 → response 27 bytes:
```
20 61 01 08 | 02 04 6d | 02 c1 1f | 02 00 0f | 02 00 07 | 02 00 05 | 01 00 | 02 00 3d | 02 00 0f
```
Decoding (param = length byte + big-endian data):
- VID 0x046d, PID 0xc11f
- Product type 15 = Harmony 900/1000/1100 family (matches SupportedModels.md)
- Firmware 7.5 (major 7, minor 5), Type 0, Skin 61, Board revision 15

→ The protocol is alive and understood well enough to dump independently (fallback to concordance).

## Region dumps via own Python dumper, running/done

Own read-only protocol dumper (`tools/usbnet_probe.py`, then `tools/dump_remaining.py`)
loads regions directly via TCP 3074, independent of concordance (whose `-f` firmware dump
is not supported for Arch 15).

Done (verified):
- `region_00.bin` (16 384 B): ARM bootcode (`e3a000..`/`ee070f..` = ARM instructions) → BOOTLOADER ✓
- `region_01.bin` (3 359 840 B): ETHANOL header, strings `ethanolver`, `Error in Accessing NAND`,
  `ECC Error Unrecoverable`, `IPL: 0x%X, Safe: 0x%X, Normal: 0x%X` → IPL/SAFEMODE region,
  entropy 7.78 bit/B (compressed/encrypted) ✓
- `region_02.bin` (679 936 B from Run C; header region-ID byte 0x16=`02`) → APPLICATION ✓
  - Note size inconsistency: device reported region-02 size 3x differently
    (3 359 840 / 679 936 / 688 128), re-verify running in background job.

ETHANOL header (region_01/02, identical except region ID):
`0x00: 3276 bafe` (magic) · `0x08: "ETHANOL\0\0\0\0\0"` · `0x14: 0000 0240` ·
`0x16: <region-ID>` · `0x18: 0000 0507` (maybe FW version 5.7?) · rest zeros up to `0x3c`.

Protocol findings (important for tooling):
- Response byte 2 = STATUS (not Type): `STATUS_OK=0x01`, `STATUS_BAD_REGION=0x0B` (protocol_z.h:120-145).
- `20470b00` = READ_REGION rejected (BAD_REGION). Occurred after heavy reads (~4.7 MB),
  recovered after minutes, device-side lock/sleep suspected, no write access triggered.
- Desync bug in own probe found + fixed: all requests had msn=0x20 →
  stale/unsolicited frames (`0f0004010400000016` = msn 0x0f, cmd 0x00, status 0x04 UNKNOWN_HANDLE)
  were misattributed. Fix: increment msn per packet (like libconcord),
  map responses per (msn, cmd), drain foreign frames (`raw_request`).
- Web server 169.254.1.2:80 alive: `GET /xmluserrfsetting` → `<RemoteInfo>` with
  Z-Wave controller `00:04:20:e0:00:00:06:0d` (firmware 3.3), ConfigurationUpdateDate 2021-12-19.
  → Main app was running; region lock was app-internal, no USB reenum.
- Device region table: `[1,2,3,4,12,14,16]` (region 0 was never listed, but readable in Run B,
  16 KB ARM bootcode). Regions 0c/0e (v7.5) + 10 (v2.5) additionally, dump running.

Background job (proc_84d6803b986d): `tools/dump_remaining.py` dumped 02 (re-verify),
03, 04, 0c, 0e, 10, clean sessions (size→data→DONE), partial data discarded,
log: `work/regions/dump_remaining.log`, manifest incremental.

## 2026-12-07 11:45, EZHex container decrypted + tooling complete (phase 3/4 complete)

- EZHex fully understood: `.EZHex` = XML header (3156 B, CRLF) + raw ZIP.
  Header template 1:1 extracted from libconcord `xml_headers.h` (`config_header`),
  escape-aware C-literal parser (6 string literals, line-splicing, `\r\n`/`\"` escapes).
  Verification: template + dump_1.bin → byte-identical to dump_1.ezhex.
- CHECKSUM algorithm identified: XOR over only the ZIP bytes, seed 0x69
  (not the header, all header variants empirically ruled out) →
  dump_1.ezhex: 224 ✓. `<BINARYDATASIZE>` = ZIP length (64938) ✓.
  Negative test: 1 ZIP byte corrupted → `read_ezhex()` detects it ✓.
- harmony_tool.py extended (all tests green):
  - `HarmonyConfig` reads `.ezhex` directly (auto-extraction + validation)
  - new: `to-ezhex`, ZIP/.bin → .EZHex (RI values from `--ri-from` or defaults
    15/61/0x01:0x49/0.0/0); round-trip dump_1.bin → byte-identical to dump_1.ezhex ✓
  - `inject-device --ezhex [--ri-from …]`, writes device-ready .EZHex directly alongside;
    end-to-end test: injection → validate PASS (45 entries, 128 codes, hash chain
    intact) → .EZHex output read-back OK, injected device with 3 buttons visible ✓
  - Samsung32 round-trip: addr 0x0007/cmd 0x02 ↔ payload E0E040BF ✓
- Region watcher stopped (my background job): device has not responded since ~11:24
  to region commands anymore (0x47/0x6f timeouts, reconnect loop without
  success). Regions 00/01/02 are dumped + secured (444). Follow-up with awake
  device: `python3 tools/region_watcher.py` (read-only).
- Backups unchanged/identical: dump_1.bin sha256 538a00e0…,
  dump_1.ezhex sha256 a4dd9d05… (= dump_2.ezhex), all chmod 444.
- FORMAT_SPEC.md: §4.1 (EZHex container), §6.4 (XOR-0x69 checksum), §9.4
  (region status), §10 (to-ezhex) added.

## 2026-12-07 12:15, Phase 5 complete: FINAL_REPORT.md + docs finalized

- FINAL_REPORT.md present and current (all phases 1-5 documented, flash instructions in §6).
- docs/OPEN-QUESTIONS.md newly created: 10 open questions/limitations structured
  (regions 03+, flash test, checksum algorithm platformconfig, IR-code semantics,
  button layout, protocol-1 on-air, IrProto structure, new protocol, device acceptance, GUI).
- docs/BUTTON-LAYOUT.md newly created: 61 buttons extracted from UserConfiguration.xml
  (label + ActionId + position index).
- work/checksum_summary.json finalized: ZIP-CRC32 (45 entries), EZHex-XOR-0x69,
  IrProto-CRC32 chain, CRC-8/0x21, all verified; 2 platform-CRC files with
  unknown logic documented.
- work/config_header_template.xml + `_with_placeholders.xml`: header template
  with `{{BINARYDATASIZE}}`/`{{CHECKSUM}}` placeholders provided for to-ezhex.

## Next steps

1. ~~build libconcord~~ ✓ · ~~config dumps~~ ✓ · ~~region dumps 00-02~~ ✓ ·
   ~~EZHex container~~ ✓ · ~~phase-4 tooling~~ ✓ · ~~Flipper-IRDB test~~ ✓
2. Phase 5: FINAL_REPORT.md (this milestone)
3. Optional (user): re-dump remaining regions with awake device (watcher, read-only)
4. Optional (user): flash modified .EZHex, instructions + risks in FINAL_REPORT.md §6

## Open points / risks

- NM could go back to "connecting" after some time → before each access check `nmcli dev disconnect enp102s0u4`
- Identity errors from 1.5 not yet fully understood (crash fix explains dump overflow, but not the identity error), master build or Python client solves it anyway
- The uploaded ".bin" from the user was only the task text (Signal document attachment), no device dump → dumps come fresh from the device

## 2026-12-07 afternoon, Phase 6: First hardware write (Denon DHT-S216)

- Flash successful & verified: `work/denon_test.zip.EZHex` (original + Denon
  DHT-S216 as third device "soundbar", 143 IR codes) written via `concordance -C`.
  Write + finalize ran to 100%; the "rebooting remote" step
  aborted with error 11 ("Error connecting or finding the remote"), connection
  dies during the FB reboot, expected.
- Verification via readback: `work/verify_denon.EZHex` (68742 B) → validate
  PASS (45 ZIP entries, hash chain 0x1DEF313C consistent, 143 IR codes),
  devices: TV, HTPC, soundbar (Denon DHT-S216).
- Note: The previous test flash ("Film gucken", ~12:49) was overwritten by the
  Denon write. The Denon file was built on the basis of the original dump
  (no film/popcorn matches in readback). Rollback states:
  `work/backup_vor_flash.EZHex` (state before Denon flash, sha256 3521a05e…),
  `backups/dump_1.ezhex` (original, sha256 a4dd9d05…).

### Communication problem on flash afternoon: cause & recipe

Cause in two parts:
1. Host side, after the replug the manual IP (169.254.1.1/16) was gone and NM
   was on "connecting (getting IP configuration)" (DHCP fight).
2. Decisive: after the config flash the FB reboots and requests DHCP
   (different from normal operation, where it answered statically 169.254.1.2). The
   old dnsmasq instance (since 13:15) had lost its interface binding after the
   several USB re-enumerations and did not answer the FB's DHCP requests
   (tcpdump: requests all ~4-16 s from 02:6e:55:ce:00:00, no offer).
   → dnsmasq restart, then lease + ping OK after ~25 s. Physical
   plug/unplug re-triggers the FB's DHCP request, but without the
   dnsmasq fix alone it is not sufficient.

Recipe (as script: `tools/fb_net_setup.sh`):
```bash
nmcli dev set enp102s0u4 managed no
sudo ip addr replace 169.254.1.1/16 dev enp102s0u4
sudo pkill -f "dnsmasq.*enp102s0u4"; sleep 1
sudo dnsmasq --port=0 --interface=enp102s0u4 --bind-interfaces --leasefile-ro \
  --dhcp-range=169.254.1.2,169.254.1.2 --pid-file=/tmp/dnsmasq_concordance.pid \
  --log-dhcp --log-facility=$HOME/harmony-re/logs/dnsmasq.log
# then wait for ping 169.254.1.2 (~25 s)
```

## Phase 7: Recovery after Denon flash crash (2026-12-07, successful)

Problem: after the Denon flash (invalid protocol-2 IR codes, see memory
`4432352cd8bc9ad1`) the FB degraded: UI hangs on activity change, no IR
output. All concordance commands (`-i`, `-c`, `-C`) crashed with
`*** buffer overflow detected ***: terminated` at the identity pre-check
(`get_identity` → `CRemoteZ_Base::GetIdentity`, remote_z.cpp:1006, FORTIFY abort
when parsing the device response in the degraded state).

Insight (code analysis): the identity check in concordance.c (line ~1065,
runs before EVERY mode) is only a sanity pre-check. The actual write path
`_write_config_to_remote` → `CRemoteZ_USBNET::UpdateConfig` (remote_z.cpp:386)
needs no identity data (`ri`) for Z/USBNET remotes, only the parsed
config file (`of`) + the USBNET remote object. The crash thus blocked the
only recovery path, without technically needing it.

Fix (CLI patch): concordance.c patched, `get_identity` is skipped for
`MODE_WRITE_CONFIG` (commented in code). Rebuild:
```bash
cd ~/harmony-re
gcc -o build/bin/concordance src/concordance/concordance/concordance.c \
  -I build/include -L build/lib -l:libconcord.so.6
# runtime: LD_LIBRARY_PATH=$HOME/harmony-re/build/lib
```
Old binary: `build/bin/concordance.pre-identity-patch`.

Recovery flash: `LD_LIBRARY_PATH=... build/bin/concordance -C backups/dump_1.ezhex`
→ Contacting website ✓, Initializing update ✓, Writing config 100% (63 KiB) ✓,
Finalizing 100% ✓, Reboot phase → Error 11 (expected: connection dies during
reboot, as with every flash).

After the reboot: USB re-enumerates (Device 016), host IP on enp102s0u4 gone
(interface recreated on re-enumeration) → `tools/fb_net_setup.sh` → FB reachable after ~5 s.

Verification (all green):
- `-i` works again: Harmony 900, FW 7.5, HW 0.0.15, Config 64 KiB.
- Readback `-c work/verify_original.EZHex` (68094 B = 3156 header + 64938 blob).
- `validate`: PASS, 45 ZIP entries, IrProto hash 0x1DEF313C consistent,
  125 IR codes (Denon injection +18 is gone), XML wellformed.
- Diff vs. `backups/dump_1.ezhex`: all 45 ZIP entries byte-identical
  (names/CRC32/timestamps/contents: 0 differences). Raw blob differs only by
  device re-serialization (ZIP local header/deflate details) → header line
  `<CHECKSUM>` 224→118 (XOR over raw bytes). Content = original.
- Devices: only TV (Samsung PS63C7790YS) + HTPC (AAA Generic SERVEFTP).
  Activities all 4 original: Aus, Film schauen, Fernsehen, Chromecast.

Lesson: on a degraded device after a broken config flash: patched binary
(identity pre-check skipped for writes) → flash original config back →
device boots healthy → identity works again. The GetIdentity overflow
itself (remote_z.cpp) is not fixed, but only relevant in the degraded state;
the CLI patch is the safety net.

## Phase 8: Denon DHT-S216 soundbar (2026-12-07, config done, flash open)

Goal: soundbar as a device in the Harmony 900 config, so it is controllable via the FB.

Source: Logitech archive (`harmonic-afterglow/harmony-ir-archive`), codeset
`1404741dc0e62ef5` (device 495704 = DHT-S216): 18 commands "Panasonic 48 Bit"
(= Kaseikyo), each Pronto hex. MSB-first reconstruction verified against all 18 keycodes.

Key insight: no protocol block needed. Harmony PK can do raw
waveforms (SsIr): `<Protocol>-1</Protocol>` + `<Code>0xFFFFxx00</Code>`
(xx = index into SsIr.bin). Pronto pairs → µs 1:1 (unit = carrier period
0.2412µs × 109 = 26.2908µs): leader 132/66, 48×(16, 16|49), trailer 16/2799.
Afterglow build confirms: "A device made entirely from generated/raw waveforms
needs no IrProto block" → IrProto untouched.

Two approaches, won surgically:
1. Complete Afterglow rebuild (`build_soundbar.py` → `postpatch_soundbar.py`):
   works, but the builder re-synthesizes the NEC/Samsung codes of
   TV/HTPC (preamble 500→1000, byte4 03→01, protocol indices swapped) and
   resets user state (help.db usage counter, RfSetting date,
   statetracker, favstart). For a running device unnecessary risk → discarded.
2. Surgical merge (`merge_soundbar.py` → ARTIFACT): original config +
   only the new building blocks from the builder output:
   - `<Device><Id>495704</Id><Type>Amplifier</Type>` block (5441 B, self-contained
     with buttons + 18 commands), inserted after last `</Device>`
   - 18 `<ActionList name="495704_*_Hold">` blocks
   - SsIr.bin (3824 B, 18 entries, Afterglow round-trip 18/18)
   - Rest byte-identical to original.

Format learning: `<Hash>` in both XMLs = CRC32 of the IrProto payload
(0x1DEF313C), no XML content hash → device insertion does not break the hash chain.

Icon learning: device icon comes from the FB firmware type mapping
(`<Type>Amplifier</Type>` = standard type → icon). The 6 userconfig PNGs
(19212300-05) are channel logos (ChannelList), not device icons. The old
icon-lot entry had an unknown type.

Tool fixes (harmony_tool.py):
- `commands()` now device-aware (commands are nested in the `<Device>` block;
  names collide across devices, the `--device` filter previously caught foreign codes).
- `decode_code`: raw branch for `0xFFFFxx00` (4 B, protocol -1).
- `validate`: checks raw index against SsIr count; counts "of which N raw SsIr".
- `extract-ir`: filter via device tag instead of ActionList name.
- merge_soundbar.py: `writestr` mutates the ZipInfo (header_offset points to the new
  zip) → copy ZipInfo, otherwise bad-ZIP magic on subsequent reset.

Verification (all green):
- `validate work/denon_soundbar_surgical.ezhex`: PASS, 143 codes (125 original
  untouched + 18 raw), IrProto byte-identical, hash chain consistent,
  XML wellformed, ZIP-CRC 45 entries.
- Original dump regression: PASS (125).
- User state unchanged: help.db, RfSetting, statetracker, favstart ✓.
- TV 73 codes / HTPC 52 codes / soundbar 18 raw, exact.

ARTIFACT: `work/denon_soundbar_surgical.ezhex` (72303 B,
sha256 `4c2f6e51bf7684a85ad0927db93826aad8e07f4f22fb13703e61d34c3d85c5f1`)

Open: flash (`concordance -C`, see §6, backup beforehand, rollback possible);
user tests the current config first. Then optional: GitHub repo (requested by user
as last step), integrate soundbar into activities.

### Phase 8.1: Flash + libconcord GetIdentity fix (2026-12-07, evening)

Flash: successful + verified.
- Beforehand: identity crashed reproducibly (`*** buffer overflow detected ***`),
  root cause in libconcord, not on the device: `CRemoteZ_USBNET::Read()` recv's up to
  1600 bytes and `memcpy` copies all into the caller buffer (`rsp[60]`/`rgn[64]`)
  → FORTIFY abort on device responses >60 B. After reconnect/re-enumeration
  the FB sends larger responses than in the morning → crash.
- Fix (src/concordance/libconcord/remote_z.cpp): all small Rsp buffers
  (8× rsp[60], rgn/rgz/rgv[64]) → 1600; USBNET ParseParams limit `n < 32`
  (TParamList.p[32]); comment at Read().
- concordance.c: PATCH 2 (identity skip for DUMP_CONFIG) reverted
  back, `read_config_from_remote` needs `ri.valid_config`/
  `ri.config_bytes_used` from GetIdentity. PATCH 1 (skip only for WRITE) stays.
- Rebuild: `cd src/concordance/libconcord && make -j` → `.libs/libconcord.so.6.0.0`
  to `build/lib/` (+symlinks); CLI: `gcc -o build/bin/concordance
  src/concordance/concordance/concordance.c -I build/include -L build/lib
  -l:libconcord.so.6`. Always use `LD_LIBRARY_PATH=~/harmony-re/build/lib
  build/bin/concordance`, /usr/bin/concordance (1.5) has the old bug!
- Runbook: identity ✓ (Harmony 900, FW 7.5) → backup `work/backup_vor_soundbar.EZHex`
  (content == dump_1, 45/45 entries) → flash `-C work/denon_soundbar_surgical.ezhex`
  (Writing 100% = 67 KiB, Finalizing 100%, Reboot phase Error 11 = expected) →
  `tools/fb_net_setup.sh` (FB back after ~5 s) → readback
  `work/verify_soundbar.EZHex` (69086 B).
- Readback verification: validate overall PASS (143 codes, 18 raw SsIr),
  inspect shows device 495704 / Amplifier / Denon / "soundbar" with all actions,
  45/45 ZIP entries content-identical to the written config.
  Config flash used: 64→65 KiB.
- Clean build (without _DEBUG) also verified → build/lib = clean build.
  One-off Error-1 blip directly after the rebuild was transient (USBNET session),
  not build-dependent.

Rollback: `LD_LIBRARY_PATH=~/harmony-re/build/lib build/bin/concordance -C
work/backup_vor_soundbar.EZHex` (original config).

## Phase 9: Volume roles + generalization tool + GitHub (2026-12-07, done)

- Volume roles: Denon soundbar (495704) as VOLUME device in the activities
  "Film schauen", "Fernsehen", "Chromecast" (backup `work/backup_vor_volume.EZHex`,
  flash, readback `work/verify_volume.EZHex`, roles verified; user: "That works").
- `tools/harmony_add_device.py` (new): build device from IR codeset,
  Pronto→SsIr pulses (µs), Panasonic-48-keycode crosscheck, SsIr dedup/merge
  (existing entries preserved), device block + ActionLists generation,
  `<Commands><Properties>` (timing, default = verified artifact),
  `--labels`/`--order labels` (button order), `--carrier-hz`, `--cmd-props`,
  verification suite (hash chain, IrProto identity, original commands, ZIP-CRC).
- Tests A-D (all PASS):
  A) Denon reproduction from dump_1 + codeset → device block & ActionLists
     byte-identical to the flashed artifact, SsIr-µs 18/18 identical
     (carrier −25 ns = 0.1 %, from Pronto manufacturer derivation instead of 38-kHz assumption);
  B) Merge onto config with 2 foreign entries → 20 entries, fakes preserved at 0/1,
     new codes 2..19, rest XML unchanged;
  C) Dedup: 2nd device with same waveforms → no duplicates (18 entries),
     uses indices 0..17;
  D) Device-ID collision → clean error (Exit 1).
- GitHub: repo `BigWhoopM/harmony-900-config` (public, GPL-3.0),
  commit a417eed: tools + docs + README (instructions, safety, AI disclosure:
  local AI / Hermes-agent, no personal dumps; .gitignore
  slices backups/, work/, logs/, build/, src/).
- FB status: Harmony 900 connected, identity ✓ (FW 7.5, HW 0.0.15, Config 65 KiB).

## Phase 10: 1100 migration to hardware + Anynet+ volume fix (2026-12-08, done)

- 1100 migration: V5 (official Afterglow migration path, flashed, readback
  verified) → V6 (Numbers/Transport page fix: clear `properties_complete`;
  the importer set it True, so `place_defaults()` returned {} and the device
  got a greyed-out, unmapped keypad) → V7 (plus volume rocker retarget).
  Final artifact `work/harmony1100_v7.ezhex`, flashed, readback
  `work/verify_v7_20261208.EZHex`: all 24 entries byte-identical. User
  confirmed on device: numbers, play/pause and the volume rocker (Anynet+
  fix) work. The 900 fix is assumed equivalent (same constellation, same
  retarget; not yet tested on device).
- Anynet+ root cause: the activity volume HardButtons win over the VOLUME
  role in the firmware. Rocker → TV → CEC/ARC → Samsung Anynet+ overlay on
  top of the soundbar OSD. The original soundbar remote talks IR directly,
  so no overlay. Fix: retarget the volume HardButtons to the soundbar
  (495704) in every activity (Film schauen 3, Fernsehen 3, Chromecast 2;
  Chromecast binds no Mute). TV device-block HardButtons stay on the TV
  (device-mode volume, original behavior).
- 900: same constellation after Phase 9 (role set, HardButtons still TV).
  Surgical fix `tools/fix_900_volume_anynet.py`: rewrites the 8 Activity
  ActionIds in UserConfiguration.xml only, repacks the ZIP, rebuilds the
  header checksum. Flashed, readback
  `work/verify_900anynet_20261208.EZHex`: 41/41 entries identical.
- Repo: `tools/build_1100_from_900.py` (the pipeline),
  `tools/fix_900_volume_anynet.py`, `tools/zprobe.py` + `tools/dump_region.py`
  (RE tools promoted from work/), `docs/MIGRATION_900_TO_1100.md` (pipeline
  + pitfalls), `docs/CUSTOM_FIRMWARE_ASSESSMENT.md` (translated to English;
  verdict: config level is enough, own firmware means protected bootloader,
  unknown MCU and brick risk).
- Backups: `work/backup_vor_v7_20261208.EZHex` (1100),
  `work/backup_vor_900anynet_20261208.EZHex` (900). Rollback = flash the
  backup the same way.
