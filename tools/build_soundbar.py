#!/usr/bin/env python3
"""Denon DHT-S216 Soundbar als SsIr-Rohdatengerät in die Harmony-900-Config bauen.

Quelle der Wellenformen: Logitech-Archiv (harmonic-afterglow/harmony-ir-archive),
Codeset 1404741dc0e62ef5, 18 Befehle "Panasonic 48 Bit" (= Kaseikyo) mit Pronto-Hex.
Die Pronto-Paare werden 1:1 in µs-Umsetzung transkribiert (Einheit = Trägerperiode
0.2412µs * 109 = 26.2908µs) und als rohe SsIr-Wellenform eingetragen - KEIN
IrProto-Block, KEINE selbstgebaute Code-Struktur. Protocol-Index bleibt unangetastet.

Pipeline (Afterglow, headless): ezhex.unpack -> importer.build_project ->
Gerät ergänzen -> ConfigBuildService.build -> Verifikation.

Aufruf:  python3 tools/build_soundbar.py [--out work/denon_soundbar.ezhex]
"""
from __future__ import annotations

import argparse
import contextlib
import gzip
import io
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent          # ~/harmony-re
AG_SRC = HERE / "work" / "afterglow-src" / "src"
sys.path.insert(0, str(AG_SRC))

from afterglow import build_service, ezhex, importer, ir_signal   # noqa: E402
from afterglow.backends.harmony_pk import ssir                    # noqa: E402

DUMP = HERE / "backups" / "dump_1.ezhex"
CODESET = HERE / "work" / "ag_cs140.json.gz"
CODESET_KEY = "1404741dc0e62ef5"      # DHT-S216 (Logitech-Archiv, Device 495704)
DEVICE_ID = "495704"                  # Archiv-Id der DHT-S216
UNIT_US = 0.2412 * 0x6D               # 26.2908 µs = Trägerperiode (38 kHz)

# Deutsche Button-Labels (Reihenfolge = Reihenfolge auf der Geräte-Seite)
LABELS = [
    ("PowerToggle",   "Ein-/Ausschalten"),
    ("VolumeUp",      "Lauter"),
    ("VolumeDown",    "Leiser"),
    ("Mute",          "Stumm"),
    ("InputTv",       "TV"),
    ("InputHdmi",     "HDMI"),
    ("InputAux",      "AUX"),
    ("InputBluetooth", "Bluetooth"),
    ("BassUp",        "Bass +"),
    ("BassDown",      "Bass -"),
    ("MovieMode",     "Movie"),
    ("MusicMode",     "Music"),
    ("NightMode",     "Night"),
    ("Pure",          "Pure"),
    ("DTSVirtualX",   "DTS Virtual:X"),
    ("DialogLow",     "Dialog -"),
    ("DialogMedium",  "Dialog M"),
    ("DialogHigh",    "Dialog +"),
]
INPUTS = [["TV", "InputTv"], ["HDMI", "InputHdmi"],
          ["AUX", "InputAux"], ["Bluetooth", "InputBluetooth"]]


def pronto_to_pulses(pronto: str) -> tuple[list[int], int]:
    """Pronto-Hex -> (µs-Pulse, rekonstruierter 48-Bit-Wert, MSB-first).

    Framing (verifiziert gegen alle 18 Befehle + Protokoll-Definition):
    Header-Word[4]/[5] = Leader-Mark/-Space in Trägerperioden, danach 48 Datenpaare
    (Mark immer 16, Space 16 = Bit 0 / 49 = Bit 1), letztes Paar = Trailer
    (16, 2799). Pair 0 = Bit 47 (MSB).
    """
    words = [int(w, 16) for w in pronto.split()]
    leader_mark, leader_space = words[4], words[5]
    flat = words[6:]
    pairs = [(flat[2 * i], flat[2 * i + 1]) for i in range(len(flat) // 2)]
    assert len(pairs) == 49, f"erwartet 49 Paare, bekommen {len(pairs)}"

    pulses = [round(leader_mark * UNIT_US), -round(leader_space * UNIT_US)]
    value = 0
    for mark, space in pairs[:-1]:                      # 48 Datenbits
        assert mark == 16, f"unerwartetes Mark {mark}"
        bit = 1 if space == 49 else 0
        assert space in (16, 49), f"unerwarteter Space {space}"
        value = (value << 1) | bit
        pulses += [round(mark * UNIT_US), -round(space * UNIT_US)]
    mark, space = pairs[-1]                             # Trailer
    assert (mark, space) == (16, 2799), f"unerwarteter Trailer {mark},{space}"
    pulses += [round(mark * UNIT_US), -round(space * UNIT_US)]
    return pulses, value


def load_commands() -> list[dict]:
    with gzip.open(CODESET, "rt", encoding="utf-8") as fh:
        cs = json.load(fh)[CODESET_KEY]
    by_name = {c["Name"]: c for c in cs}
    cmds = []
    for name, label in LABELS:
        c = by_name[name]
        pulses, value = pronto_to_pulses(c["pronto"])
        expected = int(re.search(r"0x([0-9A-Fa-f]+)", c["KeyCode"]).group(1), 16)
        if value != expected:
            raise SystemExit(f"{name}: Rekonstruktion {value:012X} != KeyCode {expected:012X}")
        cmds.append({"name": name, "label": label, "pulses": pulses,
                     "value": expected})
    if len(cmds) != 18:
        raise SystemExit(f"erwartet 18 Befehle, bekommen {len(cmds)}")
    return cmds


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "work" / "denon_soundbar.ezhex"))
    ap.add_argument("--keep-tree", action="store_true")
    args = ap.parse_args()

    cmds = load_commands()
    print(f"Codeset geladen: {len(cmds)} Befehle, alle MSB-first-Rekonstruktionen OK")

    # --- Import der Original-Config -------------------------------------------
    work = HERE / "work" / "build_soundbar"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    tree = work / "tree"
    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.unpack(str(DUMP), str(tree))
    project = importer.build_project(str(tree))
    project.setdefault("settings", {})["out_file"] = args.out
    print(f"Import OK: {len(project.get('devices') or [])} Geräte, "
          f"remote={project['settings'].get('remote')}")

    # --- DHT-S216 als Wellenform-Gerät ergänzen --------------------------------
    signals = {c["name"]: ir_signal.waveform(
        c["pulses"], name=c["name"], carrier_hz=38000) for c in cmds}
    device = {
        "schema": "afterglow-project-device/1",
        "id": DEVICE_ID,
        "label": "Soundbar",
        "type": "Amplifier",                 # -> FB-Icon "Amplifier" (Typ 19)
        "mfr": "Denon",
        "model": "DHT-S216",
        "commands": [[c["name"], c["label"], "", "", None] for c in cmds],
        "signals": signals,
        "inputs": INPUTS,
    }
    project.setdefault("devices", []).append(device)

    # --- Bauen ------------------------------------------------------------------
    out = Path(args.out)
    with contextlib.redirect_stdout(io.StringIO()) as log:
        build_service.ConfigBuildService(AG_SRC.parent, lambda m: None).build(project)
    print(f"Build OK: {out}")

    # --- Verifikation ------------------------------------------------------------
    vtree = work / "verify"
    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.unpack(str(out), str(vtree))

    # 1) IrProto.bin muss byte-identisch sein
    orig_proto = (tree / "userconfig" / "IrProto.bin").read_bytes()
    new_proto = (vtree / "userconfig" / "IrProto.bin").read_bytes()
    print(f"IrProto.bin identisch zum Original: {orig_proto == new_proto}")

    # 2) SsIr.bin: 18 Einträge, Wellenformen decodieren und vergleichen
    ssir_path = vtree / "userconfig" / "SsIr.bin"
    entries = ssir.parse(ssir_path.read_bytes())
    print(f"SsIr.bin: {len(entries)} Einträge")
    ok = 0
    for c in cmds:
        sig = ir_signal.normalise(signals[c["name"]])
        blob = ssir.encode_capture(sig)
        if blob in entries:
            idx = entries.index(blob)
            ok += 1
    print(f"SsIr-Entries verifiziert (Round-Trip): {ok}/18")

    # 3) XML: Gerät, Type, Commands mit Protocol -1 und 0xFFFF-Codes
    xml_name = [n for n in zipfile.ZipFile(out).namelist() if "UserConfiguration" in n]
    xml = zipfile.ZipFile(out).read(xml_name[0]).decode("utf-8")
    m = re.search(r'<Device><Id>%s</Id><Type>(\w+)</Type>' % DEVICE_ID, xml)
    print(f"Device im XML: {bool(m)}, Type={m.group(1) if m else '?'}")
    raw_cmds = re.findall(r'<Command><Name>(\w+)</Name><Data><Protocol>(-?\d+)</Protocol>'
                          r'<Code>(0xFFFF[0-9A-Fa-f]{2}00)</Code>', xml)
    print(f"Raw-Commands im XML: {len(raw_cmds)}/18 "
          f"(alle Protocol=-1: {all(p == '-1' for _, p, _ in raw_cmds)})")

    # 4) Original-Geräte/Aktivitäten unberührt?
    for did in ("92248467", "57319129"):
        print(f"Ursprüngliches Gerät {did} noch im XML: {('<Id>%s</Id>' % did) in xml}")
    print(f"Aktivitäten: {xml.count('<Activity>')}")

    if not args.keep_tree:
        pass  # Tree bleibt für Inspektion
    return 0


if __name__ == "__main__":
    raise SystemExit(main())