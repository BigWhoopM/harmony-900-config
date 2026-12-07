#!/usr/bin/env python3
"""Post-Patch: Nutzer-Zustandsdateien zurück in die gebaute Config.

Der Afterglow-Builder schreibt platformconfig/ aus dem Scaffold: help.db
(Tasten-Nutzungszähler), XmlUserRfSetting.xml (ConfigurationUpdateDate),
system_statetracker.dat (letzte Aktivität) und system_favstart.dat gehen
verloren. Diese Dateien sind Nutzer-Zustand, kein Geräte-Inhalt - sie werden
1:1 aus der Original-Config zurückgesetzt. Alles andere (UserConfiguration.xml,
ActionLists.xml, SsIr.bin, IrProto.bin, .ezhex_*) bleibt wie gebaut.

Danach: Repack mit Afterglow's eigenem Packer (do_rehash) + Verifikation.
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
ORIG_TREE = WORK / "tree"          # Original dump_1.ezhex extrahiert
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
            print(f"FEHLER: Original fehlt: {rel}")
            return 1
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"wiederhergestellt: {rel} ({dst.stat().st_size} Bytes)")

    with contextlib.redirect_stdout(io.StringIO()):
        ezhex.pack_standalone(str(FINAL_TREE), str(FINAL), do_rehash=True)
    print(f"\nFinal: {FINAL} ({FINAL.stat().st_size} Bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())