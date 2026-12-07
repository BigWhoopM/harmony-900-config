#!/usr/bin/env python3
"""Surgical merge: DHT-S216 soundbar into the ORIGINAL config.

Why not the complete builder output? The Afterglow builder re-synthesizes
the NEC/Samsung codes of the existing devices (preamble 500->1000, byte4 03->01,
protocol indices swapped) and resets help.db/RfSetting/Statetracker.
Since the FB already runs with the original codes, nothing there is changed.

Instead, the merge takes ONLY the newly generated building blocks from the builder output
and inserts them into the original config:
  1. <Device><Id>495704</Id>...Amplifier...</Device>  (self-contained: buttons +
     18 commands with <Protocol>-1</Protocol> + 0xFFFFxx00 codes)
  2. 18 <ActionList name="495704_*_Hold"> blocks
  3. userconfig/SsIr.bin (18 waveforms, round-trip-verified via Afterglow ssir)

Unchanged (byte-identical to the original): IrProto.bin (=> <Hash> in both XMLs
stays valid: Hash = CRC32 of the IrProto payload), all TV/HTPC codes, help.db,
XmlUserRfSetting, system_statetracker, system_favstart, Images, all platformconfig
files. ZIP repack preserves the ZipInfo entries (compression/timestamp/extra).
EZHex wrapper via write_ezhex (RI values from the original dump).

Usage: python3 tools/merge_soundbar.py [--out work/denon_soundbar_surgical.ezhex]
"""
from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "tools"))
sys.path.insert(0, str(HERE / "work" / "afterglow-src" / "src"))

from harmony_tool import HarmonyConfig, write_ezhex          # noqa: E402
from afterglow.backends.harmony_pk import ssir                # noqa: E402

ORIG = HERE / "backups" / "dump_1.ezhex"
BUILT = HERE / "work" / "build_soundbar" / "final_verify"     # builder output (extracted)
DEVICE_ID = "495704"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "work" / "denon_soundbar_surgical.ezhex"))
    args = ap.parse_args()

    cfg = HarmonyConfig(str(ORIG))

    # --- Building blocks from the builder output ---
    xml_built = (BUILT / "userconfig" / "UserConfiguration.xml").read_text(encoding="utf-8")
    i = xml_built.find(f"<Device><Id>{DEVICE_ID}</Id>")
    if i < 0:
        raise SystemExit("Soundbar device block not found in builder output")
    j = xml_built.find("</Device>", i) + len("</Device>")
    device_block = xml_built[i:j]
    if device_block.count("<Protocol>-1</Protocol>") != 18:
        raise SystemExit("Device block does not contain 18 raw commands")

    al_built = (BUILT / "userconfig" / "ActionLists.xml").read_text(encoding="utf-8")
    action_blocks = re.findall(
        r'<ActionList name="%s_[^"]+">.*?</ActionList>' % DEVICE_ID, al_built, re.S)
    if len(action_blocks) != 18:
        raise SystemExit(f"expected 18 ActionLists, found {len(action_blocks)}")

    ssir_new = (BUILT / "userconfig" / "SsIr.bin").read_bytes()
    n_entries = len(ssir.parse(ssir_new))
    if n_entries != 18:
        raise SystemExit(f"SsIr.bin has {n_entries} entries (expected 18)")
    print(f"Building blocks: Device block {len(device_block)} B, "
          f"{len(action_blocks)} ActionLists, SsIr {len(ssir_new)} B / {n_entries} Entries")

    # --- String surgery into the original XMLs ---
    user_xml = cfg.user_xml
    anchor = user_xml.rfind("</Device>")
    if anchor < 0:
        raise SystemExit("</Device> anchor not found")
    at = anchor + len("</Device>")
    user_xml = user_xml[:at] + device_block + user_xml[at:]

    actions_xml = cfg.actions_xml
    anchor = actions_xml.rfind("</ActionList>")
    if anchor < 0:
        raise SystemExit("</ActionList> anchor not found")
    at = anchor + len("</ActionList>")
    actions_xml = actions_xml[:at] + "".join(action_blocks) + actions_xml[at:]

    # XML well-formedness before packing
    ET.fromstring(user_xml)
    ET.fromstring(actions_xml)

    # --- Repack ZIP (ZipInfo preserved, 3 entries replaced) ---
    # WARNING: writestr MUTATES the passed ZipInfo (header_offset/size/CRC then point
    # to the NEW zip) - the ZipInfo objects from cfg.zf must be copied,
    # otherwise later reads via cfg.zf are corrupted (Bad magic number).
    import copy as _copy
    out_zip = Path(args.out).with_suffix(".zip")
    replaced = 0
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in cfg.zf.infolist():
            data = cfg.zf.read(item.filename)
            if item.filename == "userconfig/UserConfiguration.xml":
                data = user_xml.encode("utf-8")
                replaced += 1
            elif item.filename == "userconfig/ActionLists.xml":
                data = actions_xml.encode("utf-8")
                replaced += 1
            elif item.filename == "userconfig/SsIr.bin":
                data = ssir_new
                replaced += 1
            zout.writestr(_copy.copy(item), data)
    if replaced != 3:
        raise SystemExit(f"{replaced} of 3 entries replaced")

    # --- EZHex wrapper (RI values from the original) ---
    zip_bytes = out_zip.read_bytes()
    write_ezhex(zip_bytes, args.out, ref_ezhex=str(ORIG))
    print(f"Wrote: {args.out} ({Path(args.out).stat().st_size} bytes)")

    # --- Verification ---
    cfg2 = HarmonyConfig(args.out)
    chain = cfg2.protocol_cache_hash()
    print(f"Hash chain (IrProto-CRC == XML-Hash): {chain['consistent']} "
          f"(stored={chain['stored']}, calc={chain['calc']})")

    # IrProto byte-identical?
    orig_proto = cfg.zf.read("userconfig/IrProto.bin")
    new_proto = cfg2.zf.read("userconfig/IrProto.bin")
    print(f"IrProto.bin byte-identical: {orig_proto == new_proto}")

    # All original codes untouched?
    orig_cmds = {(c["name"], c["protocol"], c["code"].upper()) for c in cfg.commands()}
    new_cmds = {(c["name"], c["protocol"], c["code"].upper()) for c in cfg2.commands()}
    missing = orig_cmds - new_cmds
    added = new_cmds - orig_cmds
    print(f"Original codes: {len(orig_cmds)}, preserved: {len(orig_cmds) - len(missing)}")
    print(f"New codes: {len(added)} (all raw: "
          f"{all(c[1] == -1 or c[2].startswith('0xFFFF') for c in added)})")

    # SsIr + XML checks
    entries = ssir.parse(cfg2.zf.read("userconfig/SsIr.bin"))
    print(f"SsIr entries in final: {len(entries)}")
    xml2 = cfg2.user_xml
    print(f"Soundbar device: {('<Id>%s</Id>' % DEVICE_ID) in xml2}, "
          f"Type Amplifier: {'<Type>Amplifier</Type>' in xml2}")
    print(f"TV/HTPC intact: {('<Id>92248467</Id>' in xml2, '<Id>57319129</Id>' in xml2)}")
    print(f"Activities: {xml2.count('<Activity>')} (original: {cfg.user_xml.count('<Activity>')})")

    # User state files untouched?
    for f in ("platformconfig/help.db", "platformconfig/XmlUserRfSetting.xml",
              "platformconfig/system_statetracker.dat", "platformconfig/system_favstart.dat"):
        same = cfg.zf.read(f) == cfg2.zf.read(f)
        print(f"unchanged {f}: {same}")

    ET.fromstring(cfg2.user_xml)
    ET.fromstring(cfg2.actions_xml)
    print("XML wellformed: OK")
    out_zip.unlink(missing_ok=True)   # clean up temp zip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
