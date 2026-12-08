#!/usr/bin/env python3
"""Retarget the Harmony 900 volume rocker from TV to soundbar (Anynet+ fix).

Base: a current 900 config dump (EZHex), pulled with concordance.

Problem: setting the VOLUME role of an activity to the soundbar is not
enough. The activity HardButtons (the physical volume rocker) still carry
the TV ActionIds (92248467_VolumeUp/VolumeDown/Mute_Hold), and the
firmware lets the HardButtons win over the role. The rocker then goes
through the TV, the TV pulls the soundbar in over CEC/ARC, and the Samsung
Anynet+ overlay appears on top of the soundbar OSD. The original soundbar
remote talks IR to the soundbar directly, so no overlay appears.

Fix: retarget the activity volume HardButton ActionIds to the soundbar.
The TV device-block HardButtons (device mode) stay on the TV: that is the
original behavior, on-screen/device-mode volume is intentional.

The 900 resolves ActionIds via the separate userconfig/ActionLists.xml.
All needed entries (495704_VolumeUp/VolumeDown/Mute_Hold) must already
exist there (a device added through the soundbar tooling carries them);
otherwise ActionLists.xml and SsIr.bin would also need changes.

Repack: copy every ZIP entry, replace only UserConfiguration.xml, rebuild
the EZHex header (original header bytes with BINARYDATASIZE + CHECKSUM
recalculated; CHECKSUM = XOR over all ZIP bytes, start 0x69).

Configure BASE and OUT below. The expected replacement count depends on
how many activities bind volume slots (Chromecast binds no Mute in the
source project, so it gets two, the others three).
"""
import copy
import io
import re
import zipfile

# --- configure these paths for your setup ------------------------------------
BASE = "/home/stefan/harmony-re/work/verify_volume.EZHex"  # current device dump
OUT = "/home/stefan/harmony-re/work/harmony900_anynetfix.EZHex"
# -----------------------------------------------------------------------------

XML_NAME = "userconfig/UserConfiguration.xml"

REPL = [
    ("<ActionId>92248467_VolumeUp_Hold</ActionId>",
     "<ActionId>495704_VolumeUp_Hold</ActionId>"),
    ("<ActionId>92248467_VolumeDown_Hold</ActionId>",
     "<ActionId>495704_VolumeDown_Hold</ActionId>"),
    ("<ActionId>92248467_Mute_Hold</ActionId>",
     "<ActionId>495704_Mute_Hold</ActionId>"),
]
EXPECTED = 8  # Film schauen 3 + Fernsehen 3 + Chromecast 2

raw = open(BASE, "rb").read()
i = raw.find(b"PK\x03\x04")
header, zipblob = raw[:i], raw[i:]
z = zipfile.ZipFile(io.BytesIO(zipblob))
xml = z.read(XML_NAME).decode("utf-8")

# --- retarget inside <Activity> spans only (device-block occurrences stay) ---
total = 0
parts, last = [], 0
for m in re.finditer(r"<Activity>.*?</Activity>", xml, re.S):
    span = m.group(0)
    lbl_m = re.search(r"<Label>([^<]*)</Label>", span)
    name = lbl_m.group(1) if lbl_m else "?"
    new_span, n = span, 0
    for old, new in REPL:
        c = new_span.count(old)
        if c:
            new_span = new_span.replace(old, new)
            n += c
    if n:
        parts.append(xml[last:m.start()])
        parts.append(new_span)
        last = m.end()
        total += n
        print(f"  {name!r}: {n} ActionIds retargeted")
parts.append(xml[last:])
new_xml = "".join(parts)
print(f"Total replacements: {total} (expected {EXPECTED})")
assert total == EXPECTED, f"Expected {EXPECTED}, got {total}"

# --- repack the ZIP (replace only the XML; copy ZipInfo entries) -------------
out_buf = io.BytesIO()
zout = zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED)
for info in z.infolist():
    ni = copy.copy(info)
    if info.filename == XML_NAME:
        zout.writestr(ni, new_xml.encode("utf-8"))
    else:
        zout.writestr(ni, z.read(info.filename))
zout.close()
new_zip = out_buf.getvalue()

# --- header: rebuild BINARYDATASIZE + CHECKSUM --------------------------------
h = header.decode("utf-8")
assert "<BINARYDATASIZE>" in h and "<CHECKSUM>" in h
c = 0x69
for b in new_zip:
    c ^= b
h2 = re.sub(r"<BINARYDATASIZE>\d+</BINARYDATASIZE>",
            f"<BINARYDATASIZE>{len(new_zip)}</BINARYDATASIZE>", h)
h2 = re.sub(r"<CHECKSUM>\d+</CHECKSUM>", f"<CHECKSUM>{c}</CHECKSUM>", h2)
final = h2.encode("utf-8") + new_zip
open(OUT, "wb").write(final)
print(f"\nARTIFACT: {OUT}")
print(f"Header {len(h2.encode('utf-8'))} B, ZIP {len(new_zip)} B, "
      f"CHECKSUM {c}, total {len(final)} B")
