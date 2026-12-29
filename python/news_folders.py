#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
news_folders.py — die MP3-Ordner der Nachrichten-Pause: einlesen, zufällig
auswählen, merken, was schon lief.

Der Hauptloop ruft nur take() auf und bekommt einen fertig vorbereiteten Titel
oder nichts. Alles, was auf dem Netzlaufwerk warten könnte, läuft in zwei
eigenen Threads: Eine große Freigabe einzulesen dauert Minuten, und ein
hängender Mount blockiert jeden Zugriff unbegrenzt. Zwei statt einem, damit
während eines langen Einlesens trotzdem Titel bereitstehen.

Dateien und Ordner werden hier ausschließlich gelesen.
"""

import collections
import logging
import os
import random
import sqlite3
import threading
import time
import zlib
from dataclasses import dataclass

import audio_tags
import news_break
from music_library import MAX_SCAN_DEPTH

log = logging.getLogger("newsfolders")

ROOT = "/app/news_mp3"  # der Mount aus docker-compose.yml, mehr ist nicht erlaubt
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news_state", "news_folders.db")

OK, EMPTY, MISSING, FORBIDDEN, PENDING = "ok", "empty", "missing", "forbidden", "pending"

RESCAN_SECONDS = 6 * 3600
RETRY_SECONDS = 300          # fehlende und leere Ordner
CHECK_SECONDS = 15           # so oft wird der bereitliegende Titel geprüft ...
STALE_SECONDS = 60           # ... und so alt darf die letzte Prüfung höchstens sein
LEAD_MINUTES = 3             # so früh vor dem Zeitfenster wird vorbereitet
BAD_SECONDS = 1800           # unlesbare Datei so lange nicht wieder versuchen
RECENT = 3                   # Abstand zwischen zwei Runden


@dataclass
class Track:
    path: str
    name: str
    tags: dict = None
    duration: float = None


def is_allowed(path: str, root: str = None) -> bool:
    """Ob `path` samt aufgelöster Symlinks im erlaubten Basisordner liegt."""
    root = os.path.realpath(root or ROOT)
    real = os.path.realpath(path)
    return real == root or real.startswith(root + os.sep)


class NewsFolders:
    def __init__(self, cfg: dict, root: str = None, state_file: str = None):
        self.root = os.path.realpath(root or ROOT)
        self._state_file = state_file or STATE_FILE
        # Nie während eines Dateizugriffs halten: der Hauptloop braucht sie.
        self._lock = threading.Lock()
        self._db_lock = threading.Lock()
        self._db = None
        self._cfg, self._folders = {}, []
        self._changed = True
        self._scans = {}             # Ordner -> (Zustand, [Pfade])
        self._scanned_at = {}        # Ordner -> Zeitpunkt, nur aus diesem Lauf
        self._due_now = set()
        self._logged = {}
        self._scanning = None
        self._pool = []              # alle Titel, jede Datei einmal
        self._played = set()         # in der laufenden Runde
        self._recent = collections.deque(maxlen=RECENT)
        self._unsaved = []
        self._bad = {}
        self._track, self._checked_at = None, 0.0
        self._busy_until = 0.0
        self._stop = threading.Event()
        self._loaded = threading.Event()
        self._scan_wake, self._prepare_wake = threading.Event(), threading.Event()
        self.configure(cfg)
        self._threads = [threading.Thread(target=self._run, args=(step, wake), daemon=True, name=name)
                         for step, wake, name in ((self._scan_step, self._scan_wake, "news-scan"),
                                                  (self._prepare_step, self._prepare_wake, "news-next"))]

    def start(self):
        for thread in self._threads:
            thread.start()
        return self

    def close(self):
        self._stop.set()
        self._scan_wake.set()
        self._prepare_wake.set()
        for thread in self._threads:
            if thread.is_alive():
                thread.join(2)  # hängt einer am Netzlaufwerk, geht es ohne ihn weiter

    # --- vom Hauptloop und Webserver aus, wartet nie auf Dateien ---

    def configure(self, cfg: dict):
        with self._lock:
            self._cfg = dict(cfg)
            self._folders = list(cfg.get("mp3_folders") or [])
            self._changed = True
        self._scan_wake.set()
        self._prepare_wake.set()

    def take(self) -> Track | None:
        """Der nächste Titel, oder None. Eine alte Prüfung zählt nicht: dann
        antwortet das Laufwerk vermutlich nicht mehr."""
        with self._lock:
            track = self._track
            if track is None or time.monotonic() - self._checked_at > STALE_SECONDS:
                return None
            self._track = None
            self._played.add(track.path)
            self._recent.append(track.path)
            self._unsaved.append(track.path)
            self._busy_until = time.monotonic() + 1800
        self._prepare_wake.set()
        return track

    def status(self) -> dict:
        with self._lock:
            folders = []
            for folder in self._folders:
                state, files = self._scans.get(folder, (PENDING, ()))
                folders.append({"path": folder, "state": state, "count": len(files),
                                "scanning": folder == self._scanning})
            return {"folders": folders, "total": len(self._pool),
                    "unusable": all(f["state"] not in (OK, PENDING) for f in folders)}

    # --- Threads ---

    def _run(self, step, wake):
        while not self._stop.is_set():
            wake.clear()
            try:
                pause = step()
            except Exception:  # der Thread muss weiterlaufen, sonst fiele jede Pause aus
                log.exception("⚠ Nachrichten-Pause: Fehler beim Vorbereiten der MP3s.")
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
            enabled = self._cfg.get("enabled")
            for folder in self._folders:  # neue zuerst, ein Neueinlesen kann dauern
                if folder not in self._scans:
                    return folder
            for folder in self._folders:
                if folder in self._due_now:
                    return folder
                if enabled:  # sonst reicht der gespeicherte Stand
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
                        elif entry.name.lower().endswith(".mp3"):
                            if not entry.is_symlink():
                                found.add(entry.path)
                            elif is_allowed(entry.path, self.root):
                                found.add(os.path.realpath(entry.path))
            except OSError as e:
                if path == top:
                    return MISSING, []
                unreadable += 1
                log.debug("Nachrichten-Pause: %s nicht lesbar (%s).", path, e)
        # Ist das Laufwerk mittendrin verschwunden, wäre die Liste nur ein Rest.
        if unreadable and not os.path.isdir(top):
            return MISSING, []
        return (OK, sorted(found)) if found else (EMPTY, [])

    def _log_state(self, folder: str, state: str, files: list):
        if self._logged.get(folder) == state:
            return
        self._logged[folder] = state
        if state == OK:
            log.info("📰 Nachrichten-Pause: %d MP3s in %s.", len(files), folder)
            return
        reason = {EMPTY: "enthält keine MP3s", MISSING: "fehlt oder ist nicht lesbar",
                  FORBIDDEN: f"liegt außerhalb von {self.root}"}[state]
        log.log(logging.WARNING if self._cfg.get("enabled") else logging.INFO,
                "⚠ Nachrichten-Pause: Ordner %s %s, wird übersprungen.", folder, reason)

    def _rebuild_if_changed(self):
        with self._lock:
            if not self._changed:
                return
            self._changed = False
            lists = [self._scans[f][1] for f in self._folders if f in self._scans]
        pool = set().union(*lists)
        with self._lock:
            self._pool = list(pool)
            if self._track and self._track.path not in pool:
                self._track = None
        self._prepare_wake.set()

    def _prepare_step(self) -> float:
        if not self._loaded.wait(1):
            return 0
        self._save_played()
        now = time.monotonic()
        with self._lock:
            cfg, track, checked_at = self._cfg, self._track, self._checked_at
            busy = now < self._busy_until
        # Sonst bliebe die Platte des Netzlaufwerks rund um die Uhr wach.
        soon = news_break.active_slot(
            {**cfg, "window_minutes": float(cfg.get("window_minutes") or 0) + LEAD_MINUTES})
        if not cfg.get("enabled") or not (soon or busy):
            return 20
        if track:
            if now - checked_at < CHECK_SECONDS:
                return CHECK_SECONDS - (now - checked_at)
            if self._readable(track.path):
                with self._lock:
                    self._checked_at = time.monotonic()
                return CHECK_SECONDS
            with self._lock:
                if self._track is track:
                    self._track = None
        path = self._pick()
        if path is None:
            return CHECK_SECONDS
        if not self._readable(path):
            return 0.2
        track = Track(path, os.path.relpath(path, self.root),
                      audio_tags.read_display_tags(path), audio_tags.read_duration_seconds(path))
        with self._lock:
            # Der Ordner kann während des Lesens entfernt worden sein, das
            # Aufräumen in _rebuild_if_changed() hat dann nichts gesehen.
            if not self._changed and path in self._pool:
                self._track, self._checked_at = track, time.monotonic()
        return CHECK_SECONDS

    def _readable(self, path: str) -> bool:
        try:
            with open(path, "rb") as f:
                if f.read(65536):
                    return True
            reason = "leer"
        except OSError as e:
            reason = e
        log.warning("⚠ Nachrichten-Pause: %s nicht lesbar (%s), nehme einen anderen Titel.", path, reason)
        now = time.monotonic()
        with self._lock:
            self._bad[path] = now
            # Vielleicht ist gleich der ganze Ordner weg.
            for folder in self._folders:
                if (path in self._scans.get(folder, (None, ()))[1]
                        and now - self._scanned_at.get(folder, now) > 60):
                    self._due_now.add(folder)
        self._scan_wake.set()
        return False

    def _pick(self) -> str | None:
        """Gleichmäßig über alle Titel, Wiederholung erst nach einer vollen Runde."""
        now = time.monotonic()
        with self._lock:
            pool = self._pool
            played = set(self._played)
            recent = list(self._recent)
            self._bad = {p: at for p, at in self._bad.items() if now - at < BAD_SECONDS}
            usable = [p for p in pool if p not in self._bad]
        if not usable:
            return None
        fresh = [p for p in usable if p not in played]
        if not fresh:
            # Nur die vorhandenen Titel zurücksetzen: Ein gerade fehlender
            # Ordner macht später da weiter, wo er war.
            with self._lock:
                self._played.difference_update(pool)
            self._save("UPDATE played SET done = 0 WHERE path = ?", [(os.fsencode(p),) for p in pool])
            if len(usable) > 1:
                log.info("📰 Nachrichten-Pause: alle %d Titel liefen einmal, neue Runde.", len(usable))
            avoid = set(recent[-min(RECENT, len(usable) - 1):]) if len(usable) > 1 else set()
            fresh = [p for p in usable if p not in avoid]
        return random.choice(fresh)

    # --- gespeicherter Stand; ohne ihn läuft alles weiter, nur vergesslich ---

    def _load(self):
        try:
            os.makedirs(os.path.dirname(self._state_file), exist_ok=True)
            db = sqlite3.connect(self._state_file, timeout=10, check_same_thread=False)
            with db:
                # Pfade als BLOB: Dateinamen sind nicht immer gültiges UTF-8.
                db.execute("CREATE TABLE IF NOT EXISTS played (id INTEGER PRIMARY KEY, path BLOB UNIQUE NOT NULL,"
                           " done INTEGER NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS scans (folder BLOB PRIMARY KEY, state TEXT NOT NULL,"
                           " files BLOB NOT NULL)")
            played = [(os.fsdecode(p), done) for p, done in db.execute("SELECT path, done FROM played ORDER BY id")]
            scans = {}
            for folder, state, files in db.execute("SELECT folder, state, files FROM scans"):
                files = zlib.decompress(files)
                scans[os.fsdecode(folder)] = (state, [os.fsdecode(p) for p in files.split(b"\0")] if files else [])
        except (sqlite3.Error, OSError, zlib.error) as e:
            log.warning("⚠ Nachrichten-Pause: %s nicht nutzbar (%s), gespielte Titel werden nur bis zum "
                        "Neustart gemerkt.", self._state_file, e)
            return
        self._db = db
        with self._lock:
            self._scans = scans
            self._played = {p for p, done in played if done}
            self._recent.extend(p for p, _ in played[-RECENT:])
            self._changed = True

    def _save(self, sql: str, rows: list):
        if self._db is None:
            return
        try:
            with self._db_lock, self._db:
                self._db.executemany(sql, rows)
        except sqlite3.Error as e:
            log.warning("⚠ Nachrichten-Pause: Stand nicht gespeichert (%s).", e)

    def _save_played(self):
        with self._lock:
            paths, self._unsaved = self._unsaved, []
        if paths:
            self._save("INSERT OR REPLACE INTO played (path, done) VALUES (?, 1)", [(os.fsencode(p),) for p in paths])

    def _save_scan(self, folder: str, state: str, files: list):
        self._save("INSERT OR REPLACE INTO scans VALUES (?, ?, ?)",
                   [(os.fsencode(folder), state, zlib.compress(b"\0".join(map(os.fsencode, files))))])
