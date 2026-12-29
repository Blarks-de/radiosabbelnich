# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
sample_recorder.py — Testaufnahmen zu den Fingerprint-Samples.

Ein Sample ist nur rund 2 s lang, zu kurz zum Beurteilen. Hier entsteht dazu
eine Aufnahme mit Zusammenhang: Vorlauf, das Sample und was bis zum Umschalten
noch kommt. Der Hauptloop meldet nur, was er ohnehin tut; Lernen, Erkennen und
Umschalten hängen an nichts davon ab. Deshalb fängt `_guarded` jeden Fehler:
lieber keine Aufnahme als ein gestörter Hauptloop.

Komprimieren (ffmpeg) und Schreiben laufen im eigenen Thread.
"""

import collections
import functools
import logging
import os
import queue
import re
import sqlite3
import subprocess
import threading
import time

import numpy as np

log = logging.getLogger("sample_recorder")

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ki_test", "aufnahmen")
DB_NAME = "aufnahmen.db"
PRE_SECONDS = 8.0
# Wird nicht umgeschaltet, gäbe es kein Ende: so viel Nachlauf reicht.
POST_SECONDS = 8.0
# Länger kein Fenster (Pause, Hänger): der Ton davor gehört nicht mehr dazu.
MAX_PAUSE_SECONDS = 5.0
RING_WINDOWS = 40

MATCH = "match"                # bekanntes Sample wiedererkannt
NEW_SWITCHED = "new_switched"  # neu gelernt, danach wegen Sprache umgeschaltet
NEW_KEPT = "new_kept"          # neu gelernt, aber nicht umgeschaltet
KINDS = (NEW_KEPT, NEW_SWITCHED, MATCH)


def limit_mb(environ=os.environ) -> float:
    """SAMPLE_RECORDINGS_MAX_MB aus .env; leer, 0 oder Unsinn = aus."""
    try:
        return max(0.0, float(environ.get("SAMPLE_RECORDINGS_MAX_MB") or 0))
    except ValueError:
        return 0.0


def last_clip_id(fp_db) -> int:
    """Höchste Clip-Nummer. match_or_learn() meldet "neu gelernt" und "zu
    wenig Merkmale, nichts gelernt" beide mit None; nur eine neue Nummer zeigt
    den Unterschied, ohne am Lernen selbst etwas zu ändern."""
    try:
        return fp_db.conn.execute("SELECT MAX(id) FROM clips").fetchone()[0] or 0
    except sqlite3.Error:
        return 0  # dann eben keine Aufnahme, der Hauptloop läuft weiter


def _guarded(method):
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        if self.broken:
            return
        try:
            method(self, *args, **kwargs)
        except Exception:
            self.broken = True
            log.exception("⚠ Testaufnahmen nach einem Fehler abgeschaltet.")
    return wrapper


class SampleRecorder:
    def __init__(self, folder: str, max_mb: float, sample_rate: int):
        self.folder, self.sample_rate = folder, sample_rate
        self.max_bytes = int(max_mb * 1024 * 1024)
        self.broken = False
        self._key = None
        self._last = 0.0
        self._ring = collections.deque(maxlen=RING_WINDOWS)
        self._pending = None
        self._queue = queue.Queue(maxsize=8)
        self._thread = threading.Thread(target=self._work, daemon=True, name="sample-rec")
        self._thread.start()

    # -- Meldungen aus dem Hauptloop ------------------------------------

    @_guarded
    def window(self, key, station: dict, pcm: np.ndarray, now: float):
        """Jedes gelesene Fenster. `key` ändert sich mit jedem Senderwechsel."""
        if key != self._key or now - self._last > MAX_PAUSE_SECONDS:
            self._clear()
        self._key, self._last = key, now
        self._ring.append(pcm)
        if self._pending:
            self._pending["after"].append(pcm)
            if self._seconds(self._pending["after"]) >= POST_SECONDS:
                self._finish(NEW_KEPT)

    @_guarded
    def sample(self, station: dict, matched: bool, clip_id: int, windows: int, now: float):
        """Die letzten `windows` Fenster waren das Sample."""
        if self._pending:
            self._finish(NEW_KEPT)
        ring = list(self._ring)
        before = ring[:-windows]
        while before and self._seconds(before[1:]) >= PRE_SECONDS:
            before.pop(0)
        self._pending = {"station": station, "matched": matched, "clip_id": clip_id, "ts": now,
                         "before": before, "sample": ring[-windows:], "after": [], "talking": True}

    @_guarded
    def speech_ended(self):
        if self._pending:
            self._pending["talking"] = False

    @_guarded
    def switched(self):
        """Umschalten wegen Sprache oder Treffer."""
        if self._pending:
            self._finish(NEW_SWITCHED if self._pending["talking"] else NEW_KEPT)

    @_guarded
    def reset(self):
        """Der Tonfluss reißt ab (Nachrichten-Pause, Neuverbindung)."""
        self._clear()

    @_guarded
    def close(self):
        self._clear()
        try:
            self._queue.put(None, timeout=1)
        except queue.Full:
            return
        self._thread.join(timeout=10)

    # -- intern ----------------------------------------------------------

    def _seconds(self, windows: list) -> float:
        return sum(w.size for w in windows) / self.sample_rate

    def _clear(self):
        # Lief die Sprache noch, ist offen, ob umgeschaltet worden wäre:
        # dann keine Aufnahme statt einer falschen Erkennungsart.
        if self._pending and not self._pending["talking"]:
            self._finish(NEW_KEPT)
        self._pending = None
        self._ring.clear()

    def _finish(self, kind: str):
        done, self._pending = self._pending, None
        start = self._seconds(done["before"])
        end = start + self._seconds(done["sample"])
        try:
            self._queue.put_nowait({
                "ts": done["ts"], "station_id": done["station"]["id"],
                "station_name": done["station"]["name"], "clip_id": done["clip_id"],
                "kind": MATCH if done["matched"] else kind, "sample_start": start, "sample_end": end,
                "duration": end + self._seconds(done["after"]),
                "windows": done["before"] + done["sample"] + done["after"]})
        except queue.Full:
            log.warning("⚠ Testaufnahme verworfen: das Schreiben kommt nicht nach.")

    def _work(self):
        while (job := self._queue.get()) is not None:
            try:
                self._write(job)
            except (OSError, sqlite3.Error, subprocess.SubprocessError) as e:
                log.warning("⚠ Testaufnahme nicht geschrieben: %s", e)

    def _write(self, job: dict):
        os.makedirs(self.folder, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(job["ts"]))
        station = re.sub(r"[^a-z0-9-]", "_", job["station_id"].lower())[:60]
        name = f"{stamp}_{station}_{job['clip_id']}.flac"
        path = os.path.join(self.folder, name)
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(self.sample_rate), "-ac", "1",
             "-i", "-", "-c:a", "flac", "-f", "flac", path + ".tmp"],
            input=np.concatenate(job["windows"]).tobytes(), check=True, timeout=60)
        os.replace(path + ".tmp", path)
        conn = sqlite3.connect(os.path.join(self.folder, DB_NAME), timeout=10)
        try:
            with conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS recordings (name TEXT PRIMARY KEY, ts REAL NOT NULL,"
                    " station_id TEXT NOT NULL, station_name TEXT NOT NULL, clip_id INTEGER NOT NULL,"
                    " kind TEXT NOT NULL, duration REAL NOT NULL, sample_start REAL NOT NULL,"
                    " sample_end REAL NOT NULL)")
                conn.execute(
                    "INSERT OR REPLACE INTO recordings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (name, job["ts"], job["station_id"], job["station_name"], job["clip_id"],
                     job["kind"], job["duration"], job["sample_start"], job["sample_end"]))
                self._prune(conn)
        finally:
            conn.close()
        log.debug("Testaufnahme %s (%s, %.1f s)", name, job["kind"], job["duration"])

    def _prune(self, conn):
        """Älteste zuerst löschen, bis das Limit wieder passt. Geht nach den
        Dateien im Ordner, nicht nach der Tabelle: so bleibt nichts liegen."""
        files = []
        for entry in os.scandir(self.folder):
            if entry.name.endswith((".flac", ".flac.tmp")):
                files.append((entry.name, entry.stat().st_size))
        total = sum(size for _, size in files)
        for name, size in sorted(files):  # Name beginnt mit dem Zeitstempel
            if total <= self.max_bytes:
                break
            os.remove(os.path.join(self.folder, name))
            conn.execute("DELETE FROM recordings WHERE name = ?", (name,))
            total -= size
