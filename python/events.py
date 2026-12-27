# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
events.py — Ereignisprotokoll: Umschaltungen, Ausfälle, Abbrüche, Neustarts.

Speist die Lese-API (read_api.py). Die Tabellen liegen in title_log.db, weil
sie sich so wenig wiederherstellen lassen wie das Logbuch und dessen Sicherung
sie mitnimmt.

Der Hauptloop ruft nur add()/tick()/heard() auf, geschrieben wird in einem
eigenen Thread: eine gesperrte Datenbank darf nie das Audio anhalten. Ein
einziger Schreib-Thread heißt auch: IDs erscheinen in aufsteigender
Reihenfolge, ein Leser mit "alles nach ID x" übersieht nichts.
"""

import json
import logging
import os
import queue
import re
import sqlite3
import threading
import time
import uuid

log = logging.getLogger("radiozapper")

ALIVE_SECONDS = 60.0
STALL_SECONDS = 2.0
WRITE_ATTEMPTS = 3
MAX_DETAIL = 300

# Typ -> Bedeutung (steht so auch in /schema).
TYPES = {
    "start": "Dienst gestartet, auch nach Absturz oder Neustart",
    "crash": "Hauptloop durch einen unerwarteten Fehler beendet",
    "switch": "Anderer Sender läuft; reason nennt den Grund, station ist der neue Sender",
    "switch_failed": "Umschalten versucht, aber kein passender Sender gefunden; station läuft weiter",
    "station_blocked": "Senderausfall: Sender vorübergehend aus der Rotation genommen",
    "reconnect": "Sender liefert nichts, Verbindung wird neu aufgebaut",
    "silence": "Stille: Ton kommt an, liegt aber unter der Schwelle",
    "dead_air": "Stille so lange, dass weitergeschaltet wurde",
    "dropout": "Verbindungsabbruch zur Quelle: es kamen keine oder zu wenig Daten",
    "icecast_disconnect": "Verbindung vom Dienst zu Icecast abgebrochen",
    "listener_left": "Hörer nicht mehr verbunden; reason too_slow = Icecast hat ihn wegen Rückstand getrennt",
    "playback_stall": "Wiedergabe im Browser eines Hörers stockte (nur Startseite)",
    "loop_stall": "Hauptschleife hing länger als 2 s, ohne dass ein Umschalten der Grund war",
}
ERROR_TYPES = ("crash", "station_blocked", "reconnect", "dead_air", "dropout", "icecast_disconnect")
GAP_TYPES = ("silence", "dead_air", "dropout")

REASONS = {
    "speech": "Moderation erkannt",
    "jingle": "Bekannte Werbung oder Jingle erkannt",
    "zap_button": "ZAPPEN!-Knopf oder API-Befehl zap",
    "german": "Deutschsprachiger Song übersprungen",
    "christmas": "Weihnachtslied übersprungen",
    "christmas_button": "Weihnachtslied von Hand gemeldet",
    "manual": "Sender von Hand oder per API gewählt",
    "station_disabled": "Laufender Sender wurde deaktiviert oder gelöscht",
    "no_audio": "Sender liefert kein Audio",
    "silence": "Sender sendet nur Stille",
    "too_slow": "Empfänger kam nicht hinterher: langsame Verbindung oder angehaltene Wiedergabe",
    "buffer_dead": "Vorgepufferte Quelle ist im Hintergrund gestorben",
}

_URL = re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)
_INSERT = ("INSERT INTO events (ts, type, station_id, station_name, reason, seconds, listener, data)"
           " VALUES (?, ?, ?, ?, ?, ?, ?, ?)")


def clean_detail(text):
    """Fehlertext ohne Adressen: Stream-URLs können Zugangsdaten enthalten."""
    return _URL.sub("<url>", " ".join(text.split()))[:MAX_DETAIL] if text else None


def error_of(source):
    """Letzte ffmpeg-Fehlermeldung einer Quelle oder None."""
    return clean_detail(source.error_text()) if hasattr(source, "error_text") else None


class EventLog:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.started_at = time.time()
        self.version = ""
        self.since = None         # seit wann der laufende Sender läuft
        self._playing = None
        self._station = None      # laufender Radiosender, None im Musikmodus
        self._last_tick = None    # monotonic
        self._recorded = set()    # Typen seit dem letzten tick()
        self._last_alive = 0.0
        self._heard = {}          # station_id -> letzter Zeitpunkt mit Ton
        self._queue: queue.Queue = queue.Queue(maxsize=1000)
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        conn = self._connect()
        try:
            with conn:
                self._create(conn)
            row = conn.execute("SELECT value FROM event_meta WHERE key = 'alive'").fetchone()
            self.previous_alive = float(row[0]) if row else None
        finally:
            conn.close()
        threading.Thread(target=self._run, daemon=True, name="event-log").start()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    @staticmethod
    def _create(conn):
        conn.execute("BEGIN IMMEDIATE")  # Anlegen und Übernahme ganz oder gar nicht
        # AUTOINCREMENT: ohne das vergäbe SQLite die höchste ID nach einem
        # Löschen noch einmal, und ein Leser hielte sie für schon gelesen.
        conn.execute(
            "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " ts REAL NOT NULL, type TEXT NOT NULL, station_id TEXT, station_name TEXT,"
            " reason TEXT, seconds REAL, listener INTEGER, data TEXT)")
        conn.execute("CREATE INDEX IF NOT EXISTS events_ts ON events (ts)")
        conn.execute("CREATE INDEX IF NOT EXISTS events_station ON events (type, station_id, ts)")
        conn.execute("CREATE TABLE IF NOT EXISTS listener_samples ("
                     "id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, listeners INTEGER NOT NULL,"
                     " groups TEXT NOT NULL)")
        conn.execute("CREATE INDEX IF NOT EXISTS listener_samples_ts ON listener_samples (ts)")
        conn.execute("CREATE TABLE IF NOT EXISTS station_heard ("
                     "station_id TEXT PRIMARY KEY, ts REAL NOT NULL)")
        conn.execute("CREATE TABLE IF NOT EXISTS event_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        if conn.execute("SELECT 1 FROM event_meta WHERE key = 'db_id'").fetchone():
            return
        conn.execute("INSERT INTO event_meta VALUES ('db_id', ?)", (uuid.uuid4().hex,))
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "station_gaps" in tables:  # einmalig: was vor dem Protokoll schon gemessen war
            conn.execute("INSERT INTO events (ts, type, station_id, station_name, seconds, listener)"
                         " SELECT ts, kind, station_id, station_name, seconds, listener"
                         " FROM station_gaps ORDER BY ts")
        for table, column in (("station_stats", "hour"), ("gap_time", "hour"), ("title_log", "last_seen")):
            if table in tables:
                conn.execute(
                    f"INSERT INTO station_heard SELECT station_id, MAX({column}) FROM {table}"
                    " WHERE true GROUP BY station_id"
                    " ON CONFLICT (station_id) DO UPDATE SET ts = MAX(ts, excluded.ts)")

    # ---- Hauptloop ----

    def add(self, kind: str, now: float, station: dict = None, reason: str = None,
            seconds: float = None, listener: bool = None, **data):
        if kind not in TYPES:
            raise ValueError(f"Unbekannter Ereignistyp: {kind}")
        self._recorded.add(kind)
        self._insert(kind, now, station, reason, seconds, listener, data)

    def _insert(self, kind, now, station, reason, seconds, listener, data):
        data = {k: v for k, v in data.items() if v is not None}
        self._put(_INSERT, [(now, kind, station and station["id"], station and station["name"], reason,
                             None if seconds is None else round(seconds, 2),
                             None if listener is None else int(bool(listener)),
                             json.dumps(data, ensure_ascii=False) if data else None)])

    def start(self, station: dict, version: str, now: float):
        self.version = version
        previous = self.previous_alive
        self.add("start", now, station, version=version,
                 last_alive=previous, downtime_seconds=None if previous is None
                 else round(max(0.0, now - previous)))

    def gap(self, station: dict, kind: str, begin: float, seconds: float, listener: bool):
        self.add(kind, begin, station, seconds=seconds, listener=listener)

    def switch(self, old: dict, new: dict, reason: str, seconds: float, buffered: bool,
               listener: bool, now: float):
        if old["id"] == new["id"]:
            return
        self.add("switch", now, new, reason, seconds, listener,
                 **{"from": {"id": old["id"], "name": old["name"]}, "buffered": buffered})

    def heard(self, station: dict, now: float):
        """Der gehörte Sender hat gerade Ton geliefert."""
        self._heard[station["id"]] = now

    # ---- Andere Threads: an _recorded vorbei, das gehört dem Hauptloop ----

    def listeners(self, count: int, groups: dict):
        """Vom Listener-Gate, einmal pro Minute."""
        self._put("INSERT INTO listener_samples (ts, listeners, groups) VALUES (?, ?, ?)",
                  [(time.time(), count, json.dumps(groups))])

    def listener_left(self, ended: float, seconds: float, device: str, network: str, kbit: int,
                      too_slow: bool):
        self._insert("listener_left", ended, self._station_at(ended), "too_slow" if too_slow else None,
                     seconds, True, {"device": device, "network": network, "kbit_per_second": kbit})

    def playback_stall(self, begin: float, seconds: float, data: dict):
        self._insert("playback_stall", begin, self._station_at(begin), None, seconds, True, data)

    def _station_at(self, when: float):
        """Der Sender zu diesem Zeitpunkt; None, wenn seitdem gewechselt wurde."""
        station, since = self._station, self.since
        return station if station and since is not None and since <= when else None

    # ---- wieder Hauptloop ----

    def tick(self, station: dict, mode: str, listener: bool, now: float, mono: float):
        """Am Anfang jedes Loop-Durchlaufs."""
        if self._last_tick is not None and mono - self._last_tick > STALL_SECONDS:
            # Ein Umschalten bringt seine Dauer selbst mit.
            if not self._recorded & {"switch", "switch_failed"}:
                during = sorted(self._recorded)
                length = mono - self._last_tick
                self.add("loop_stall", now - length, station, seconds=length, listener=listener,
                         during=during or None)
        self._last_tick = mono
        self._recorded.clear()
        if self._playing != (mode, station["id"]):
            self._playing, self.since = (mode, station["id"]), now
            self._station = station if mode == "radio" else None
        if now - self._last_alive >= ALIVE_SECONDS:
            self._last_alive = now
            self._put("INSERT INTO event_meta VALUES ('alive', ?) ON CONFLICT (key)"
                      " DO UPDATE SET value = excluded.value", [(str(now),)])
            self._flush_heard()

    def _flush_heard(self):
        if self._heard:
            heard, self._heard = self._heard, {}
            self._put("INSERT INTO station_heard VALUES (?, ?) ON CONFLICT (station_id)"
                      " DO UPDATE SET ts = excluded.ts", list(heard.items()))

    def close(self):
        self._flush_heard()
        self._queue.join()

    # ---- Schreib-Thread ----

    def _put(self, sql: str, rows: list):
        try:
            self._queue.put_nowait((sql, rows))
        except queue.Full:
            log.warning("🧾 Ereignisprotokoll kommt nicht nach, %d Einträge verworfen.", len(rows))

    def _run(self):
        while True:
            sql, rows = self._queue.get()
            try:
                self._write(sql, rows)
            finally:
                self._queue.task_done()

    def _write(self, sql: str, rows: list):
        for attempt in range(1, WRITE_ATTEMPTS + 1):
            try:
                conn = self._connect()
                try:
                    with conn:
                        conn.executemany(sql, rows)
                    return
                finally:
                    conn.close()
            except sqlite3.Error as e:
                log.warning("🧾 Ereignisprotokoll: Datenbankfehler (%d/%d): %s", attempt, WRITE_ATTEMPTS, e)
                time.sleep(attempt)
