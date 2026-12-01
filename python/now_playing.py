# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
now_playing.py — "Was läuft gerade?" laut Sender-Metadaten.

Zwei Wege:

- Normalfall: stream_source.py holt den Stream selbst (feed()), trennt die
  ICY-Titel ab und reicht nur das Audio an ffmpeg weiter: Ton und Titel kommen
  aus DERSELBEN Verbindung. Nötig, weil viele Sender (RADIO BOB!, R.SH,
  ANTENNE BAYERN, 80s80s ...) direkt nach dem Verbinden nur ihren Namen senden
  und den Song erst danach -- eine kurze Abfrage sieht dort nie einen.
- Notweg: Kann Python den Stream nicht selbst lesen (Playlist/HLS,
  Verbindungsfehler, eigenwilliger Server), liest ffmpeg wie früher direkt von
  der Adresse, und die Titel holt eine kurze eigene Abfrage (current_icy()).

Die BOB-Titelschnittstelle (flow.json) liefert nur noch die Songdauer. Als
Quelle für "läuft gerade" taugt sie nicht: gemessen am 2026-11-29 eilt sie dem
Ton einer frischen Verbindung um 47 s (Best of Rock) bzw. 75 s (bob-live)
voraus, nach zwei Stunden um bis zu 120 s.
"""

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace

CACHE_TTL = 15.0
USER_AGENT = "RadioSabbelNich/1.0"

# Server, bei denen "Interpret - Titel" verlässlich ist. Bei allen anderen
# bleibt die Reihenfolge offen (NDR sendet "Titel - Interpret").
ORDER_CERTAIN_HOSTS = ("streams.radiobob.de", "streams.rsh.de")
# Server, die verlässlich "Titel - Interpret" senden (Titel-Check 2026-11-29,
# alle drei NDR-Wellen) -- wird beim Einlesen gedreht.
REVERSED_ORDER_HOSTS = ("icecast.ndr.de",)
# Das sind keine Audiodaten -- solche Adressen löst nur ffmpeg selbst auf.
PLAYLIST_SUFFIXES = (".m3u8", ".m3u", ".pls", ".mpd", ".xspf", ".asx")
PLAYLIST_TYPES = ("mpegurl", "scpls", "dash+xml", "xspf", "ms-asf", "text/", "xml")

# "Echter Song" statt Sendername/Werbung: verworfen wird NUR bei eindeutigen
# Zeichen. Einzelne Wörter wie "Radio", "Live" oder "Hit" sperren nichts
# ("Queen - Radio Ga Ga", "Live - I Alone" sind Songs). Namen und Slogans
# zählen nur, wenn ein Teil (oder der ganze Text) vollständig daraus besteht.
STATION_NAMES = ("radio bob", "r.sh")
SLOGANS = ("leading britain's conversation", "regiotrailer", "ndr 1 welle nord")
AD_PHRASES = ("jetzt einschalten", "jetzt reinhören", "die besten hits", "die beste musik",
              "hol dir die app", "jetzt app laden")
_CONTACT_RE = re.compile(
    r"https?://|\bwww\.|\b[\w-]+\.(?:de|com|net|org|fm|uk|at|ch)\b"  # Webadresse
    r"|\S@\S+\.\w"                                              # E-Mail
    r"|(?:\+|\b0)\d[\d /-]{5,}\d",                               # Telefon ("867-5309" bleibt)
    re.IGNORECASE)

# Ein Titel bleibt bis zum nächsten Wechsel stehen -- auch durch Moderation und
# Nachrichten hindurch. Deshalb verfällt er: nach Songdauer, sonst nach MAX.
MAX_TITLE_SECONDS = 300.0
END_TOLERANCE_SECONDS = 5.0
FEED_TIMEOUT = 15.0

BOB_URL = "https://iris-bob.loverad.io/flow.json?station={station_id}&offset=1&count=1"

# Stream-Pfad (aus der Sender-URL) -> station_id der Titelschnittstelle,
# ausgelesen aus dem HTML von radiobob.de (Muster stream:"...",station_id:"...").
# Bewusst über den Pfad statt über die Sender-ID aus stations.json: die
# ändert sich beim Umbenennen oder Neu-Importieren.
# Achtung: "bob-live" ist der Hessen-Stream (9), nicht der nationale (69) --
# derselbe Song lief dort bei der Prüfung rund 2,5 Minuten früher.
# "bob-queen" fehlt: radiobob.de nennt dafür keine feste ID.
BOB_STATION_IDS = {
    "bob-national": 69, "bob-live": 9, "bob-shlive": 110, "live-nrw-mitte": 415,
    "bob-christmas": 76, "bob-classicrock": 16, "bob-alternative": 15,
    "bob-hartesaite": 14, "bob-acdc": 72, "bob-deutsch": 81, "70errock": 665,
    "summerrock": 689, "bob-80srock": 97, "bob-90srock": 98, "2000er": 565,
    "rockparty": 384, "bob-bestofrock": 96, "bob-wacken": 135, "womenofrock": 746,
    "bob-rockhits": 95, "metallica": 385, "bosshoss": 497, "deathmetal": 511,
    "symphmetal": 510, "guitarheroes": 776, "fury": 498, "sammet": 482,
    "electrorock": 744, "collegerock": 634, "rockamring": 797, "bob-ironmaiden": 825,
    "rockmadeingermany": 838, "ozzyosbourne": 837, "gamingrock": 842, "woodstock": 786,
    "ritter": 346, "ska": 682, "motoerhead": 670, "numetal": 745, "hairmetal": 790,
    "bob-britpop": 695, "powermetal": 664, "blues": 557, "progrock": 566,
    "donots": 615, "emo": 644, "rockoldies": 675, "bob-metal": 99, "kiss": 766,
    "country": 567, "bob-punk": 103, "rollingstones": 747, "metalcore": 347,
    "roadtrip": 688, "bob-grunge": 102, "bob-hardrock": 101, "stonerrock": 690,
    "bob-festival": 105, "folkrock": 687, "gothic": 235, "mittelalter": 234,
    "southernrock": 267, "bob-rockabilly": 104, "newcomer": 492,
    "bob-kuschelrock": 106, "bob-singersong": 100, "bob-chillout": 73,
}
_BOB_URL_RE = re.compile(r"//streams\.radiobob\.de/([^/?]+)")



@dataclass(frozen=True)
class Song:
    text: str                       # fertige Anzeigezeile
    source: str                     # "stream": Reihenfolge verlässlich | "icy": offen
    artist: str | None = None       # erster Teil von "A - B"
    title: str | None = None
    starts_at: float | None = None  # Unix-Zeit des ersten Auftauchens
    ends_at: float | None = None
    duration_known: bool = False    # ends_at stammt aus der echten Songdauer
    raw: str | None = None          # StreamTitle, wie der Sender ihn geschickt hat

    def is_running(self, now: float) -> bool:
        return self.ends_at is None or now < self.ends_at


def stream_order(url: str) -> str:
    """"normal" (Regiocast), "reversed" (NDR) oder "unknown"."""
    host = urllib.parse.urlsplit(url or "").hostname
    return "normal" if host in ORDER_CERTAIN_HOSTS else \
        "reversed" if host in REVERSED_ORDER_HOSTS else "unknown"


def can_feed(url: str) -> bool:
    """Ob stream_source.py versuchen soll, diese Adresse selbst zu lesen."""
    parts = urllib.parse.urlsplit(url or "")
    return parts.scheme in ("http", "https") and not parts.path.lower().endswith(PLAYLIST_SUFFIXES)


def bob_station_id(url: str) -> int | None:
    match = _BOB_URL_RE.search(url or "")
    return BOB_STATION_IDS.get(match.group(1)) if match else None


def _norm(text: str | None) -> str:
    return "".join(c for c in (text or "").casefold() if c.isalnum())


def split_song_title(raw: str | None, names=()) -> tuple[str, str] | None:
    """(Teil 1, Teil 2) von "A - B", wenn das nach einem Song aussieht, sonst
    None. Welcher Teil der Interpret ist, bleibt offen -- NDR sendet z.B.
    "Titel - Interpret". `names`: Namen dieses Senders."""
    first, sep, second = (raw or "").partition(" - ")
    first, second = first.strip(), second.strip()
    if not sep or not first or not second:
        return None
    lower = raw.casefold()
    if _CONTACT_RE.search(raw) or any(p in lower for p in AD_PHRASES):
        return None
    # Ein Trennstrich mitten in einer Klammer: interne Kennung, kein Song
    # ("WOE Image TR05.1 REGIO (Interpret - Titel) OHNE" vom NDR).
    if any(part.count("(") != part.count(")") for part in (first, second)):
        return None
    blocked = {_norm(n) for n in (*names, *STATION_NAMES, *SLOGANS)} - {""}
    if blocked & {_norm(first), _norm(second), _norm(raw)}:
        return None
    return first, second


def song_from_stream_title(raw: str | None, icy_name: str | None, now: float,
                           order: str = "normal") -> Song | None:
    """Song aus einem StreamTitle der Audio-Verbindung. Nur bei "normal"
    (Regiocast) verfällt die Anzeige nach MAX_TITLE_SECONDS: die anderen
    ersetzen den Titel selbst durch Sendertexte, und lange Stücke sollen
    stehen bleiben."""
    parts = split_song_title(raw, (icy_name,))
    if not parts:
        return None
    artist, title = reversed(parts) if order == "reversed" else parts
    return Song(f"{artist} - {title}", "icy" if order == "unknown" else "stream", artist, title, now,
                now + MAX_TITLE_SECONDS if order == "normal" else None, raw=raw)


def bob_duration(data, title: str) -> float | None:
    """Songdauer aus einer flow.json-Antwort, nur wenn sie denselben Titel meint."""
    try:
        entry = data["result"]["entry"][0]
        found = entry["song"]["entry"][0]["title"].strip()
        duration = float(entry["duration"])
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        return None
    return duration if found.casefold() == title.casefold() and duration > 0 else None


def _get_json(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except (urllib.error.URLError, OSError, ValueError):
        return None


def with_duration(url: str, song: Song, timeout: float = 5) -> Song:
    """Ersetzt die Höchstdauer durch die echte Songdauer, soweit bekannt."""
    station_id = bob_station_id(url)
    if station_id is None:
        return song
    duration = bob_duration(_get_json(BOB_URL.format(station_id=station_id), timeout), song.title)
    if duration is None:
        return song
    return replace(song, ends_at=song.starts_at + duration + END_TOLERANCE_SECONDS,
                   duration_known=True)


def _read_exact(resp, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = resp.read(n - len(buf))
        if not chunk:
            break
        buf += chunk
    return buf


def _stream_title(meta: bytes) -> str | None:
    # Bis "';" statt bis zum nächsten Hochkomma: "Guns N' Roses".
    try:
        text = meta.decode("utf-8")
    except UnicodeDecodeError:
        text = meta.decode("latin-1")  # ältere Server
    match = re.search(r"StreamTitle='(.*?)';", text)
    title = match.group(1).strip() if match else None
    return title or None


def demux(resp, metaint: int, write, on_title, stopped) -> None:
    """Trennt einen ICY-Stream: Audio an write(), neue StreamTitle an on_title()."""
    last = None
    while not stopped():
        audio = _read_exact(resp, metaint)
        if audio:
            write(audio)
        if len(audio) < metaint:
            return
        length = _read_exact(resp, 1)
        if not length:
            return
        if length[0]:
            title = _stream_title(_read_exact(resp, length[0] * 16))
            if title != last:
                last = title
                on_title(title)


def feed(url: str, pipe, on_title, stopped, on_fallback) -> None:
    """Holt den Stream selbst und schreibt das Audio in `pipe` (ffmpegs stdin).
    on_title(raw, icy_name) bei jedem Titelwechsel. Schließt `pipe` am Ende --
    ffmpeg läuft dann leer, und der Watchdog verbindet wie gewohnt neu.
    Kam noch gar kein Audio an (Fehler oder Playlist), wird vorher
    on_fallback() gerufen: dann soll ffmpeg die Adresse selbst lesen."""
    req = urllib.request.Request(url, headers={"Icy-MetaData": "1", "User-Agent": USER_AGENT})
    delivered = False

    def write(data: bytes):
        nonlocal delivered
        pipe.write(data)
        pipe.flush()
        delivered = True

    try:
        with urllib.request.urlopen(req, timeout=FEED_TIMEOUT) as resp:
            content_type = (resp.headers.get("content-type") or "").lower()
            if any(t in content_type for t in PLAYLIST_TYPES):
                return
            metaint = int(resp.headers.get("icy-metaint") or 0)
            icy_name = resp.headers.get("icy-name")
            if metaint > 0:
                demux(resp, metaint, write, lambda t: on_title(t, icy_name), stopped)
            else:
                while not stopped():
                    data = resp.read(8192)
                    if not data:
                        break
                    write(data)
    except (OSError, ValueError, http.client.HTTPException):
        pass  # auch BrokenPipe (ffmpeg beendet) und "ICY 200 OK"-Server
    finally:
        if not delivered and not stopped():
            on_fallback()
        try:
            pipe.close()
        except OSError:
            pass


def fetch_icy_title(url: str, timeout: float = 3) -> tuple[str | None, str | None]:
    """Öffnet kurz eine eigene Verbindung zum Stream mit `Icy-MetaData: 1`
    und liest das erste eingebettete Metadaten-Paket aus. Gibt (StreamTitle,
    icy-name) zurück, beides ggf. None.
    Nicht jeder Sender füllt das mit echten Song/Interpret-Daten (manche
    zeigen nur den Sendernamen oder gar nichts) — das ist serverseitig
    entschieden, nicht etwas, das wir beeinflussen können."""
    req = urllib.request.Request(url, headers={"Icy-MetaData": "1", "User-Agent": "RadioSabbelNich/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            icy_name = resp.headers.get("icy-name")
            metaint = resp.headers.get("icy-metaint")
            if not metaint:
                return None, icy_name
            metaint = int(metaint)
            _read_exact(resp, metaint)  # Audio-Bytes bis zum Metadaten-Block verwerfen
            length_byte = _read_exact(resp, 1)
            if not length_byte:
                return None, icy_name
            meta_len = length_byte[0] * 16
            if meta_len == 0:
                return None, icy_name
            meta = _read_exact(resp, meta_len)
    except (OSError, ValueError, http.client.HTTPException):
        return None, None
    return _stream_title(meta), icy_name


# Cache: jede Abfrage kostet eine eigene Verbindung zum Sender -- bei mehreren
# offenen Browser-Tabs soll das nicht bei jedem /api/status-Poll passieren.
# (sender_id, url) -> (abgefragt_um, (Rohtext, Song oder None))
_cache: dict = {}
_lock = threading.Lock()


def current_icy(station: dict, timeout: float = 3) -> tuple[str | None, Song | None]:
    """Notweg für Quellen, die ffmpeg direkt liest: (roher Radiotext, geprüfter
    Song). Der Rohtext ist reine Anzeige."""
    if not station:
        return None, None
    key = (station["id"], station["url"])
    now = time.time()
    with _lock:
        cached = _cache.get(key)
    if cached and now - cached[0] < CACHE_TTL:
        return cached[1]
    raw, icy_name = fetch_icy_title(station["url"], timeout)  # außerhalb des Locks: Netzwerk
    parts = split_song_title(raw, (station.get("name"), icy_name))
    song = Song(raw, "icy", *parts, raw=raw) if parts else None
    if song and stream_order(station["url"]) == "reversed":
        song = Song(f"{parts[1]} - {parts[0]}", "stream", parts[1], parts[0], raw=raw)
    result = raw, song
    with _lock:
        _cache[key] = (now, result)
    return result
