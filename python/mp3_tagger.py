# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
mp3_tagger.py — Fehlende Tags in Pausen-MP3s nachtragen (Option, Vorgabe aus).

Füllt ausschließlich leere Felder (Interpret, Titel, Album, Jahr). Vorhandene
Angaben werden nie geändert, Dateien nie umbenannt.

Anders als die Anzeige (song_info.complete_tags()) wartet das Schreiben auf die
Antwort von MusicBrainz: die schnelle iTunes-Angabe liegt gelegentlich daneben,
und was in der Datei steht, wird später nicht mehr nachgeprüft.
"""

import logging
import os
import shutil
import tempfile
import threading
import time

from mutagen import MutagenError
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3, ID3NoHeaderError
from mutagen.mp3 import MP3

import song_info

log = logging.getLogger("mp3tagger")

FIELDS = ("artist", "title", "album", "date")
# Nach dem Stück kurz warten, bis ffmpeg die Datei losgelassen hat: über SMB
# lässt sich eine geöffnete Datei nicht ersetzen.
RELEASE_SECONDS = 5.0
MAX_WAIT_SECONDS = 1800.0
# So lange zeigt die Startseite eine Ergänzung: das Schreiben passiert erst,
# wenn schon das nächste Stück läuft, eine Pause spielt oft mehrere MP3s.
NOTICE_SECONDS = 900.0
_notices: list = []  # (Zeitpunkt, {"file", "tags"}), neueste zuletzt


def can_write(folder: str | None) -> bool:
    """Ob der Ordner beschreibbar eingebunden ist (Vorgabe ist nur lesend)."""
    return bool(folder) and os.path.isdir(folder) and os.access(folder, os.W_OK)


def _read(path: str) -> dict:
    """Die echten Tags, ohne den Dateinamen-Ersatz der Anzeige."""
    try:
        tags = EasyID3(path)
    except ID3NoHeaderError:
        return dict.fromkeys(FIELDS)
    return {f: next((v.strip() for v in tags.get(f, []) if v.strip()), None) for f in FIELDS}


def missing_fields(current: dict, answer: dict) -> dict:
    """Welche leeren Felder die Antwort (song_info.final_answer()) füllen darf."""
    album, year = answer.get("album"), answer.get("year")
    old_year = int(current["date"][:4]) if (current["date"] or "")[:4].isdigit() else None
    new = {}
    # Passt das vorhandene Jahr nicht zum gefundenen Album, ist es vermutlich
    # eine andere Ausgabe -- dann lieber nichts eintragen.
    if not current["album"] and album and (
            not current["date"] or (old_year and year and abs(old_year - year) <= 1)):
        new["album"] = album
    if not current["date"] and year and (
            not current["album"] or (album and song_info.same_name(album, current["album"]))):
        new["date"] = str(year)
    # Beide zusammen oder gar nicht: steht im Titel-Tag "Interpret - Titel",
    # stünde der Interpret sonst doppelt da.
    if not current["artist"] and not current["title"] and answer.get("artist"):
        new["artist"], new["title"] = answer["artist"], answer["title"]
    return new


def _audio_bytes(path: str) -> bytes:
    """Der Ton ohne ID3-Kopf (vorn) und ID3v1-Block (hinten)."""
    with open(path, "rb") as f:
        data = f.read()
    start = 0
    if data[:3] == b"ID3":
        size = 0
        for byte in data[6:10]:
            size = size << 7 | byte & 0x7F
        start = 10 + size + (10 if data[5] & 0x10 else 0)
    end = len(data) - 128 if data[-128:-125] == b"TAG" else len(data)
    return data[start:end]


def write_missing(path: str, answer: dict) -> dict:
    """Trägt fehlende Felder ein und gibt sie zurück ({} = nichts zu tun).

    Geschrieben wird eine Kopie im selben Ordner, die das Original erst nach
    einem Vergleich der Tondaten ersetzt: ein Abbruch mittendrin (Netzlaufwerk
    weg, Container gestoppt) lässt die Musikdatei so immer heil."""
    if not path.lower().endswith(".mp3"):
        return {}
    new = missing_fields(_read(path), answer)
    if not new:
        return {}
    before = os.stat(path)
    try:
        version = ID3(path).version
    except ID3NoHeaderError:
        version = None
    fd, tmp = tempfile.mkstemp(prefix=".radiosabbelnich-", suffix=".tmp", dir=os.path.dirname(path))
    os.close(fd)
    try:
        shutil.copyfile(path, tmp)
        audio = MP3(tmp, ID3=EasyID3)
        if audio.tags is None:
            audio.add_tags()
        for field, value in new.items():
            audio.tags[field] = value
        # v2.4 bleibt v2.4, alles andere wird v2.3 -- das lesen auch alte Geräte.
        audio.save(v2_version=4 if version and version[:2] == (2, 4) else 3)
        written = _read(tmp)
        if any(written[f] != v for f, v in new.items()) or _audio_bytes(tmp) != _audio_bytes(path):
            raise OSError("Kontrolle nach dem Schreiben fehlgeschlagen")
        now = os.stat(path)
        if (now.st_mtime_ns, now.st_size) != (before.st_mtime_ns, before.st_size):
            raise OSError("Datei wurde inzwischen geändert")
        os.chmod(tmp, before.st_mode & 0o7777)
        if (os.stat(tmp).st_uid, os.stat(tmp).st_gid) != (before.st_uid, before.st_gid):
            os.chown(tmp, before.st_uid, before.st_gid)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return new


def recent_notices() -> list:
    """Letzte Ergänzungen für die Startseite, neueste zuerst, höchstens drei."""
    now = time.time()
    return [notice for at, notice in reversed(_notices[:]) if now - at < NOTICE_SECONDS]


def start(path: str, tags: dict, is_playing) -> None:
    """Sucht während der Wiedergabe und schreibt danach. `is_playing()` sagt, ob
    genau diese Datei noch läuft; danach gehört die Suche dem nächsten Song."""
    if not path.lower().endswith(".mp3") or not song_info.wants_lookup(tags):
        return
    if not can_write(os.path.dirname(path)):
        log.warning("🏷 Tags nachtragen: %s ist nur lesend eingebunden "
                    "(NEWS_MP3_MODE=rw in .env fehlt).", os.path.dirname(path))
        return
    threading.Thread(target=_run, args=(path, tags, is_playing), daemon=True,
                     name="mp3-tagger").start()


def _run(path: str, tags: dict, is_playing) -> None:
    try:
        answer, give_up = None, time.time() + MAX_WAIT_SECONDS
        while is_playing() and time.time() < give_up:
            answer = answer or song_info.final_answer(tags)
            time.sleep(1)
        if not answer:
            log.debug("🏷 Keine gesicherte Angabe zu %s, nichts eingetragen.", path)
            return
        time.sleep(RELEASE_SECONDS)
        new = write_missing(path, answer)
        if new:
            log.info("🏷 Tags ergänzt in '%s': %s", os.path.basename(path),
                     ", ".join(f"{k}={v}" for k, v in new.items()))
            _notices[:] = _notices[-2:] + [
                (time.time(), {"file": os.path.basename(path), "tags": [new[f] for f in FIELDS if f in new]})]
    except (MutagenError, OSError, ValueError) as e:
        log.warning("🏷 Tags in '%s' nicht ergänzt, Datei unverändert: %s", os.path.basename(path), e)
