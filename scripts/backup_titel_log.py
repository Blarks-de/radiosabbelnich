#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
Tägliche Sicherung des Titel-Logbuchs (data/titel/title_log.db).

    python3 backup_titel_log.py ZIELORDNER [--notify SKRIPT]

Legt daily/title_log-JJJJ-MM-TT.db.gz an (30 Stände) und beim ersten Lauf
eines Monats monthly/title_log-JJJJ-MM.db.gz (12 Stände). SKRIPT wird bei
Fehlern mit "Titel Nachricht Priorität" aufgerufen (z.B. ~/gotify.sh).

Kopiert wird über die SQLite-Backup-Funktion, nicht per cp: nur so ist der
Stand auch bei laufendem Schreiben in sich stimmig. Gebaut und geprüft wird
lokal, weil SQLite auf einer CIFS-Freigabe unzuverlässig ist.
"""

import argparse
import gzip
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "data" / "titel" / "title_log.db"
KEEP = {"daily": 30, "monthly": 12}


def snapshot(source: Path, copy: Path) -> int:
    """Kopie ziehen und prüfen; Anzahl der Einträge."""
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
    dst = sqlite3.connect(copy)
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise RuntimeError(f"Integritätsprüfung: {check}")
        return dst.execute("SELECT count(*) FROM title_log").fetchone()[0]
    finally:
        dst.close()
        src.close()


def store(packed: Path, target: Path):
    """Erst unter .part ablegen: ein abgebrochener Lauf ersetzt nichts."""
    part = target.with_suffix(".part")
    shutil.copyfile(packed, part)
    part.replace(target)


def backup(source: Path, root: Path, now: float) -> str:
    # Fehlt der Elternordner, ist das Netzlaufwerk nicht da -- dann nicht
    # unbemerkt auf die lokale Platte sichern.
    if not root.parent.is_dir():
        raise RuntimeError(f"Zielordner nicht erreichbar: {root.parent}")
    with tempfile.TemporaryDirectory() as tmp:
        copy, packed = Path(tmp) / "title_log.db", Path(tmp) / "title_log.db.gz"
        count = snapshot(source, copy)
        with open(copy, "rb") as raw, gzip.open(packed, "wb") as out:
            shutil.copyfileobj(raw, out)
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        for kind, stamp in (("daily", day), ("monthly", day[:7])):
            folder = root / kind
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"title_log-{stamp}.db.gz"
            if kind == "daily" or not target.exists():
                store(packed, target)
            for old in sorted(folder.glob("title_log-*.db.gz"))[:-KEEP[kind]]:
                old.unlink()
    return f"{count} Einträge gesichert nach {root / 'daily' / f'title_log-{day}.db.gz'}"


def main():
    parser = argparse.ArgumentParser(description="Titel-Logbuch sichern")
    parser.add_argument("target", type=Path)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--notify", help="Skript für Fehlermeldungen")
    args = parser.parse_args()
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        print(now, backup(args.source, args.target, time.time()))
    except (OSError, sqlite3.Error, RuntimeError) as e:
        print(now, f"FEHLER: {e}", file=sys.stderr)
        if args.notify:
            subprocess.run([args.notify, "RadioSabbelNich: Logbuch-Backup fehlgeschlagen",
                            str(e), "8"], check=False)
        sys.exit(1)


if __name__ == "__main__":
    main()
