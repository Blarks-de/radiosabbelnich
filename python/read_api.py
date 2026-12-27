# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
read_api.py — Lese-API unter /api/read/v1/ (Anleitung: docs/API.md).

Gibt Status, Ereignisse und Statistik als JSON aus und ändert nie etwas. Eigener
Token statt REMOTE_API_TOKEN: wer nur Zahlen abholt, soll nicht schalten können.

Hörer erscheinen nur als Anzahl und Geräteart, nie mit Adresse, und Sender-URLs ohne
Zugangsdaten und Parameter. SCHEMA unten beschreibt jede Antwort; ein Test
vergleicht es mit den echten Antworten.
"""

import datetime
import hmac
import ipaddress
import json
import logging
import os
import sqlite3
import time
import urllib.parse

import events
import listener_watch
import remote_api
import rotation
import stats
from remote_api import ApiError

log = logging.getLogger("api")

PREFIX = "/api/read/v1/"
DEFAULT_LIMIT = 500
MAX_LIMIT = 1000
HOUR, DAY = 3600, 86400
STEPS = {"hour": HOUR, "day": DAY}
DEFAULT_SPAN = {"hour": DAY, "day": 30 * DAY}
MAX_SPAN = {"hour": 31 * DAY, "day": 366 * DAY}
# Zähler kommen gesammelt einmal pro Minute in die Datenbank.
SETTLE_SECONDS = 180
# Der Hauptloop wartet höchstens 8 s auf einen Sender, dazu Verbindungsaufbau.
RUNNING_SECONDS = 30
# Ein Titel gilt nach 15 min Abstand als neue Ausstrahlung (logbook.py), bis
# dahin kann sich last_seen noch ändern. Doppelte Zeit wegen Nachrichtenpausen.
TITLE_SETTLE_SECONDS = 30 * 60


def iso(ts):
    if ts is None:
        return None
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat(
        timespec="milliseconds").replace("+00:00", "Z")


def parse_time(text: str, name: str) -> float:
    try:
        # Ein "+" in der Zeitzone kommt aus einer nicht kodierten URL als Leerzeichen an.
        value = datetime.datetime.fromisoformat(text.strip().replace(" ", "+")
                                                if "T" in text else text.strip())
    except ValueError:
        raise ApiError(400, f"{name} muss ein Zeitpunkt nach ISO 8601 sein.") from None
    if value.tzinfo is None:
        value = value.replace(tzinfo=datetime.timezone.utc)
    return value.timestamp()


def public_url(url: str) -> str:
    """Ohne Zugangsdaten, Parameter und Fragment."""
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", ""))


def _flag(value):
    return None if value is None else bool(value)


def _station(station_id, name):
    return {"id": station_id, "name": name} if station_id else None


# ---------------------------------------------------------------- Auswertung

def _event(row) -> dict:
    event_id, ts, kind, station_id, name, reason, seconds, listener, data = row
    return {"id": event_id, "at": iso(ts), "type": kind, "station": _station(station_id, name),
            "reason": reason, "duration_seconds": seconds, "listening": _flag(listener),
            "data": _public_data(json.loads(data)) if data else {}}


def _public_data(data: dict) -> dict:
    if "last_alive" in data:
        data["last_alive"] = iso(data["last_alive"])
    return data


_EVENT_COLUMNS = "id, ts, type, station_id, station_name, reason, seconds, listener, data"


def _counters(row=None) -> dict:
    row = row or [0] * len(stats._COUNTERS)
    return {("listening_seconds" if c == "seconds" else c):
            round(v or 0, 1) if c.endswith("seconds") else int(v or 0)
            for c, v in zip(stats._COUNTERS, row)}


def _empty_station() -> dict:
    result = {**_counters(), "with_listeners": _counters(), "monitored_seconds": 0.0}
    for kind in events.GAP_TYPES:
        result[kind + "_count"] = 0
        result[kind + "_seconds"] = 0.0
    return {**result, "outages": 0, "titles": 0, "christmas_heard": 0,
            "christmas_skipped": 0, "christmas_marked": 0}


def _add(total: dict, part: dict):
    for key, value in part.items():
        if isinstance(value, dict):
            _add(total[key], value)
        elif key not in ("id", "name"):
            total[key] = round(total[key] + value, 1)


def _bucket_stations(conn, start: float, end: float, step: int) -> dict:
    """(Beginn, station_id) -> Zahlen."""
    found = {}
    period = (start, end)

    def entry(bucket, station_id, name):
        item = found.setdefault((bucket, station_id), {"id": station_id, "name": name, **_empty_station()})
        item["name"] = name
        return item

    def bucket(column):
        return f"CAST({column} / {step} AS INTEGER) * {step}"

    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    if "station_stats" in tables:
        sums = ", ".join(f"SUM({c})" for c in stats._COUNTERS)
        for where, target in (("", None), (" AND listener = 1", "with_listeners")):
            for at, station_id, name, _, *row in conn.execute(
                    f"SELECT {bucket('hour')} AS b, station_id, station_name, MAX(hour), {sums} FROM station_stats"
                    f" WHERE hour >= ? AND hour < ?{where} GROUP BY b, station_id", period):
                item = entry(at, station_id, name)
                (item[target] if target else item).update(_counters(row))
    if "gap_time" in tables:
        for at, station_id, name, _, seconds in conn.execute(
                f"SELECT {bucket('hour')} AS b, station_id, station_name, MAX(hour), SUM(seconds) FROM gap_time"
                " WHERE hour >= ? AND hour < ? GROUP BY b, station_id", period):
            entry(at, station_id, name)["monitored_seconds"] = round(seconds, 1)
    if "station_gaps" in tables:
        for at, station_id, name, _, kind, count, seconds in conn.execute(
                f"SELECT {bucket('ts')} AS b, station_id, station_name, MAX(ts), kind, COUNT(*), SUM(seconds)"
                " FROM station_gaps WHERE ts >= ? AND ts < ? GROUP BY b, station_id, kind", period):
            entry(at, station_id, name).update({kind + "_count": count, kind + "_seconds": round(seconds, 1)})
    for at, station_id, name, _, count in conn.execute(
            f"SELECT {bucket('ts')} AS b, station_id, station_name, MAX(ts), COUNT(*) FROM events"
            " WHERE type = 'station_blocked' AND ts >= ? AND ts < ? GROUP BY b, station_id", period):
        entry(at, station_id, name)["outages"] = count
    if "title_log" in tables:
        for at, station_id, name, _, count in conn.execute(
                f"SELECT {bucket('started_at')} AS b, station_id, station_name, MAX(started_at), COUNT(*)"
                " FROM title_log WHERE started_at >= ? AND started_at < ? GROUP BY b, station_id", period):
            entry(at, station_id, name)["titles"] = count
    if "christmas_log" in tables:
        for at, station_id, name, _, action, count in conn.execute(
                f"SELECT {bucket('ts')} AS b, station_id, station_name, MAX(ts), action, COUNT(*)"
                " FROM christmas_log WHERE ts >= ? AND ts < ? GROUP BY b, station_id, action", period):
            entry(at, station_id, name)["christmas_" + action] = count
    return found


def build_stats(conn, start: int, end: int, step: int, now: float) -> list:
    buckets = {}
    for at in range(start, end, step):
        buckets[at] = {"start": iso(at), "end": iso(at + step),
                       "complete": at + step + SETTLE_SECONDS <= now,
                       "totals": _empty_station(), "events": {}, "switch_reasons": {},
                       "listeners": None, "playback_stalls": {}, "stations": []}
    for (at, _), station in sorted(_bucket_stations(conn, start, end, step).items()):
        buckets[at]["stations"].append(station)
        _add(buckets[at]["totals"], station)
    grouped = f"CAST(ts / {step} AS INTEGER) * {step}"
    for at, kind, reason, count in conn.execute(
            f"SELECT {grouped} AS b, type, reason, COUNT(*) FROM events WHERE ts >= ? AND ts < ?"
            " GROUP BY b, type, reason", (start, end)):
        found = buckets[at]["events"]
        found[kind] = found.get(kind, 0) + count
        if kind == "switch":
            buckets[at]["switch_reasons"][reason or "unknown"] = count
    for at, connection, count in conn.execute(
            f"SELECT {grouped} AS b, json_extract(data, '$.connection'), COUNT(*) FROM events"
            " WHERE type = 'playback_stall' AND ts >= ? AND ts < ? GROUP BY 1, 2", (start, end)):
        buckets[at]["playback_stalls"][connection] = count
    minutes = ", ".join(f"SUM(json_extract(groups, '$.devices.{d}') > 0)" for d in listener_watch.DEVICES)
    for at, low, high, mean, count, *devices in conn.execute(
            f"SELECT {grouped} AS b, MIN(listeners), MAX(listeners), AVG(listeners), COUNT(*), {minutes}"
            " FROM listener_samples WHERE ts >= ? AND ts < ? GROUP BY b", (start, end)):
        buckets[at]["listeners"] = {"min": low, "max": high, "average": round(mean, 2), "samples": count,
                                    "samples_with": dict(zip(listener_watch.DEVICES, devices))}
    return list(buckets.values())


# ---------------------------------------------------------------- Beschreibung

def _obj(description, fields, nullable=False):
    return {"type": "object", "nullable": nullable, "description": description, "fields": fields}


def _list(description, fields):
    return {"type": "array", "description": description, "items": fields}


def _field(kind, description, nullable=False):
    return {"type": kind, "nullable": nullable, "description": description}


def _map(description, keys):
    return {"type": "map", "description": description, "keys": keys}


_TIME = "timestamp"
_DEVICES = _obj("Hörer je Geräteart, nach Gerätekennung geschätzt", {
    "mobile": _field("integer", "Handy oder Tablet"),
    "computer": _field("integer", "Computer (auch iPads, die sich als Mac ausgeben)"),
    "speaker": _field("integer", "Lautsprecher, Cast, Fernseher, Verstärker"),
    "other": _field("integer", "Nicht erkannt, etwa VLC"),
})
_NETWORKS = _obj("Hörer je Netz. vpn heißt nicht unterwegs: auch zu Hause kann das VPN laufen", {
    "lan": _field("integer", "Heimnetz"), "vpn": _field("integer", "VPN (100.64.0.0/10)"),
    "other": _field("integer", "Anderes"),
})
_STATION = {"id": _field("string", "Feste Sender-ID"), "name": _field("string", "Name")}
_COUNTER_FIELDS = {
    "listening_seconds": _field("number", "Spielzeit, in der der Sabbelfilter mitlief"),
    "speech_seconds": _field("number", "Davon als Sprache erkannt"),
    "zaps_speech": _field("integer", "Weggeschaltet wegen Moderation"),
    "zaps_jingle": _field("integer", "Weggeschaltet wegen Werbung oder Jingle"),
    "zaps_manual": _field("integer", "Weggeschaltet per ZAPPEN!-Knopf oder API"),
    "zaps_german": _field("integer", "Weggeschaltet wegen eines deutschsprachigen Songs"),
    "probes": _field("integer", "Als Wechselkandidat geprüft"),
    "probes_speech": _field("integer", "Dabei lief gerade Sprache"),
}
_SUMS = {
    **_COUNTER_FIELDS,
    "with_listeners": _obj("Dieselben Zähler, nur für Zeiten mit Hörern", _COUNTER_FIELDS),
    "monitored_seconds": _field("number", "Auf Stille und Aussetzer geprüfte Spielzeit, auch ohne Sabbelfilter"),
    "silence_count": _field("integer", "Stille-Lücken"),
    "silence_seconds": _field("number", "Ihre Gesamtdauer"),
    "dead_air_count": _field("integer", "Lange Stille mit Umschalten"),
    "dead_air_seconds": _field("number", "Ihre Gesamtdauer"),
    "dropout_count": _field("integer", "Verbindungsabbrüche zur Quelle"),
    "dropout_seconds": _field("number", "Ihre Gesamtdauer"),
    "outages": _field("integer", "Senderausfälle (Ereignis station_blocked)"),
    "titles": _field("integer", "Erfasste Titel"),
    "christmas_heard": _field("integer", "Weihnachtslieder gehört"),
    "christmas_skipped": _field("integer", "Weihnachtslieder übersprungen"),
    "christmas_marked": _field("integer", "Weihnachtslieder von Hand gemeldet"),
}
_EVENT = {
    "id": _field("integer", "Fortlaufend, wird nie neu vergeben"),
    "at": _field(_TIME, "Beginn. Bei Lücken früher als der Eintrag, deshalb nicht streng aufsteigend"),
    "type": _field("string", "Siehe event_types"),
    "station": _obj("Betroffener Sender", _STATION, nullable=True),
    "reason": _field("string", "Siehe reasons", nullable=True),
    "duration_seconds": _field("number", "Dauer", nullable=True),
    "listening": _field("boolean", "War jemand verbunden? Im Zweifel true", nullable=True),
    "data": _map("Zusatzangaben je nach Typ", {
        "from": "switch: voriger Sender mit id und name",
        "buffered": "switch: true = nahtlos aus dem Puffer, false = frisch verbunden",
        "blocked_seconds": "station_blocked: Dauer der Sperre",
        "detail": "station_blocked, reconnect: letzte Meldung von ffmpeg, Adressen entfernt",
        "attempt": "reconnect: wievielter Versuch in Folge",
        "restarted": "icecast_disconnect: false, wenn der Neustart des Encoders scheiterte",
        "during": "loop_stall: Ereignistypen im selben Durchlauf, fehlt bei unbekannter Ursache",
        "version": "start: gestartete Version",
        "last_alive": "start: letztes Lebenszeichen davor, auf eine Minute genau",
        "downtime_seconds": "start: Zeit seitdem",
        "error": "crash: Art des Fehlers",
        "device": "listener_left, playback_stall: " + ", ".join(listener_watch.DEVICES),
        "network": "listener_left, playback_stall: " + ", ".join(listener_watch.NETWORKS),
        "kbit_per_second": "listener_left: mittlere Datenrate, bei kurzen Verbindungen durch den Anfangspuffer zu hoch",
        "outcome": "playback_stall: " + "; ".join(f"{k} = {v}" for k, v in listener_watch.OUTCOMES.items()),
        "connection": "playback_stall: Verbindung des Geräts zu Beginn (" + ", ".join(listener_watch.CONNECTIONS)
                      + "). Nur Chrome auf Android nennt sie, sonst unknown",
        "connection_after": "playback_stall: dasselbe am Ende",
        "online": "playback_stall: false = das Gerät hatte zu Beginn gar kein Netz",
        "downlink_mbit": "playback_stall: vom Browser geschätzte Bandbreite",
        "rtt_ms": "playback_stall: vom Browser geschätzte Antwortzeit",
    }),
}
_PAGE = {
    "db_id": _field("string", "Kennung der Datenbank. Ändert sie sich, wieder bei after=0 anfangen"),
    "next_after": _field("integer", "Beim nächsten Abruf als after angeben"),
    "has_more": _field("boolean", "Es liegen weitere Einträge bereit"),
    "last_id": _field("integer", "Höchste vergebene ID. Kleiner als after heißt: ältere Datenbank zurückgespielt"),
}
_PAGE_PARAMS = {
    "after": _field("integer", "Nur Einträge mit größerer ID, Standard 0"),
    "limit": _field("integer", f"Höchstzahl, 1 bis {MAX_LIMIT}, Standard {DEFAULT_LIMIT}"),
}
SCHEMA = {
    "status": {
        "description": "Momentaufnahme",
        "parameters": {},
        "fields": {
            "running": _field("boolean", "Der Dienst gibt gerade Ton oder Stille an Icecast aus"),
            "state": _field("string", "playing oder stopped"),
            "mode": _field("string", "radio oder music (Musiksammlung)"),
            "station": _obj("Laufender Sender, im Musikmodus null", _STATION, nullable=True),
            "since": _field(_TIME, "Seit wann dieser Sender (oder Musikmodus) läuft", nullable=True),
            "news_break": _field("boolean", "Statt des Senders läuft eine Pausen-MP3"),
            "artist": _field("string", "Interpret", nullable=True),
            "title": _field("string", "Titel", nullable=True),
            "radio_text": _field("string", "Roher Text des Senders", nullable=True),
            "listeners": _field("integer", "Verbundene Hörer, null = Icecast antwortet nicht", nullable=True),
            "listener_devices": {**_DEVICES, "nullable": True},
            "started_at": _field(_TIME, "Start des Dienstes"),
            "uptime_seconds": _field("integer", "Laufzeit"),
            "version": _field("string", "Programmversion"),
            "last_error": _obj("Jüngstes Ereignis der Typen " + ", ".join(events.ERROR_TYPES),
                               _EVENT, nullable=True),
        },
    },
    "events": {
        "description": "Ereignisse in aufsteigender ID-Folge, zum lückenlosen Abholen",
        "parameters": _PAGE_PARAMS,
        "fields": {**_PAGE, "events": _list("Ereignisse", _EVENT)},
        "event_types": events.TYPES,
        "reasons": events.REASONS,
    },
    "stations": {
        "description": "Alle Sender, auch ausgeschaltete, mit Summen seit Beginn der Erfassung",
        "parameters": {},
        "fields": {"stations": _list("Sender", {
            **_STATION,
            "url": _field("string", "Stream-Adresse ohne Zugangsdaten und Parameter"),
            "category": _field("string", "Kategorie", nullable=True),
            "language": _field("string", "Sprache für den STT-Filter", nullable=True),
            "enabled": _field("boolean", "In der Rotation"),
            "weight": _field("integer", f"Gewichtung 0 bis {rotation.MAX_WEIGHT}, höher = öfter"),
            "playing": _field("boolean", "Läuft gerade"),
            "blocked": _field("boolean", "Wegen Ausfall gerade gesperrt"),
            "country": _field("string", "Land, wenn bekannt", nullable=True),
            "state": _field("string", "Bundesland, wenn bekannt", nullable=True),
            "codec": _field("string", "Codec, wenn bekannt", nullable=True),
            "bitrate": _field("integer", "kbit/s, wenn bekannt", nullable=True),
            "last_success_at": _field(_TIME, "Zuletzt als laufender Sender Ton geliefert. Vor Einführung des "
                                             "Ereignisprotokolls teils nur der Stundenbeginn", nullable=True),
            "last_outage_at": _field(_TIME, "Letzter Ausfall", nullable=True),
            "totals": _obj("Summen", _SUMS),
        })},
    },
    "stats": {
        "description": "Summen pro Stunde oder Tag (UTC), gesamt und je Sender",
        "parameters": {
            "bucket": _field("string", "hour (Standard) oder day"),
            "from": _field(_TIME, "Beginn, wird abgerundet. Standard: 24 Stunden bzw. 30 Tage zurück"),
            "to": _field(_TIME, "Ende (ausschließlich), wird aufgerundet. Standard: jetzt. "
                                "Höchstens 31 Tage bei hour, 366 bei day"),
        },
        "fields": {
            "bucket": _field("string", "hour oder day"),
            "buckets": _list("Zeiträume, lückenlos", {
                "start": _field(_TIME, "Beginn"),
                "end": _field(_TIME, "Ende (ausschließlich)"),
                "complete": _field("boolean", "false = kann sich noch ändern, später neu abholen"),
                "totals": _obj("Summe über alle Sender", _SUMS),
                "events": _map("Anzahl je Ereignistyp", "event_types"),
                "switch_reasons": _map("Umschaltungen je Grund", "reasons"),
                "listeners": _obj("Hörerzahl, null ohne Messwerte", {
                    "min": _field("integer", "Kleinster Wert"), "max": _field("integer", "Größter Wert"),
                    "average": _field("number", "Mittelwert"),
                    "samples": _field("integer", "Messungen, eine pro Minute"),
                    "samples_with": _obj("Messungen mit mindestens einem Hörer dieser Geräteart",
                                         _DEVICES["fields"])}, nullable=True),
                "playback_stalls": _map("Stocken im Browser je Verbindung (wifi, cellular ...)", "connections"),
                "stations": _list("Sender mit Daten in diesem Zeitraum", {**_STATION, **_SUMS}),
            }),
        },
    },
    "titles": {
        "description": "Gehörte Titel. Ein Eintrag erscheint erst, wenn er sich nicht mehr ändert: "
                       "rund 30 Minuten nach dem Ende des Titels",
        "parameters": _PAGE_PARAMS,
        "fields": {**_PAGE, "titles": _list("Titel", {
            "id": _field("integer", "Fortlaufend"),
            "started_at": _field(_TIME, "Beginn"),
            "last_seen_at": _field(_TIME, "Zuletzt gesehen"),
            "station": _obj("Sender", _STATION),
            "artist": _field("string", "Interpret"),
            "title": _field("string", "Titel"),
            "raw": _field("string", "Unveränderter Text des Senders", nullable=True),
            "source": _field("string", "Woher der Titel kam"),
            "order_certain": _field("boolean", "false = Interpret und Titel könnten vertauscht sein", nullable=True),
        })},
    },
    "listeners": {
        "description": "Hörerzahl, eine Messung pro Minute. Fehlt, solange Icecast nicht antwortet",
        "parameters": _PAGE_PARAMS,
        "fields": {**_PAGE, "samples": _list("Messungen", {
            "id": _field("integer", "Fortlaufend"), "at": _field(_TIME, "Zeitpunkt"),
            "listeners": _field("integer", "Verbundene Hörer"),
            "devices": _DEVICES, "networks": _NETWORKS})},
    },
    "schema": {"description": "Diese Beschreibung", "parameters": {}, "fields": {}},
}


# ---------------------------------------------------------------- Anfragen

class ReadApi:
    def __init__(self, state, get_status, token: str = "", nets: str = "", other_token: str = ""):
        self.state = state
        self.get_status = get_status
        self._token = token.strip().encode("utf-8")
        self.nets = []
        self.enabled = False
        if not self._token:
            log.info("📖 Lese-API: inaktiv (READ_API_TOKEN nicht gesetzt).")
        elif len(self._token) < remote_api.MIN_TOKEN_LENGTH:
            log.warning("⚠ Lese-API: inaktiv, READ_API_TOKEN ist kürzer als %d Zeichen.",
                        remote_api.MIN_TOKEN_LENGTH)
        elif self._token == other_token.strip().encode("utf-8"):
            log.warning("⚠ Lese-API: inaktiv, READ_API_TOKEN muss sich von REMOTE_API_TOKEN "
                        "unterscheiden, sonst könnte der Leser auch schalten.")
        else:
            try:
                self.nets = remote_api.parse_nets(nets.strip() or remote_api.DEFAULT_NETS)
            except ValueError as e:
                log.warning("⚠ Lese-API: inaktiv, READ_API_ALLOWED_NETS ungültig (%s).", e)
                return
            self.enabled = True
            log.info("📖 Lese-API: aktiv unter %s (erlaubte Netze: %s).",
                     PREFIX, ", ".join(map(str, self.nets)))

    @classmethod
    def from_env(cls, state, get_status):
        return cls(state, get_status, os.environ.get("READ_API_TOKEN", ""),
                   os.environ.get("READ_API_ALLOWED_NETS", ""), os.environ.get("REMOTE_API_TOKEN", ""))

    def _authorize(self, headers, client_ip: str):
        """Dieselben Regeln wie bei der Fernsteuer-API (remote_api.py)."""
        if not self.enabled:
            raise ApiError(404, "Die Lese-API ist ausgeschaltet.")
        if any(headers.get(h) for h in remote_api.PROXY_HEADERS):
            raise ApiError(403, "Zugriff über einen Proxy ist nicht erlaubt.")
        try:
            allowed = any(ipaddress.ip_address(client_ip) in net for net in self.nets)
        except ValueError:
            allowed = False
        if not allowed:
            raise ApiError(403, "Absenderadresse nicht erlaubt.")
        scheme, _, given = (headers.get("Authorization") or "").partition(" ")
        if scheme.lower() != "bearer" or not hmac.compare_digest(
                given.strip().encode("utf-8", "replace"), self._token):
            raise ApiError(401, "Token fehlt oder ist falsch.")

    def handle(self, method: str, path: str, headers, client_ip: str) -> tuple[int, dict]:
        route, _, query = path.partition("?")
        name = route[len(PREFIX):].rstrip("/")
        try:
            self._authorize(headers, client_ip)
            if method != "GET":
                raise ApiError(405, "Die Lese-API kennt nur GET.")
            if name not in SCHEMA:
                raise ApiError(404, "Unbekannter Endpunkt.", endpoints=list(SCHEMA))
            params = self._params(name, query)
            return 200, {"ok": True, "generated_at": iso(time.time()), **getattr(self, "_" + name)(params)}
        except ApiError as e:
            log.warning("📖 Lese-API: %s %.80r von %s abgelehnt (%d: %.200r)",
                        method, name, client_ip, e.status, str(e))
            return e.status, e.body
        except sqlite3.Error as e:
            log.warning("📖 Lese-API: %s: Datenbankfehler: %s", name, e)
            return 503, {"ok": False, "error": "Datenbank gerade nicht lesbar, später erneut versuchen."}

    @staticmethod
    def _params(name: str, query: str) -> dict:
        params = {}
        for key, value in urllib.parse.parse_qsl(query, keep_blank_values=True):
            # Lieber ablehnen als still ignorieren: ein vertipptes "after"
            # lieferte sonst jedes Mal alles von vorn.
            if key not in SCHEMA[name]["parameters"]:
                raise ApiError(400, "Unbekannter Parameter.", parameters=list(SCHEMA[name]["parameters"]))
            if key in params:
                raise ApiError(400, f"{key} ist doppelt angegeben.")
            params[key] = value
        return params

    def _connect(self):
        conn = sqlite3.connect(self.state.events.db_path, timeout=10)
        conn.execute("PRAGMA query_only = ON")
        return conn

    # ---- Endpunkte ----

    def _status(self, params) -> dict:
        now = time.time()
        full = self.get_status()
        status = remote_api.public_status(full, self.state.real_station())
        recorder = self.state.events
        last_write = getattr(self.state.output, "last_write", None)
        conn = self._connect()
        try:
            row = conn.execute(
                f"SELECT {_EVENT_COLUMNS} FROM events WHERE type IN ({','.join('?' * len(events.ERROR_TYPES))})"
                " ORDER BY id DESC LIMIT 1", events.ERROR_TYPES).fetchone()
        finally:
            conn.close()
        return {
            "running": last_write is not None and time.monotonic() - last_write < RUNNING_SECONDS,
            **status,
            "since": iso(recorder.since),
            "listeners": None if full["listeners"] is None else len(full["listeners"]),
            "listener_devices": None if full["listeners"] is None else listener_watch.count_groups(
                (item["ip"], item["user_agent"]) for item in full["listeners"])["devices"],
            "started_at": iso(recorder.started_at),
            "uptime_seconds": int(now - recorder.started_at),
            "version": recorder.version,
            "last_error": _event(row) if row else None,
        }

    def _page(self, params: dict, table: str, columns: str, key: str, convert, below: int = None) -> dict:
        def number(name, default, low, high):
            text = params.get(name, str(default))
            if not (text.isascii() and text.isdigit() and len(text) < 19 and low <= int(text) <= high):
                raise ApiError(400, f"{name} muss eine ganze Zahl von {low} bis {high} sein.")
            return int(text)

        after = number("after", 0, 0, 10 ** 18)
        limit = number("limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
        conn = self._connect()
        try:
            conn.execute("BEGIN")  # alles aus demselben Stand
            last = conn.execute(f"SELECT MAX(id) FROM {table}").fetchone()[0] or 0
            where, args = "id > ?", [after]
            if below is not None:
                # Der erste noch offene Eintrag hält alle späteren zurück,
                # sonst liefe der Leser mit after an ihm vorbei.
                pending = conn.execute(f"SELECT MIN(id) FROM {table} WHERE last_seen >= ?", (below,)).fetchone()[0]
                if pending is not None:
                    where, args = "id > ? AND id < ?", [after, pending]
            rows = conn.execute(f"SELECT {columns} FROM {table} WHERE {where} ORDER BY id LIMIT ?",
                                (*args, limit + 1)).fetchall()
            db_id = conn.execute("SELECT value FROM event_meta WHERE key = 'db_id'").fetchone()[0]
        finally:
            conn.close()
        page = rows[:limit]
        return {"db_id": db_id, "next_after": page[-1][0] if page else after,
                "has_more": len(rows) > limit, "last_id": last, key: [convert(r) for r in page]}

    def _events(self, params) -> dict:
        return self._page(params, "events", _EVENT_COLUMNS, "events", _event)

    def _titles(self, params) -> dict:
        return self._page(
            params, "title_log", "id, started_at, last_seen, station_id, station_name, artist, title, raw,"
            " source, order_sure", "titles",
            lambda r: {"id": r[0], "started_at": iso(r[1]), "last_seen_at": iso(r[2]),
                       "station": _station(r[3], r[4]), "artist": r[5], "title": r[6], "raw": r[7],
                       "source": r[8], "order_certain": _flag(r[9])},
            below=time.time() - TITLE_SETTLE_SECONDS)

    def _listeners(self, params) -> dict:
        return self._page(params, "listener_samples", "id, ts, listeners, groups", "samples",
                          lambda r: {"id": r[0], "at": iso(r[1]), "listeners": r[2], **json.loads(r[3])})

    def _stations(self, params) -> dict:
        stations = self.state.all_stations
        info = self.state.station_info.snapshot(stations) if self.state.station_info else {}
        real = self.state.real_station()
        playing = real["id"] if real and self.state.mode == "radio" and not self.state.stopped else None
        conn = self._connect()
        try:
            # Ein einziger Zeitraum von Anfang an.
            totals = {sid: values for (_, sid), values in
                      _bucket_stations(conn, 0, 10 ** 11, 10 ** 11).items()}
            heard = dict(conn.execute("SELECT station_id, ts FROM station_heard"))
            outages = dict(conn.execute("SELECT station_id, MAX(ts) FROM events"
                                        " WHERE type = 'station_blocked' GROUP BY station_id"))
        finally:
            conn.close()
        result = []
        for s in stations:
            extra = info.get(s["id"]) or {}
            total = totals.get(s["id"]) or _empty_station()
            result.append({
                "id": s["id"], "name": s["name"], "url": public_url(s["url"]),
                "category": s.get("category"), "language": s.get("language"),
                "enabled": bool(s.get("enabled")), "weight": rotation.weight_of(s),
                "playing": s["id"] == playing, "blocked": self.state.is_dead(s["id"]),
                **{key: extra.get(key) or None for key in ("country", "state", "codec", "bitrate")},
                "last_success_at": iso(heard.get(s["id"])), "last_outage_at": iso(outages.get(s["id"])),
                "totals": {k: v for k, v in total.items() if k not in ("id", "name")},
            })
        return {"stations": result}

    def _stats(self, params) -> dict:
        now = time.time()
        bucket = params.get("bucket", "hour")
        if bucket not in STEPS:
            raise ApiError(400, "bucket muss hour oder day sein.")
        step = STEPS[bucket]
        end = parse_time(params["to"], "to") if "to" in params else now
        end = min(end, now)
        start = parse_time(params["from"], "from") if "from" in params else end - DEFAULT_SPAN[bucket]
        if not 0 <= start < end:
            raise ApiError(400, "from muss vor to und vor jetzt liegen.")
        start, end = int(start // step) * step, int(-(-end // step)) * step
        if end - start > MAX_SPAN[bucket] + step:
            raise ApiError(400, f"Höchstens {MAX_SPAN[bucket] // DAY} Tage pro Abruf.")
        conn = self._connect()
        try:
            conn.execute("BEGIN")
            return {"bucket": bucket, "buckets": build_stats(conn, start, end, step, now)}
        finally:
            conn.close()

    def _schema(self, params) -> dict:
        return {
            "base_path": PREFIX,
            "authentication": "Header 'Authorization: Bearer <READ_API_TOKEN>'",
            "conventions": {
                "timestamps": "ISO 8601 in UTC, z. B. 2026-01-31T12:00:00.000Z",
                "envelope": "Jede Antwort hat ok und generated_at. Fehler: ok = false und error",
                "incremental": "after = next_after des letzten Abrufs, wiederholen solange has_more true ist",
                "new_fields": "Neue Felder und Ereignistypen können dazukommen",
            },
            "endpoints": SCHEMA,
        }
