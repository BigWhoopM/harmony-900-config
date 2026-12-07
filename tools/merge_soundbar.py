#!/usr/bin/env python3
"""Chirurgischer Merge: DHT-S216 Soundbar in die ORIGINAL-Config.

Warum nicht der komplette Builder-Output? Der Afterglow-Builder re-synthetisiert
die NEC/Samsung-Codes der bestehenden Geräte (Präambel 500->1000, byte4 03->01,
Protokoll-Indizes getauscht) und setzt help.db/RfSetting/Statetracker zurück.
Da die FB mit den Original-Codes bereits läuft, wird nichts daran geändert.

Der Merge nimmt stattdessen NUR die neu erzeugten Bausteine aus dem Builder-Output
und setzt sie in die Original-Config ein:
  1. <Device><Id>495704</Id>...Amplifier...</Device>  (selten-contained: Buttons +
     18 Commands mit <Protocol>-1</Protocol> + 0xFFFFxx00-Codes)
  2. 18 <ActionList name="495704_*_Hold">-Blöcke
  3. userconfig/SsIr.bin (18 Wellenformen, per Afterglow ssir round-trip-verifiziert)

Unverändert (byte-identisch zum Original): IrProto.bin (=> <Hash> in beiden XMLs
bleibt gültig: Hash = CRC32 des IrProto-Payloads), alle TV/HTPC-Codes, help.db,
XmlUserRfSetting, system_statetracker, system_favstart, Images, alle platformconfig-
Dateien. ZIP-Repack erhält die ZipInfo-Einträge (Kompression/Zeitstempel/Extra).
EZHex-Wrapper via write_ezhex (RI-Werte aus dem Original-Dump).

Aufruf: python3 tools/merge_soundbar.py [--out work/denon_soundbar_surgical.ezhex]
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
BUILT = HERE / "work" / "build_soundbar" / "final_verify"     # Builder-Output (extrahiert)
DEVICE_ID = "495704"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "work" / "denon_soundbar_surgical.ezhex"))
    args = ap.parse_args()

    cfg = HarmonyConfig(str(ORIG))

    # --- Bausteine aus dem Builder-Output ------------------------------------
    xml_built = (BUILT / "userconfig" / "UserConfiguration.xml").read_text(encoding="utf-8")
    i = xml_built.find(f"<Device><Id>{DEVICE_ID}</Id>")
    if i < 0:
        raise SystemExit("Soundbar-Device-Block im Builder-Output nicht gefunden")
    j = xml_built.find("</Device>", i) + len("</Device>")
    device_block = xml_built[i:j]
    if device_block.count("<Protocol>-1</Protocol>") != 18:
        raise SystemExit("Device-Block enthält nicht 18 Raw-Commands")

    al_built = (BUILT / "userconfig" / "ActionLists.xml").read_text(encoding="utf-8")
    action_blocks = re.findall(
        r'<ActionList name="%s_[^"]+">.*?</ActionList>' % DEVICE_ID, al_built, re.S)
    if len(action_blocks) != 18:
        raise SystemExit(f"erwartet 18 ActionLists, gefunden {len(action_blocks)}")

    ssir_new = (BUILT / "userconfig" / "SsIr.bin").read_bytes()
    n_entries = len(ssir.parse(ssir_new))
    if n_entries != 18:
        raise SystemExit(f"SsIr.bin hat {n_entries} Einträge (erwartet 18)")
    print(f"Bausteine: Device-Block {len(device_block)} B, "
          f"{len(action_blocks)} ActionLists, SsIr {len(ssir_new)} B / {n_entries} Entries")

    # --- String-Surgery in die Original-XMLs ----------------------------------
    user_xml = cfg.user_xml
    anchor = user_xml.rfind("</Device>")
    if anchor < 0:
        raise SystemExit("</Device>-Anker nicht gefunden")
    at = anchor + len("</Device>")
    user_xml = user_xml[:at] + device_block + user_xml[at:]

    actions_xml = cfg.actions_xml
    anchor = actions_xml.rfind("</ActionList>")
    if anchor < 0:
        raise SystemExit("</ActionList>-Anker nicht gefunden")
    at = anchor + len("</ActionList>")
    actions_xml = actions_xml[:at] + "".join(action_blocks) + actions_xml[at:]

    # XML-Wellformedness vor dem Packen
    ET.fromstring(user_xml)
    ET.fromstring(actions_xml)

    # --- ZIP neu packen (ZipInfo erhalten, 3 Einträge ersetzt) ------------------
    # ACHTUNG: writestr MUTIERT das übergebene ZipInfo (header_offset/size/CRC zeigen
    # danach auf das NEUE Zip) - die ZipInfo-Objekte von cfg.zf müssen kopiert werden,
    # sonst sind spätere Reads über cfg.zf verstellt (Bad magic number).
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
        raise SystemExit(f"{replaced} von 3 Einträgen ersetzt")

    # --- EZHex-Wrapper (RI-Werte aus dem Original) -------------------------------
    zip_bytes = out_zip.read_bytes()
    write_ezhex(zip_bytes, args.out, ref_ezhex=str(ORIG))
    print(f"Geschrieben: {args.out} ({Path(args.out).stat().st_size} Bytes)")

    # --- Verifikation -------------------------------------------------------------
    cfg2 = HarmonyConfig(args.out)
    chain = cfg2.protocol_cache_hash()
    print(f"Hash-Kette (IrProto-CRC == XML-Hash): {chain['consistent']} "
          f"(stored={chain['stored']}, calc={chain['calc']})")

    # IrProto byte-identisch?
    orig_proto = cfg.zf.read("userconfig/IrProto.bin")
    new_proto = cfg2.zf.read("userconfig/IrProto.bin")
    print(f"IrProto.bin byte-identisch: {orig_proto == new_proto}")

    # Alle Original-Codes unangetastet?
    orig_cmds = {(c["name"], c["protocol"], c["code"].upper()) for c in cfg.commands()}
    new_cmds = {(c["name"], c["protocol"], c["code"].upper()) for c in cfg2.commands()}
    missing = orig_cmds - new_cmds
    added = new_cmds - orig_cmds
    print(f"Original-Codes: {len(orig_cmds)}, davon erhalten: {len(orig_cmds) - len(missing)}")
    print(f"Neue Codes: {len(added)} (alle Raw: "
          f"{all(c[1] == -1 or c[2].startswith('0xFFFF') for c in added)})")

    # SsIr + XML-Checks
    entries = ssir.parse(cfg2.zf.read("userconfig/SsIr.bin"))
    print(f"SsIr-Entries im Final: {len(entries)}")
    xml2 = cfg2.user_xml
    print(f"Soundbar-Gerät: {('<Id>%s</Id>' % DEVICE_ID) in xml2}, "
          f"Type Amplifier: {'<Type>Amplifier</Type>' in xml2}")
    print(f"TV/HTPC intact: {('<Id>92248467</Id>' in xml2, '<Id>57319129</Id>' in xml2)}")
    print(f"Aktivitäten: {xml2.count('<Activity>')} (Original: {cfg.user_xml.count('<Activity>')})")

    # Nutzer-Zustandsdateien unangetastet?
    for f in ("platformconfig/help.db", "platformconfig/XmlUserRfSetting.xml",
              "platformconfig/system_statetracker.dat", "platformconfig/system_favstart.dat"):
        same = cfg.zf.read(f) == cfg2.zf.read(f)
        print(f"unverändert {f}: {same}")

    ET.fromstring(cfg2.user_xml)
    ET.fromstring(cfg2.actions_xml)
    print("XML wellformed: OK")
    out_zip.unlink(missing_ok=True)   # Zwischen-zip aufräumen
    return 0


if __name__ == "__main__":
    raise SystemExit(main())