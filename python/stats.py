# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
stats.py — Zahlen für die Statistik-Seite: erfassen und auswerten.

Erfasst wird je Stunde, Sender und "hört jemand?" eine Zeile mit Zählern in
station_stats. Die Tabelle liegt bewusst in title_log.db: sie lässt sich so
wenig wiederherstellen wie das Logbuch und wird von dessen Sicherung
mitgenommen. Die Erfassung läuft immer, nur die Anzeige hängt am Schalter
statistics.enabled.

Was NICHT zählt (Nachrichtenpause, Totluft, Sabbelfilter aus ...),
entscheidet der Hauptloop, der diese Fälle als einziger kennt.

Lücken (gaps.py) stehen einzeln in station_gaps, dazu die geprüfte Zeit je
Stunde in gap_time als Nenner für "pro Stunde". Eigene Tabelle statt Spalte in
station_stats, weil die Lückenprüfung auch bei abgeschaltetem Sabbelfilter misst
und solche Stunden sonst im Sabbel-Ranking auftauchten.

window()/zap()/probe()/flush_if_due() laufen im Hauptloop und rechnen nur im
Speicher; geschrieben wird einmal pro Minute in einem eigenen Thread.
build() läuft im Webserver-Thread mit eigener Verbindung.
"""

import datetime
import logging
import os
import queue
import re
import sqlite3
import threading
import unicodedata
import zoneinfo

log = logging.getLogger("radiozapper")

FLUSH_SECONDS = 60.0
# Darunter steht ein Sender als "zu wenig Daten" da: ein einziger Zapp in fünf
# Minuten ergäbe sonst 12 Zapps pro Stunde.
MIN_RANK_SECONDS = 3600.0
MIN_PROBES = 10
MIN_CELL_SECONDS = 600.0
TOP_SONGS = 20
TOP_ARTISTS = 15
RECENT_GAPS = 50

ZAP_KINDS = ("speech", "jingle", "manual", "german")
_COUNTERS = ("seconds", "speech_seconds", "zaps_speech", "zaps_jingle", "zaps_manual",
             "zaps_german", "probes", "probes_speech")

_STATS_SQL = (
    f"INSERT INTO station_stats (hour, station_id, listener, station_name, {', '.join(_COUNTERS)})"
    f" VALUES ({', '.join('?' * (4 + len(_COUNTERS)))})"
    " ON CONFLICT (hour, station_id, listener) DO UPDATE SET station_name = excluded.station_name, "
    + ", ".join(f"{c} = {c} + excluded.{c}" for c in _COUNTERS))
_GAP_TIME_SQL = ("INSERT INTO gap_time VALUES (?, ?, ?, ?) ON CONFLICT (hour, station_id) DO UPDATE"
                 " SET station_name = excluded.station_name, seconds = seconds + excluded.seconds")
_GAP_SQL = "INSERT INTO station_gaps VALUES (?, ?, ?, ?, ?, ?)"
_CHRISTMAS_SQL = "INSERT INTO christmas_log VALUES (?, ?, ?, ?, ?, ?, ?)"


class StationStats:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._pending = {}  # (Stunde, station_id, listener) -> [Name, {Zähler}]
        self._pending_gap_time = {}  # (Stunde, station_id) -> [Name, Sekunden]
        self._last_flush = 0.0
        self._queue: queue.Queue = queue.Queue(maxsize=100)  # (SQL, Zeilen)
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        conn = self._connect()
        with conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS station_stats ("
                "hour INTEGER NOT NULL, station_id TEXT NOT NULL, listener INTEGER NOT NULL,"
                " station_name TEXT NOT NULL, "
                + ", ".join(f"{c} REAL NOT NULL DEFAULT 0" for c in _COUNTERS)
                + ", PRIMARY KEY (hour, station_id, listener))")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS christmas_log ("
                "ts REAL NOT NULL, station_id TEXT NOT NULL, station_name TEXT NOT NULL,"
                " artist TEXT NOT NULL, title TEXT NOT NULL, action TEXT NOT NULL,"
                " listener INTEGER NOT NULL)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS station_gaps ("
                "ts REAL NOT NULL, station_id TEXT NOT NULL, station_name TEXT NOT NULL,"
                " kind TEXT NOT NULL, seconds REAL NOT NULL, listener INTEGER NOT NULL)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS gap_time ("
                "hour INTEGER NOT NULL, station_id TEXT NOT NULL, station_name TEXT NOT NULL,"
                " seconds REAL NOT NULL, PRIMARY KEY (hour, station_id))")
        conn.close()
        threading.Thread(target=self._run, daemon=True, name="station-stats").start()

    def _connect(self):
        return sqlite3.connect(self.db_path, timeout=10)

    def _add(self, station: dict, listener: bool, now: float, **values):
        key = (int(now // 3600) * 3600, station["id"], int(bool(listener)))
        entry = self._pending.setdefault(key, [station["name"], dict.fromkeys(_COUNTERS, 0)])
        entry[0] = station["name"]
        for name, value in values.items():
            entry[1][name] += value

    def window(self, station: dict, speech: bool, listener: bool, now: float, seconds: float):
        """Ein gezähltes Analysefenster des laufenden Senders."""
        self._add(station, listener, now, seconds=seconds, speech_seconds=seconds if speech else 0)

    def zap(self, station: dict, kind: str, listener: bool, now: float):
        """Von diesem Sender wurde weggeschaltet (kind aus ZAP_KINDS)."""
        if kind not in ZAP_KINDS:
            raise ValueError(f"Unbekannte Zapp-Art: {kind}")
        self._add(station, listener, now, **{f"zaps_{kind}": 1})

    def probe(self, station: dict, speech: bool, listener: bool, now: float):
        """Der Sender wurde als Wechselkandidat geprüft: eine Stichprobe zu
        einem Zeitpunkt, den er nicht selbst bestimmt -- anders als die Zeit,
        in der er läuft und bei Sprache sofort verlassen wird."""
        self._add(station, listener, now, probes=1, probes_speech=1 if speech else 0)

    def christmas(self, station: dict, artist, title, action: str, listener: bool, now: float):
        """Ein Weihnachtslied: action "heard", "skipped" oder "marked". Selten,
        deshalb sofort in die Warteschlange statt in die Stundensummen."""
        self._put(_CHRISTMAS_SQL, [(now, station["id"], station["name"], artist or "",
                                    title or "", action, int(bool(listener)))])

    def gap(self, station: dict, kind: str, begin: float, seconds: float, listener: bool):
        """Eine beendete Lücke (kind aus gaps.KINDS), sofort wie christmas()."""
        self._put(_GAP_SQL, [(begin, station["id"], station["name"], kind, round(seconds, 1),
                              int(bool(listener)))])

    def gap_time(self, station: dict, now: float, seconds: float):
        """Auf Lücken geprüfte Zeit des laufenden Senders."""
        entry = self._pending_gap_time.setdefault((int(now // 3600) * 3600, station["id"]),
                                                  [station["name"], 0.0])
        entry[0] = station["name"]
        entry[1] += seconds

    def _put(self, sql: str, rows: list):
        try:
            self._queue.put_nowait((sql, rows))
        except queue.Full:
            log.warning("📊 Statistik kommt nicht nach, %d Einträge verworfen.", len(rows))

    def flush_if_due(self, now: float):
        if now - self._last_flush >= FLUSH_SECONDS:
            self._last_flush = now
            self.flush()

    def flush(self):
        if self._pending:
            pending, self._pending = self._pending, {}
            self._put(_STATS_SQL, [(*key, name, *(counts[c] for c in _COUNTERS))
                                   for key, (name, counts) in pending.items()])
        if self._pending_gap_time:
            pending, self._pending_gap_time = self._pending_gap_time, {}
            self._put(_GAP_TIME_SQL, [(*key, *entry) for key, entry in pending.items()])

    def close(self):
        self.flush()
        self._queue.join()

    def _run(self):
        while True:
            sql, rows = self._queue.get()
            try:
                self._write(sql, rows)
            except sqlite3.Error as e:
                log.warning("📊 Statistik: Datenbankfehler: %s", e)
            finally:
                self._queue.task_done()

    def _write(self, sql: str, rows: list):
        conn = self._connect()
        try:
            with conn:
                conn.executemany(sql, rows)
        finally:
            conn.close()


# ---------------------------------------------------------------- Auswertung

_APOSTROPHES = str.maketrans({c: "'" for c in "’‘´`ʼ"})
# "feat."-Zusätze: in Klammern auch ohne Punkt, frei stehend nur eindeutig
# ("ft" ohne Punkt ist in "6 ft Under" ein normales Wort).
_FEAT_BRACKET = re.compile(r"\s*[(\[]\s*(?:feat\.?|ft\.?|featuring)\s[^)\]]*[)\]]", re.IGNORECASE)
_FEAT_TAIL = re.compile(r"\s+(?:feat\.?|ft\.|featuring)\s+[^()\[\]]+", re.IGNORECASE)


def strip_feat(text: str) -> str:
    cleaned = _FEAT_TAIL.sub("", _FEAT_BRACKET.sub("", text))
    return " ".join(cleaned.split()) or " ".join(text.split())


def normalize(text: str) -> str:
    """Vergleichsschlüssel für Titel und Interpreten."""
    text = unicodedata.normalize("NFKC", text).translate(_APOSTROPHES)
    return strip_feat(text).casefold()


def merge_songs(rows) -> list:
    """rows: (artist, title, order_sure, Anzahl). Fasst Schreibweisen
    zusammen, auch vertauschtes "Titel - Interpret". Angezeigt wird die
    häufigste Schreibweise, bevorzugt aus Einträgen mit sicherer Reihenfolge."""
    songs = {}
    for artist, title, order_sure, count in rows:
        a, t = normalize(artist), normalize(title)
        if not a or not t:
            continue
        song = songs.setdefault(tuple(sorted((a, t))), {"count": 0, "spellings": {}})
        song["count"] += count
        spelling = (strip_feat(artist), strip_feat(title))
        sure, total = song["spellings"].get(spelling, (0, 0))
        song["spellings"][spelling] = (sure + (count if order_sure else 0), total + count)
    result = []
    for song in songs.values():
        artist, title = max(song["spellings"], key=lambda s: (song["spellings"][s], s))
        result.append({"artist": artist, "title": title, "count": song["count"]})
    result.sort(key=lambda s: (-s["count"], s["artist"].casefold(), s["title"].casefold()))
    return result


def top_artists(songs: list) -> list:
    artists = {}
    for song in songs:
        entry = artists.setdefault(normalize(song["artist"]), {"artist": song["artist"], "count": 0})
        entry["count"] += song["count"]
    return sorted(artists.values(), key=lambda a: (-a["count"], a["artist"].casefold()))


def _zone(name):
    try:
        return zoneinfo.ZoneInfo(name) if name else datetime.timezone.utc
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        return datetime.timezone.utc


def _ranking(rows, zone, min_seconds=MIN_RANK_SECONDS):
    """rows: (hour, station_id, name, *_COUNTERS), nach hour sortiert."""
    stations, cells = {}, {}
    for hour, station_id, name, *values in rows:
        counts = dict(zip(_COUNTERS, values))
        station = stations.setdefault(station_id, dict.fromkeys(_COUNTERS, 0))
        station["name"] = name  # jüngster Name gewinnt
        for key in _COUNTERS:
            station[key] += counts[key]
        local = datetime.datetime.fromtimestamp(hour, zone).hour
        cell = cells.setdefault((station_id, local), [0.0, 0.0])
        cell[0] += counts["seconds"]
        cell[1] += counts["zaps_speech"] + counts["zaps_jingle"] + counts["zaps_manual"]

    ranking = []
    for station_id, s in stations.items():
        seconds = s["seconds"]
        zaps = s["zaps_speech"] + s["zaps_jingle"] + s["zaps_manual"]
        ranked = seconds >= min_seconds and seconds > 0
        ranking.append({
            "id": station_id,
            "name": s["name"],
            "seconds": round(seconds),
            "ranked": ranked,
            "zaps_per_hour": round(zaps * 3600 / seconds, 2) if ranked else None,
            "zaps_speech": int(s["zaps_speech"]),
            "zaps_jingle": int(s["zaps_jingle"]),
            "zaps_manual": int(s["zaps_manual"]),
            "zaps_german": int(s["zaps_german"]),
            "probes": int(s["probes"]),
            "probe_speech_share": (round(s["probes_speech"] / s["probes"], 3)
                                   if s["probes"] >= MIN_PROBES else None),
            "speech_share": round(s["speech_seconds"] / seconds, 3) if seconds else None,
        })
    # "Sabbelste" zuerst; Sender mit zu wenig Daten hinten, die längsten oben.
    ranking.sort(key=lambda r: (not r["ranked"], -(r["zaps_per_hour"] or 0), -r["seconds"],
                                r["name"].casefold()))

    ranked = [r for r in ranking if r["ranked"]]
    best = (min(ranked, key=lambda r: (r["zaps_per_hour"], -r["seconds"]))["id"]
            if len(ranked) > 1 else None)

    heatmap = []
    for row in ranked:
        values = []
        for hour in range(24):
            seconds, zaps = cells.get((row["id"], hour), (0.0, 0.0))
            values.append(round(zaps * 3600 / seconds, 1) if seconds >= MIN_CELL_SECONDS else None)
        heatmap.append({"name": row["name"], "values": values})
    return ranking, best, heatmap


def _station_rows(conn, since: float) -> list:
    return conn.execute(
        "SELECT hour, station_id, station_name, "
        + ", ".join(f"SUM({c})" for c in _COUNTERS)
        + " FROM station_stats WHERE hour >= ? GROUP BY hour, station_id ORDER BY hour",
        (int(since // 3600) * 3600,)).fetchall()


def chatter(db_path: str, now: float, days: int, min_seconds: float) -> dict:
    """station_id -> Zapps pro Stunde, nur für Sender mit genug Daten (für die
    Sabbel-Ampel in der Senderliste)."""
    if not os.path.isfile(db_path):
        return {}
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        rows = _station_rows(conn, now - days * 86400)
    finally:
        conn.close()
    ranking = _ranking(rows, datetime.timezone.utc, min_seconds)[0]
    return {r["id"]: r["zaps_per_hour"] for r in ranking if r["ranked"]}


def _christmas(rows) -> dict:
    stations, songs = {}, {}
    for station_id, name, artist, title, action in rows:
        station = stations.setdefault(station_id, {"name": name, "count": 0, "skipped": 0})
        station["name"] = name
        station["count"] += 1
        station["skipped"] += action == "skipped"
        if title:
            song = songs.setdefault((normalize(artist), normalize(title)),
                                    {"artist": artist, "title": title, "count": 0})
            song["count"] += 1
    order = lambda key: lambda row: (-row["count"], row[key].casefold())
    return {"total": len(rows), "skipped": sum(s["skipped"] for s in stations.values()),
            "stations": sorted(stations.values(), key=order("name")),
            "songs": sorted(songs.values(), key=order("title"))[:TOP_SONGS]}


def _gaps(rows, watched) -> dict:
    """rows: (ts, station_id, name, kind, seconds), nach ts sortiert.
    watched: (station_id, name, geprüfte Sekunden). In Anzahl, Dauer und längste
    zählt nur Stille; Totluft und Abbrüche stehen getrennt daneben."""
    stations = {}

    def entry(station_id, name):
        station = stations.setdefault(station_id, {
            "id": station_id, "count": 0, "total": 0.0, "longest": 0.0, "last": None,
            "dead_air": 0, "dropouts": 0, "watched": 0.0})
        station["name"] = name
        return station

    for station_id, name, seconds in watched:
        entry(station_id, name)["watched"] = seconds
    for ts, station_id, name, kind, seconds in rows:
        station = entry(station_id, name)
        if kind == "dead_air":
            station["dead_air"] += 1
        elif kind == "dropout":
            station["dropouts"] += 1
        else:
            station["count"] += 1
            station["total"] += seconds
            station["longest"] = max(station["longest"], seconds)
            station["last"] = ts
    for station in stations.values():
        enough = station["watched"] >= MIN_RANK_SECONDS
        station["per_hour"] = (round(station["count"] * 3600 / station["watched"], 2)
                               if enough else None)
        station["total"] = round(station["total"], 1)
        station["watched"] = round(station["watched"])
    return {
        # Wer nie eine Lücke hatte, steht nur in "clean".
        "stations": sorted((s for s in stations.values()
                            if s["count"] or s["dead_air"] or s["dropouts"]),
                           key=lambda s: (s["per_hour"] is None, -(s["per_hour"] or 0),
                                          -s["count"], s["name"].casefold())),
        "clean": sum(not (s["count"] or s["dead_air"] or s["dropouts"])
                     for s in stations.values()),
        "recent": [{"ts": ts, "name": name, "kind": kind, "seconds": seconds}
                   for ts, _, name, kind, seconds in reversed(rows[-RECENT_GAPS:])],
    }


def build(db_path: str, days, now: float, tz: str = None) -> dict:
    """Alles für die Statistik-Seite, fertig zusammengefasst. days=None: alles."""
    since = 0 if days is None else now - days * 86400
    result = {
        "days": days, "ranking": [], "best_station_id": None, "heatmap": [],
        "songs": [], "artists": [], "stations": [], "airings": 0,
        "christmas": {"total": 0, "skipped": 0, "stations": [], "songs": []},
        "gaps": _gaps([], []), "gaps_since": None,
        "stats_since": None, "songs_since": None,
        "min_rank_seconds": MIN_RANK_SECONDS,
    }
    if not os.path.isfile(db_path):
        return result
    conn = sqlite3.connect(db_path, timeout=10)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "station_stats" in tables:
            rows = _station_rows(conn, since)
            result["ranking"], result["best_station_id"], result["heatmap"] = _ranking(rows, _zone(tz))
            result["stats_since"] = conn.execute("SELECT MIN(hour) FROM station_stats").fetchone()[0]
        if "christmas_log" in tables:
            result["christmas"] = _christmas(conn.execute(
                "SELECT station_id, station_name, artist, title, action FROM christmas_log"
                " WHERE ts >= ? ORDER BY ts", (since,)).fetchall())
        if "station_gaps" in tables and "gap_time" in tables:
            result["gaps"] = _gaps(
                conn.execute("SELECT ts, station_id, station_name, kind, seconds FROM station_gaps"
                             " WHERE ts >= ? ORDER BY ts", (since,)).fetchall(),
                # MAX(hour) legt fest, aus welcher Zeile SQLite den Namen nimmt.
                [row[:3] for row in conn.execute(
                    "SELECT station_id, station_name, SUM(seconds), MAX(hour) FROM gap_time"
                    " WHERE hour >= ? GROUP BY station_id", (int(since // 3600) * 3600,))])
            result["gaps_since"] = conn.execute("SELECT MIN(hour) FROM gap_time").fetchone()[0]
        if "title_log" in tables:
            songs = merge_songs(conn.execute(
                "SELECT artist, title, order_sure, COUNT(*) FROM title_log WHERE started_at >= ?"
                " GROUP BY artist, title, order_sure", (since,)))
            result["songs"] = songs[:TOP_SONGS]
            result["artists"] = top_artists(songs)[:TOP_ARTISTS]
            stations = {}
            for station_id, name, artist, title, count, _last in conn.execute(
                    "SELECT station_id, station_name, artist, title, COUNT(*), MAX(started_at)"
                    " FROM title_log WHERE started_at >= ? GROUP BY station_id, artist, title"
                    " ORDER BY 6", (since,)):
                station = stations.setdefault(station_id, {"airings": 0, "songs": set()})
                station["name"] = name
                station["airings"] += count
                station["songs"].add(tuple(sorted((normalize(artist), normalize(title)))))
            result["stations"] = sorted(
                ({"name": s["name"], "airings": s["airings"], "songs": len(s["songs"])}
                 for s in stations.values()),
                key=lambda s: (-s["airings"], s["name"].casefold()))
            result["airings"] = sum(s["airings"] for s in result["stations"])
            result["songs_since"] = conn.execute("SELECT MIN(started_at) FROM title_log").fetchone()[0]
    finally:
        conn.close()
    return result
