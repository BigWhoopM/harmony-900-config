#!/usr/bin/env python3
"""Build the Denon DHT-S216 soundbar as an SsIr raw-data device in the Harmony-900 config.

Waveform source: Logitech archive (harmonic-afterglow/harmony-ir-archive),
codeset 1404741dc0e62ef5, 18 commands "Panasonic 48 Bit" (= Kaseikyo) with Pronto hex.
The Pronto pairs are transcribed 1:1 into µs (unit = carrier period
0.2412µs * 109 = 26.2908µs) and entered as a raw SsIr waveform - NO
IrProto block, NO self-built code structure. Protocol index stays untouched.

Pipeline (Afterglow, headless): ezhex.unpack -> importer.build_project ->
add device -> ConfigBuildService.build -> verification.

Usage:  python3 tools/build_soundbar.py [--out work/denon_soundbar.ezhex]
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
CODESET_KEY = "1404741dc0e62ef5"      # DHT-S216 (Logitech archive, device 495704)
DEVICE_ID = "495704"                  # archive id of the DHT-S216
UNIT_US = 0.2412 * 0x6D               # 26.2908 µs = carrier period (38 kHz)

# German button labels (order = order on the device page)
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
    """Pronto hex -> (µs pulses, reconstructed 48-bit value, MSB-first).

    Framing (verified against all 18 commands + protocol definition):
    Header word[4]/[5] = leader mark/space in carrier periods, then 48 data pairs
    (mark always 16, space 16 = bit 0 / 49 = bit 1), last pair = trailer
    (16, 2799). Pair 0 = bit 47 (MSB).
    """
    words = [int(w, 16) for w in pronto.split()]
    leader_mark, leader_space = words[4], words[5]
    flat = words[6:]
    pairs = [(flat[2 * i], flat[2 * i + 1]) for i in range(len(flat) // 2)]
    assert len(pairs) == 49, f"expected 49 pairs, got {len(pairs)}"

    pulses = [round(leader_mark * UNIT_US), -round(leader_space * UNIT_US)]
    value = 0
    for mark, space in pairs[:-1]:                      # 48 data bits
        assert mark == 16, f"unexpected mark {mark}"
        bit = 1 if space == 49 else 0
        assert space in (16, 49), f"unexpected space {space}"
        value = (value << 1) | bit
        pulses += [round(mark * UNIT_US), -round(space * UNIT_US)]
    mark, space = pairs[-1]                             # trailer
    assert (mark, space) == (16, 2799), f"unexpected trailer {mark},{space}"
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
            raise SystemExit(f"{name}: reconstruction {value:012X} != KeyCode {expected:012X}")
        cmds.append({"name": name, "label": label, "pulses": pulses,
                     "value": expected})
    if len(cmds) != 18:
        raise SystemExit(f"expected 18 commands, got {len(cmds)}")
    return cmds


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE / "work" / "denon_soundbar.ezhex"))
    ap.add_argument("--keep-tree", action="store_true")
    args = ap.parse_args()

    cmds = load_commands()
    print(f"Codeset loaded: {len(cmds)} commands, all MSB-first reconstructions OK")

    # --- Import of the original config ---
    work = HERE / "work" / "build_soundbar"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    tree = work / "tree"
    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.unpack(str(DUMP), str(tree))
    project = importer.build_project(str(tree))
    project.setdefault("settings", {})["out_file"] = args.out
    print(f"Import OK: {len(project.get('devices') or [])} devices, "
          f"remote={project['settings'].get('remote')}")

    # --- Add DHT-S216 as waveform device ---
    signals = {c["name"]: ir_signal.waveform(
        c["pulses"], name=c["name"], carrier_hz=38000) for c in cmds}
    device = {
        "schema": "afterglow-project-device/1",
        "id": DEVICE_ID,
        "label": "Soundbar",
        "type": "Amplifier",                 # -> FB icon "Amplifier" (type 19)
        "mfr": "Denon",
        "model": "DHT-S216",
        "commands": [[c["name"], c["label"], "", "", None] for c in cmds],
        "signals": signals,
        "inputs": INPUTS,
    }
    project.setdefault("devices", []).append(device)

    # --- Build ---
    out = Path(args.out)
    with contextlib.redirect_stdout(io.StringIO()) as log:
        build_service.ConfigBuildService(AG_SRC.parent, lambda m: None).build(project)
    print(f"Build OK: {out}")

    # --- Verification ---
    vtree = work / "verify"
    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.unpack(str(out), str(vtree))

    # 1) IrProto.bin must be byte-identical
    orig_proto = (tree / "userconfig" / "IrProto.bin").read_bytes()
    new_proto = (vtree / "userconfig" / "IrProto.bin").read_bytes()
    print(f"IrProto.bin identical to original: {orig_proto == new_proto}")

    # 2) SsIr.bin: 18 entries, decode and compare waveforms
    ssir_path = vtree / "userconfig" / "SsIr.bin"
    entries = ssir.parse(ssir_path.read_bytes())
    print(f"SsIr.bin: {len(entries)} entries")
    ok = 0
    for c in cmds:
        sig = ir_signal.normalise(signals[c["name"]])
        blob = ssir.encode_capture(sig)
        if blob in entries:
            idx = entries.index(blob)
            ok += 1
    print(f"SsIr entries verified (round-trip): {ok}/18")

    # 3) XML: device, type, commands with Protocol -1 and 0xFFFF codes
    xml_name = [n for n in zipfile.ZipFile(out).namelist() if "UserConfiguration" in n]
    xml = zipfile.ZipFile(out).read(xml_name[0]).decode("utf-8")
    m = re.search(r'<Device><Id>%s</Id><Type>(\w+)</Type>' % DEVICE_ID, xml)
    print(f"Device in XML: {bool(m)}, Type={m.group(1) if m else '?'}")
    raw_cmds = re.findall(r'<Command><Name>(\w+)</Name><Data><Protocol>(-?\d+)</Protocol>'
                          r'<Code>(0xFFFF[0-9A-Fa-f]{2}00)</Code>', xml)
    print(f"Raw commands in XML: {len(raw_cmds)}/18 "
          f"(all Protocol=-1: {all(p == '-1' for _, p, _ in raw_cmds)})")

    # 4) Original devices/activities untouched?
    for did in ("92248467", "57319129"):
        print(f"Original device {did} still in XML: {('<Id>%s</Id>' % did) in xml}")
    print(f"Activities: {xml.count('<Activity>')}")

    if not args.keep_tree:
        pass  # Tree kept for inspection
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
