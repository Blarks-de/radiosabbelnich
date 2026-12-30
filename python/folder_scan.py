#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
folder_scan.py — Musikordner im Hintergrund einlesen. Gemeinsame Grundlage für
die Nachrichten-Pause (news_folders.py) und den Player (music_folders.py).

Eine große Freigabe einzulesen dauert Minuten, und ein hängender Mount blockiert
jeden Zugriff unbegrenzt. Deshalb passiert das nur im eigenen Thread, Hauptloop
und Webserver sehen immer den letzten Stand. Er liegt in einer SQLite-Datei und
gilt nach einem Neustart sofort.

Dateien und Ordner werden hier ausschließlich gelesen.
"""

import logging
import os
import sqlite3
import threading
import time
import zlib

from music_library import MAX_SCAN_DEPTH

log = logging.getLogger("folderscan")

STATE_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news_state")

OK, EMPTY, MISSING, FORBIDDEN, PENDING = "ok", "empty", "missing", "forbidden", "pending"

RESCAN_SECONDS = 6 * 3600
RETRY_SECONDS = 300          # fehlende und leere Ordner


def is_allowed(path: str, root: str) -> bool:
    """Ob `path` samt aufgelöster Symlinks im erlaubten Basisordner liegt."""
    root = os.path.realpath(root)
    real = os.path.realpath(path)
    return real == root or real.startswith(root + os.sep)


class FolderScanner:
    LABEL = "Musikordner"        # für Log-Meldungen
    EXTENSIONS = (".mp3",)

    def __init__(self, folders: list, root: str, state_file: str):
        self.root = os.path.realpath(root)
        self._state_file = state_file
        # Nie während eines Dateizugriffs halten: der Hauptloop braucht sie.
        self._lock = threading.Lock()
        self._db_lock = threading.Lock()
        self._db = None
        self._folders = list(folders)
        self._changed = True
        self._scans = {}             # Ordner -> (Zustand, [Pfade])
        self._scanned_at = {}        # Ordner -> Zeitpunkt, nur aus diesem Lauf
        self._due_now = set()
        self._logged = {}
        self._scanning = None
        self._pool = []              # alle Titel, jede Datei einmal
        self._ready = False          # der gespeicherte Stand ist übernommen
        self._stop = threading.Event()
        self._loaded = threading.Event()
        self._scan_wake = threading.Event()
        self._wakes = [self._scan_wake]
        self._threads = [self._thread(self._scan_step, self._scan_wake, "scan")]

    def _thread(self, step, wake, name):
        return threading.Thread(target=self._run, args=(step, wake), daemon=True, name=name)

    # --- für die Unterklassen ---

    def _active(self) -> bool:
        """Ob regelmäßig neu eingelesen wird. Sonst reicht der gespeicherte Stand."""
        return True

    def _set_pool(self, lists: list):
        """Läuft im Einlese-Thread: `lists` sind die Pfade je Ordner."""
        with self._lock:
            self._pool = list(set().union(*lists))

    def _load_more(self, db):
        """Weiterer Stand aus derselben Datei."""

    # --- von außen, wartet nie auf Dateien ---

    def start(self):
        for thread in self._threads:
            thread.start()
        return self

    def close(self):
        self._stop.set()
        for wake in self._wakes:
            wake.set()
        for thread in self._threads:
            if thread.is_alive():
                thread.join(2)  # hängt einer am Netzlaufwerk, geht es ohne ihn weiter

    def set_folders(self, folders: list):
        with self._lock:
            self._folders = list(folders)
            self._changed = True
        for wake in self._wakes:
            wake.set()

    def status(self) -> dict:
        with self._lock:
            folders = []
            for folder in self._folders:
                state, files = self._scans.get(folder, (PENDING, ()))
                folders.append({"path": folder, "state": state, "count": len(files),
                                "scanning": folder == self._scanning})
            return {"folders": folders, "total": len(self._pool),
                    "unusable": all(f["state"] not in (OK, PENDING) for f in folders)}

    # --- Thread ---

    def _run(self, step, wake):
        while not self._stop.is_set():
            wake.clear()
            try:
                pause = step()
            except Exception:  # der Thread muss weiterlaufen, sonst bliebe die Liste für immer stehen
                log.exception("⚠ %s: Fehler im Hintergrund.", self.LABEL)
                pause = 60
            if pause:
                wake.wait(pause)

    def _scan_step(self) -> float:
        if not self._loaded.is_set():
            self._load()
            self._loaded.set()
        self._rebuild_if_changed()
        folder = self._next_due()
        if folder is None:
            return 30
        with self._lock:
            self._scanning = folder
            self._due_now.discard(folder)
        try:
            result = self._scan(folder)
        finally:
            with self._lock:
                self._scanning = None
        if result:
            with self._lock:
                before = self._scans.get(folder)
                self._scans[folder] = result
                self._scanned_at[folder] = time.monotonic()
                self._changed = True
            self._log_state(folder, *result)
            if before != result:
                self._save_scan(folder, *result)
            self._rebuild_if_changed()
        return 0

    def _next_due(self) -> str | None:
        now = time.monotonic()
        with self._lock:
            active = self._active()
            for folder in self._folders:  # neue zuerst, ein Neueinlesen kann dauern
                if folder not in self._scans:
                    return folder
            for folder in self._folders:
                if folder in self._due_now:
                    return folder
                if active:
                    at = self._scanned_at.get(folder)
                    pause = RESCAN_SECONDS if self._scans[folder][0] == OK else RETRY_SECONDS
                    if at is None or now - at > pause:
                        return folder
        return None

    def _scan(self, folder: str) -> tuple | None:
        """-> (Zustand, Pfade), None bei Abbruch."""
        if not is_allowed(folder, self.root):
            return FORBIDDEN, []
        top = os.path.realpath(folder)
        found, unreadable = set(), 0
        todo = [(top, 0)]
        while todo:
            self._rebuild_if_changed()
            with self._lock:
                if self._stop.is_set() or folder not in self._folders:
                    return None
            path, depth = todo.pop()
            try:
                with os.scandir(path) as entries:
                    for entry in entries:
                        if entry.is_dir(follow_symlinks=False):
                            if depth < MAX_SCAN_DEPTH:
                                todo.append((entry.path, depth + 1))
                        elif entry.name.lower().endswith(self.EXTENSIONS):
                            if not entry.is_symlink():
                                found.add(entry.path)
                            elif is_allowed(entry.path, self.root):
                                found.add(os.path.realpath(entry.path))
            except OSError as e:
                if path == top:
                    return MISSING, []
                unreadable += 1
                log.debug("%s: %s nicht lesbar (%s).", self.LABEL, path, e)
        # Ist das Laufwerk mittendrin verschwunden, wäre die Liste nur ein Rest.
        if unreadable and not os.path.isdir(top):
            return MISSING, []
        return (OK, sorted(found)) if found else (EMPTY, [])

    def _log_state(self, folder: str, state: str, files: list):
        if self._logged.get(folder) == state:
            return
        self._logged[folder] = state
        if state == OK:
            log.info("📁 %s: %d Titel in %s.", self.LABEL, len(files), folder)
            return
        reason = {EMPTY: "enthält keine Titel", MISSING: "fehlt oder ist nicht lesbar",
                  FORBIDDEN: f"liegt außerhalb von {self.root}"}[state]
        log.log(logging.WARNING if self._active() else logging.INFO,
                "⚠ %s: Ordner %s %s, wird übersprungen.", self.LABEL, folder, reason)

    def _rebuild_if_changed(self):
        with self._lock:
            if not self._changed:
                return
            self._changed = False
            lists = [self._scans[f][1] for f in self._folders if f in self._scans]
        self._set_pool(lists)
        self._ready = True

    # --- gespeicherter Stand; ohne ihn läuft alles weiter, nur vergesslich ---

    def _load(self):
        try:
            os.makedirs(os.path.dirname(self._state_file), exist_ok=True)
            db = sqlite3.connect(self._state_file, timeout=10, check_same_thread=False)
            with db:
                # Pfade als BLOB: Dateinamen sind nicht immer gültiges UTF-8.
                db.execute("CREATE TABLE IF NOT EXISTS scans (folder BLOB PRIMARY KEY, state TEXT NOT NULL,"
                           " files BLOB NOT NULL)")
            scans = {}
            for folder, state, files in db.execute("SELECT folder, state, files FROM scans"):
                files = zlib.decompress(files)
                scans[os.fsdecode(folder)] = (state, [os.fsdecode(p) for p in files.split(b"\0")] if files else [])
            self._load_more(db)
        except (sqlite3.Error, OSError, zlib.error) as e:
            log.warning("⚠ %s: %s nicht nutzbar (%s), der Stand gilt nur bis zum Neustart.",
                        self.LABEL, self._state_file, e)
            return
        self._db = db
        with self._lock:
            self._scans = scans
            self._changed = True

    def _save(self, sql: str, rows: list):
        if self._db is None:
            return
        try:
            with self._db_lock, self._db:
                self._db.executemany(sql, rows)
        except sqlite3.Error as e:
            log.warning("⚠ %s: Stand nicht gespeichert (%s).", self.LABEL, e)

    def _save_scan(self, folder: str, state: str, files: list):
        self._save("INSERT OR REPLACE INTO scans VALUES (?, ?, ?)",
                   [(os.fsencode(folder), state, zlib.compress(b"\0".join(map(os.fsencode, files))))])
