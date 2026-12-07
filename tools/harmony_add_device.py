#!/usr/bin/env python3
"""harmony_add_device.py — Add a device with raw IR waveforms to a Harmony config.

Standalone: needs only python3 (stdlib) and harmony_tool.py in the same directory.
No Afterglow, no network.

Pipeline:
  1. Load codeset (Logitech-archive JSON[.gz] or custom Pronto-JSON)
  2. Pronto-hex -> µs pulse train (unit = 0.2412µs × pronto word[1])
  3. Encode SsIr waveform entries (carrier period + 15-bit mark/space words)
  4. Build <Device> block + <ActionList> entries (raw commands: Protocol -1,
     Code 0xFFFFxx00 where xx = SsIr entry index)
  5. Surgical merge into the config: device + action lists + SsIr APPEND
     (existing entries — e.g. learned codes — keep their indices), everything
     else stays byte-identical (IrProto.bin => <Hash> chain stays valid)
  6. Verify: hash chain, IrProto identity, original commands preserved,
     index consistency, XML well-formedness

Why raw SsIr instead of protocol blocks (IrProto)?
  - Protocol-agnostic: any Pronto-hex waveform works (NEC, Kaseikyo/Panasonic,
    Samsung, Toshiba, Sharp, ...). No protocol encoder needed.
  - Zero risk to existing devices: IrProto.bin and all parsed codes untouched.
  - Hardware-proven path (Denon DHT-S216, Harmony 900 FW 7.5).

Usage:
  python3 harmony_add_device.py --config DUMP.ezhex --codeset CODESET.json[.gz] \
      --type Amplifier --manufacturer Denon --model DHT-S216 --label Soundbar \
      [--codeset-key KEY] [--device-id ID] [--labels LABELS.json] \
      [--carrier-hz HZ] [--out OUT.ezhex] [--dry-run]

Codeset formats (auto-detected):
  1. Archive bundle:   {"<hexkey>": [ {"Name":..., "pronto":..., "KeyCode":...} ]}
                       -> select with --codeset-key (required if >1 codeset)
  2. Archive codeset:  {"manufacturer":..., "model":..., "globalDeviceId":...,
                        "deviceType":..., "codeset": [ {...} ]}
  3. Custom list:      [ {"Name"/"name":..., "pronto":..., "label"?} ]
                       (build your own from any Pronto-hex source)

Get a backup of your remote config first:
  concordance -c dump.ezhex        (libconcord; see README for the build)
"""
from __future__ import annotations

import argparse
import copy
import gzip
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
import xml.sax.saxutils as saxutils
import zipfile
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harmony_tool import HarmonyConfig, write_ezhex  # noqa: E402

# --- SsIr format (port of Afterglow backends/harmony_pk/ssir.py) -------------
# Payload: [6B prefix][u16 count][u16 entry-starts][entries]
# Entry:   [u32 LE carrier period ns][u16 word count][u16 words]
# Word:    bit15 = mark (carrier on), bits0-14 = duration µs (max 32767).
#          A space longer than 32767µs is written as consecutive space words.
SSIR_PREFIX = bytes.fromhex("010105000001")
SSIR_ENTRY_BIAS = 5
_MARK = 0x8000
_US = 0x7FFF


def ssir_parse(payload: bytes) -> list:
    """Waveform entries in index order. Empty table = no raw IR (normal)."""
    if len(payload) < 8 or payload[:6] != SSIR_PREFIX:
        raise ValueError(f"not an SsIr payload (prefix {payload[:6].hex()})")
    count, = struct.unpack_from("<H", payload, 6)
    if count == 0:
        return []
    starts = [struct.unpack_from("<H", payload, 8 + 2 * i)[0] + SSIR_ENTRY_BIAS
              for i in range(count)]
    bounds = starts + [len(payload)]
    return [payload[bounds[i]:bounds[i + 1]] for i in range(count)]


def ssir_build(entries: list) -> bytes:
    """Entries -> payload. Order is the index order the codes refer to."""
    count = len(entries)
    out = bytearray(SSIR_PREFIX + struct.pack("<H", count))
    position = 8 + 2 * count
    offsets = []
    for entry in entries:
        offsets.append(position - SSIR_ENTRY_BIAS)
        position += len(entry)
    for offset in offsets:
        out += struct.pack("<H", offset)
    for entry in entries:
        out += entry
    return bytes(out)


def _words_for(pulse: int) -> list:
    """One signed µs duration -> SsIr words. Spaces chunk at 32767µs;
    an oversized MARK is an error (no real IR mark is that long)."""
    duration = abs(pulse)
    if pulse > 0:
        if duration > _US:
            raise ValueError(f"mark duration {pulse}µs exceeds 15-bit limit ({_US}µs)")
        return [duration | _MARK]
    words = []
    while duration > 0:
        chunk = min(duration, _US)
        words.append(chunk)
        duration -= chunk
    return words or [0]


def ssir_encode(pulses: list, period_ns: int) -> bytes:
    """µs pulse train + carrier period -> one SsIr entry."""
    words = [w for p in pulses for w in _words_for(p)]
    if len(words) > _US:
        raise ValueError(f"entry needs {len(words)} pulse words; max is {_US}")
    out = bytearray(struct.pack("<I", period_ns))
    out += struct.pack("<H", len(words))
    for w in words:
        out += struct.pack("<H", w)
    return bytes(out)


# --- Pronto-hex -> pulses ------------------------------------------------------
# Pronto header: word[1] = carrier-period multiplier (unit = 0.2412µs × w1),
# word[4]/[5] = leader mark/space in units, word[6:] = mark/space pairs.
# Verified on hardware: Denon DHT-S216 (Kaseikyo, w1=109 -> 26.2908µs, 38kHz).

def pronto_to_pulses(pronto: str):
    """Pronto-hex -> (pulses_µs, period_ns, warnings). Generic transcription."""
    warns = []
    words = [int(w, 16) for w in pronto.split()]
    if len(words) < 8:
        raise ValueError(f"pronto too short ({len(words)} words)")
    w1 = words[1]
    if w1 == 0:
        raise ValueError("pronto word[1] is 0 — cannot derive carrier unit")
    unit_us = 0.2412 * w1
    period_ns = round(unit_us * 1000)

    leader_mark, leader_space = words[4], words[5]
    flat = words[6:]
    if len(flat) % 2:
        raise ValueError(f"pronto data words not pair-aligned ({len(flat)})")
    pairs = [(flat[2 * i], flat[2 * i + 1]) for i in range(len(flat) // 2)]

    pulses = []
    if leader_mark or leader_space:
        pulses += [round(leader_mark * unit_us), -round(leader_space * unit_us)]
    for mark, space in pairs:
        pulses.append(round(mark * unit_us))
        pulses.append(-round(space * unit_us))

    # Plausibility (not fatal — different protocols differ wildly)
    for p in pulses:
        if p > 20000:
            warns.append(f"mark {p}µs unusually long")
        elif 0 < p < 100:
            warns.append(f"mark {p}µs unusually short")
    if len(warns) > 2:
        warns = warns[:2] + [f"… {len(warns) - 2} more"]
    return pulses, period_ns, warns


def panasonic48_check(words: list, keycode: str):
    """Optional KeyCode cross-check for the Panasonic-48-bit (Kaseikyo) framing:
    49 pairs, mark==16, space 16=0/49=1, trailer (16,2799), MSB-first.
    Returns (value, expected, ok) or None if the framing does not apply."""
    m = re.search(r"0x([0-9A-Fa-f]{4,16})", keycode or "")
    if not m:
        return None
    flat = words[6:]
    if len(flat) != 98:
        return None
    pairs = [(flat[2 * i], flat[2 * i + 1]) for i in range(49)]
    if any(mk != 16 for mk, _ in pairs):
        return None
    if any(sp not in (16, 49) for _, sp in pairs[:-1]):
        return None
    if pairs[-1] != (16, 2799):
        return None
    value = 0
    for _, sp in pairs[:-1]:
        value = (value << 1) | (1 if sp == 49 else 0)
    expected = int(m.group(1), 16)
    return value, expected, value == expected


# --- Codeset loading -----------------------------------------------------------

def load_codeset(path: str, key: str | None):
    """-> (commands, metadata). Accepts archive bundles, archive codesets,
    and custom [{Name, pronto}] lists."""
    p = Path(path)
    opener = gzip.open if p.suffix == ".gz" else open
    with opener(p, "rt", encoding="utf-8") as fh:
        data = json.load(fh)

    meta: dict = {}
    cmds_raw = None
    if isinstance(data, dict):
        if isinstance(data.get("codeset"), list) or isinstance(data.get("commands"), list):
            for k in ("manufacturer", "model", "globalDeviceId", "deviceType"):
                if data.get(k):
                    meta[k] = data[k]
            cmds_raw = data.get("codeset") or data.get("commands")
        else:
            keys = [k for k, v in data.items() if isinstance(v, list)]
            if not keys:
                raise ValueError("codeset JSON: no command list found")
            if key is None:
                if len(keys) == 1:
                    key = keys[0]
                else:
                    raise ValueError(f"bundle has {len(keys)} codesets — pass --codeset-key "
                                     f"(e.g. {keys[0]}…)")
            elif key not in data:
                raise ValueError(f"--codeset-key {key} not in bundle (have: {', '.join(keys)})")
            cmds_raw = data[key]
            meta["codeset_key"] = key
    elif isinstance(data, list):
        cmds_raw = data
    else:
        raise ValueError("codeset JSON: unsupported top-level structure")

    cmds = []
    for c in cmds_raw:
        name = c.get("Name") or c.get("name")
        pronto = c.get("pronto") or c.get("Pronto")
        if not name or not pronto:
            raise ValueError(f"command without Name/pronto: {c!r:.80}")
        cmds.append({
            "name": name,
            "pronto": pronto,
            "keycode": c.get("KeyCode") or c.get("keycode"),
            "label": c.get("label") or c.get("Label"),
        })
    if not cmds:
        raise ValueError("codeset is empty")
    return cmds, meta


# --- XML builders ---------------------------------------------------------------

def esc(s: str) -> str:
    return saxutils.escape(str(s))


def input_value(cmd_name: str) -> str:
    """InputTv -> TV, InputHdmi -> HDMI, InputBluetooth -> Bluetooth.
    Short alphabetic remainders are acronyms (upper); longer ones are words."""
    rest = cmd_name[len("Input"):]
    if not rest:
        return ""
    if len(rest) <= 6 and rest.isalpha():
        return rest.upper()
    return rest[:1].upper() + rest[1:]


# Timing-Parameter der Command-Gruppe (XML <Commands><Properties>).
# Defaults = verifiziertes Artefakt (geflasht, funktioniert); s. FORMAT_SPEC §5.
DEFAULT_CMD_PROPS = [("PressPreSilence", "1000"), ("PressInterKey", "500"),
                     ("HoldPreSilence", "50"), ("HoldInterKey", "100")]


def build_device_block(devid, dtype, mfr, model, label, commands, codes, cmd_props=None):
    """commands: [(name, button_label)], codes: [(name, ssir_index)] in order."""
    buttons = "".join(
        f"<Button><Label>{esc(lbl)}</Label><Position>{i}</Position>"
        f"<ActionId>{devid}_{name}_Hold</ActionId></Button>"
        for i, (name, lbl) in enumerate(commands))
    inputs = [(name, input_value(name)) for name, _ in commands
              if name.startswith("Input") and name != "Input"]
    if inputs:
        values = "".join(f"<Value>{esc(v)}</Value>" for _, v in inputs)
        sets = "".join(
            f"<SetAction><Action><Target>Device</Target><Operation>"
            f"<Name>SendCommand</Name><Parameter name=\"DeviceId\">{devid}</Parameter>"
            f"<Parameter name=\"Command\">{esc(name)}</Parameter>"
            f"<Parameter name=\"Modifier\">Press</Parameter></Operation></Action>"
            f"<Name>{esc(v)}</Name></SetAction>"
            for name, v in inputs)
        states = (f"<States><State><Id>Input</Id>{values}"
                  f"<DiscreteActions>{sets}</DiscreteActions></State></States>")
    else:
        states = ""
    cmd_xml = "".join(
        f"<Command><Name>{esc(name)}</Name><Data><Protocol>-1</Protocol>"
        f"<Code>0xFFFF{idx:02X}00</Code></Data></Command>"
        for name, idx in codes)
    props = dict(cmd_props) if cmd_props else {}
    default_keys = [k for k, _ in DEFAULT_CMD_PROPS]
    ordered_props = [(k, props.get(k, v)) for k, v in DEFAULT_CMD_PROPS]
    ordered_props += [(k, v) for k, v in props.items() if k not in default_keys]
    props_xml = "".join(f'<Property name="{esc(k)}">{esc(v)}</Property>'
                        for k, v in ordered_props)
    return (f"<Device><Id>{devid}</Id><Type>{esc(dtype)}</Type>"
            f"<Manufacturer>{esc(mfr)}</Manufacturer><Model>{esc(model)}</Model>"
            f"<Presentation><Label>{esc(label)}</Label>"
            f"<ControlGroup name=\"Misc\">{buttons}</ControlGroup>"
            f"<ControlGroup name=\"HardButtons\" /></Presentation>"
            f"<Properties><Property name=\"ManualPower\">false</Property>"
            f"<Property name=\"AlwaysOn\">false</Property></Properties>"
            f"{states}<Commands><Properties>{props_xml}</Properties>"
            f"{cmd_xml}</Commands></Device>")


def build_action_lists(devid, commands):
    return "".join(
        f"<ActionList name=\"{devid}_{name}_Hold\"><Action><Target>Device</Target>"
        f"<Operation><Name>SendCommand</Name><Parameter name=\"DeviceId\">{devid}</Parameter>"
        f"<Parameter name=\"Command\">{esc(name)}</Parameter>"
        f"<Parameter name=\"Modifier\">Hold</Parameter></Operation></Action></ActionList>"
        for name, _ in commands)


# --- Device-ID ------------------------------------------------------------------

def existing_device_ids(user_xml: str) -> set:
    return set(re.findall(r"<Device><Id>(\d+)</Id>", user_xml))


def generate_device_id(mfr, model, cmds, existing: set) -> str:
    """Deterministic from content (same device -> same id across configs)."""
    h = zlib.crc32(f"{mfr}|{model}|{','.join(c['name'] for c in cmds)}".encode())
    cand = 1_000_000 + h % 130_000_000
    while str(cand) in existing:
        cand = cand % 130_000_000 + 1_000_001
    return str(cand)


# --- Main ------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="backup .EZHex of the remote")
    ap.add_argument("--codeset", required=True, help="codeset JSON or .json.gz")
    ap.add_argument("--codeset-key", help="codeset key inside a bundle JSON")
    ap.add_argument("--type", help="Harmony device type (e.g. Amplifier, Television)")
    ap.add_argument("--manufacturer", "--mfr", dest="mfr")
    ap.add_argument("--model")
    ap.add_argument("--label", help="display label (default: model or manufacturer)")
    ap.add_argument("--device-id", help="device id (default: codeset globalDeviceId or generated)")
    ap.add_argument("--labels", help="JSON {CommandName: ButtonLabel}")
    ap.add_argument("--order", choices=["codeset", "labels"], default="codeset",
                    help="command/button order: 'codeset' = archive order (default), "
                         "'labels' = order of keys in the --labels JSON")
    ap.add_argument("--carrier-hz", type=float, help="override carrier frequency")
    ap.add_argument("--cmd-props",
                    help='JSON override for the command-group timing properties, '
                         'e.g. \'{"PressInterKey": 300}\' (defaults: verified artifact)')
    ap.add_argument("--out", help="output .EZHex (default: <config>-plus-<label>.ezhex)")
    ap.add_argument("--dry-run", action="store_true", help="build+verify in memory, write nothing")
    args = ap.parse_args()

    # --- Load config + codeset ---------------------------------------------------
    cfg = HarmonyConfig(args.config)
    cmds, meta = load_codeset(args.codeset, args.codeset_key)
    print(f"Codeset: {len(cmds)} commands"
          + (f" (key {meta['codeset_key']})" if meta.get("codeset_key") else ""))

    dtype = args.type or meta.get("deviceType") or "Amplifier"
    mfr = args.mfr or meta.get("manufacturer") or "Unknown"
    model = args.model or meta.get("model") or ""
    label = args.label or model or mfr

    labels_override = {}
    if args.labels:
        labels_override = json.loads(Path(args.labels).read_text(encoding="utf-8"))

    if args.order == "labels" and labels_override:
        by_name = {c["name"]: c for c in cmds}
        ordered = [by_name[k] for k in labels_override if k in by_name]
        ordered += [c for c in cmds if c["name"] not in labels_override]
        cmds = ordered

    existing_ids = existing_device_ids(cfg.user_xml)
    devid = args.device_id or str(meta.get("globalDeviceId") or "") \
        or generate_device_id(mfr, model, cmds, existing_ids)
    if devid in existing_ids:
        print(f"ERROR: device id {devid} already exists in this config.", file=sys.stderr)
        print("Pick another with --device-id.", file=sys.stderr)
        return 1

    # --- Pronto -> pulses -> SsIr blobs -------------------------------------------
    carrier_override_ns = round(1e9 / args.carrier_hz) if args.carrier_hz else None
    blobs, warns_total = [], []
    checked48 = 0
    for c in cmds:
        words = [int(w, 16) for w in c["pronto"].split()]
        try:
            pulses, period_ns, warns = pronto_to_pulses(c["pronto"])
        except ValueError as e:
            print(f"ERROR {c['name']}: {e}", file=sys.stderr)
            return 1
        chk = panasonic48_check(words, c["keycode"])
        if chk is not None:
            checked48 += 1
            value, expected, ok = chk
            if not ok:
                print(f"ERROR {c['name']}: KeyCode check failed "
                      f"(rebuilt {value:012X} != {expected:012X})", file=sys.stderr)
                return 1
        if carrier_override_ns:
            period_ns = carrier_override_ns
        try:
            blobs.append(ssir_encode(pulses, period_ns))
        except ValueError as e:
            print(f"ERROR {c['name']}: {e}", file=sys.stderr)
            return 1
        warns_total += [f"{c['name']}: {w}" for w in warns]
    if checked48:
        print(f"KeyCode cross-check (Panasonic-48 framing): {checked48}/{len(cmds)} OK")

    # --- SsIr merge: keep existing entries, append new (dedup) ---------------------
    try:
        orig_entries = ssir_parse(cfg.zf.read("userconfig/SsIr.bin"))
    except KeyError:
        orig_entries = []
    except ValueError:
        orig_entries = []
    merged = list(orig_entries)
    codes = []
    for c, blob in zip(cmds, blobs):
        if blob in merged:
            idx = merged.index(blob)          # identical waveform already present
        else:
            idx = len(merged)
            merged.append(blob)
        codes.append((c["name"], idx))
    new_ssir = ssir_build(merged)
    print(f"SsIr: {len(orig_entries)} existing + {len(blobs)} new -> {len(merged)} entries "
          f"(dedup: {len(merged) - len(orig_entries) - len(blobs) == 0 and 'none' or 'reused'})")

    # --- XML surgery ----------------------------------------------------------------
    commands = [(c["name"], labels_override.get(c["name"], c["label"] or c["name"]))
                for c in cmds]
    cmd_props = None
    if args.cmd_props:
        cmd_props = dict(DEFAULT_CMD_PROPS)
        cmd_props.update(json.loads(args.cmd_props))
    device_block = build_device_block(devid, dtype, mfr, model, label, commands, codes,
                                      cmd_props)
    action_blocks = build_action_lists(devid, commands)

    user_xml = cfg.user_xml
    anchor = user_xml.rfind("</Device>")
    if anchor < 0:
        print("ERROR: </Device> anchor not found — is this a Harmony config?", file=sys.stderr)
        return 1
    at = anchor + len("</Device>")
    user_xml = user_xml[:at] + device_block + user_xml[at:]

    actions_xml = cfg.actions_xml
    anchor = actions_xml.rfind("</ActionList>")
    if anchor < 0:
        print("ERROR: </ActionList> anchor not found", file=sys.stderr)
        return 1
    at = anchor + len("</ActionList>")
    actions_xml = actions_xml[:at] + action_blocks + actions_xml[at:]

    try:
        ET.fromstring(user_xml)
        ET.fromstring(actions_xml)
    except ET.ParseError as e:
        print(f"ERROR: generated XML is not well-formed: {e}", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"\nDRY-RUN OK: device {devid} ({dtype} {mfr} {model} \"{label}\"), "
              f"{len(cmds)} commands, SsIr {len(orig_entries)}->{len(merged)}. Nothing written.")
        return 0

    # --- Re-zip (ZipInfo copied — writestr mutates it) -------------------------------
    out_path = args.out or str(Path(args.config).with_name(
        Path(args.config).stem + f"-plus-{re.sub(r'[^A-Za-z0-9]+', '-', label)}").lower() + ".ezhex")
    with zipfile.ZipFile(Path(out_path).with_suffix(".tmpzip"), "w", zipfile.ZIP_DEFLATED) as zout:
        for item in cfg.zf.infolist():
            data = cfg.zf.read(item.filename)
            if item.filename == "userconfig/UserConfiguration.xml":
                data = user_xml.encode("utf-8")
            elif item.filename == "userconfig/ActionLists.xml":
                data = actions_xml.encode("utf-8")
            elif item.filename == "userconfig/SsIr.bin":
                data = new_ssir
            zout.writestr(copy.copy(item), data)
        if "userconfig/SsIr.bin" not in cfg.names:
            zout.writestr("userconfig/SsIr.bin", new_ssir)
    tmpzip = Path(out_path).with_suffix(".tmpzip")
    write_ezhex(tmpzip.read_bytes(), out_path, ref_ezhex=args.config)
    tmpzip.unlink(missing_ok=True)
    print(f"\nWritten: {out_path} ({Path(out_path).stat().st_size} bytes)")

    # --- Verification ----------------------------------------------------------------
    cfg2 = HarmonyConfig(out_path)
    chain = cfg2.protocol_cache_hash()
    print(f"Hash chain (IrProto CRC == XML hash): {chain['consistent']} "
          f"({chain['stored']})")
    print(f"IrProto.bin byte-identical: {cfg.irproto == cfg2.irproto}")
    orig_cmds = {(c["name"], c["protocol"], c["code"].upper()) for c in cfg.commands()}
    new_cmds = {(c["name"], c["protocol"], c["code"].upper()) for c in cfg2.commands()}
    missing = orig_cmds - new_cmds
    added = new_cmds - orig_cmds
    all_raw = all(p == -1 or str(code).startswith("0xFFFF") for _, p, code in added)
    print(f"Original commands: {len(orig_cmds)} preserved: {len(orig_cmds) - len(missing)}"
          f"{'' if not missing else f' MISSING {missing}'}")
    print(f"New commands: {len(added)} (all raw SsIr: {all_raw})")
    entries2 = ssir_parse(cfg2.zf.read("userconfig/SsIr.bin"))
    print(f"SsIr entries in output: {len(entries2)} (expected {len(merged)})")
    for f in ("platformconfig/help.db", "platformconfig/XmlUserRfSetting.xml",
              "platformconfig/system_statetracker.dat", "platformconfig/system_favstart.dat"):
        if f in cfg.names and f in cfg2.names:
            same = cfg.zf.read(f) == cfg2.zf.read(f)
            if not same:
                print(f"WARNING: user state file changed: {f}")
    if warns_total:
        print("Plausibility warnings (non-fatal):")
        for w in warns_total[:10]:
            print(f"  - {w}")
    ok = (chain["consistent"] and cfg.irproto == cfg2.irproto
          and not missing and all_raw and len(entries2) == len(merged))
    print(f"\n{'PASS' if ok else 'FAIL'}: device {devid} added — flash with concordance -C "
          f"(after 'concordance -c' backup of the live config!)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
