# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
song_info.py — Album und Erscheinungsjahr zum laufenden Song (iTunes, MusicBrainz).

Reine Anzeige. get() blockiert nie: es liefert, was schon bekannt ist, und
stößt die Abfrage sonst in einem Hintergrund-Thread an.

Zwei Quellen nacheinander: iTunes antwortet sofort, MusicBrainz ist genauer und
ersetzt die Angabe später. MusicBrainz weist unter Last viele Suchanfragen mit
503 ab (gemessen 21 von 32 am 2026-11-29, 6 von 8 am 2026-12-27) -- deshalb die
geduldigen Wiederholungen, und deshalb reicht es allein nicht: kurze Songs waren
vorbei, bevor eine Antwort kam.

Die iTunes-Suche nennt oft Sammelalben oder Soundtracks. Ihr Titel-Datum ist das
der Erstveröffentlichung, auch auf Samplern; erst das Datum des ALBUMS (eigener
lookup-Abruf) verrät das Original. Deezer taugt dafür nicht: dort stehen meist
die Daten der Neuauflagen.
"""

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("radiozapper.song-info")

SEARCH_URL = "https://musicbrainz.org/ws/2/recording?"
ITUNES_URL = "https://itunes.apple.com/"
USER_AGENT = "now-playing-lookup/1.0"
RETRY_DELAYS = (2, 5, 5, 10, 10, 20, 30)
FAILED_COOLDOWN = 300.0   # nach lauter Fehlschlägen so lange nicht erneut
MAX_CACHE = 500
# Liegt das früheste passende Album so viel später als die erste
# Veröffentlichung, ist es nicht das Originalalbum -> nur das Jahr zeigen.
MAX_ALBUM_GAP_YEARS = 8

_BRACKETS_RE = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]")
# Was iTunes als Album führt, aber kein Studioalbum ist (es gibt dort kein
# Kennzeichen dafür wie bei MusicBrainz).
_NO_ALBUM_RE = re.compile(
    r"\b(?:singles?|ep|live|unplugged|best of|greatest|hits|collections?|essential"
    r"|anthology|platinum|soundtrack|remix(?:es)?|karaoke)\b", re.IGNORECASE)
# Andere Aufnahme als auf dem Studioalbum: dessen Name wäre hier falsch.
_OTHER_VERSION_RE = re.compile(r"\b(?:live|unplugged|acc?oustic|akustik|karaoke)\b", re.IGNORECASE)
_TRACK_NO_RE = re.compile(r"^\d{1,3}\s*[.\-_]\s*")
_AND_RE = re.compile(r"\b(?:and|und)\b", re.IGNORECASE)  # "Simon and/& Garfunkel"
_BAND_RE = re.compile(r"\s*(?:[&+,]|\b(?:and|und)\b)\s*", re.IGNORECASE)
_FEAT_RE = re.compile(r"\s+(?:feat\.?|ft\.|featuring)\s.*$", re.IGNORECASE)


def _clean(text: str) -> str:
    """Ohne Klammerzusätze und "feat. ..." -- die stehen so nicht in der Datenbank."""
    return _FEAT_RE.sub("", _BRACKETS_RE.sub("", text)).strip() or text.strip()


def _norm(text: str) -> str:
    return "".join(c for c in _clean(text).casefold() if c.isalnum())


def _artist_matches(found: str, wanted: str) -> bool:
    """Gleich, oder `found` nennt hinter dem Interpreten noch Begleitband/Partner:
    Sender melden "Bob Marley", iTunes führt "Bob Marley & The Wailers". Bewusst
    nur am Anfang -- "The Wailers" allein ist ein anderer Interpret."""
    if not _norm(wanted):
        return False
    found, wanted = (_AND_RE.sub("&", _clean(name)) for name in (found, wanted))
    ends = [m.start() for m in _BAND_RE.finditer(found)] + [len(found)]
    return any(_norm(found[:end]) == _norm(wanted) for end in ends if end)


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


def parse_itunes(songs: list, albums: list, today: str | None = None) -> dict | None:
    """Passende iTunes-Titel und ihre Alben -> wie parse(). Album = das früheste,
    das kein Sampler ist; bei gleichem Datum der kürzeste Name (die Normalausgabe
    statt "Deluxe Edition")."""
    today = today or time.strftime("%Y-%m-%d")
    dates = [d for d in ((s.get("releaseDate") or "")[:10] for s in songs) if _year(d) and d <= today]
    if not dates:
        return None
    first = _year(min(dates))
    found = []
    for album in albums:
        name, date = album.get("collectionName") or "", (album.get("releaseDate") or "")[:10]
        if name and _year(date) and date <= today and not _NO_ALBUM_RE.search(name):
            found.append((date, len(name), _BRACKETS_RE.sub("", name).strip() or name))
    if found:
        date, _, name = min(found)
        if _year(date) - first <= MAX_ALBUM_GAP_YEARS:
            return {"album": name, "year": _year(date)}
    return {"album": None, "year": first}


def _itunes_duration(songs: list, album: str | None) -> float | None:
    """Songdauer in Sekunden: vom gefundenen Album, sonst die häufigste. Remixe
    und Liveaufnahmen stehen meist in Klammern und zählen nur, wenn sonst nichts da ist."""
    songs = [s for s in songs if s.get("trackTimeMillis")]
    for wanted in (lambda s: not _BRACKETS_RE.search(s.get("trackName") or ""),
                   lambda s: album and same_name(s.get("collectionName") or "", album)):
        songs = [s for s in songs if wanted(s)] or songs
    if not songs:
        return None
    seconds = [round(s["trackTimeMillis"] / 1000) for s in songs]
    return float(max(sorted(set(seconds)), key=seconds.count))


def _get_json(url: str, timeout: float) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())


def _itunes(artist: str, title: str, order_uncertain: bool) -> tuple[dict | None, bool]:
    """-> (Ergebnis, vertauscht). Eine Suche deckt beide Reihenfolgen ab, weil
    iTunes Interpret und Titel getrennt zurückgibt."""
    data = _get_json(ITUNES_URL + "search?" + urllib.parse.urlencode({
        "term": f"{_clean(artist)} {_clean(title)}", "media": "music", "entity": "song",
        "country": "DE", "limit": 50}), timeout=10)
    pairs = [(artist, title)]
    if order_uncertain:
        pairs.append(pairs[0][::-1])
    for swapped, (wanted_artist, wanted_title) in enumerate(pairs):
        songs = [s for s in data.get("results") or []
                 if _norm(s.get("trackName") or "") == _norm(wanted_title)
                 and _artist_matches(s.get("artistName") or "", wanted_artist)]
        if not songs:
            continue
        # collectionArtistName steht nur bei Samplern mit mehreren Interpreten.
        ids = dict.fromkeys(str(s["collectionId"]) for s in songs
                            if s.get("collectionId") and not s.get("collectionArtistName"))
        albums = []
        if ids:
            albums = _get_json(ITUNES_URL + "lookup?" + urllib.parse.urlencode(
                {"id": ",".join(ids), "country": "DE"}), timeout=10).get("results") or []
        result = parse_itunes(songs, albums)
        duration = _itunes_duration(songs, result["album"]) if result else None
        if duration:
            result["duration"] = duration
        return result, bool(swapped)
    return None, False


def _search(artist: str, title: str) -> dict:
    query = (f"recording:{_quote(_clean(title))} AND artist:{_quote(_clean(artist))}"
             " AND status:official AND primarytype:album")
    url = SEARCH_URL + urllib.parse.urlencode({"query": query, "fmt": "json", "limit": 100})
    return _get_json(url, timeout=20)


_lock = threading.Lock()
_cache: dict = {}    # key -> Ergebnis (auch None = nichts gefunden)
_quick: dict = {}    # key -> (iTunes-Ergebnis, vertauscht), gilt bis MusicBrainz antwortet
_failed: dict = {}   # key -> Zeitpunkt des Aufgebens
_wanted = None       # zuletzt angefragter Song
_busy = False        # nur EINE MusicBrainz-Abfrage gleichzeitig (Rate-Limit)
_quick_key = None    # Song, für den gerade iTunes gefragt wird


def get(artist: str, title: str, order_uncertain: bool = False) -> dict | None:
    """Bekannte Angaben zum Song, sonst None (Abfrage läuft dann ggf. an).
    `order_uncertain`: Sender, die auch "Titel - Interpret" senden."""
    global _wanted, _busy, _quick_key
    key = (artist, title, order_uncertain)
    with _lock:
        if key in _cache:
            return _cache[key]
        _wanted = key
        if key not in _quick:
            # Eigener Thread: der MusicBrainz-Thread schläft zwischen zwei
            # Versuchen bis zu 30 s und hielte den nächsten Song so lange auf.
            if _quick_key != key and time.time() - _failed.get(key, 0) >= FAILED_COOLDOWN:
                _quick_key = key
                threading.Thread(target=_ask_itunes, args=(key,), daemon=True,
                                 name="song-info-itunes").start()
            return None
        quick = _quick[key][0]
        if _busy or time.time() - _failed.get(key, 0) < FAILED_COOLDOWN:
            return quick
        _busy = True
    threading.Thread(target=_worker, args=(key,), daemon=True, name="song-info").start()
    return quick


def same_name(a: str, b: str) -> bool:
    return bool(_norm(a)) and _norm(a) == _norm(b)


def wants_lookup(tags: dict | None) -> tuple | None:
    """Suchschlüssel (wie bei get()) zu Datei-Tags mit fehlendem Album oder Jahr
    (audio_tags.read_display_tags()), sonst None."""
    if not tags or (tags.get("album") and tags.get("year")):
        return None
    artist, title = tags.get("artist"), tags.get("title") or ""
    from_name = not artist
    if from_name:  # ohne Tags steht "Interpret - Titel" oft im Dateinamen
        artist, separator, title = _TRACK_NO_RE.sub("", title).partition(" - ")
        if not separator:
            return None
    if not _norm(artist) or not _norm(title) or _OTHER_VERSION_RE.search(title):
        return None
    return artist.strip(), title.strip(), from_name


def complete_tags(tags: dict | None) -> dict | None:
    """Ergänzt fehlendes Album/Jahr einer Pausen-MP3 für die Anzeige; blockiert
    nie, wie get().

    Sind Album und Jahr da, gelten sie unverändert und es geht keine Anfrage
    raus. Ein gefundenes Album ersetzt auch ein einzelnes Jahr aus der Datei --
    sonst stünde das Jahr eines Samplers hinter dem Originalalbum. Umgekehrt
    bekommt ein Album aus der Datei nur dann ein Jahr, wenn es dasselbe ist."""
    key = wants_lookup(tags)
    found = get(key[0], key[1], order_uncertain=key[2]) if key else None
    if not found:
        return tags
    if tags.get("album"):
        same = found["album"] and same_name(found["album"], tags["album"])
        return {**tags, "year": found["year"]} if same else tags
    if found["album"]:
        return {**tags, "album": found["album"], "year": found["year"]}
    return {**tags, "year": tags.get("year") or found["year"]}


def final_answer(tags: dict | None) -> dict | None:
    """Wie complete_tags() eine Suche anstoßen, aber erst antworten, wenn auch
    MusicBrainz geantwortet hat: {"album", "year", "artist", "title"}. Interpret
    und Titel nur, wenn iTunes bestätigt hat, was im Dateinamen was ist."""
    key = wants_lookup(tags)
    if not key:
        return None
    get(*key)
    with _lock:
        found = _cache.get(key)
        quick, swapped = _quick.get(key, (None, False))
    if not found:
        return None
    artist, title = (key[1], key[0]) if swapped else key[:2]
    return {**found, "artist": artist if quick else None, "title": title if quick else None}


def _ask_itunes(key) -> None:
    """Merkt auch "nichts gefunden" und Fehler: erst danach fragt get() MusicBrainz."""
    global _quick_key
    answer = (None, False)
    try:
        answer = _itunes(*key)
    except Exception as e:  # Netz weg, Sperre oder unerwartete Antwort
        log.debug("💿 iTunes-Abfrage fehlgeschlagen: %s", e)
    finally:
        with _lock:
            if len(_quick) >= MAX_CACHE:
                _quick.clear()
            _quick[key] = answer
            if _quick_key == key:
                _quick_key = None


def _worker(key) -> None:
    global _busy
    artist, title, order_uncertain = key
    try:
        quick, swapped = _quick.get(key, (None, False))
        pairs = [(artist, title), (title, artist)]
        if quick:
            # Reihenfolge ist damit bekannt: spart bei MusicBrainz die halbe Wartezeit.
            pairs = pairs[swapped:swapped + 1]
        elif not order_uncertain:
            pairs = pairs[:1]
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
                    if not quick:
                        _quick.pop(key, None)  # nach der Ruhezeit auch iTunes neu fragen
                log.debug("💿 MusicBrainz antwortet nicht für %s - %s, iTunes: %s", a, t, quick)
                return
            if result:
                break
            time.sleep(2)
        # Kennt MusicBrainz kein Album, bleibt die vollständigere iTunes-Angabe.
        if quick and not (result and result["album"]):
            result = quick
        elif quick and quick.get("duration"):
            result = {**result, "duration": quick["duration"]}
        log.debug("💿 Album/Jahr zu %s - %s: %s", artist, title, result)
        with _lock:
            if len(_cache) >= MAX_CACHE:
                _cache.clear()
            _cache[key] = result
    finally:
        with _lock:
            _busy = False
