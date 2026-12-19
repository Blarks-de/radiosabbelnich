# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
christmas.py — "Weihnachtslieder überspringen": Erkennung am Titel,
Handmarkierungen, Zeitraum und eine Bremse gegen Dauer-Zappen.

Quellen sind der Titel aus dem Stream (sofort da) und der erkannte Song
(erst nach dem Fingerprint). Handmarkierungen gewinnen immer, auch "nein".
"""

import collections
import datetime
import json
import logging
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request

log = logging.getLogger("radiozapper")

SEARCH_URL = "https://itunes.apple.com/search?"
# Apple nennt rund 20 Anfragen je Minute als Grenze.
MIN_REQUEST_GAP = 4.0
RETRY_AFTER = 900.0  # nach einem Fehlschlag

# Ganze Wörter/Wendungen, damit "Santana" oder Senderjingles nicht treffen.
# "Santa" allein nur, wenn kein Ortsname/Schlager folgt.
_KEYWORDS = re.compile(
    r"\b(?:christmas|xmas|x-mas|\w*weihnacht\w*|feliz navidad|jingle bells|sleigh ride|"
    r"santa(?! (?:maria|monica|fe|barbara|cruz|lucia|esmeralda)\b)|rudolph the|"
    r"frosty the snowman|winter wonderland|let it snow|stille nacht|silent night|"
    r"o tannenbaum|oh tannenbaum|schneeflöckchen|leise rieselt|alle jahre wieder|"
    r"o du fröhliche|kling glöckchen|little drummer boy|most wonderful time|mistletoe|"
    # Bekannte Titel ohne Weihnachtswort
    r"holidays are coming|fairytale of new york|when a child is born|deck the halls)\b",
    re.IGNORECASE)

BRAKE_COUNT = 5
BRAKE_WINDOW = 600.0  # Sekunden, zugleich Länge der Pause


def looks_christmas(text) -> bool:
    return bool(text) and bool(_KEYWORDS.search(text))


def parse_day(text: str) -> str:
    """"TT.MM." -> "MM-TT". Wirft ValueError."""
    found = re.fullmatch(r"\s*(\d{1,2})\.\s*(\d{1,2})\.?\s*", text or "")
    if not found:
        raise ValueError("Datum bitte als Tag.Monat angeben, z.B. 01.11.")
    day, month = int(found[1]), int(found[2])
    datetime.date(2024, month, day)  # Schaltjahr: 29.02. ist gültig
    return f"{month:02d}-{day:02d}"


def active(cfg: dict, today: datetime.date | None = None) -> bool:
    if cfg.get("mode") == "always":
        return True
    if cfg.get("mode") != "period":
        return False
    day = (today or datetime.date.today()).strftime("%m-%d")
    start, end = cfg["start"], cfg["end"]
    return start <= day <= end if start <= end else day >= start or day <= end


class Brake:
    """Spielt überall Weihnachtliches, würde das Radio sonst im Kreis zappen."""

    def __init__(self):
        self._skips = collections.deque(maxlen=BRAKE_COUNT)
        self._paused_until = 0.0

    def allow(self, now: float) -> bool:
        if now < self._paused_until:
            return False
        if len(self._skips) == BRAKE_COUNT and now - self._skips[0] < BRAKE_WINDOW:
            self._paused_until = now + BRAKE_WINDOW
            self._skips.clear()
            return False
        self._skips.append(now)
        return True


def _key(artist, title) -> str:
    parts = [" ".join(re.findall(r"\w+", (p or "").casefold())) for p in (artist, title)]
    return "|".join(parts) if parts[1] else ""


class Marks:
    """Handmarkierungen nach Interpret und Titel, auch für Songs ohne Fingerprint."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._run("CREATE TABLE IF NOT EXISTS christmas_marks ("
                  "key TEXT PRIMARY KEY, is_christmas INTEGER NOT NULL)")

    def _run(self, sql: str, args=()) -> list:
        conn = sqlite3.connect(self.db_path, timeout=10)
        try:
            with conn:
                return conn.execute(sql, args).fetchall()
        finally:
            conn.close()

    def set(self, artist, title, flag: bool):
        key = _key(artist, title)
        if key:
            self._run("INSERT OR REPLACE INTO christmas_marks VALUES (?, ?)", (key, int(flag)))

    def get(self, artist, title):
        key = _key(artist, title)
        rows = self._run("SELECT is_christmas FROM christmas_marks WHERE key = ?",
                         (key,)) if key else []
        return bool(rows[0][0]) if rows else None


def _plain(title: str) -> str:
    return "".join(c for c in re.sub(r"[\(\[].*", "", (title or "").casefold()) if c.isalnum())


def holiday_share(data: dict, title: str) -> bool:
    """Ob genug Treffer mit diesem Titel unter einem Weihnachtsgenre laufen.
    Gemessen: Weihnachtstitel 40 bis 60 %, andere Songs 0 %. Ein einzelner
    Treffer (Festtags-Sampler) reicht nicht."""
    wanted = _plain(title)
    same = [r for r in data.get("results") or [] if _plain(r.get("trackName")) == wanted]
    hits = sum(bool(re.search("holiday|christmas", r.get("primaryGenreName") or "", re.I))
               for r in same)
    return bool(wanted) and hits >= 2 and hits * 4 >= len(same)


def _itunes(artist: str, title: str) -> dict:
    query = urllib.parse.urlencode({"term": f"{artist} {title}", "media": "music",
                                    "entity": "song", "limit": 25, "country": "US"})
    request = urllib.request.Request(SEARCH_URL + query,
                                     headers={"User-Agent": "RadioSabbelNich"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read(2 * 1024 * 1024))


def usable_id(recognized: dict | None, stream: tuple | None):
    """song_id der Erkennung, falls sie zum laufenden Titel passt. Sie hinkt
    nach: nennt der Stream schon einen anderen Titel, ist es der vorige."""
    if not recognized or recognized.get("song_id") is None:
        return None
    if stream and recognized.get("title") and _plain(recognized["title"]) != _plain(stream[1]):
        return None
    return recognized["song_id"]


class OnlineCheck:
    """Fragt je neuem Titel einmal die iTunes-Suche und merkt die Antwort.
    get() blockiert nie: None heißt "noch nicht bekannt"."""

    def __init__(self, marks: "Marks", fetch=_itunes, background: bool = True):
        self.marks = marks
        self._fetch = fetch
        self._background = background
        self._busy = False
        self._next_at = 0.0
        self._failed = (None, 0.0)
        marks._run("CREATE TABLE IF NOT EXISTS christmas_lookup ("
                   "key TEXT PRIMARY KEY, is_christmas INTEGER NOT NULL)")

    def get(self, artist, title, now: float | None = None):
        key = _key(artist, title)
        if not key or not artist:
            return None
        rows = self.marks._run("SELECT is_christmas FROM christmas_lookup WHERE key = ?", (key,))
        if rows:
            return bool(rows[0][0])
        now = time.time() if now is None else now
        if self._busy or now < self._next_at or (
                self._failed[0] == key and now - self._failed[1] < RETRY_AFTER):
            return None
        self._busy, self._next_at = True, now + MIN_REQUEST_GAP
        if self._background:
            threading.Thread(target=self._ask, args=(key, artist, title, now),
                             daemon=True, name="christmas").start()
        else:
            self._ask(key, artist, title, now)
        return None

    def _ask(self, key, artist, title, now):
        try:
            flag = holiday_share(self._fetch(artist, title), title)
            self.marks._run("INSERT OR REPLACE INTO christmas_lookup VALUES (?, ?)",
                            (key, int(flag)))
        except Exception as e:  # Netz oder Antwort kaputt: später neu
            self._failed = (key, now)
            log.debug("🎄 Online-Nachfrage fehlgeschlagen: %s", e)
        finally:
            self._busy = False


def is_christmas(recognized: dict | None, stream: tuple | None, marks: Marks,
                 online: OnlineCheck | None = None) -> bool:
    """recognized: aktueller Song der Liederkennung, stream: (Interpret, Titel)
    aus dem Stream. Der Stream-Titel hat Vorrang: die Erkennung hinkt nach und
    kann noch den vorigen Song melden."""
    if stream and any(stream):
        artist, title = stream
    elif recognized:
        if recognized.get("is_christmas") is not None:
            return recognized["is_christmas"]
        artist, title = recognized.get("artist"), recognized.get("title")
    else:
        return False
    marked = marks.get(artist, title)
    if marked is not None:
        return marked
    # Beide Teile: manche Sender drehen "Interpret - Titel" um.
    if looks_christmas(f"{artist or ''} - {title or ''}"):
        return True
    return bool(online and online.get(artist, title))
