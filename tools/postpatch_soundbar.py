#!/usr/bin/env python3
"""Post-patch: restore user-state files into the built config.

The Afterglow builder writes platformconfig/ from the scaffold: help.db
(button usage counters), XmlUserRfSetting.xml (ConfigurationUpdateDate),
system_statetracker.dat (last activity) and system_favstart.dat are
lost. These files are user state, not device content - they are
restored 1:1 from the original config. Everything else (UserConfiguration.xml,
ActionLists.xml, SsIr.bin, IrProto.bin, .ezhex_*) stays as built.

Then: repack with Afterglow's own packer (do_rehash) + verification.
"""
from __future__ import annotations

import contextlib
import io
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
AG_SRC = HERE / "work" / "afterglow-src" / "src"
sys.path.insert(0, str(AG_SRC))

from afterglow import ezhex  # noqa: E402

WORK = HERE / "work" / "build_soundbar"
BUILT = HERE / "work" / "denon_soundbar.ezhex"
FINAL = HERE / "work" / "denon_soundbar_final.ezhex"
ORIG_TREE = WORK / "tree"          # original dump_1.ezhex extracted
FINAL_TREE = WORK / "final_tree"

RESTORE = [
    "platformconfig/help.db",
    "platformconfig/help.db.backup",
    "platformconfig/help.db.crc",
    "platformconfig/help.db.backup.crc",
    "platformconfig/XmlUserRfSetting.xml",
    "platformconfig/XmlUserRfSetting.xml.backup",
    "platformconfig/XmlUserRfSetting.xml.crc",
    "platformconfig/XmlUserRfSetting.xml.backup.crc",
    "platformconfig/system_statetracker.dat",
    "platformconfig/system_favstart.dat",
]


def main() -> int:
    if FINAL_TREE.exists():
        shutil.rmtree(FINAL_TREE)
    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.unpack(str(BUILT), str(FINAL_TREE))

    for rel in RESTORE:
        src = ORIG_TREE / rel
        dst = FINAL_TREE / rel
        if not src.exists():
            print(f"ERROR: original missing: {rel}")
            return 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"restored: {rel} ({dst.stat().st_size} bytes)")

    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.pack_standalone(str(FINAL_TREE), str(FINAL), do_rehash=True)
    print(f"\nFinal: {FINAL} ({FINAL.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
