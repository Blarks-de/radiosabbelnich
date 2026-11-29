# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
logbook.py — Titel-Logbuch: welche Songs auf dem gehörten Sender liefen.

Eigene Tabelle `title_log` in song_fingerprints.db (kein zusätzlicher Mount;
"Clip-DB leeren" und der Fingerprint-Cache rühren sie nicht an). Geschrieben
wird nur geprüfter Sender-Titel (now_playing.Song), nie der rohe Radiotext.

observe() läuft im Hauptloop und tut nur Billiges; die Datenbank bedient ein
eigener Thread, damit eine Sperre nie das Audio anhält.
"""

import logging
import queue
import sqlite3
import threading
import time

log = logging.getLogger("radiozapper")

# Erst wer so lange am Stück läuft, zählt -- sonst stünde jeder Sender im Buch,
# den der Zapper nur kurz gestreift hat.
MIN_SECONDS = 20.0
# Derselbe Song auf demselben Sender ist eine neue Ausstrahlung, wenn er so
# lange nicht mehr gesehen wurde (Wegzappen und Zurückkommen zählt nicht neu).
AIRING_GAP_SECONDS = 15 * 60
TOUCH_SECONDS = 60.0
PRUNE_SECONDS = 3600.0


class TitleLog:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._current = None   # (station_id, artist, title)
        self._since = 0.0
        self._written = None   # Zeitpunkt des letzten Schreibens
        self._last_prune = 0.0
        self._queue: queue.Queue = queue.Queue(maxsize=100)
        with self._connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS title_log (
                id INTEGER PRIMARY KEY, started_at REAL NOT NULL, last_seen REAL NOT NULL,
                station_id TEXT NOT NULL, station_name TEXT NOT NULL,
                artist TEXT NOT NULL, title TEXT NOT NULL, source TEXT NOT NULL)""")
            conn.execute("CREATE INDEX IF NOT EXISTS title_log_song"
                         " ON title_log (station_id, last_seen)")
        conn.close()
        threading.Thread(target=self._run, daemon=True, name="title-log").start()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def observe(self, station: dict, song, source: str, now: float):
        """Einmal pro Analysefenster, solange das Logbuch aktiv ist."""
        if not song or not song.artist or not song.title:
            self.reset()
            return
        key = (station["id"], song.artist, song.title)
        if key != self._current:
            self._current, self._since, self._written = key, now, None
        if now - self._since < MIN_SECONDS or (
                self._written is not None and now - self._written < TOUCH_SECONDS):
            return
        self._written = now
        self._put((self.record, (station["id"], station["name"], song.artist, song.title,
                                 source, self._since, now)))

    def reset(self):
        self._current = None

    def prune_if_due(self, retention_days: int, now: float):
        if now - self._last_prune >= PRUNE_SECONDS:
            self._last_prune = now
            self._put((self.prune, (retention_days, now)))

    def prune_soon(self):
        self._last_prune = 0.0

    def _put(self, job):
        try:
            self._queue.put_nowait(job)
        except queue.Full:
            log.warning("📒 Logbuch kommt nicht nach, Eintrag verworfen.")

    def _run(self):
        while True:
            function, args = self._queue.get()
            try:
                function(*args)
            except sqlite3.Error as e:
                log.warning("📒 Logbuch: Datenbankfehler: %s", e)
            finally:
                self._queue.task_done()

    def record(self, station_id, station_name, artist, title, source, since, now):
        conn = self._connect()
        try:
            with conn:
                row = conn.execute(
                    "SELECT id, last_seen FROM title_log WHERE station_id = ? AND last_seen >= ?"
                    " AND artist = ? COLLATE NOCASE AND title = ? COLLATE NOCASE"
                    " ORDER BY last_seen DESC LIMIT 1",
                    (station_id, since - AIRING_GAP_SECONDS, artist, title)).fetchone()
                if row:
                    conn.execute("UPDATE title_log SET last_seen = ? WHERE id = ?", (now, row[0]))
                    return
                conn.execute(
                    "INSERT INTO title_log (started_at, last_seen, station_id, station_name,"
                    " artist, title, source) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (since, now, station_id, station_name, artist, title, source))
            log.debug("📒 Logbuch: %s - %s (%s)", artist, title, station_name)
        finally:
            conn.close()

    def prune(self, retention_days: int, now: float):
        conn = self._connect()
        try:
            with conn:
                deleted = conn.execute("DELETE FROM title_log WHERE started_at < ?",
                                       (now - retention_days * 86400,)).rowcount
            if deleted:
                log.info("📒 Logbuch: %d Einträge älter als %d Tage gelöscht.", deleted, retention_days)
        finally:
            conn.close()

    def entries(self, limit: int = 100) -> list:
        conn = self._connect()
        try:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT started_at, station_name, artist, title, source FROM title_log"
                                " ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def drain(self):
        """Wartet, bis alle anstehenden Aufträge erledigt sind (für Tests)."""
        self._queue.join()
