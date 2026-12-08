#!/usr/bin/env python3
"""Build a Harmony 1100 config from a Harmony 900 project (Afterglow pipeline).

Pipeline (produces the "v7" config that is flashed to the 1100):
1. Rename activity property names to the 1100 vocabulary (the 900 project
   uses names the 1100 remote model does not declare).
2. Official Afterglow migration: 900 project -> 1100 remote model.
3. Set the 1100 screen-model tab flags on every imported activity, plus the
   ActivityStartPage. Without these the 1100 shows "no screens" for the
   activity.
4. Clear properties_complete on every activity. The importer sets it to
   True, which short-circuits the builder's place_defaults() to {} and the
   1100 then gets no Numbers/Transport screen ControlGroups: the on-screen
   keypad arrives greyed out and unmapped. Clearing the flag lets the
   builder fill and append the fixed screen places.
5. Volume rocker retarget (Anynet+ fix): the physical volume rocker is
   hard-bound to the TV in the 900 project (hard_macros VolumeUp/Down/Mute
   point at the TV device; activities without volume macros fall back to the
   control device's TV hardslots). Changing TV volume makes the TV pull the
   soundbar in over CEC/ARC, which raises the Samsung Anynet+ overlay on top
   of the soundbar OSD. The original soundbar remote talks IR to the
   soundbar directly, so no overlay appears. Retarget the volume hard
   buttons to the soundbar on every activity: existing TV macros are
   rewritten 1:1 (the soundbar spells VolumeUp/VolumeDown/Mute the same),
   and activities whose volume slots are bound but macro-less get
   held-command macros. An activity that binds no Mute keeps it unbound.
6. Header identity: settings.board = 0.5.0 (matches the original 1100
   readback; the device hardware reports 0.5.14).

Requires an Afterglow source checkout (set AFTERGLOW_SRC below) and a 900
project JSON (set PROJECT below). Device IDs below come from the source
project's device list; adjust them for another setup.

Afterglow (https://github.com/harmonic-afterglow/afterglow) is GPL-3.0, the
same license as this repository; this script wraps its migration and build
API.
"""
import json
import shutil
import sys
from pathlib import Path

# --- configure these paths for your setup ------------------------------------
AFTERGLOW_SRC = Path("/home/stefan/harmony-re/work/afterglow-src/src")
PROJECT = Path("/home/stefan/harmony-re/work/project_900stand.json")
OUT = Path("/home/stefan/harmony-re/work/harmony1100_v7.ezhex")
REPO_ROOT = Path("/home/stefan/harmony-re")  # builder root (icons, resources)
# -----------------------------------------------------------------------------

sys.path.insert(0, str(AFTERGLOW_SRC))

from afterglow import build_service, migrate, remotes

TV_ID = "92248467"
SOUNDBAR_ID = "495704"
# slot -> soundbar command name (same names as the TV's, so macros swap 1:1)
VOL_SLOTS = {"VolumeUp": "VolumeUp", "VolumeDown": "VolumeDown", "VolumeMute": "Mute"}

with open(PROJECT) as f:
    project = json.load(f)

p1100 = remotes.get("harmony-1100")

# --- 1. map activity property names to the target vocabulary -----------------
declared = set(((p1100.properties or {}).get("activity") or {}).keys())
squash = lambda s: s.replace(" ", "").replace("_", "").lower()
equiv = {squash(n): n for n in declared}
renamed = []
for act in project["activities"]:
    props = act.get("properties") or {}
    for name in list(props):
        if name not in declared:
            target = equiv.get(squash(name))
            if target and target != name:
                props[target] = props.pop(name)
                renamed.append((act.get("label"), name, target))
print("renamed activity properties:", renamed)

# --- 2. official migration ----------------------------------------------------
migrated, report = migrate.migrate(project, p1100)
print(f"\nmigration report ({len(report)} rows):")
for row in report:
    print(f"  [{row['change']}] {row['subject']}: {row['detail']}")

# --- 3. 1100 screen-model tab flags for the imported activities ---------------
screens = p1100.activity_screens or {}
for act in migrated["activities"]:
    if act.get("type") == "PowerOff":
        continue
    props = act.setdefault("properties", {})
    props.update(p1100.activity_tabs(act))
    props.update(p1100.required_tabs())
    shown = [t["group"] for t in screens.get("tabs") or []
             if props.get(t["flag"]) == "True"]
    if props.get("ActivityStartPage") not in shown:
        start = p1100.start_screen(shown)
        if start:
            props["ActivityStartPage"] = start
    print(f"\n{act.get('label')} ({act.get('type')}): start={props.get('ActivityStartPage')}")
    print(f"  tab flags: " + ", ".join(f"{k}={v}" for k, v in sorted(props.items())
                                        if k.startswith("ControlGroup")))

# --- 3c. let the builder fill the fixed screen places -------------------------
# properties_complete=True (set by the importer) short-circuits place_defaults
# to {} -> no Numbers/Transport page ControlGroups -> greyed-out, unmapped
# keypad on the device. Clear the flag so the pages get filled + appended.
for act in migrated["activities"]:
    if act.get("type") == "PowerOff":
        continue
    act["properties_complete"] = False

# --- 3d. volume rocker -> soundbar (Anynet+ fix) ------------------------------
for act in migrated["activities"]:
    if act.get("type") == "PowerOff":
        continue
    bound = act.get("bound_keys") or []
    hm = act.get("hard_macros")
    if hm is None:
        hm = {}
        act["hard_macros"] = hm
    changed = []
    for slot, cmd in VOL_SLOTS.items():
        m = hm.get(slot)
        if m:  # rewrite an existing TV-bound macro 1:1
            if (len(m) == 1 and len(m[0]) == 4 and m[0][0] == "command"
                    and str(m[0][1]) == TV_ID):
                m[0][1] = SOUNDBAR_ID
                changed.append(f"{slot}: TV->{SOUNDBAR_ID}")
        elif slot in bound:  # slot bound but macro-less: add one
            hm[slot] = [["command", SOUNDBAR_ID, cmd, "Hold"]]
            changed.append(f"{slot}: new -> {SOUNDBAR_ID} {cmd}")
    if changed:
        print(f"\nvolume retarget {act.get('label')!r}: " + "; ".join(changed))

# --- 3b. header identity ------------------------------------------------------
migrated["settings"]["board"] = "0.5.0"

# --- 4. build ------------------------------------------------------------------
svc = build_service.ConfigBuildService(
    root=REPO_ROOT, log=lambda m: print("  |", m))
result = svc.build_result(migrated)
print("\nARTIFACT:", result.artifact)
shutil.copyfile(result.artifact, OUT)
print("COPIED ->", OUT)
