# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
zap_recorder.py — was lief, als jemand ZAPPEN gedrückt hat.

Sammelt Material für eine spätere Trailer-Erkennung: die letzten 90 s des
Senders als FLAC, dazu die Stelle des Knopfdrucks. Nur sammeln, Erkennung und
Umschalten wissen davon nichts.

Der Hauptloop liest dem Hörer voraus (Playout-Delay), und dessen Player hinkt
noch einmal hinterher. Deshalb zwei Stellen: `sent_at` verließ beim Drücken den
Server, `heard_at` war zu hören, soweit der Browser seinen Rückstand kennt. Was
schon gelesen, aber noch nicht gesendet war, bleibt als Nachlauf dran.

snapshot() kopiert nur Verweise. save() kommt erst nach dem Umschalten, und
komprimiert wird im eigenen Thread mit niedriger Priorität.
"""

import collections
import functools
import logging
import math
import os
import queue
import re
import sqlite3
import subprocess
import threading
import time

import numpy as np

log = logging.getLogger("zap_recorder")

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zapp_aufnahmen")
DB_NAME = "zapp_aufnahmen.db"
SECONDS = 90.0
MIN_SECONDS = 3.0
MAX_PAUSE_SECONDS = 5.0  # länger kein Fenster: der Ton davor gehört nicht mehr dazu
RING_WINDOWS = 170       # 90 s und der längste einstellbare Vorlauf, rund 15 MB
MAX_PLAYER_DELAY = 300.0
_ADOPTED = object()


def limit_mb(environ=os.environ) -> float:
    """ZAPP_RECORDINGS_MAX_MB aus .env; leer, 0 oder Unsinn = aus."""
    try:
        value = float(environ.get("ZAPP_RECORDINGS_MAX_MB") or 0)
    except ValueError:
        return 0.0
    return value if 0 < value < math.inf else 0.0


def clean_delay(value) -> float | None:
    """Rückstand laut Browser in Sekunden, None bei allem Unglaubwürdigen."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 <= value <= MAX_PLAYER_DELAY else None


def write_flac(path: str, windows: list, sample_rate: int):
    """Fensterweise statt am Stück: 9 MB auf einmal zu kopieren hielte den
    Hauptloop mit auf. Unter dem endgültigen Namen steht nur Fertiges."""
    with subprocess.Popen(
            ["nice", "-n", "15", "ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(sample_rate),
             "-ac", "1", "-i", "-", "-c:a", "flac", "-f", "flac", path + ".tmp"],
            stdin=subprocess.PIPE) as process:
        for window in windows:
            process.stdin.write(window.tobytes())
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, "ffmpeg")
    os.replace(path + ".tmp", path)


def _guarded(method):
    """Lieber keine Aufnahme als ein gestörter Hauptloop."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        if self.broken:
            return None
        try:
            return method(self, *args, **kwargs)
        except Exception:
            self.broken = True
            log.exception("⚠ ZAPPEN-Aufnahmen nach einem Fehler abgeschaltet.")
            return None
    return wrapper


class ZapRecorder:
    def __init__(self, folder: str, max_mb: float, sample_rate: int):
        self.folder, self.sample_rate = folder, sample_rate
        self.max_bytes = int(max_mb * 1024 * 1024)
        self.broken = False
        self._key, self._last = None, 0.0
        self._ring = collections.deque(maxlen=RING_WINDOWS)
        self._queue = queue.Queue(maxsize=4)
        self._thread = threading.Thread(target=self._work, daemon=True, name="zap-rec")
        self._thread.start()

    # -- Meldungen aus dem Hauptloop ------------------------------------

    @_guarded
    def adopt(self, windows: list, now: float):
        """Ein vorgepufferter Sender übernimmt, sein Puffer wird noch gehört."""
        self._ring.clear()
        self._ring.extend(windows)
        self._key, self._last = _ADOPTED, now

    @_guarded
    def window(self, key, pcm: np.ndarray, now: float):
        """Jedes gelesene Fenster. `key` ändert sich mit jedem Senderwechsel."""
        if (key != self._key and self._key is not _ADOPTED) or now - self._last > MAX_PAUSE_SECONDS:
            self._ring.clear()
        self._key, self._last = key, now
        self._ring.append(pcm)

    @_guarded
    def reset(self):
        """Der Tonfluss reißt ab (Nachrichten-Pause, Neuverbindung)."""
        self._ring.clear()
        self._key = None

    @_guarded
    def snapshot(self, station: dict, pressed_at: float, player_delay, unsent: float, now: float) -> dict | None:
        """`unsent`: gelesen, aber noch nicht gesendet (Playout-Delay), in Sekunden.
        Zwischen Klick und Aufruf lief der Ton weiter, das wird zurückgerechnet."""
        if now - self._last > MAX_PAUSE_SECONDS:
            return None
        windows = list(self._ring)
        duration = sum(w.size for w in windows) / self.sample_rate
        sent = duration - unsent - max(0.0, now - pressed_at)
        first = 0
        while first < len(windows) and sent - windows[first].size / self.sample_rate >= SECONDS:
            sent -= windows[first].size / self.sample_rate
            duration -= windows[first].size / self.sample_rate
            first += 1
        if sent < MIN_SECONDS:
            return None
        delay = clean_delay(player_delay)
        return {"ts": pressed_at, "station_id": station["id"], "station_name": station["name"],
                "duration": duration, "sent_at": sent, "player_delay": delay,
                "heard_at": sent - delay if delay is not None and delay <= sent else None,
                "windows": windows[first:]}

    @_guarded
    def save(self, job: dict | None):
        if job is None:
            return
        try:
            self._queue.put_nowait(job)
        except queue.Full:
            log.warning("⚠ ZAPPEN-Aufnahme verworfen: das Schreiben kommt nicht nach.")

    @_guarded
    def close(self):
        try:
            self._queue.put(None, timeout=1)
        except queue.Full:
            return
        self._thread.join(timeout=10)

    # -- Thread ----------------------------------------------------------

    def _work(self):
        while (job := self._queue.get()) is not None:
            try:
                self._write(job)
            except (OSError, sqlite3.Error, subprocess.SubprocessError) as e:
                log.warning("⚠ ZAPPEN-Aufnahme nicht geschrieben: %s", e)

    def _write(self, job: dict):
        os.makedirs(self.folder, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(job["ts"]))
        name = f"{stamp}_{re.sub(r'[^a-z0-9-]', '_', job['station_id'].lower())[:60]}.flac"
        path = os.path.join(self.folder, name)
        write_flac(path, job["windows"], self.sample_rate)
        conn = sqlite3.connect(os.path.join(self.folder, DB_NAME), timeout=10)
        try:
            with conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS recordings (name TEXT PRIMARY KEY, ts REAL NOT NULL,"
                    " station_id TEXT NOT NULL, station_name TEXT NOT NULL, duration REAL NOT NULL,"
                    " sent_at REAL NOT NULL, heard_at REAL, player_delay REAL)")
                conn.execute("INSERT OR REPLACE INTO recordings VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (name, job["ts"], job["station_id"], job["station_name"], job["duration"],
                              job["sent_at"], job["heard_at"], job["player_delay"]))
                self._prune(conn)
        finally:
            conn.close()
        log.info("🎙  ZAPPEN-Aufnahme %s: %.0f s, gedrückt bei %.1f s%s.", name, job["duration"], job["sent_at"],
                 "" if job["heard_at"] is None else f", gehört {job['heard_at']:.1f} s")

    def _prune(self, conn):
        """Älteste zuerst löschen, bis das Limit wieder passt."""
        files = [(entry.name, entry.stat().st_size) for entry in os.scandir(self.folder)
                 if entry.name.endswith((".flac", ".flac.tmp"))]
        total = sum(size for _, size in files)
        for name, size in sorted(files):  # Name beginnt mit dem Zeitstempel
            if total <= self.max_bytes:
                break
            os.remove(os.path.join(self.folder, name))
            conn.execute("DELETE FROM recordings WHERE name = ?", (name,))
            total -= size
