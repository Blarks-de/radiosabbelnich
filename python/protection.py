# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
protection.py — Interpreten-Schutzliste ("hier wird nicht gezappt").

Läuft laut Sender-Metadaten ein geschützter Interpret, unterbleibt das
AUTOMATISCHE Zappen. Gelesen werden nur geprüfte Songdaten
(now_playing.Song), nie der rohe Radiotext. Ohne Daten wird normal gezappt.
"""

import logging
import re
import threading
import time
from dataclasses import replace

import now_playing

log = logging.getLogger("radiozapper")

POLL_SECONDS = 15.0

# Trennt Gemeinschaftsproduktionen in einzelne Interpreten. Verglichen wird
# immer der GANZE Teil, nie ein Wortanfang: "Queens of the Stone Age" ist
# nicht "Queen". Der volle Name zählt zusätzlich ("AC/DC", "Simon & Garfunkel").
_SPLIT_RE = re.compile(r"\s*(?:&|,|/|;|\s\+\s|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b)\s*", re.IGNORECASE)
_TITLE_FEAT_RE = re.compile(r"\b(?:feat|ft|featuring)\b\.?\s+([^\)\]]+)", re.IGNORECASE)


def _norm(name: str) -> str:
    return " ".join(name.replace("’", "'").casefold().split())


def _names(text: str):
    yield _norm(text)
    for part in _SPLIT_RE.split(text):
        yield _norm(part.strip(" ()[]"))


def matched_artist(song: "now_playing.Song", protected: list) -> str | None:
    """Der Eintrag der Schutzliste, der zu diesem Song passt, sonst None."""
    wanted = {_norm(name): name for name in protected if name.strip()}
    if not wanted or not song or not song.artist:
        return None
    texts = [song.artist]
    # Kurze ICY-Abfrage: die Reihenfolge ist offen (NDR sendet "Titel -
    # Interpret"), deshalb zählen beide Teile.
    if song.source == "icy" and song.title:
        texts.append(song.title)
    for match in _TITLE_FEAT_RE.finditer(song.title or ""):
        texts.append(match.group(1))
    for text in texts:
        for name in _names(text):
            if name in wanted:
                return wanted[name]
    return None


def check(song, cfg: dict, now: float) -> str | None:
    """Geschützter Interpret, falls dieser Song JETZT schützt. Alte Titel
    schützen nicht ewig: mit bekannter Songdauer bis zum Songende, sonst
    höchstens max_minutes ab dem ersten Auftauchen."""
    if not cfg.get("enabled") or not song:
        return None
    if song.duration_known:
        until = song.ends_at
    elif song.starts_at is not None:
        until = song.starts_at + cfg["max_minutes"] * 60
    else:
        return None
    if now >= until:
        return None
    return matched_artist(song, cfg["artists"])


class IcyWatcher:
    """Fragt für Sender OHNE Titel in der Audio-Verbindung den ICY-Titel im
    Hintergrund ab (alle POLL_SECONDS und sofort nach einem Wechsel), damit der
    Hauptloop nie auf das Netz wartet."""

    def __init__(self):
        self._station = None
        self._wake = threading.Event()
        self._result = (None, None)  # (station_id, Song|None)
        self._seen: dict = {}        # station_id -> (Rohtext, erstmals gesehen)
        self._thread = None

    def watch(self, station: dict | None):
        """Pro Schleifendurchlauf aufrufbar; None = nichts abfragen."""
        if station and now_playing.has_stream_titles(station["url"]):
            station = None
        if (station or {}).get("id") == (self._station or {}).get("id"):
            return
        self._station = station
        self._wake.set()
        if station and self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True, name="icy-watch")
            self._thread.start()

    def song(self, station_id: str):
        sid, song = self._result
        return song if sid == station_id else None

    def poll(self, station: dict):
        raw, song = now_playing.current_icy(station)
        if raw:
            # Ein Titel, der stehen bleibt, behält sein erstes Auftauchen --
            # auch nach Wegschalten und Zurückkommen. Ein Abfrageaussetzer
            # (raw None) setzt das nicht zurück.
            first = self._seen.get(station["id"])
            if not first or first[0] != raw:
                first = self._seen[station["id"]] = (raw, time.time())
            if song:
                song = replace(song, starts_at=first[1])
        self._result = (station["id"], song)

    def _run(self):
        while True:
            self._wake.wait(POLL_SECONDS)
            self._wake.clear()
            station = self._station
            if station:
                try:
                    self.poll(station)
                except Exception:
                    log.exception("🛡 Titelabfrage für die Schutzliste fehlgeschlagen.")
                    self._result = (station["id"], None)
