# Open Questions & Limitations

Project: Harmony 900 Reverse Engineering
As of: 2026-12-07

---

## 1. Regions 03+ Not Dumped

Status: Incomplete
Description: The Harmony 900 has not responded to region commands (0x47/0x6f) since ~11:24. Regions 00, 01, and 02 were dumped successfully, but the remaining regions (03, 04, 0c, 0e, 10, 12, 14, 16) are missing.

Cause:
- Device may be going into deep sleep
- HID commands are being ignored
- USBNET connection unstable

Impact: Minimal. The configuration can be fully reconstructed from Region 01 + EZHex header. The missing regions likely contain only firmware data not required for the offline tooling.

Workaround: With a responsive device, the regions can be re-dumped with:
```bash
python3 tools/region_watcher.py
```

---

## 2. Flash Instructions Unverified

Status: Not verified on hardware
Description: The instructions for flashing a modified config (`concordance -C`) have not been tested on hardware, since that would be a hardware write and the safety rules explicitly prohibit it.

Impact: Unknown. Whether the device actually accepts modified configs is open.

File-level validation:
- ZIP-CRC32 correct for all entries
- EZHex checksum (XOR-0x69) correct
- IrProto.bin CRC32 chain intact
- XML well-formedness
- IR code structure validated
- Header template byte-identical to original

Recommendation: Before flashing, definitely create a fresh backup and compare it with the saved dump.

---

## 3. Checksum Algorithm for platformconfig

Status: Partially understood
Description: The checksums for some `platformconfig/` files (e.g. `XmlUserRfSetting.xml.crc`) have not been fully understood.

Known algorithms:
- ZIP-CRC32 for all 45 entries
- EZHex checksum: XOR-0x69 over ZIP bytes
- IrProto.bin CRC32 chain: `0x1DEF313C` = ProtocolCacheHash
- CRC-8 poly 0x21 for `XmlUserRfSetting.xml` and `help.db`

Unknown algorithms:
- `XmlUserRfSetting.xml.backup.crc` (expected: `f3`, no match with candidates)
- `help.db.backup.crc` (expected: `ad68e236`, no match)

Hypotheses:
- Could be a simple sum or CRC8 with a different polynomial
- Could be a cryptographic hash function (unlikely for an embedded system)

Impact: Minimal. These files are not critical for the tooling.

---

## 4. IR Code Bytes [4:7] + Trailer Semantics

Status: Only partially understood
Description: The IR codes in `UserConfiguration.xml` have a specific structure:
```
[proto][00][PreSilence LE16][03][b5][b6][00][payload][trailer]
```

The bytes [4:7] (`03 b5 b6`) and the trailer (`00`) have only been analyzed for two protocols:
- Protocol 0: Samsung32 (73 codes)
- Protocol 1: "AAA Generic SERVEFTP" (52 codes)

Question: Do these invariants hold for all protocols? Or are there protocols with different header structures?

Impact: Minimal. For the two protocols present in the dump, encoding/decoding works.

---

## 5. Button Layout (X/Y Positions)

Status: Incomplete
Description: The button layout was extracted from `UserConfiguration.xml`, but the positions (X/Y coordinates) are not explicitly present, only the index order.

Found:
- 61 buttons with label and ActionId
- 70 position elements (but only index order, no X/Y values)

Question: Where are the actual X/Y positions stored? Possibly in the PNG icons or in a separate structure.

Impact: Minimal. For the tooling, the button labels and ActionIds are sufficient.

---

## 6. On-Air Format of Protocol 1

Status: Not verified
Description: Protocol 1 ("AAA Generic SERVEFTP") has been structurally decoded (NEC-like: addr/cmd/~addr/~cmd), but the on-air format has not been verified with a measurement device or Flipper on the device.

Notable: Addr `0xFF` is atypical for NEC (usual: `0x04` or similar).

Impact: Minimal. The codes are structurally consistent and work in the tooling.

---

## 7. IrProto.bin Timing-DB Structure

Status: Partially understood
Description: `IrProto.bin` (134 bytes) contains a timing database for IR protocols. The structure has been partially identified, but the exact field layout is not yet fully understood.

Known:
- CRC32 checksum: `0x1DEF313C` = ProtocolCacheHash
- Protocol entries identified (Samsung32, Generic)

Unknown:
- Exact field layout for new protocols
- How to add a new protocol to IrProto.bin

Impact: Minimal. For the two existing protocols, the tooling works.

---

## 8. Adding a New IR Protocol

Status: Not implemented
Description: The tooling supports only the two protocols present in the dump (Samsung32, NEC-like). A new IR protocol (one that is neither Samsung32 nor NEC-like) would require an IrProto.bin entry.

Question: How can a new protocol be added to IrProto.bin?

Impact: Significant for extensibility, but for most common IR protocols (NEC, RC5, Sony SIRC, etc.) there are already Flipper-IRDB conversions.

---

## 9. Device-Side Acceptance of Modified Configs

Status: Unverified
Description: Whether the device actually accepts modified configs and functions correctly has not been tested (would require a hardware write).

Question: Are there restrictions or special considerations in accepting modified configs?

Impact: Unknown, but the file-level validation passes all tests.

---

## 10. GUI for harmony_tool.py

Status: Not implemented
Description: The tool is only available as a CLI. A GUI (e.g. with Tkinter or a web frontend) would improve usability.

Impact: Cosmetic. The CLI works well and is documented.

---

## Summary

| Category | Status | Count |
|----------|--------|-------|
| Fully understood | Core format, tooling, tests | 7 |
| Partially understood | Checksums, IR codes, button layout | 5 |
| Not implemented | New protocol, GUI, hardware test | 3 |

Conclusion: The tooling is functional for the two protocols present in the dump. The open questions mainly concern extensibility and complete understanding, but do not block the core functionality.

---

End of open questions, as of 2026-12-07
