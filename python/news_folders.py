#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
news_folders.py — die MP3-Ordner der Nachrichten-Pause: zufällig auswählen,
merken, was schon lief. Das Einlesen steckt in folder_scan.py.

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
import threading
import time
from dataclasses import dataclass

import audio_tags
import news_break
from folder_scan import STATE_FOLDER, FolderScanner

log = logging.getLogger("newsfolders")

ROOT = "/app/news_mp3"  # der Mount aus docker-compose.yml, mehr ist nicht erlaubt
STATE_FILE = os.path.join(STATE_FOLDER, "news_folders.db")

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


class NewsFolders(FolderScanner):
    LABEL = "Nachrichten-Pause"

    def __init__(self, cfg: dict, root: str = None, state_file: str = None):
        super().__init__(cfg.get("mp3_folders") or [], root or ROOT, state_file or STATE_FILE)
        self._cfg = dict(cfg)
        self._played = set()         # in der laufenden Runde
        self._recent = collections.deque(maxlen=RECENT)
        self._unsaved = []
        self._bad = {}
        self._track, self._checked_at = None, 0.0
        self._busy_until = 0.0
        self._prepare_wake = threading.Event()
        self._wakes.append(self._prepare_wake)
        self._threads.append(self._thread(self._prepare_step, self._prepare_wake, "news-next"))

    def _active(self) -> bool:
        return bool(self._cfg.get("enabled"))

    # --- vom Hauptloop und Webserver aus, wartet nie auf Dateien ---

    def configure(self, cfg: dict):
        with self._lock:
            self._cfg = dict(cfg)
        self.set_folders(cfg.get("mp3_folders") or [])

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

    # --- Threads ---

    def _set_pool(self, lists: list):
        super()._set_pool(lists)
        with self._lock:
            if self._track and self._track.path not in set(self._pool):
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

    # --- gespeicherter Stand ---

    def _load_more(self, db):
        with db:
            # Pfade als BLOB: Dateinamen sind nicht immer gültiges UTF-8.
            db.execute("CREATE TABLE IF NOT EXISTS played (id INTEGER PRIMARY KEY, path BLOB UNIQUE NOT NULL,"
                       " done INTEGER NOT NULL)")
        played = [(os.fsdecode(p), done) for p, done in db.execute("SELECT path, done FROM played ORDER BY id")]
        with self._lock:
            self._played = {p for p, done in played if done}
            self._recent.extend(p for p, _ in played[-RECENT:])

    def _save_played(self):
        with self._lock:
            paths, self._unsaved = self._unsaved, []
        if paths:
            self._save("INSERT OR REPLACE INTO played (path, done) VALUES (?, 1)", [(os.fsencode(p),) for p in paths])
