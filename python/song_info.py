# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
song_info.py — Album und Erscheinungsjahr zum laufenden Song (MusicBrainz).

Reine Anzeige. get() blockiert nie: es liefert, was schon bekannt ist, und
stößt die Abfrage sonst in einem Hintergrund-Thread an.

Warum MusicBrainz und nicht die iTunes-Suche: getestet am 2026-11-29 nannte
iTunes oft Sammelalben oder Soundtracks statt des Originalalbums. MusicBrainz
kennzeichnet diese, weist aber unter Last viele Suchanfragen mit 503 ab
(gemessen 21 von 32) -- deshalb die geduldigen Wiederholungen.
"""

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

SEARCH_URL = "https://musicbrainz.org/ws/2/recording?"
USER_AGENT = "now-playing-lookup/1.0"
RETRY_DELAYS = (2, 5, 5, 10, 10, 20, 30)
FAILED_COOLDOWN = 300.0   # nach lauter Fehlschlägen so lange nicht erneut
MAX_CACHE = 500
# Liegt das früheste passende Album so viel später als die erste
# Veröffentlichung, ist es nicht das Originalalbum -> nur das Jahr zeigen.
MAX_ALBUM_GAP_YEARS = 8

_BRACKETS_RE = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")
_FEAT_RE = re.compile(r"\s+(?:feat\.?|ft\.|featuring)\s.*$", re.IGNORECASE)


def _clean(text: str) -> str:
    """Ohne Klammerzusätze und "feat. ..." -- die stehen so nicht in der Datenbank."""
    return _FEAT_RE.sub("", _BRACKETS_RE.sub("", text)).strip() or text.strip()


def _norm(text: str) -> str:
    return "".join(c for c in _clean(text).casefold() if c.isalnum())


def _quote(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _year(date: str | None) -> int | None:
    return int(date[:4]) if date and date[:4].isdigit() else None


def parse(data: dict, title: str, today: str | None = None) -> dict | None:
    """Suchantwort -> {"album": str|None, "year": int} oder None (nichts Passendes).
    Album = frühestes offizielles Studioalbum (keine Compilation, kein
    Soundtrack/Live -- die tragen bei MusicBrainz einen "secondary type").
    Daten in der Zukunft zählen nicht: angekündigte Alben, deren Song schon
    als Single läuft."""
    today = today or time.strftime("%Y-%m-%d")
    wanted = _norm(title)
    first_years, albums = [], []
    for recording in data.get("recordings") or []:
        if _norm(recording.get("title") or "") != wanted:
            continue
        if _year(recording.get("first-release-date")) and recording["first-release-date"] <= today:
            first_years.append(_year(recording["first-release-date"]))
        for release in recording.get("releases") or []:
            group = release.get("release-group") or {}
            if (release.get("status") == "Official" and group.get("primary-type") == "Album"
                    and not group.get("secondary-types") and _year(release.get("date"))
                    and release["date"] <= today):
                albums.append((release["date"], group.get("title")))
    first = min(first_years, default=None)
    if albums:
        date, album = min(albums)
        if first is None or _year(date) - first <= MAX_ALBUM_GAP_YEARS:
            return {"album": album, "year": _year(date)}
    return {"album": None, "year": first} if first else None


def _search(artist: str, title: str) -> dict:
    query = (f"recording:{_quote(_clean(title))} AND artist:{_quote(_clean(artist))}"
             " AND status:official AND primarytype:album")
    url = SEARCH_URL + urllib.parse.urlencode({"query": query, "fmt": "json", "limit": 100})
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read())


_lock = threading.Lock()
_cache: dict = {}    # key -> Ergebnis (auch None = nichts gefunden)
_failed: dict = {}   # key -> Zeitpunkt des Aufgebens
_wanted = None       # zuletzt angefragter Song
_busy = False        # nur EINE Abfrage gleichzeitig (Rate-Limit)


def get(artist: str, title: str, order_uncertain: bool = False) -> dict | None:
    """Bekannte Angaben zum Song, sonst None (Abfrage läuft dann ggf. an).
    `order_uncertain`: Sender, die auch "Titel - Interpret" senden."""
    global _wanted, _busy
    key = (artist, title, order_uncertain)
    with _lock:
        if key in _cache:
            return _cache[key]
        _wanted = key
        if _busy or time.time() - _failed.get(key, 0) < FAILED_COOLDOWN:
            return None
        _busy = True
    threading.Thread(target=_worker, args=(key,), daemon=True, name="song-info").start()
    return None


def _worker(key) -> None:
    global _busy
    artist, title, order_uncertain = key
    pairs = [(artist, title)] + ([(title, artist)] if order_uncertain else [])
    try:
        result = None
        for a, t in pairs:
            for delay in (0,) + RETRY_DELAYS:
                time.sleep(delay)
                if _wanted != key:
                    return  # inzwischen läuft ein anderer Song
                try:
                    result = parse(_search(a, t), t)
                    break
                except (urllib.error.URLError, OSError, ValueError):
                    continue
            else:
                with _lock:
                    _failed[key] = time.time()
                return
            if result:
                break
            time.sleep(2)
        with _lock:
            if len(_cache) >= MAX_CACHE:
                _cache.clear()
            _cache[key] = result
    finally:
        with _lock:
            _busy = False
