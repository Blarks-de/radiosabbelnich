#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
music_folders.py — die Ordner des Players (Musiksammlung) als eine Playlist.

Reihenfolge: Ordner wie in der Liste, darin alphabetisch, jede Datei nur einmal.
Eingelesen wird im Hintergrund (folder_scan.py). Neu gelesen wird nur auf Anstoß
(refresh), sonst hielte der Dienst die Platte des Netzlaufwerks wach, auch wenn
nur Radio läuft.
"""

import os
import time

from folder_scan import STATE_FOLDER, FolderScanner
from music_library import AUDIO_EXTENSIONS

ROOT = "/app/music_library"  # der Mount aus docker-compose.yml, mehr ist nicht erlaubt
STATE_FILE = os.path.join(STATE_FOLDER, "music_folders.db")
FRESH_SECONDS = 60


class MusicFolders(FolderScanner):
    LABEL = "Musiksammlung"
    EXTENSIONS = AUDIO_EXTENSIONS

    def __init__(self, folders: list, root: str = None, state_file: str = None):
        super().__init__(folders, root or ROOT, state_file or STATE_FILE)
        self._relative = []

    def _active(self) -> bool:
        return False

    def _set_pool(self, lists: list):
        ordered = dict.fromkeys(path for files in lists for path in sorted(files, key=str.lower))
        # Schon hier umrechnen: bei 160.000 Dateien hielte das den Hauptloop auf.
        relative = [os.path.relpath(path, self.root) for path in ordered]
        with self._lock:
            self._pool, self._relative = list(ordered), relative

    def refresh(self):
        """Ordner neu einlesen, die nicht gerade erst gelesen wurden."""
        now = time.monotonic()
        with self._lock:
            self._due_now.update(f for f in self._folders
                                 if now - self._scanned_at.get(f, -FRESH_SECONDS) >= FRESH_SECONDS)
        self._scan_wake.set()

    def tracks(self) -> tuple:
        """-> (Pfade relativ zu ROOT, ob noch ein Ordner zum ersten Mal gelesen wird)"""
        with self._lock:
            pending = not self._ready or any(f not in self._scans for f in self._folders)
            return self._relative, pending
