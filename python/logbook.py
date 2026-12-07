# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
logbook.py — Titel-Logbuch: welche Songs auf dem gehörten Sender liefen.

Eigene Datenbank titel/title_log.db: die gesammelten Titel lassen sich nicht
wiederherstellen, anders als ein Cache. Gemountet ist deshalb das ganze
Verzeichnis -- bei einem Einzeldatei-Mount läge das SQLite-Journal im Container
und ginge bei dessen Neubau verloren. Bis v1.12 lag die Tabelle in
song_fingerprints.db; sie wird einmalig übernommen und dort stehen gelassen.

Erfasst wird nur, was als Song geprüft ist (now_playing.Song); dessen
unveränderter Radiotext steht zusätzlich in `raw`.

observe() läuft im Hauptloop und tut nur Billiges; die Datenbank bedient ein
eigener Thread, damit eine Sperre nie das Audio anhält.
"""

import logging
import os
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
# Blieb observe() länger aus (Musiksammlung, toter Stream), wurde in der Zeit
# nichts gehört: neu anfangen zu zählen.
INTERRUPT_SECONDS = 30.0
# So lange nach einer Nachrichtenpause zählt der erste Song noch als der erste
# "nach der Pause" (manche Sender liefern den Titel erst nach 20-30 s).
AFTER_PAUSE_SECONDS = 5 * 60

_OLD_COLUMNS = "started_at, last_seen, station_id, station_name, artist, title, source"


class TitleLog:
    def __init__(self, db_path: str, legacy_db_path: str | None = None):
        self.db_path = db_path
        self._current = None   # (station_id, artist, title)
        self._since = 0.0
        self._written = None   # Zeitpunkt des letzten Schreibens
        self._last_prune = 0.0
        self._last_observed = 0.0
        self._pause = None       # (Beginn, letztes Fenster) der Nachrichtenpause
        self._reference = 0.0    # ab hier rückwärts zählt AIRING_GAP_SECONDS
        self._queue: queue.Queue = queue.Queue(maxsize=100)
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        conn = self._connect()
        with conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS title_log (
                id INTEGER PRIMARY KEY, started_at REAL NOT NULL, last_seen REAL NOT NULL,
                station_id TEXT NOT NULL, station_name TEXT NOT NULL,
                artist TEXT NOT NULL, title TEXT NOT NULL, source TEXT NOT NULL,
                raw TEXT, origin TEXT NOT NULL DEFAULT 'sender', order_sure INTEGER)""")
            conn.execute("CREATE INDEX IF NOT EXISTS title_log_song"
                         " ON title_log (station_id, last_seen)")
            conn.execute("CREATE INDEX IF NOT EXISTS title_log_started"
                         " ON title_log (started_at)")
        conn.close()
        if legacy_db_path:
            self._take_over(legacy_db_path)
        threading.Thread(target=self._run, daemon=True, name="title-log").start()

    def _take_over(self, legacy_db_path: str):
        """Einmalig die Einträge aus der alten Tabelle kopieren (nie löschen).
        user_version merkt sich das, damit später gelöschte Einträge nicht
        wiederkommen. Scheitert es, versucht der nächste Start es erneut."""
        if not os.path.isfile(legacy_db_path):  # ATTACH würde sie sonst anlegen
            return
        conn = self._connect()
        try:
            if conn.execute("PRAGMA user_version").fetchone()[0]:
                return
            conn.execute("ATTACH DATABASE ? AS legacy", (legacy_db_path,))
            with conn:
                copied = 0
                if conn.execute("SELECT 1 FROM legacy.sqlite_master"
                                " WHERE type = 'table' AND name = 'title_log'").fetchone():
                    copied = conn.execute(
                        f"INSERT INTO main.title_log ({_OLD_COLUMNS})"
                        f" SELECT {_OLD_COLUMNS} FROM legacy.title_log ORDER BY id").rowcount
                conn.execute("PRAGMA user_version = 1")
            if copied:
                log.info("📒 Logbuch: %d Einträge aus der alten Datenbank übernommen.", copied)
        except sqlite3.Error as e:
            log.error("📒 Logbuch: Übernahme der alten Einträge fehlgeschlagen: %s", e)
        finally:
            conn.close()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def observe(self, station: dict, song, source: str, now: float):
        """Einmal pro Analysefenster, solange das Logbuch aktiv ist."""
        if now - self._last_observed > INTERRUPT_SECONDS:
            self._current = None
        self._last_observed = now
        # Abgelaufen = laut Sender-Metadaten schon vorbei, also nicht gehört.
        if not song or not song.artist or not song.title or not song.is_running(now):
            self.reset()
            return
        key = (station["id"], song.artist, song.title)
        if key != self._current:
            self._current, self._since, self._written = key, now, None
            self._reference = now
            if self._pause:
                began, ended = self._pause
                if now - ended <= AFTER_PAUSE_SECONDS:
                    # Läuft noch der Song von vor der Pause, zählt die Pause
                    # nicht als Abstand -- egal wie lange sie gedauert hat.
                    self._reference = began
        if now - self._since < MIN_SECONDS or (
                self._written is not None and now - self._written < TOUCH_SECONDS):
            return
        self._written = now
        self._pause = None
        self._put((self.record, (station["id"], station["name"], song.artist, song.title,
                                 source, self._since, now, song.raw,
                                 int(song.source == "stream"), self._reference)))

    def pause(self, now: float):
        """Einmal pro Fenster während der Nachrichtenpause: nichts erfassen."""
        began = self._pause[0] if self._pause and now - self._pause[1] <= INTERRUPT_SECONDS else now
        self._pause = (began, now)
        self.reset()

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

    def record(self, station_id, station_name, artist, title, source, since, now,
               raw=None, order_sure=None, reference=None):
        conn = self._connect()
        try:
            with conn:
                row = conn.execute(
                    "SELECT id, last_seen FROM title_log WHERE station_id = ? AND last_seen >= ?"
                    " AND artist = ? COLLATE NOCASE AND title = ? COLLATE NOCASE"
                    " ORDER BY last_seen DESC LIMIT 1",
                    (station_id, (since if reference is None else reference) - AIRING_GAP_SECONDS,
                     artist, title)).fetchone()
                if row:
                    conn.execute("UPDATE title_log SET last_seen = ? WHERE id = ?", (now, row[0]))
                    return
                conn.execute(
                    "INSERT INTO title_log (started_at, last_seen, station_id, station_name,"
                    " artist, title, source, raw, order_sure) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (since, now, station_id, station_name, artist, title, source, raw, order_sure))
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
