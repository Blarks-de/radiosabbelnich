# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
listener_watch.py — Aussetzer auf der Hörerseite: welche Art Gerät, wann
getrennt, wo hat die Wiedergabe gestockt.

Drei Quellen, die sich ergänzen:
  Icecast-Hörerliste   Geräteart und Netz der Hörer (jede Minute)
  Icecast-Protokolle   Ende jeder Verbindung und ob Icecast sie wegen
                       Rückstand getrennt hat
  Startseite           Stocken der Wiedergabe samt WLAN/Mobilfunk. Nur der
                       Browser weiß das: über ein VPN sieht die Adresse in
                       beiden Fällen gleich aus.

IP-Adresse und Gerätekennung werden nur zum Einordnen gelesen, nie gespeichert.
"""

import collections
import datetime
import ipaddress
import logging
import math
import os
import re
import threading
import time

log = logging.getLogger("radiozapper")

DEVICES = ("mobile", "computer", "speaker", "other")
NETWORKS = ("lan", "vpn", "other")
CONNECTIONS = ("wifi", "cellular", "ethernet", "bluetooth", "wimax", "none", "other", "unknown")
OUTCOMES = {
    "recovered": "lief von selbst weiter",
    "reconnected": "Seite hat neu verbunden, dann lief es weiter",
    "ended": "Stream wurde beendet (nur v1.32.0)",
    "error": "Neu verbinden vom Browser nicht erlaubt",
    "given_up": "Nutzer hat währenddessen gestoppt oder die Seite geschlossen",
}

_SPEAKER = re.compile(r"CrKey|SmartSpeaker|SmartTV|Network_Module|Sonos|Roku|AppleTV|BRAVIA|UPnP|DLNA", re.I)
_MOBILE = re.compile(r"Android|iPhone|iPad|iPod|\bMobile\b|Dalvik|okhttp|ExoPlayer|AndroidXMedia3|stagefright", re.I)
_COMPUTER = re.compile(r"Windows NT|Macintosh|X11|CrOS", re.I)
_VPN = ipaddress.ip_network("100.64.0.0/10")


def device_of(user_agent: str) -> str:
    # Reihenfolge zählt: Cast-Geräte nennen sich zugleich "Linux"/"Android".
    for pattern, device in ((_SPEAKER, "speaker"), (_MOBILE, "mobile"), (_COMPUTER, "computer")):
        if pattern.search(user_agent or ""):
            return device
    return "other"


def network_of(ip: str) -> str:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return "other"
    if address in _VPN:
        return "vpn"
    return "lan" if address.is_private else "other"


def count_groups(listeners) -> dict:
    """listeners: (ip, user_agent). Anzahl je Geräteart und Netz."""
    result = {"devices": dict.fromkeys(DEVICES, 0), "networks": dict.fromkeys(NETWORKS, 0)}
    for ip, user_agent in listeners:
        result["devices"][device_of(user_agent)] += 1
        result["networks"][network_of(ip)] += 1
    return result


# ------------------------------------------------------------ Icecast-Protokolle

_ACCESS = re.compile(r'(\S+) \S+ \S+ \[([^\]]+)\] "GET ([^ "?]+)[^"]*" 200 (\d+) ".*?" "(.*)" (\d+)\s*$')
_BEHIND = re.compile(r"\(([0-9a-fA-F.:]+)\) has fallen too far behind")


class _Tail:
    """Liest neue Zeilen einer Datei, auch über Icecasts Rotation hinweg."""

    def __init__(self, path: str):
        self.path = path
        self._file = None
        self._rest = b""
        self._open(at_end=True)

    def _open(self, at_end: bool):
        try:
            self._file = open(self.path, "rb")
        except OSError:
            self._file = None
            return
        if at_end:
            self._file.seek(0, os.SEEK_END)

    def lines(self) -> list:
        if self._file is None:
            self._open(at_end=False)
            if self._file is None:
                return []
        data = self._file.read()
        try:
            now = os.stat(self.path)
            mine = os.fstat(self._file.fileno())
            if now.st_ino != mine.st_ino or now.st_size < self._file.tell():
                data += self._file.read()  # was zwischen read() und stat() noch kam
                self._file.close()
                self._open(at_end=False)
                if self._file:
                    data += self._file.read()
        except OSError:
            pass  # mitten in der Rotation: beim nächsten Mal
        *lines, self._rest = (self._rest + data).split(b"\n")
        return [line.decode("utf-8", "replace") for line in lines]


class IcecastLog:
    POLL_SECONDS = 2.0
    # Der Rückstand steht im Fehlerprotokoll, das Verbindungsende im
    # Zugriffsprotokoll. So lange wird auf den jeweils anderen Eintrag gewartet.
    MATCH_SECONDS = 6.0
    # Kürzere Verbindungen sind Prüfabrufe (Cast-Geräte, Browser-Vorschau).
    MIN_SECONDS = 2

    def __init__(self, folder: str, mount: str, left):
        """left(Ende, Dauer, Geräteart, Netz, kbit/s, wegen Rückstand getrennt?)"""
        self._mount = mount
        self._left = left
        self._access = _Tail(os.path.join(folder, "access.log"))
        self._error = _Tail(os.path.join(folder, "error.log"))
        self._behind = []   # [(gesehen, ip)]
        self._waiting = []  # [(gesehen, ip, Angaben)]

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="icecast-log").start()

    def _run(self):
        while True:
            try:
                self.poll(time.monotonic())
            except Exception:  # Zusatzfunktion: ein seltsamer Eintrag darf sie nicht beenden
                log.warning("🎧 Icecast-Protokoll: Eintrag nicht auswertbar.", exc_info=True)
            time.sleep(self.POLL_SECONDS)

    def poll(self, mono: float):
        for line in self._error.lines():
            match = _BEHIND.search(line)
            if match:
                self._behind.append((mono, match[1]))
        for line in self._access.lines():
            match = _ACCESS.match(line)
            if not match or match[3] != self._mount:
                continue
            ip, stamp, _, size, user_agent, seconds = match.groups()
            seconds = int(seconds)
            if seconds < self.MIN_SECONDS:
                continue
            ended = datetime.datetime.strptime(stamp, "%d/%b/%Y:%H:%M:%S %z").timestamp()
            self._waiting.append((mono, ip, (ended, seconds, device_of(user_agent), network_of(ip),
                                             round(int(size) * 8 / 1000 / seconds))))
        waiting, self._waiting = self._waiting, []
        for seen, ip, details in waiting:
            hit = next((b for b in self._behind if b[1] == ip), None)
            if hit:
                self._behind.remove(hit)
            elif mono - seen < self.MATCH_SECONDS:
                self._waiting.append((seen, ip, details))
                continue
            self._left(*details, hit is not None)
        self._behind = [b for b in self._behind if mono - b[0] < self.MATCH_SECONDS]


# ------------------------------------------------------------ Meldungen der Startseite

class PlaybackReports:
    """Nimmt Meldungen über stockende Wiedergabe an. Der Endpunkt ist wie die
    übrige Oberfläche ohne Anmeldung, deshalb nur feste Werte und eine Bremse."""

    MAX_PER_REQUEST = 20
    MAX_PER_MINUTE = 60
    MAX_AGE = 7 * 86400

    def __init__(self, record):
        """record(Beginn, Dauer, data)"""
        self._record = record
        self._lock = threading.Lock()
        self._seen = collections.deque(maxlen=500)  # die Seite schickt nach einem Funkloch erneut
        self._times = collections.deque()

    def add(self, body, ip: str, user_agent: str, now: float) -> bool:
        """False = zu viele Meldungen, später noch einmal schicken."""
        reports = body.get("reports") if isinstance(body, dict) else None
        if not isinstance(reports, list) or len(reports) > self.MAX_PER_REQUEST:
            raise ValueError("reports fehlt oder ist zu lang.")
        checked = [self._check(r) for r in reports]
        with self._lock:
            while self._times and now - self._times[0] > 60:
                self._times.popleft()
            if len(self._times) + len(checked) > self.MAX_PER_MINUTE:
                return False
            for key, ago, seconds, data in checked:
                if key in self._seen:
                    continue
                self._seen.append(key)
                self._times.append(now)
                self._record(now - ago, seconds, {
                    "device": device_of(user_agent), "network": network_of(ip), **data})
        return True

    def _check(self, report) -> tuple:
        if not isinstance(report, dict) or str(report.get("outcome")) not in OUTCOMES:
            raise ValueError("Ungültige Meldung.")

        def number(name, high, optional=True):
            value = report.get(name)
            if value is None and optional:
                return None
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} ist ungültig.")
            return min(max(value, 0), high)

        def connection(name):
            value = str(report.get(name))
            return value if value in CONNECTIONS else "unknown"

        online = report.get("online")
        return (str(report.get("id"))[:40], number("ago_seconds", self.MAX_AGE, False),
                number("seconds", 86400, False), {
                    "outcome": report["outcome"],
                    "connection": connection("connection"),
                    "connection_after": connection("connection_after"),
                    "downlink_mbit": number("downlink_mbit", 10000),
                    "rtt_ms": number("rtt_ms", 60000),
                    "online": online if isinstance(online, bool) else None})
