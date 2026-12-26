#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
remote_api.py — Fernsteuer-API unter /api/v1/ (Anleitung: docs/API.md).

Nur Anmeldung, Reihenfolge und Antworten. Umgeschaltet wird ausschließlich
im Hauptloop, über dieselben SwitcherState.request_*-Methoden wie bei der
WebUI. Der HTTP-Teil steckt in webui.py.
"""

import collections
import hmac
import ipaddress
import json
import logging
import os
import threading
import time

log = logging.getLogger("api")

PREFIX = "/api/v1/"
MIN_TOKEN_LENGTH = 32
MAX_BODY_BYTES = 4096
COMMAND_TIMEOUT = 20.0  # Sekunden bis zur Antwort "pending" (202)
MAX_WAITING = 5         # wartende Befehle, darüber 429
DEFAULT_NETS = ("127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,"
                "192.168.0.0/16,100.64.0.0/10")
# Setzt jeder übliche Reverse-Proxy. Hinter einem wäre die Absenderadresse die
# des Proxys, also privat, und die Netzprüfung wirkungslos.
PROXY_HEADERS = ("X-Forwarded-For", "X-Real-IP", "Forwarded")

COMMANDS = ("next", "prev", "zap", "mp3", "radio", "stop", "play")
READS = ("status", "stations")


class ApiError(Exception):
    def __init__(self, status: int, message: str, **extra):
        super().__init__(message)
        self.status = status
        self.body = {"ok": False, "error": message, **extra}


def parse_nets(text: str) -> list:
    return [ipaddress.ip_network(part.strip()) for part in text.split(",") if part.strip()]


def find_station(stations: list, wanted: str) -> dict:
    """Sender per ID, Name oder eindeutigem Teilnamen (ohne Groß/Klein)."""
    for s in stations:
        if s["id"] == wanted:
            return s
    needle = wanted.strip().casefold()
    hits = [s for s in stations if s["name"].strip().casefold() == needle]
    if not hits and needle:
        hits = [s for s in stations if needle in s["name"].casefold()]
    if not hits:
        raise ApiError(404, f"Kein aktiver Sender passt zu '{wanted}'.")
    if len(hits) > 1:
        raise ApiError(409, f"'{wanted}' ist nicht eindeutig.",
                       candidates=[{"id": s["id"], "name": s["name"]} for s in hits])
    return hits[0]


def public_status(status: dict, station: dict | None) -> dict:
    """Kurzfassung von webui._build_status(). `station` ist der echte Sender,
    auch während der Nachrichten-Pause (dort steht im Status ein Platzhalter)."""
    music = status["mode"] == "music"
    playing = not status["stopped"] and (not music or status["music"]["active"])
    song = status["now_playing_song"] or {}
    tags = status["now_playing_tags"] or {}
    from_tags = playing and (music or status["news_break_active"])
    return {
        "mode": status["mode"],
        "state": "playing" if playing else "stopped",
        "station": None if music or not station else {"id": station["id"], "name": station["name"]},
        "news_break": status["news_break_active"],
        "artist": (tags if from_tags else song).get("artist"),
        "title": (tags if from_tags else song).get("title"),
        "radio_text": status["radio_text"],
    }


class RemoteApi:
    def __init__(self, state, get_status, token: str = "", nets: str = ""):
        self.state = state
        self.get_status = get_status
        self._token = token.strip().encode("utf-8")
        self._queue = collections.deque()
        self._turn = threading.Condition()
        self.nets = []
        self.enabled = False
        if not self._token:
            log.info("🤖 Fernsteuer-API: inaktiv (REMOTE_API_TOKEN nicht gesetzt).")
        elif len(self._token) < MIN_TOKEN_LENGTH:
            log.warning("⚠ Fernsteuer-API: inaktiv, REMOTE_API_TOKEN ist kürzer als %d Zeichen.",
                        MIN_TOKEN_LENGTH)
        else:
            try:
                self.nets = parse_nets(nets.strip() or DEFAULT_NETS)
            except ValueError as e:
                log.warning("⚠ Fernsteuer-API: inaktiv, REMOTE_API_ALLOWED_NETS ungültig (%s).", e)
                return
            self.enabled = True
            log.info("🤖 Fernsteuer-API: aktiv unter %s (erlaubte Netze: %s).",
                     PREFIX, ", ".join(map(str, self.nets)))

    @classmethod
    def from_env(cls, state, get_status):
        return cls(state, get_status, os.environ.get("REMOTE_API_TOKEN", ""),
                   os.environ.get("REMOTE_API_ALLOWED_NETS", ""))

    # ---- Zugang ----

    def _authorize(self, headers, client_ip: str):
        if not self.enabled:
            raise ApiError(404, "Die Fernsteuer-API ist ausgeschaltet.")
        if any(headers.get(h) for h in PROXY_HEADERS):
            raise ApiError(403, "Zugriff über einen Proxy ist nicht erlaubt.")
        try:
            ip = ipaddress.ip_address(client_ip)
        except ValueError:
            raise ApiError(403, "Absenderadresse nicht erlaubt.") from None
        if not any(ip in net for net in self.nets):
            raise ApiError(403, "Absenderadresse nicht erlaubt.")
        scheme, _, given = (headers.get("Authorization") or "").partition(" ")
        # Bytes statt str: compare_digest() lehnt Umlaute in str ab.
        if scheme.lower() != "bearer" or not hmac.compare_digest(
                given.strip().encode("utf-8", "replace"), self._token):
            raise ApiError(401, "Token fehlt oder ist falsch.")

    # ---- Anfrage ----

    def handle(self, method: str, path: str, headers, client_ip: str, rfile) -> tuple[int, dict]:
        name = path.partition("?")[0][len(PREFIX):].rstrip("/")
        started = time.monotonic()
        try:
            self._authorize(headers, client_ip)
            if name not in COMMANDS + READS:
                raise ApiError(404, "Unbekannter Befehl.", commands=COMMANDS, reads=READS)
            expected = "POST" if name in COMMANDS else "GET"
            if method != expected:
                raise ApiError(405, f"{name} braucht {expected}.")
            if name == "status":
                return 200, {"ok": True, **self.status()}
            if name == "stations":
                return 200, {"ok": True, "stations": [
                    {"id": s["id"], "name": s["name"]} for s in self.state.active_stations]}
            args = self._read_body(headers, rfile)
            done = self._run(name, args)
        except ApiError as e:
            # %r: Pfad und Fehlertext können Zeichen aus der Anfrage enthalten.
            log.warning("🤖 API: %s %.80r von %s abgelehnt (%d: %.200r)",
                        method, name, client_ip, e.status, str(e))
            return e.status, e.body
        status = self.status()
        log.info("🤖 API: %s von %s -> %s, %s%s (%.1f s)", name, client_ip, status["state"],
                 status["station"]["name"] if status["station"] else "Musiksammlung",
                 "" if done else ", noch in Arbeit", time.monotonic() - started)
        body = {"ok": True, **status}
        if not done:
            body["pending"] = True
        return 200 if done else 202, body

    def status(self) -> dict:
        return public_status(self.get_status(), self.state.real_station())

    @staticmethod
    def _read_body(headers, rfile) -> dict:
        try:
            length = int(headers.get("Content-Length") or 0)
        except ValueError:
            raise ApiError(400, "Content-Length ist ungültig.") from None
        if not 0 <= length <= MAX_BODY_BYTES:
            raise ApiError(413, "Anfrage zu groß.")
        raw = rfile.read(length) if length else b""
        try:
            body = json.loads(raw) if raw.strip() else {}
        except ValueError:
            raise ApiError(400, "Der Body ist kein gültiges JSON.") from None
        if not isinstance(body, dict):
            raise ApiError(400, "Der Body muss ein JSON-Objekt sein.")
        return body

    # ---- Befehle ----

    def _run(self, name: str, args: dict) -> bool:
        """Führt Befehle streng nacheinander aus, in der Reihenfolge ihres
        Eintreffens. Die Requests in SwitcherState haben nur je einen Platz:
        ohne das Warten rechneten zwei schnelle "next" beide vom selben Sender
        aus und ergäben zusammen nur einen Schritt."""
        me = object()
        with self._turn:
            if len(self._queue) > MAX_WAITING:
                raise ApiError(429, "Zu viele wartende Befehle.")
            self._queue.append(me)
            if not self._turn.wait_for(lambda: self._queue[0] is me, COMMAND_TIMEOUT):
                self._queue.remove(me)
                self._turn.notify_all()
                raise ApiError(429, "Ein früherer Befehl ist noch in Arbeit.")
        try:
            slots = self._request(name, args)
            return self.state.wait_for_requests(slots, COMMAND_TIMEOUT)
        finally:
            with self._turn:
                self._queue.remove(me)
                self._turn.notify_all()

    def _request(self, name: str, args: dict) -> tuple:
        """Stößt den Befehl an und nennt die Request-Plätze, die der Hauptloop
        dafür leeren muss."""
        state = self.state
        music = state.mode == "music"
        if name == "stop":
            state.request_playback("stop")
            return ("_playback_request",)
        if name == "mp3":
            state.request_mode_change("music")
            state.request_music_play()  # nötig, wenn dort schon alles stillsteht
            return "_mode_change_requested", "_music_play_requested"
        if name == "radio":
            state.request_playback("play")
            state.request_mode_change("radio")
            return "_mode_change_requested", "_playback_request"
        if name == "zap":
            if music:
                raise ApiError(409, "zap gibt es nur im Radiomodus. Nimm next für den nächsten Titel.")
            state.request_skip()
            return ("_skip_requested",)
        if name in ("next", "prev"):
            direction = 1 if name == "next" else -1
            if music:
                state.request_music_skip(direction)
                return ("_music_skip_requested",)
            if state.request_switch_relative(direction) is None:
                raise ApiError(409, "Es gibt keine aktiven Sender.")
            return ("_manual_request",)
        # play
        wanted = args.get("station")
        if wanted is None:
            state.request_playback("play")
            return ("_playback_request",)
        if not isinstance(wanted, str) or not wanted.strip():
            raise ApiError(400, "station muss Name oder ID eines Senders sein.")
        station = find_station(state.active_stations, wanted)
        state.request_switch(station["id"])  # zuerst: der Moduswechsel holt ihn mit ab
        if music:
            state.request_mode_change("radio")
            return "_mode_change_requested", "_manual_request"
        return ("_manual_request",)
