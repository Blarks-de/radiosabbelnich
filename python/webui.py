#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
webui.py — Eingebettetes Webinterface für RadioSabbelNich.

Läuft als ThreadingHTTPServer in einem Hintergrund-Thread des
Hauptprozesses (radiosabbelnich.py). Zeigt den aktuell laufenden Sender und
verbundene Hörer (IP/User-Agent/Verbindungsdauer, abgefragt über Icecasts
Admin-API) und erlaubt manuelles Umschalten über eine Sender-Liste aus
stations.json.

Kommunikation mit dem Hauptloop läuft über SwitcherState: geteilter,
lock-geschützter In-Memory-Zustand statt Datei-Polling oder IPC — läuft
im selben Prozess, also reicht das.
"""

import base64
import json
import logging
import os
import re
import shutil
import sqlite3
import ssl
import subprocess
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import csv_import
import fingerprint
import folder_browse
import i18n
import mp3_tagger
import music_query
import music_scan
import listener_watch
import folder_scan
import music_folders
import news_folders
import read_api
import remote_api
import rotation
import night_scan
import now_playing as station_titles
import resource_monitor
import settings_store
import song_info
import song_fingerprint
import stats
from stats_page import STATS_PAGE_HTML
import ai_review
from ai_review_page import AI_REVIEW_PAGE_HTML
from trailer_page import TRAILER_PAGE_HTML
import station_import
import stations_store
import vosk_catalog
import vosk_download
import stt_filter
import trailer
import update_check
import usage_report
import zap_recorder

log = logging.getLogger("webui")

# Synthetische Sender-ID für die Nachrichten-Pause (siehe news_break.py) —
# existiert absichtlich NICHT in stations.json, damit Rotation/Watchdog/
# Prebuffering sie nie zu Gesicht bekommen. Nur SwitcherState.current_station()
# kennt sie, um dem Web-Interface während der Pause etwas Sinnvolles zu zeigen.
NEWS_BREAK_STATION_ID = "__news_break__"

# Feste Docker-Mount-Grenzen für die Breadcrumb-Ordner-Browser-Komponente
# (siehe folder_browse.py) -- EIN gemeinsamer Baustein, zwei unabhängig
# gespeicherte Ziele (news_break.mp3_folders bzw. music_library.paths,
# siehe settings_store.py). Absichtlich hier als Konstante statt aus
# settings.json abgeleitet: der Mount-Pfad selbst ist über Docker fix
# (docker-compose.yml), nur der jeweils AUSGEWÄHLTE Unterordner darunter
# ist konfigurierbar.
_BROWSE_ROOTS = {
    "news_break": news_folders.ROOT,
    "music_library": music_folders.ROOT,
}

# Deckel pro Stufe (Sprache/Musik) im STT-Kalibrierungs-Wizard (siehe
# SwitcherState.add_calibration_sample()) -- gegen unbegrenztes Wachstum,
# falls eine Session vergessen im Hintergrund weiterläuft. Bei
# sample_interval_seconds=8s (Default) entspricht das ~13 Minuten
# Sampling pro Stufe, reichlich für eine Kalibrierung.
MAX_CALIBRATION_SAMPLES = 100

# Container-interner Pfad des beschreibbaren Sammel-Mounts für per WebUI
# heruntergeladene Vosk-Modelle (siehe docker-compose.yml VOSK_MODELS_FOLDER,
# vosk_download.py) -- fix wie _BROWSE_ROOTS oben, der Mount-Pfad selbst
# ist über Docker fest verdrahtet, nur sein Inhalt ändert sich zur Laufzeit.
VOSK_MODELS_DIR = "/app/vosk-models"

# Platzhalter-Konfidenzschwelle für frisch heruntergeladene Sprachen --
# NICHT empirisch kalibriert (kann es zum Download-Zeitpunkt gar nicht
# sein, siehe README/ARCHITECTURE.md-Kalibrierungs-Wizard). Bewusst
# konservativ (eher zu hoch als zu niedrig): eine zu hohe Schwelle
# verpasst anfangs echte Moderation (kein Fehlverhalten, nur weniger
# Bullshitometer-Treffer), eine zu niedrige würde Musik fälschlich als
# Sprache werten und ungewollt umschalten. Der einzelne de-Erfahrungswert
# (0.75) ist nicht automatisch auf jede Sprache übertragbar (andere
# Modellgröße/-qualität), deshalb hier bewusst kein "geerbter" Default.
DEFAULT_DOWNLOADED_CONFIDENCE_THRESHOLD = 0.6

# Einmalig beim Modul-Import gelesen (statt bei jedem Request von der
# Platte) — kleines statisches Asset, ändert sich nicht zur Laufzeit.
_BANNER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "radiosabbelnich.webp")
try:
    with open(_BANNER_PATH, "rb") as _f:
        _BANNER_BYTES = _f.read()
except OSError as _e:
    _BANNER_BYTES = None
    log.warning("⚠ Banner-Bild %s nicht lesbar (%s) — Seite läuft ohne.", _BANNER_PATH, _e)

# Versionsstring aus VERSION (Repo-Root, siehe CLAUDE.md "Versionspflege")
# -- rein informativ, unter dem Banner-Bild angezeigt. Gleiches
# Lade-Muster wie oben: einmalig beim Modul-Import, kein Datei-Zugriff
# pro Request.
_VERSION_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION")
try:
    with open(_VERSION_PATH, "r", encoding="utf-8") as _f:
        _VERSION_STRING = _f.read().strip()
except OSError as _e:
    _VERSION_STRING = ""
    log.warning("⚠ VERSION-Datei %s nicht lesbar (%s) — Seite zeigt keine Versionsnummer.",
                _VERSION_PATH, _e)

def version_number() -> str:
    """"1.18.0" aus "v1.18.0 build ..." (für den User-Agent)."""
    return (_VERSION_STRING.split() or ["v0"])[0].lstrip("v")


# Vendorte QR-Code-Bibliothek (siehe qrcode.js) statt CDN-Einbindung: das
# Web-Interface läuft laut CLAUDE.md nur im eigenen VPN, ein Client dort
# hat nicht zwangsläufig Internetzugriff für ein <script src="cdn...">.
_QRCODE_JS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qrcode.js")
try:
    with open(_QRCODE_JS_PATH, "rb") as _f:
        _QRCODE_JS_BYTES = _f.read()
except OSError as _e:
    _QRCODE_JS_BYTES = None
    log.warning("⚠ %s nicht lesbar (%s) — QR-Code-Button bleibt ohne Wirkung.", _QRCODE_JS_PATH, _e)

# PWA-Assets (Manifest, Service Worker, Icons) -- statische Dateien wie
# oben, gleiches Lade-Muster. Fehlen sie, bleibt die Seite ein normales
# Webinterface: kein "Zum Home-Bildschirm hinzufügen" auf Android, aber
# keine Fehlfunktion.
def _load_static(filename, binary=True):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    try:
        with open(path, "rb" if binary else "r", **({} if binary else {"encoding": "utf-8"})) as f:
            return f.read()
    except OSError as e:
        log.warning("⚠ PWA-Asset %s nicht lesbar (%s) — Installierbarkeit eingeschränkt.", path, e)
        return None


# Flaggen liegen lokal: im Container unter flags/, im Repo unter web/flags/.
_HERE = os.path.dirname(os.path.abspath(__file__))
_FLAG_DIR = next((d for d in (os.path.join(_HERE, "flags"), os.path.join(_HERE, "..", "web", "flags"))
                  if os.path.isdir(d)), None)
_FLAG_PATH_RE = re.compile(r"/flags/([a-z]{2}(?:-[a-z]{2,3})?|arab)\.svg")
_LOGO_PATH_RE = re.compile(r"/logos/([0-9a-f]{40}\.png)")


_MANIFEST_JSON_BYTES = _load_static("manifest.json")
_SERVICE_WORKER_JS_BYTES = _load_static("sw.js")
# "maskable" hat mehr Rand: Android schneidet App-Icons rund zu.
_APP_ICON_BYTES = {f"/{name}": _load_static(name)
                   for name in ("icon-192.png", "icon-512.png", "icon-maskable-512.png")}
# Browser-Tab-Icon -- eine per Center-Crop quadratisch zugeschnittene
# Miniatur von radiosabbelnich.webp (768x768, dann intern von den Browsern auf
# 16/32/48px skaliert), NICHT dieselbe Grafik wie icon-192/512.png (anderer
# Ausschnitt, ohne die Verbotsschilder am Rand).
_FAVICON_ICO_BYTES = _load_static("favicon.ico")
# Symbole der QR-Knöpfe (VLC-Stream, Handy-Fernsteuerung) und die Neon-Bilder
# für Senderwechsel und Radio/Player-Umschalter.
_ICON_WEBP_BYTES = {
    f"/icon-{name}.webp": _load_static(f"icon-{name}.webp")
    for name in ("vlc", "remote", "last", "next", "radio", "player")
}


class SwitcherState:
    """Thread-sicherer geteilter Zustand zwischen Hauptloop und Webserver.

    Hält den Live-Rotationszustand (welcher Sender läuft gerade, anstehende
    manuelle Switch-/Reload-Requests) als In-Memory-Cache. stations.json
    (über stations_store) bleibt die eigentliche Quelle der Wahrheit für
    Senderdaten — reload() liest sie neu ein, z.B. nachdem die Config-Seite
    etwas geändert hat."""

    def __init__(self):
        self._lock = threading.Lock()
        self._stream_delay = 0.0       # so viele Sekunden hinkt der Ton dem gelesenen Titel nach
        self._file_track = (None, 0.0)  # (Dauer, Startzeit) der laufenden Pausen-/Musikdatei
        self._stream_song = (None, False, None, None)  # (station_id, liest selbst, Song, Rohtext)
        # Versionszähler + Condition fürs Long-Polling (siehe wait_for_change()):
        # bumped bei allem, was die Web-UI zeitnah sehen soll (Senderwechsel,
        # News-Break-Start/Ende, Filter-Toggle) -- NICHT bei speech_probability/
        # stt_status, die ändern sich zu oft (jedes Analysefenster) und würden
        # den Long-Poll wieder auf Poll-Tempo runterziehen, ohne echten Nutzen
        # fürs "hinkt hinterher"-Problem (Bullshitometer bleibt Sache des
        # normalen Intervall-Pollings).
        self._version = 0
        self._version_cond = threading.Condition(self._lock)
        self._all_stations = []
        self._active_stations = []
        self._current_id = None
        self._manual_request = None
        self._buffered = []
        self._dead_ids = set()
        self._buffer_click = None
        self._switch_error = None
        self._reload_requested = False
        self._skip_requested = False
        self.last_skip = (0.0, None)  # (Zeitpunkt, Rückstand des Players in s oder None)
        self._news_break_skip_requested = False
        self._last_fingerprint_clip = None  # {"clip_id", "label", "previous_station_id"}
        self._filter_enabled = True
        self._filter_toggle_requested = False
        self._prebuffer_seconds = settings_store.DEFAULTS["prebuffer_seconds"]
        self._prebuffer_count = settings_store.DEFAULTS["prebuffer_count"]
        self._stream_url = settings_store.DEFAULTS["stream_url"]
        self._tls_enabled = settings_store.DEFAULTS["tls_enabled"]
        self._language = settings_store.DEFAULTS["language"]
        self._news_break_cfg = dict(settings_store.DEFAULTS["news_break"])
        self._news_break_active = False
        self._news_break_file = None
        self._news_break_tags = None  # {"title","artist","album","year"}, siehe set_news_break()
        # Radio/Musiksammlung-Modus (siehe radiosabbelnich.py main(),
        # Modus-Fork ganz oben) -- request/pop wie beim manuellen
        # Senderwechsel, weil player-kritisch (nur der Hauptloop darf
        # `source` anfassen, siehe CLAUDE.md). _mode ist der zuletzt vom
        # Hauptloop BESTÄTIGTE Zustand (set_mode(), nach dem echten
        # Übergang), _mode_change_requested der noch unbearbeitete Wunsch.
        self._mode = settings_store.DEFAULTS["current_mode"]
        self._mode_change_requested = None
        self._music_active = False
        self._music_file = None
        self._music_index = -1
        self._music_total = 0
        self._music_label = None  # "Artist – Titel" bei Query-Wiedergabe (Phase 2), sonst None
        self._music_tags = None  # {"title","artist","album","year"}, siehe set_music_status()
        self._music_play_requested = False
        self._music_play_tracks = None  # None=Ordner-Modus, sonst bereits aufgelöste Query-Trackliste
        self._music_stop_requested = False
        self._music_skip_requested = None  # +1/-1 oder None
        # Angehalten heißt: der Hauptloop sendet Stille (siehe request_playback()).
        self._playback_request = None  # "stop"/"play"
        self._stopped = False
        self._probe = None  # Sender, der gerade probegehört wird
        self._probe_request = None  # Sender-dict, False = beenden
        self._real_station = None
        self._request_waiters = []  # [(Request-Plätze, Event)], siehe loop_tick()
        self._stt_filter_cfg = dict(settings_store.DEFAULTS["stt_filter"])
        self._song_recognition_cfg = dict(settings_store.DEFAULTS["song_recognition"])
        self._artist_protection_cfg = dict(settings_store.DEFAULTS["artist_protection"])
        self._title_log_cfg = dict(settings_store.DEFAULTS["title_log"])
        self.events = None  # events.EventLog, vom Hauptloop gesetzt
        self.output = None  # IcecastOutput/LocalOutput, nur für den Status der Lese-API
        self.title_log = None  # logbook.TitleLog, vom Hauptloop gesetzt
        self._statistics_cfg = dict(settings_store.DEFAULTS["statistics"])
        self._gap_check_cfg = dict(settings_store.DEFAULTS["gap_check"])
        self._station_info_cfg = dict(settings_store.DEFAULTS["station_info"])
        self.station_info = None  # station_info.StationInfo, vom Hauptloop gesetzt
        self.trailer_watch = None  # trailer.TrailerWatch, vom Hauptloop gesetzt
        self.music_folders = None  # music_folders.MusicFolders, vom Hauptloop gesetzt
        self.news_folders = None  # news_folders.NewsFolders, ebenso
        self._christmas_cfg = dict(settings_store.DEFAULTS["christmas"])
        self.christmas_marks = None  # christmas.Marks, vom Hauptloop gesetzt
        self.christmas_markable = False  # läuft gerade ein benennbarer Titel?
        self._christmas_requested = False
        self._stt_status = {"engine": None, "available": False, "error": None}
        self._stt_language_status = {}  # lang -> Fehlertext|None, siehe set_stt_language_status()
        self._calibration = None  # {"language", "stage", "speech_samples", "music_samples"} oder None
        self._calibration_last_ts = None  # Dedup-Timestamp, siehe add_calibration_sample()
        self._speech_probability = 0.0
        self._audio_levels = []  # siehe set_audio_levels()
        self._stt_probability = None  # siehe set_stt_probability()
        self._stt_language = None  # siehe set_stt_language()
        self._fp_activity = None  # {"status", "label", "ts"} oder None, siehe set_fingerprint_activity()
        # Anders als _fp_activity (blinkt nur FP_ACTIVITY_TTL Sekunden auf)
        # bleiben diese beiden stehen, bis der Prozess neu startet -- Wand-
        # uhrzeit (time.time(), nicht monotonic), fürs "zuletzt gelernt/
        # erkannt: hh:mm:ss Uhr" in der Live-Anzeige (siehe
        # set_fingerprint_activity()). None, solange das jeweilige Ereignis
        # seit Prozessstart noch nie vorkam.
        self._fp_last_learned_ts = None
        self._fp_last_match_ts = None
        self.rotation = rotation.Rotation()
        self.history = rotation.History()
        self.reload()

    def reload(self):
        all_stations = stations_store.load_all()
        active = sorted(
            (s for s in all_stations if s.get("enabled", True)),
            key=lambda s: s["name"].lower(),
        )
        settings = settings_store.load()
        with self._lock:
            self._all_stations = all_stations
            self._active_stations = active
            if self._current_id is None and active:
                self._current_id = active[0]["id"]
            if self.rotation.update(active, self._current_id):
                weighted = [f"{s['name']} ({s['weight']})" for s in active if rotation.weight_of(s)]
                if weighted:
                    log.info("⚖ Sender-Gewichtung aktiv: %s", ", ".join(weighted))
            self._prebuffer_seconds = settings["prebuffer_seconds"]
            self._prebuffer_count = settings["prebuffer_count"]
            self._stream_url = settings["stream_url"]
            self._tls_enabled = settings["tls_enabled"]
            self._language = settings["language"]
            self._news_break_cfg = settings["news_break"]
            self._stt_filter_cfg = settings["stt_filter"]
            self._song_recognition_cfg = settings["song_recognition"]
            self._artist_protection_cfg = settings["artist_protection"]
            self._title_log_cfg = settings["title_log"]
            self._statistics_cfg = settings["statistics"]
            self._gap_check_cfg = settings["gap_check"]
            self._station_info_cfg = settings["station_info"]
            self._christmas_cfg = settings["christmas"]
            # Nur der Startwert -- danach ist der Hauptloop über set_mode()
            # (NACH dem echten Übergang) die alleinige Quelle für _mode zur
            # Laufzeit. reload() läuft ohnehin nur im radio-Zweig
            # (pop_reload_request()), ein Überschreiben hier wäre während
            # einer laufenden Musik-Session sowieso nie erreichbar.
            self._mode = settings["current_mode"]

    @property
    def prebuffer_seconds(self) -> float:
        with self._lock:
            return self._prebuffer_seconds

    @property
    def prebuffer_count(self) -> int:
        with self._lock:
            return self._prebuffer_count

    @property
    def stream_url(self) -> str:
        with self._lock:
            return self._stream_url

    @property
    def tls_enabled(self) -> bool:
        """Nur zum Auslesen BEIM START (siehe radiosabbelnich.py/main()) --
        anders als die anderen Settings hier wirkt eine Änderung nicht
        sofort, weil der ThreadingHTTPServer sein Socket nicht im
        laufenden Betrieb neu in TLS einwickeln kann. Ein späteres
        reload() aktualisiert diesen Wert zwar (z.B. nach einer Änderung
        über /config), das hat aber erst nach einem Neustart des
        Containers eine sichtbare Wirkung."""
        with self._lock:
            return self._tls_enabled

    @property
    def language(self) -> str:
        """Anders als tls_enabled wirkt eine Änderung sofort: do_GET liest
        diesen Wert bei jedem Seitenaufruf frisch und wählt damit nur eine
        von zwei beim Modul-Import bereits fertig gerenderten HTML-Varianten
        aus (siehe _PAGE_HTML_BYTES), kein Server-Neustart nötig."""
        with self._lock:
            return self._language

    @property
    def news_break_cfg(self) -> dict:
        with self._lock:
            return dict(self._news_break_cfg)

    @property
    def stt_filter_cfg(self) -> dict:
        with self._lock:
            return dict(self._stt_filter_cfg)

    @property
    def song_recognition_cfg(self) -> dict:
        with self._lock:
            return dict(self._song_recognition_cfg)

    @property
    def title_log_cfg(self) -> dict:
        with self._lock:
            return dict(self._title_log_cfg)

    @property
    def statistics_cfg(self) -> dict:
        with self._lock:
            return dict(self._statistics_cfg)

    @property
    def gap_check_cfg(self) -> dict:
        with self._lock:
            return dict(self._gap_check_cfg)

    @property
    def christmas_cfg(self) -> dict:
        with self._lock:
            return dict(self._christmas_cfg)

    def request_christmas_mark(self):
        """"Weihnachten!"-Knopf: der Hauptloop merkt den Titel und zappt weg."""
        with self._lock:
            self._christmas_requested = True

    def pop_christmas_mark_request(self) -> bool:
        with self._lock:
            flag, self._christmas_requested = self._christmas_requested, False
            return flag

    @property
    def station_info_cfg(self) -> dict:
        with self._lock:
            return dict(self._station_info_cfg)

    @property
    def artist_protection_cfg(self) -> dict:
        with self._lock:
            return dict(self._artist_protection_cfg)

    @property
    def active_stations(self) -> list:
        """Nur aktivierte Sender, alphabetisch — die Rotationsreihenfolge."""
        with self._lock:
            return list(self._active_stations)

    @property
    def all_stations(self) -> list:
        """Alle Sender (aktiv + deaktiviert), für die Config-Seite."""
        with self._lock:
            return list(self._all_stations)

    @property
    def current_id(self):
        with self._lock:
            return self._current_id

    def set_stream_song(self, station_id, reads_titles, song, radio_text, delay=0.0):
        """Vom Hauptloop pro Fenster: ob die gerade gehörte Quelle Titel selbst
        mitliest, dazu geprüfter Song und roher StreamTitle. `delay`: Länge der
        Playout-Deque, zählt nicht als Änderung."""
        with self._lock:
            self._stream_delay = delay
            value = (station_id, reads_titles, song, radio_text)
            if value != self._stream_song:
                self._stream_song = value
                self._version += 1
                self._version_cond.notify_all()

    def stream_title(self, station_id):
        """(liest selbst, Rohtext, noch nicht abgelaufener Song). Solange der
        Hauptloop den Sender noch nicht gemeldet hat: (True, None, None) --
        also warten statt eine eigene Abfrage zu starten."""
        with self._lock:
            sid, reads_titles, song, radio_text = self._stream_song
        if sid != station_id:
            return True, None, None
        return reads_titles, radio_text, song if song and song.is_running(time.time()) else None

    def track_position(self, song=None, duration=None) -> dict | None:
        """{"duration", "position"} in Sekunden für die Media Session, None ohne
        Dauer. Mit `song` der Radiosong, sonst die laufende Datei. Geschätzt: bei
        einem Sender zählt der Moment, in dem der Titel auftauchte. position None
        = Beginn unbekannt."""
        with self._lock:
            delay = self._stream_delay
            file_duration, started = self._file_track
        if song is None:
            return {"duration": file_duration, "position": time.time() - started} if file_duration else None
        if not duration and song.duration_known:
            duration = song.ends_at - song.starts_at - station_titles.END_TOLERANCE_SECONDS
        if not duration:
            return None
        return {"duration": duration,
                "position": time.time() - song.starts_at - delay if song.starts_at else None}

    def set_current(self, station_id):
        with self._lock:
            self._current_id = station_id
            self._version += 1
            self._version_cond.notify_all()

    def note_listened(self, station_id):
        """Vom Hauptloop: dieser Sender läuft wirklich (nicht bloß angetestet)."""
        if self.history.note(station_id):
            with self._lock:
                self._version += 1
                self._version_cond.notify_all()

    def neighbor_ids(self):
        """(zurück, weiter) für die beiden Knöpfe; None ohne aktive Sender."""
        ids = [s["id"] for s in self.active_stations]
        if not ids:
            return None, None
        current = self.current_id
        previous = self.history.previous(current, set(ids))
        if previous is None:  # frisch gestartet: alphabetischer Vorgänger
            previous = ids[((ids.index(current) if current in ids else 0) - 1) % len(ids)]
        return previous, self.rotation.candidates(current)[0]

    def current_station(self):
        """Aktuell laufender Sender als dict, oder None.

        Während einer Nachrichten-Pause (siehe set_news_break()) liefert
        das eine virtuelle Station statt in stations.json nachzuschlagen
        (dort existiert kein solcher Eintrag) — sonst würde das
        Web-Interface fälschlich "Kein Sender aktiv" zeigen, obwohl aktiv
        eine MP3 läuft."""
        with self._lock:
            if self._probe:
                return self._probe
            if self._news_break_active:
                return {"id": NEWS_BREAK_STATION_ID, "name": "📰 Nachrichten-Pause"}
            cid = self._current_id
            for s in self._active_stations:
                if s["id"] == cid:
                    return s
            for s in self._all_stations:
                if s["id"] == cid:
                    return s
            return None

    def set_news_break(self, active: bool, file_name: str = None, tags: dict = None,
                       duration: float = None):
        """Vom Hauptloop aufgerufen, sobald eine Nachrichten-Pause beginnt
        oder endet (siehe news_break.py). `file_name` (Pfad der gerade
        laufenden MP3 relativ zu /app/news_mp3, seit der Unterordner-
        Rekursion kein reiner Basename mehr) füttert das "Jetzt läuft"-
        Feld im Web-Interface — dieselbe Anzeige, die sonst ICY-Metadaten
        zeigt. `tags` (seit 2026-08-15, siehe audio_tags.read_display_tags())
        füttert die Zwei-Zeilen-Tag-Anzeige (Titel & Interpret / Album &
        Jahr) in _build_status()."""
        with self._lock:
            self._news_break_active = active
            self._news_break_file = file_name
            self._news_break_tags = tags
            self._file_track = (duration, time.time())
            if active:
                self._current_id = NEWS_BREAK_STATION_ID
            self._version += 1
            self._version_cond.notify_all()

    @property
    def news_break_active(self) -> bool:
        with self._lock:
            return self._news_break_active

    @property
    def news_break_file(self):
        with self._lock:
            return self._news_break_file

    @property
    def news_break_tags(self):
        with self._lock:
            return self._news_break_tags

    def set_buffered(self, rows: list, dead_ids: set):
        """Vom Hauptloop: Zeilen für "Parallel gepuffert" und die gerade
        gesperrten Sender."""
        with self._lock:
            self._dead_ids = dead_ids
            if rows != self._buffered:
                self._buffered = rows
                self._version += 1
                self._version_cond.notify_all()

    def buffered(self) -> list:
        with self._lock:
            return list(self._buffered)

    def is_dead(self, station_id) -> bool:
        with self._lock:
            return station_id in self._dead_ids

    def mark_buffer_click(self, station_id):
        """Kam der letzte Wechselwunsch aus dem Puffer-Kasten? Sonst None."""
        with self._lock:
            self._buffer_click = station_id

    def pop_buffer_click(self):
        with self._lock:
            clicked, self._buffer_click = self._buffer_click, None
            return clicked

    def set_switch_error(self, station: dict):
        with self._lock:
            self._switch_error = {"id": station["id"], "name": station["name"], "ts": time.time()}
            self._version += 1
            self._version_cond.notify_all()

    def switch_error(self):
        with self._lock:
            error = self._switch_error
        return error if error and time.time() - error["ts"] < SWITCH_ERROR_TTL else None

    def request_switch(self, station_id):
        with self._lock:
            self._manual_request = station_id

    def pop_manual_request(self):
        """Liefert den anstehenden manuellen Switch-Request (oder None) und
        leert ihn dabei — wird vom Hauptloop einmal pro Fenster abgefragt."""
        with self._lock:
            req = self._manual_request
            self._manual_request = None
            return req

    def request_switch_relative(self, direction: int):
        """Weiter (+1) oder zurück (-1), für WebUI und Fernsteuer-API. Gibt die
        Ziel-ID zurück, None ohne aktive Sender."""
        active = self.active_stations
        if not active:
            return None
        previous, following = self.neighbor_ids()
        if direction < 0:
            self.history.back(self.current_id, {s["id"] for s in active})
        target = following if direction > 0 else previous
        self.request_switch(target)
        return target

    # ---- Anhalten/Fortsetzen und Warten auf den Hauptloop ----

    def request_playback(self, action: str):
        """action: "stop" (Stille senden) oder "play" (fortsetzen)."""
        with self._lock:
            self._playback_request = action

    def pop_playback_request(self):
        with self._lock:
            req, self._playback_request = self._playback_request, None
            return req

    def stop_requested(self) -> bool:
        with self._lock:
            return self._playback_request == "stop"

    def resume_wanted(self) -> bool:
        """Im angehaltenen Zustand: hat jemand etwas gewählt, das Ton bedeutet?"""
        with self._lock:
            return bool(self._manual_request or self._skip_requested
                        or self._mode_change_requested or self._music_play_requested
                        or self._music_skip_requested)

    def set_stopped(self, stopped: bool):
        with self._lock:
            self._stopped = stopped
            if stopped:
                self._audio_levels = []
                self._speech_probability = 0.0
            self._version += 1
            self._version_cond.notify_all()

    @property
    def stopped(self) -> bool:
        with self._lock:
            return self._stopped

    def request_probe(self, station):
        """Probehören: Sender-dict (auch deaktiviert) oder False zum Beenden."""
        with self._lock:
            self._probe_request = station

    def pop_probe_request(self):
        with self._lock:
            req, self._probe_request = self._probe_request, None
            return req

    def set_probe(self, station):
        with self._lock:
            self._probe = station
            self._stopped = False
            self._audio_levels = []
            self._speech_probability = 0.0
            self.christmas_markable = False
            self._version += 1
            self._version_cond.notify_all()

    @property
    def probe_id(self):
        """Ein noch nicht abgeholter Wunsch zählt schon, sonst spränge der Knopf
        zwischen Klick und Umschalten kurz zurück."""
        with self._lock:
            probe = self._probe if self._probe_request is None else self._probe_request
            return probe["id"] if probe else None

    def real_station(self):
        """Der Sender hinter current_station(), auch in der Nachrichten-Pause."""
        with self._lock:
            return self._real_station

    def set_real_station(self, station):
        with self._lock:
            self._real_station = station

    def loop_tick(self):
        """Vom Hauptloop am Anfang jedes Durchlaufs. Ist ein Request-Platz hier
        leer, wurde er in einem früheren Durchlauf abgeholt, und der ist samt
        Umschaltung fertig. Am leeren Platz allein sähe man das nicht."""
        with self._lock:
            waiting = []
            for slots, event in self._request_waiters:
                if any(getattr(self, slot) for slot in slots):
                    waiting.append((slots, event))
                else:
                    event.set()
            self._request_waiters = waiting

    def wait_for_requests(self, slots: tuple, timeout: float) -> bool:
        """Wartet, bis der Hauptloop die schon gesetzten Requests erledigt hat."""
        event = threading.Event()
        entry = (slots, event)
        with self._lock:
            self._request_waiters.append(entry)
        if event.wait(timeout):
            return True
        with self._lock:
            if entry in self._request_waiters:
                self._request_waiters.remove(entry)
        return event.is_set()

    def request_reload(self):
        """Von der Config-Seite nach jeder Änderung aufgerufen — der
        Hauptloop liest stations.json beim nächsten Durchlauf neu ein."""
        with self._lock:
            self._reload_requested = True

    def pop_reload_request(self) -> bool:
        with self._lock:
            flag = self._reload_requested
            self._reload_requested = False
            return flag

    def request_skip(self, player_delay=None):
        """"ZAPPEN!"-Knopf: Nutzer hat selbst erkannt, dass gerade
        geredet wird, auch wenn VAD/Heuristik (noch) nicht angeschlagen
        haben — sofort weg vom aktuellen Sender, wie ein Auto-Switch.
        `player_delay` braucht nur zap_recorder.py."""
        with self._lock:
            self.last_skip = (time.time(), player_delay)
            self._skip_requested = True

    def pop_skip_request(self) -> bool:
        with self._lock:
            flag = self._skip_requested
            self._skip_requested = False
            return flag

    def request_news_break_skip(self):
        """Eigener Skip-Knopf NUR für eine laufende Nachrichten-Pause
        (Nutzer-Wunsch, siehe SESSION.md): ANDERS als request_skip() oben
        (das "ZAPPEN!", beendet die Pause komplett) wählt dieser nur eine
        ANDERE MP3 aus demselben Ordner, die Pause selbst läuft weiter."""
        with self._lock:
            self._news_break_skip_requested = True

    def pop_news_break_skip_request(self) -> bool:
        with self._lock:
            flag = self._news_break_skip_requested
            self._news_break_skip_requested = False
            return flag

    def set_last_fingerprint_clip(self, clip_id: int, label: str, previous_station_id: str):
        """Vom Hauptloop nach jedem Fingerprint-Treffer aufgerufen, damit
        der "Zapping-Fehler"-Knopf weiß, welchen Clip er ggf. aus der DB
        werfen soll — und zu welchem Sender er zurückschalten soll
        (der, der lief, BEVOR der Treffer den Switch ausgelöst hat)."""
        with self._lock:
            self._last_fingerprint_clip = {
                "clip_id": clip_id, "label": label, "previous_station_id": previous_station_id,
            }

    def pop_last_fingerprint_clip(self):
        """Liefert den zuletzt per Fingerprint erkannten Clip (oder None)
        und leert ihn dabei — ein zweiter Klick auf "Zapping-Fehler" ohne
        neuen Treffer dazwischen soll ins Leere laufen, nicht denselben
        (schon gelöschten) Clip nochmal anfassen."""
        with self._lock:
            clip = self._last_fingerprint_clip
            self._last_fingerprint_clip = None
            return clip

    def set_stt_status(self, engine: str, available: bool, error: str = None):
        """Vom Hauptloop nach jedem (Neu-)Laden der STT-Filter-Engine
        aufgerufen (siehe stt_filter.SttFilter.status()), damit die
        Config-Seite den tatsächlichen Zustand zeigen kann ("✅ Vosk
        aktiv" bzw. "⚠ Deaktiviert: <Fehlermeldung>") statt stillschweigend
        nichts zu tun, falls das Modell nicht ladbar war."""
        with self._lock:
            self._stt_status = {"engine": engine, "available": available, "error": error}

    @property
    def stt_status(self) -> dict:
        with self._lock:
            return dict(self._stt_status)

    def set_stt_language_status(self, status: dict):
        """Ladezustand jeder bisher für Vosk versuchten Sprache (siehe
        stt_filter.SttFilter.language_status()) -- für die Sprachen-Tabelle
        auf der Config-Seite (✅/⚠ pro Zeile), analog zu set_stt_status()
        für den Gesamtzustand der Engine."""
        with self._lock:
            self._stt_language_status = dict(status)

    @property
    def stt_language_status(self) -> dict:
        with self._lock:
            return dict(self._stt_language_status)

    # ---- STT-Kalibrierungs-Wizard (Teil 1b, siehe SESSION.md 2026-08-06) ----
    #
    # Bewusst KEIN request/pop wie bei source/current/Streak-Buchhaltung
    # (siehe CLAUDE.md): eine Kalibrierungs-Session berührt keinen der
    # Player-kritischen Zustände, für die dieses Muster da ist -- sie ist
    # ein eigenständiger, isolierter Datentopf, den der Webserver-Thread
    # direkt (lock-geschützt) schreiben und der Hauptloop direkt lesen UND
    # ergänzen darf, ohne dass beide Seiten sich in die Quere kommen
    # können. Der Hauptloop überschreibt _calibration nie komplett, nur
    # add_calibration_sample() hängt an; der Webserver setzt/leert es nie
    # während der Hauptloop mitten in add_calibration_sample() steckt (Lock).

    def start_calibration(self, language: str):
        """Startet (oder startet neu) eine Kalibrierungs-Session für
        `language`, Stufe "speech". Der Hauptloop erzwingt ab dem
        nächsten Tick `language` als STT-Zielsprache (statt der
        kategoriebasierten Auflösung) und pausiert währenddessen die
        automatische Switch-Logik komplett (siehe radiosabbelnich.py) --
        sonst könnte ein durch die erzwungene Sprache verfälschtes
        combine_label()-Ergebnis mitten in der Kalibrierung einen
        Wechsel auslösen."""
        with self._lock:
            self._calibration = {"language": language, "stage": "speech",
                                  "speech_samples": [], "music_samples": []}
            self._calibration_last_ts = None

    def set_calibration_stage(self, stage: str):
        """stage: "speech" oder "music". No-Op, falls gerade keine Session
        läuft (z.B. Doppelklick/veraltete Seite)."""
        with self._lock:
            if self._calibration is not None:
                self._calibration["stage"] = stage
                self._calibration_last_ts = None  # neue Stufe -> nächster Verdict zählt frisch

    def stop_calibration(self):
        with self._lock:
            self._calibration = None
            self._calibration_last_ts = None

    @property
    def calibration_language(self):
        """None, solange keine Session läuft -- vom Hauptloop bei JEDEM
        Tick gelesen, um zu entscheiden, ob die Sprachauflösung über die
        Sender-Kategorie überschrieben werden muss (siehe start_calibration())."""
        with self._lock:
            return self._calibration["language"] if self._calibration else None

    def add_calibration_sample(self, confidence: float, text: str, ts: float):
        """Vom Hauptloop nach jedem STT-Sample aufgerufen (auch wenn
        gerade keine Kalibrierung läuft -- No-Op dann, siehe unten).
        `ts` dedupliziert: last_verdict() liefert über mehrere Haupt-
        loop-Ticks denselben (noch nicht durch ein neues Sample ersetzten)
        Befund zurück, ohne die Dedup-Prüfung würde derselbe Sample-Wert
        mehrfach gezählt. Auf MAX_CALIBRATION_SAMPLES pro Stufe gedeckelt
        -- gegen unbegrenztes Wachstum, falls eine Session vergessen im
        Hintergrund weiterläuft.

        Samples OHNE erkannten Text werden verworfen (live an einer echten
        Kalibrierung entdeckt, siehe SESSION.md 2026-08-06): leerer Text
        bedeutet "STT hat gar kein Wort-Hypothese gebildet" (Pause/Jingle/
        Werbeblock beim Sprache-Test, reine Instrumentalpassage beim
        Musik-Test) -- NICHT "mit niedriger Konfidenz als Sprache erkannt".
        Beides ungefiltert in dieselbe Statistik zu werfen zog speech_min
        in echten Tests künstlich auf 0 herunter (jede Pause zählte als
        "schlechtester Sprache-Sample") und machte suggest_confidence_
        threshold()s Vorschlag unbrauchbar. _VoskEngine.transcribe()/
        _WhisperEngine.transcribe() liefern beide confidence=0.0 GENAU
        dann, wenn auch text leer ist (siehe stt_filter.py) -- der
        Text-Check hier ist daher gleichbedeutend, aber semantisch
        richtiger als ein Vergleich auf confidence==0.0."""
        with self._lock:
            if self._calibration is None or ts == self._calibration_last_ts:
                return
            self._calibration_last_ts = ts
            if not text.strip():
                return
            key = "speech_samples" if self._calibration["stage"] == "speech" else "music_samples"
            samples = self._calibration[key]
            if len(samples) < MAX_CALIBRATION_SAMPLES:
                samples.append({"confidence": confidence, "text": text})

    def calibration_snapshot(self):
        with self._lock:
            return dict(self._calibration) if self._calibration else None

    def set_speech_probability(self, value: float):
        """Vom Hauptloop nach jeder Klassifikation eines Analysefensters
        aufgerufen (VAD-Wahrscheinlichkeit, oder bei Heuristik-Fallback
        die Voting-Quote als grobe Näherung) -- Rohwert VOR der STT-
        Verknüpfung, fürs "Bullshitometer" im Web-Interface. Bleibt
        unverändert, solange die Nachrichten-Pause läuft oder der
        Sabbelfilter aus ist (der Hauptloop ruft classify() dann gar nicht
        auf) -- das Frontend erkennt diesen Zustand an `news_break_active`/
        `filter_enabled` und blendet den Wert entsprechend aus, statt ihn
        auf 0 zu erzwingen."""
        with self._lock:
            self._speech_probability = value

    @property
    def speech_probability(self) -> float:
        with self._lock:
            return self._speech_probability

    def set_audio_levels(self, levels: list):
        """Vom Hauptloop einmal pro Analysefenster aufgerufen (Radio- UND
        Musik-Zweig, siehe radiosabbelnich.py/sub_window_dbfs()) -- mehrere
        dBFS-Pegelwerte statt nur einem, damit das VU-Meter im Web-Interface
        pro Sekunde durch sie animieren kann statt nur 1x/Sekunde zu
        springen. Bumpt bewusst NICHT `_version`, exakt aus demselben Grund
        wie set_speech_probability(): ändert sich jedes Fenster, würde den
        Long-Poll auf Poll-Tempo runterziehen, ohne echten Nutzen -- bleibt
        Sache des normalen Intervall-Pollings."""
        with self._lock:
            self._audio_levels = levels

    @property
    def audio_levels(self) -> list:
        with self._lock:
            return self._audio_levels

    def set_stt_probability(self, value):
        """Vom Hauptloop in derselben classify()-Closure wie
        set_speech_probability() aufgerufen — rohe STT-Konfidenz (0..1)
        oder None (siehe stt_filter.live_confidence(): Filter aus oder
        kein frischer Befund) fürs STT-Live-Anzeige im Web-Interface.
        Gleiches Einfrier-Verhalten wie beim Bullshitometer: bleibt
        unverändert, solange classify() nicht aufgerufen wird (News-Break/
        Sabbelfilter aus), das Frontend blendet über news_break_active/
        filter_enabled aus."""
        with self._lock:
            self._stt_probability = value

    @property
    def stt_probability(self):
        with self._lock:
            return self._stt_probability

    def set_stt_language(self, value):
        """Sprachcode des aktuell frischen STT-Befunds (siehe
        stt_filter.live_language()) oder None -- fürs Sprachkürzel neben
        dem STT-Balken auf der Player-Seite (nur mit Teil 1 aussagekräftig,
        vorher immer der eine konfigurierte Sprachcode)."""
        with self._lock:
            self._stt_language = value

    @property
    def stt_language(self):
        with self._lock:
            return self._stt_language

    def set_fingerprint_activity(self, status: str, label: str = None):
        """status: "match" (bekannter Clip wiedererkannt) oder "learned"
        (neuer Clip gelernt, kein Treffer) — fürs Fingerprint-Live-Icon
        auf der Player-Seite. Bewusst GETRENNT von
        set_last_fingerprint_clip()/pop_last_fingerprint_clip(): die sind
        für den "Zapping-Fehler"-Button reserviert und werden beim Klick
        konsumiert (pop) — ein zweiter Konsument (die Live-Anzeige, die
        bei jedem Poll denselben Wert lesen will) würde sich mit dem
        Button den Wert sonst gegenseitig wegschnappen.

        Aktualisiert nebenbei _fp_last_learned_ts/_fp_last_match_ts (siehe
        __init__) -- die bleiben, anders als _fp_activity, über die
        FP_ACTIVITY_TTL hinaus stehen, damit "zuletzt gelernt/erkannt"
        auch dann noch etwas anzeigt, wenn das letzte Ereignis schon
        länger her ist (Nutzer-Feedback: "Fingerprint zeigt nur Idle und
        gelernt, ich hab erkannt noch nie gesehen" -- ohne die Historie
        war nicht nachvollziehbar, ob "erkannt" je ausgelöst hatte oder
        gar nicht erst funktioniert)."""
        with self._lock:
            self._fp_activity = {"status": status, "label": label, "ts": time.monotonic()}
            if status == "learned":
                self._fp_last_learned_ts = time.time()
            elif status == "match":
                self._fp_last_match_ts = time.time()

    @property
    def fingerprint_activity_raw(self):
        """Roh (ungefiltert nach Alter) — _build_status() wendet die
        FP_ACTIVITY_TTL-Frische-Prüfung an, siehe dort. Getrennter Getter
        statt die Prüfung hier einzubauen, damit _build_status() (das den
        aktuellen Zeitpunkt kennt) die Entscheidung trifft, nicht dieser
        reine Datenzugriff."""
        with self._lock:
            return dict(self._fp_activity) if self._fp_activity else None

    @property
    def fp_last_learned_ts(self):
        with self._lock:
            return self._fp_last_learned_ts

    @property
    def fp_last_match_ts(self):
        with self._lock:
            return self._fp_last_match_ts

    @property
    def filter_enabled(self) -> bool:
        """Ob die automatische Sprache-Erkennung (VAD/Heuristik/
        Fingerprint) gerade aktiv ist. Bei False spielt der Hauptloop
        einfach weiter, ohne auf Sprache zu reagieren — manuelles
        Umschalten, "ZAPPEN!" und "Zapping-Fehler" funktionieren
        trotzdem weiter, das sind explizite Nutzer-Aktionen."""
        with self._lock:
            return self._filter_enabled

    def set_filter_enabled(self, enabled: bool):
        with self._lock:
            self._filter_enabled = enabled
            self._version += 1
            self._version_cond.notify_all()

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def wait_for_change(self, known_version: int, timeout: float) -> int:
        """Blockiert (im aufrufenden Thread -- bei ThreadingHTTPServer ist
        das ein eigener Thread pro Request, blockiert also keine anderen
        Requests), bis sich die Version ändert oder `timeout` Sekunden
        vergangen sind, je nachdem was zuerst eintritt. Gibt die aktuelle
        Version zurück, damit der Aufrufer (siehe /api/status/wait) beim
        nächsten Long-Poll wieder ab hier weiterwarten kann.

        Grundlage für den Fast-Path im Frontend: normales Intervall-Polling
        bleibt als Sicherheitsnetz bestehen (Bullshitometer/Hörerzahlen
        ändern sich auch ohne Versionssprung), aber ein echter Senderwechsel
        oder News-Break-Übergang muss so nicht erst auf den nächsten
        Poll-Tick warten."""
        deadline = time.monotonic() + timeout
        with self._lock:
            while self._version == known_version:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._version_cond.wait(remaining)
            return self._version

    def request_filter_toggle(self):
        """"Sabbelfilter deaktivieren/aktivieren"-Knopf. Läuft über
        denselben Request-Pattern wie Reload/Skip statt filter_enabled
        direkt aus dem Webserver-Thread umzudrehen — der Hauptloop muss
        beim tatsächlichen Umschalten auch seine Streak-Buchhaltung
        zurücksetzen (sonst könnte nach Wieder-Aktivieren ein uralter,
        längst irrelevanter Sprache-Streak sofort einen Switch auslösen)."""
        with self._lock:
            self._filter_toggle_requested = True

    def pop_filter_toggle_request(self) -> bool:
        with self._lock:
            flag = self._filter_toggle_requested
            self._filter_toggle_requested = False
            return flag

    # ---- Radio/Musiksammlung-Modus (siehe CLAUDE.md, Modus-Fork in
    # radiosabbelnich.py main()) ----

    def request_mode_change(self, mode: str):
        """Vom Mode-Toggle im Web-Interface aufgerufen. Request/pop statt
        direktem Umschalten, weil der eigentliche Übergang `source`
        stoppt/neu verbindet -- das darf ausschließlich der Hauptloop
        machen (siehe CLAUDE.md, "Ein Prozess, zwei Akteure")."""
        with self._lock:
            self._mode_change_requested = mode

    def pop_mode_change_request(self):
        with self._lock:
            req = self._mode_change_requested
            self._mode_change_requested = None
            return req

    def set_mode(self, mode: str):
        """Vom Hauptloop aufgerufen, NACHDEM der tatsächliche Übergang
        (Sender/Track stoppen, ggf. neu verbinden) abgeschlossen ist --
        erst ab hier zeigt das Web-Interface den neuen Modus an."""
        with self._lock:
            self._mode = mode
            self._version += 1
            self._version_cond.notify_all()

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    @property
    def music_library_paths(self) -> list:
        """Bewusst NICHT über reload()/einen Cache geführt, sondern bei
        jedem Zugriff frisch von der Platte gelesen (wie z.B.
        GET /api/config/stations) -- der Musik-Tick im Hauptloop läuft
        komplett unabhängig vom pop_reload_request()-Zweig (der nur im
        radio-Zweig geprüft wird), ein gecachter Wert würde dort also nie
        aktualisiert, selbst nach einer Änderung über /config."""
        return settings_store.load()["music_library"]["paths"]

    def request_music_play(self, tracks: list = None):
        """tracks: None (Default) => Ordner-Modus, der Hauptloop baut die
        Trackliste selbst aus music_folders.py (Grundgerüst,
        unverändert). Eine bereits aufgelöste Liste => Query-Ergebnis
        (Phase 2, siehe music_query.py) -- die eigentliche SQLite-Abfrage
        läuft VOR diesem Aufruf synchron im Webserver-Thread
        (_handle_music_play()), nie hier/im Hauptloop. Ein Query-Play
        ERSETZT eine laufende Wiedergabe sofort, anders als der normale
        Play-Klick, der nur bei Idle wirkt (siehe radiosabbelnich.py)."""
        with self._lock:
            self._music_play_requested = True
            self._music_play_tracks = tracks

    def pop_music_play_request(self):
        """Gibt (requested: bool, tracks: list|None) zurück -- tracks nur
        bedeutsam, wenn requested True ist (None danach heißt dann
        "Ordner-Modus", nicht "kein Request")."""
        with self._lock:
            flag = self._music_play_requested
            tracks = self._music_play_tracks
            self._music_play_requested = False
            self._music_play_tracks = None
            return (flag, tracks) if flag else (False, None)

    def request_music_stop(self):
        with self._lock:
            self._music_stop_requested = True

    def pop_music_stop_request(self) -> bool:
        with self._lock:
            flag = self._music_stop_requested
            self._music_stop_requested = False
            return flag

    def request_music_skip(self, direction: int):
        """direction: +1 (Nächster) oder -1 (Zurück)."""
        with self._lock:
            self._music_skip_requested = direction

    def pop_music_skip_request(self):
        with self._lock:
            direction = self._music_skip_requested
            self._music_skip_requested = None
            return direction

    def set_music_status(self, active: bool, file_name: str = None,
                          index: int = -1, total: int = 0, label: str = None,
                          tags: dict = None, duration: float = None):
        """Vom Hauptloop nach jedem Track-Start/-Stop aufgerufen -- fürs
        "Jetzt läuft"-Feld und den Play/Stop-Button-Zustand auf der
        Musiksammlung-Seite (und den now_playing-Override in
        _build_status(), analog zum News-Break-Muster). label:
        "Artist – Titel" bei Query-Wiedergabe (Phase 2, aus
        music_query.py) -- None im Ordner-Modus (Grundgerüst), das
        Frontend zeigt dann weiterhin nur den Dateinamen. tags (seit
        2026-08-15, siehe audio_tags.read_display_tags()): füttert die
        Zwei-Zeilen-Tag-Anzeige, unabhängig von label -- wird für BEIDE
        Modi (Ordner UND Query) einheitlich frisch von der Datei gelesen,
        siehe start_music_track() in radiosabbelnich.py."""
        with self._lock:
            self._music_active = active
            self._music_file = file_name
            self._music_index = index
            self._music_total = total
            self._music_label = label
            self._music_tags = tags
            self._file_track = (duration, time.time())
            self._version += 1
            self._version_cond.notify_all()

    @property
    def music_status(self) -> dict:
        with self._lock:
            return {
                "active": self._music_active,
                "file": self._music_file,
                "label": self._music_label,
                "index": self._music_index,
                "total": self._music_total,
                "tags": self._music_tags,
            }


class ImportState:
    """Thread-sicherer Fortschritts-/Ergebnis-Tracker für den Sender-
    Import (station_import.py). Läuft komplett unabhängig von
    SwitcherState/dem Hauptloop — der Import schreibt direkt in
    stations.json über stations_store.bulk_add(), genau wie die übrigen
    Config-Seiten-Aktionen (add/update/delete), und stößt danach wie die
    auch nur ein state.request_reload() an. Ein eigenes Objekt statt in
    SwitcherState, weil das hier rein webui-intern ist (Downloaden/Prüfen
    einer Playlist), der Hauptloop muss davon nichts wissen.

    Der Import selbst läuft in einem Hintergrund-Thread (kann bei einer
    langen Playlist mehrere Minuten dauern) — die Config-Seite pollt
    snapshot() für die Fortschrittsanzeige ("X von Y geprüft")."""

    def __init__(self):
        self._lock = threading.Lock()
        self._running = False
        self._phase = "idle"  # idle | downloading | checking | done | error
        self._checked = 0
        self._total = 0
        self._result = None
        self._error = None

    def start(self) -> bool:
        """Markiert einen Import als laufend. Gibt False zurück, wenn
        schon einer läuft (Aufrufer soll das dann nicht nochmal starten)."""
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._phase = "downloading"
            self._checked = 0
            self._total = 0
            self._result = None
            self._error = None
            return True

    def set_phase(self, phase: str, total: int = None):
        with self._lock:
            self._phase = phase
            if total is not None:
                self._total = total

    def increment_checked(self):
        with self._lock:
            self._checked += 1

    def finish(self, result: dict):
        with self._lock:
            self._running = False
            self._phase = "done"
            self._result = result

    def fail(self, error: str):
        with self._lock:
            self._running = False
            self._phase = "error"
            self._error = error

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "phase": self._phase,
                "checked": self._checked,
                "total": self._total,
                "result": self._result,
                "error": self._error,
            }


class VoskDownloadState:
    """Thread-sicherer Fortschritts-Tracker für den Vosk-Modell-Download
    (vosk_download.py) — Kopie des ImportState-Musters oben (siehe dessen
    Docstring für die Begründung: Hintergrund-Thread + Polling statt
    SSE/WebSocket, weil der ThreadingHTTPServer hier synchron ist und alle
    anderen Langläufer im Projekt bereits so gelöst sind). Zusätzlich zu
    Phase/Fehler wird der Byte-Fortschritt gehalten (`downloaded`/`total`),
    für die MB-Anzeige/Prozent-Balken in der WebUI — bei Sender-Import/
    Musik-Scan zählt "total" Einträge, hier Bytes, deshalb eigene Klasse
    statt Wiederverwendung von ImportState. Immer nur EIN Download
    gleichzeitig (wie beim Import) -- vereinfacht Zustand/UI, ein zweiter
    Download während eines laufenden wird abgelehnt (siehe start())."""

    def __init__(self):
        self._lock = threading.Lock()
        self._running = False
        self._phase = "idle"  # idle | downloading | extracting | installing | done | error
        self._catalog_key = None
        self._downloaded = 0
        self._total = 0
        self._result = None
        self._error = None

    def start(self, catalog_key: str) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._phase = "downloading"
            self._catalog_key = catalog_key
            self._downloaded = 0
            self._total = 0
            self._result = None
            self._error = None
            return True

    def set_phase(self, phase: str, total: int = None):
        with self._lock:
            self._phase = phase
            if total is not None:
                self._total = total

    def set_downloaded(self, downloaded: int):
        with self._lock:
            self._downloaded = downloaded

    def finish(self, result: dict):
        with self._lock:
            self._running = False
            self._phase = "done"
            self._result = result

    def fail(self, error: str):
        with self._lock:
            self._running = False
            self._phase = "error"
            self._error = error

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "phase": self._phase,
                "catalog_key": self._catalog_key,
                "downloaded": self._downloaded,
                "total": self._total,
                "result": self._result,
                "error": self._error,
            }


class NightScanState:
    """Fortschritts-Tracker für den nächtlichen Sender-Scan (night_scan.py) —
    Kopie des ImportState-Musters, siehe dort für die Begründung
    (Hintergrund-Thread + Polling). Erfüllt zusätzlich das
    progress-Duck-Typing von night_scan.run_scan()
    (set_phase/set_current/record_result/increment_checked) UND das
    should_stop-Duck-Typing (siehe NightScanScheduler unten) in
    PERSONALUNION -- ein Objekt statt zwei, weil Scan-Fortschritt und
    Stop-Wunsch ohnehin denselben Lock brauchen.

    record_result() persistiert JEDEN einzelnen Sender-Befund SOFORT über
    settings_store.set_night_scan_suggestion() -- die Config-Seite sieht
    neue Vorschläge dadurch schon WÄHREND ein Scan noch läuft, nicht erst
    nach dessen Ende (bei stundenlangen Läufen sonst eine lange Blackbox).
    label="error" wird NICHT als Vorschlag gespeichert (kein Sprachvorschlag
    daraus ableitbar), nur geloggt."""

    def __init__(self):
        self._lock = threading.Lock()
        self._running = False
        self._phase = "idle"  # idle | scanning | done | error
        self._current = None
        self._checked = 0
        self._total = 0
        self._result = None
        self._error = None
        self._stop_requested = False

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._phase = "scanning"
            self._current = None
            self._checked = 0
            self._total = 0
            self._result = None
            self._error = None
            self._stop_requested = False
            return True

    def set_phase(self, phase: str, total: int = None):
        with self._lock:
            self._phase = phase
            if total is not None:
                self._total = total

    def set_current(self, name: str):
        with self._lock:
            self._current = name

    def record_result(self, station_id: str, result: dict):
        if result["label"] not in ("detected", "music", "unreachable"):
            log.warning("⚠ Nacht-Scan: Sender %s übersprungen (%s: %s).",
                        station_id, result["label"], result.get("error"))
            return
        settings_store.set_night_scan_suggestion(
            station_id, result["label"], result.get("language"), result.get("confidence"))

    def increment_checked(self):
        with self._lock:
            self._checked += 1

    def request_stop(self):
        with self._lock:
            self._stop_requested = True

    def should_stop(self) -> bool:
        with self._lock:
            return self._stop_requested

    def finish(self, result: dict):
        with self._lock:
            self._running = False
            self._phase = "done"
            self._result = result

    def fail(self, error: str):
        with self._lock:
            self._running = False
            self._phase = "error"
            self._error = error

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "phase": self._phase,
                "current": self._current,
                "checked": self._checked,
                "total": self._total,
                "result": self._result,
                "error": self._error,
            }


class NightScanScheduler:
    """Hintergrund-Thread nach dem Muster von update_check.UpdateChecker
    (siehe dort): wacht alle _POLL_INTERVAL_SECONDS auf, prüft ob gerade im
    konfigurierten Nacht-Fenster (night_scan.enabled_hours) UND noch kein
    automatischer Lauf HEUTE stattgefunden hat (night_scan.last_run_date) --
    startet dann automatisch einen Scan. Teilt sich `state` (NightScanState)
    mit dem manuellen "🌙 Jetzt scannen"-Knopf (siehe
    _handle_night_scan_start()) -- state.start() lehnt einen zweiten
    gleichzeitigen Lauf ab, ein automatischer und ein manueller Lauf können
    sich dadurch nie überschneiden.

    Scannt nur AKTIVE Sender ohne eigenes language-Feld (wie
    vosk_language_check.py per Default) -- Priorisierung nach
    night_scan.scanned_at (nie gescannt zuerst, dann längste Zeit her,
    siehe DEFAULTS-Kommentar in settings_store.py)."""

    _POLL_INTERVAL_SECONDS = 60

    def __init__(self, state: "NightScanState"):
        self._state = state

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="night-scan-scheduler").start()

    def _run(self):
        while True:
            cfg = settings_store.load()["night_scan"]
            if cfg.get("enabled") and self._due(cfg):
                self._run_scan(cfg, auto=True)
            time.sleep(self._POLL_INTERVAL_SECONDS)

    @staticmethod
    def _in_window(hours) -> bool:
        if not hours:
            return True  # enabled_hours=None -> rund um die Uhr, siehe settings_store.py
        return hours[0] <= time.localtime().tm_hour < hours[1]

    def _due(self, cfg: dict) -> bool:
        if cfg.get("last_run_date") == time.strftime("%Y-%m-%d"):
            return False
        return self._in_window(cfg.get("enabled_hours"))

    def start_now(self) -> bool:
        """Manueller Trigger (Config-Seite) -- ignoriert enabled_hours/
        last_run_date bewusst, siehe _handle_night_scan_start()."""
        cfg = settings_store.load()["night_scan"]
        return self._run_scan(cfg, auto=False)

    def _run_scan(self, cfg: dict, auto: bool) -> bool:
        if not self._state.start():
            return False

        def worker():
            settings_store.record_night_scan_run(
                started_at=time.time(), date=time.strftime("%Y-%m-%d") if auto else None)
            try:
                whisper_engine = night_scan.load_whisper_engine(cfg["whisper_model_size"])
            except Exception as e:
                log.exception("⚠ Nächtlicher Sender-Scan: Whisper-Modell nicht ladbar.")
                self._state.fail(str(e))
                return

            # load_all() statt load_active(): deckt seit 2026-08-29 auch
            # deaktivierte Sender ab (die meisten davon nie bewusst
            # deaktiviert, sondern nur nie geprüft -- Sender-Import legt
            # neue Sender standardmäßig deaktiviert an, siehe
            # station_import.py). Zweistufige Sortierung: aktive Sender
            # IMMER zuerst (`not s["enabled"]` ist False=0 für aktive,
            # True=1 für deaktivierte -- sortiert aufsteigend landen
            # aktive vorn), erst INNERHALB jeder der beiden Gruppen greift
            # die bisherige "nie gescannt zuerst, dann am längsten her"-
            # Logik. Bei 350+ Sendern zieht sich ein kompletter Durchlauf
            # über mehrere Nächte -- kein Problem, siehe scanned_at-
            # Persistenz-Kommentar in settings_store.py DEFAULTS.
            stations = [s for s in stations_store.load_all() if not s.get("language")]
            scanned_at = settings_store.load()["night_scan"]["scanned_at"]
            stations.sort(key=lambda s: (not s.get("enabled", True), scanned_at.get(s["id"], 0)))

            def should_stop():
                if self._state.should_stop():
                    return True
                # Ein automatischer Lauf bricht sauber ab, sobald das
                # Nacht-Fenster vorbei ist (z.B. Fenster 02-05 Uhr, Scan
                # läuft noch um 05:01 Uhr) -- ein manueller Lauf (auto=False)
                # ignoriert das Fenster komplett, der Nutzer hat ihn ja
                # bewusst gestartet.
                if auto:
                    hours = settings_store.load()["night_scan"].get("enabled_hours")
                    return not self._in_window(hours)
                return False

            try:
                result = night_scan.run_scan(stations, whisper_engine, cfg,
                                              progress=self._state, should_stop=should_stop)
                self._state.finish(result)
                log.info("🌙 Nächtlicher Sender-Scan fertig: %d von %d Sendern geprüft%s.",
                         result["scanned"], result["total"],
                         " (vorzeitig gestoppt)" if result["stopped_early"] else "")
            except Exception as e:
                log.exception("⚠ Nächtlicher Sender-Scan fehlgeschlagen.")
                self._state.fail(str(e))
            finally:
                settings_store.record_night_scan_run(finished_at=time.time())

        threading.Thread(target=worker, daemon=True, name="night-scan").start()
        return True


class LibraryScanState:
    """Thread-sicherer Fortschritts-/Ergebnis-Tracker für den Musik-
    Library-Scan (music_scan.py) — Kopie des ImportState-Musters oben,
    gleicher Grund: der Scan kann bei einer großen Sammlung mehrere
    Minuten dauern und läuft deshalb in einem Hintergrund-Thread, ein
    Client pollt snapshot() für den Fortschritt. Phasen: idle (noch nie
    gelaufen) -> walking (Verzeichnisbaum wird eingelesen, total noch
    unbekannt) -> scanning (total bekannt, checked zählt hoch) ->
    done/error."""

    def __init__(self):
        self._lock = threading.Lock()
        self._running = False
        self._phase = "idle"  # idle | walking | scanning | done | error
        self._checked = 0
        self._total = 0
        self._result = None
        self._error = None

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._phase = "walking"
            self._checked = 0
            self._total = 0
            self._result = None
            self._error = None
            return True

    def set_phase(self, phase: str, total: int = None):
        with self._lock:
            self._phase = phase
            if total is not None:
                self._total = total

    def increment_checked(self):
        with self._lock:
            self._checked += 1

    def finish(self, result: dict):
        with self._lock:
            self._running = False
            self._phase = "done"
            self._result = result

    def fail(self, error: str):
        with self._lock:
            self._running = False
            self._phase = "error"
            self._error = error

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "running": self._running,
                "phase": self._phase,
                "checked": self._checked,
                "total": self._total,
                "result": self._result,
                "error": self._error,
            }


def _fetch_listeners(admin_url, user, password, mount, timeout=3):
    """Fragt Icecasts Admin-API nach verbundenen Hörern eines Mountpoints ab.
    Gibt None zurück, wenn nicht konfiguriert oder die Abfrage fehlschlägt
    (Icecast down, falsche Credentials, Netzwerkproblem etc.) — der Aufrufer
    zeigt das dann als "nicht verfügbar" statt einer leeren Liste an."""
    if not (admin_url and user and password and mount):
        return None
    url = f"{admin_url.rstrip('/')}/admin/listclients?mount={mount}"
    req = urllib.request.Request(url)
    creds = base64.b64encode(f"{user}:{password}".encode()).decode()
    req.add_header("Authorization", f"Basic {creds}")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
    except (urllib.error.URLError, OSError):
        return None
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return None
    listeners = []
    for listener in root.iter("listener"):
        listeners.append({
            "ip": listener.findtext("IP") or "?",
            "user_agent": listener.findtext("UserAgent") or "",
            "connected_seconds": int(listener.findtext("Connected") or 0),
        })
    return listeners


# Obergrenze für /api/status/wait (Long-Poll, siehe SwitcherState.wait_for_change()).
# ThreadingHTTPServer startet pro Request einen eigenen Thread -- ein
# hängender Long-Poll blockiert also keine anderen Requests, hält aber
# einen Thread offen, deshalb hier begrenzt statt unbegrenzt zu warten
# (u.a. falls ein Client/Proxy dazwischen die Verbindung sonst nie beendet).
_STATUS_WAIT_TIMEOUT = 25.0

# Wie lange ein Fingerprint-Ereignis (Treffer/gelernt) in der Live-Anzeige
# sichtbar bleibt, bevor sie auf "idle" zurückfällt -- ohne das würde ein
# einmaliger Treffer für immer als "🔴 Treffer" stehen bleiben (anders als
# der Bullshitometer/STT-Balken, die bei jedem Analysefenster neu gesetzt
# werden, ist ein Fingerprint-Ereignis ein einmaliger Zeitpunkt, kein
# Dauerwert).
FP_ACTIVITY_TTL = 5.0
# So lange meldet /api/status einen gescheiterten Klick auf eine Pufferzeile.
SWITCH_ERROR_TTL = 10.0


def _fresh_fingerprint_activity(state: SwitcherState):
    act = state.fingerprint_activity_raw
    if act is None or (time.monotonic() - act["ts"]) > FP_ACTIVITY_TTL:
        return None
    return {"status": act["status"], "label": act["label"]}


def _build_calibration_status(state: SwitcherState) -> dict:
    """Snapshot der laufenden Kalibrierungs-Session (Teil 1b) plus, sobald
    beide Stufen mindestens einen Sample haben, dem berechneten
    Schwellwert-Vorschlag (siehe stt_filter.suggest_confidence_threshold())
    -- serverseitig berechnet statt in JS dupliziert, damit es nur EINE
    Implementierung der Vorschlagsformel gibt."""
    snap = state.calibration_snapshot()
    if snap is None:
        return {"active": False}
    result = {
        "active": True,
        "language": snap["language"],
        "stage": snap["stage"],
        "speech_samples": snap["speech_samples"],
        "music_samples": snap["music_samples"],
        "suggestion": None,
    }
    if snap["speech_samples"] and snap["music_samples"]:
        speech_conf = [s["confidence"] for s in snap["speech_samples"]]
        music_conf = [s["confidence"] for s in snap["music_samples"]]
        threshold, clean = stt_filter.suggest_confidence_threshold(speech_conf, music_conf)
        result["suggestion"] = {"threshold": threshold, "clean_separation": clean}
    return result


def _build_song_recognition_stats(state: SwitcherState) -> dict:
    """Snapshot für die Config-Seite ("🎵 Song-Erkennung – Statistik",
    Nutzer-Wunsch, siehe SESSION.md) -- {"enabled": False}, solange die
    Song-Erkennung komplett aus ist (kein song_recognizer registriert,
    siehe radiosabbelnich.py main(), `args.no_song_recognition`), sonst
    song_fingerprint.build_recognition_stats() gegen dieselbe DB-Datei,
    die der laufende SongRecognizer ohnehin schon offen hält
    (`song_recognizer.db.db_path`) -- kein zusätzliches Durchreichen des
    Pfads über host_paths/args nötig."""
    song_recognizer = getattr(state, "song_recognizer", None)
    if song_recognizer is None:
        return {"enabled": False}
    threshold = state.song_recognition_cfg.get("similarity_threshold", 0.65)
    stats = song_fingerprint.build_recognition_stats(song_recognizer.db.db_path, threshold)
    return {"enabled": True, **stats}


def _music_library_host_path(container_path: str, host_root: str) -> str:
    """Übersetzt den (evtl. verschachtelten) Container-Pfad des aktuell
    gewählten Musiksammlung-Unterordners in den entsprechenden Host-Pfad,
    rein zur Anzeige auf `/musik` -- reines String-Mapping anhand des
    festen Mount-Präfixes (`_BROWSE_ROOTS["music_library"]`), kein
    Dateisystemzugriff. `/app/music_library/...` ist zwar technisch
    korrekt, aber für den Nutzer bedeutungslos (siehe SESSION.md-Eintrag
    2026-08-13) -- der echte Host-Root kommt aus MUSIC_LIBRARY_FOLDER
    (.env), durchgereicht über host_paths (siehe make_handler()-Docstring)."""
    if not host_root or not container_path:
        return None
    container_root = _BROWSE_ROOTS["music_library"]
    if container_path == container_root:
        rel = ""
    elif container_path.startswith(container_root + "/"):
        rel = container_path[len(container_root) + 1:]
    else:
        # Sollte nicht vorkommen (music_library.paths wird nur über die
        # Breadcrumb-Auswahl unterhalb dieses Roots gesetzt) -- lieber
        # unverändert anzeigen als eine falsche Übersetzung vortäuschen.
        return container_path
    return host_root.rstrip("/") + ("/" + rel if rel else "")


def _build_status(state: SwitcherState, icecast_cfg: dict, host_paths: dict = None) -> dict:
    current = state.current_station()
    active = state.active_stations
    listeners = _fetch_listeners(
        icecast_cfg.get("admin_url"), icecast_cfg.get("user"),
        icecast_cfg.get("password"), icecast_cfg.get("mount"),
    )
    music = state.music_status
    music_paths = state.music_library_paths
    radio_text = None  # reine Anzeige -- nie für Schutzliste/Logbuch/Lernen
    radio_box = False
    release_info = None  # Album/Jahr zum Song, kommt ggf. erst beim nächsten Abruf
    song = None
    track_position = None  # Dauer und Stelle für die Media Session
    stopped = state.stopped
    if stopped:
        now_playing = now_playing_tags = None  # der letzte Titel läuft nicht mehr
    elif state.news_break_active:
        # now_playing (Dateiname-Fallback) tritt seit der Tag-Anzeige
        # (2026-08-15) hinter now_playing_tags zurück -- kein Grund mehr,
        # hier ICY-Metadaten vom pausierten Sender abzufragen ODER den
        # reinen Dateinamen separat anzuzeigen, wenn now_playing_tags
        # (mit Dateiname-Fallback in title, siehe audio_tags.py) dieselbe
        # Information bereits abdeckt.
        now_playing = None
        now_playing_tags = song_info.complete_tags(state.news_break_tags)
        track_position = state.track_position()
    elif state.mode == "music" and music["active"]:
        # Gleiches Muster wie News-Break direkt oben, nur für den
        # persistenten Musiksammlung-Modus statt eines einzelnen
        # pausierten Radiosenders.
        now_playing = None
        now_playing_tags = music["tags"]
        track_position = state.track_position()
    else:
        radio_box = state.mode != "music"
        if current:
            reads_titles, radio_text, song = state.stream_title(current["id"])
            if not reads_titles:
                radio_text, song = station_titles.current_icy(current)
        if not radio_box:
            radio_text = song = None
        now_playing = song.text if song else None
        if song and song.artist:
            release_info = song_info.get(song.artist, song.title, order_uncertain=song.source == "icy")
        if song:
            track_position = state.track_position(song, (release_info or {}).get("duration"))
        # Song-Erkennung Phase 2 (song_fingerprint.py, AcoustID-Cloud-Lookup):
        # dritter Fall, in dem now_playing_tags gesetzt wird (Kommentar oben
        # bezog sich nur auf News-Break/Musiksammlung, bevor es diesen Fall
        # gab). Im Radio-Modus zeigt die Box davon nur Statusmeldungen und Knöpfe,
        # keine Titel (siehe applyStatus()).
        # Debug-Zwischenzustände (Nutzer-Wunsch, siehe SESSION.md): solange
        # das Feature aus ist, bleibt es bei None wie bisher (kein
        # Anzeige-Rauschen für alle, die Song-Erkennung nie eingeschaltet
        # haben). Ist es AN, aber noch kein Song erkannt, zeigt "pending"/
        # "paused_no_listeners" (siehe applyStatus() unten) einen sichtbaren
        # Platzhalter statt stillschweigend leer zu bleiben -- sonst nicht
        # unterscheidbar, ob das Feature überhaupt läuft.
        song_recognizer = getattr(state, "song_recognizer", None)
        song_recognition_enabled = state.song_recognition_cfg.get("enabled", False)
        if not (song_recognizer and song_recognition_enabled):
            now_playing_tags = None
        else:
            # Pausiert-Status geht VOR einem evtl. erkannten Song: der
            # Hauptloop aktualisiert _current_song nur bei echten Analyse-
            # Läufen, die bei geschlossenem Hörer-Gate gar nicht mehr
            # stattfinden -- ohne diese Reihenfolge würde ein einmal
            # erkannter Titel beliebig lange stehen bleiben, obwohl gerade
            # niemand mehr zuhört und die Erkennung längst pausiert ist
            # (live beim Rollout beobachtet, siehe SESSION.md).
            gate = getattr(state, "song_listener_gate", None)
            paused = bool(gate) and not gate.has_listeners()
            if paused:
                now_playing_tags = {"title": None, "artist": None, "album": None, "year": None,
                                     "pending": True, "paused_no_listeners": True}
            else:
                recognized = song_recognizer.get_current_song()
                # "song_id"/"is_german" (seit dem "Deutsch!"-Button, siehe
                # README.md) gehen in BEIDEN Zweigen mit raus, nicht nur bei
                # bekanntem Titel: der Button muss schon bedienbar sein,
                # bevor AcoustID (falls überhaupt aktiv) den Song identifiziert
                # hat -- recognized selbst ist bereits ab einer bekannten
                # song_id gesetzt (siehe SongRecognizer._set_current_song()).
                if recognized and recognized.get("title"):
                    now_playing_tags = {"title": recognized["title"], "artist": recognized["artist"],
                                         "album": recognized.get("album"), "year": recognized.get("year"),
                                         "duration_seconds": recognized.get("duration_seconds"),
                                         "song_id": recognized.get("song_id"),
                                         "is_german": recognized.get("is_german"),
                                         "source": recognized.get("source")}
                else:
                    now_playing_tags = {"title": None, "artist": None, "album": None, "year": None,
                                         "pending": True, "paused_no_listeners": False,
                                         "song_id": recognized.get("song_id") if recognized else None,
                                         "is_german": recognized.get("is_german") if recognized else None,
                                         "source": recognized.get("source") if recognized else None}
                    # Statt des neutralen "🔍 noch nicht erkannt"-Platzhalters
                    # zeigt die Player-Seite hier den konkreten AcoustID-Grund
                    # an, falls Cloud-Lookup aktiv ist, aber gerade nicht
                    # funktioniert (Rate-Limit/Netzwerk/AcoustID-Fehler) --
                    # sonst sähe das für den Betreiber ununterscheidbar von
                    # "läuft, hat den Song nur noch nicht gefunden" aus
                    # (Nutzer-Wunsch, siehe SESSION.md). "not_configured" wird
                    # hier bewusst NICHT angezeigt, siehe
                    # get_acoustid_status()-Docstring.
                    acoustid_status = song_fingerprint.get_acoustid_status()
                    if acoustid_status and acoustid_status["state"] in ("rate_limited", "network_error", "acoustid_error"):
                        now_playing_tags["acoustid_problem"] = acoustid_status["state"]
                        now_playing_tags["acoustid_error_code"] = acoustid_status.get("error_code")
    station_list = [{"id": s["id"], "name": s["name"], "weight": rotation.weight_of(s)} for s in active]
    prev_id, next_id = state.neighbor_ids()
    if state.station_info and state.station_info_cfg["enabled"]:
        try:
            infos = state.station_info.snapshot(active)
            for entry in station_list:
                entry["info"] = infos[entry["id"]]
        except Exception:  # Zusatzanzeige: der Status muss immer kommen
            log.warning("🏷 Sender-Infos nicht lesbar.", exc_info=True)
    return {
        "current_id": current["id"] if current else None,
        "prev_id": prev_id,
        "next_id": next_id,
        "current_name": current["name"] if current else None,
        "stopped": stopped,
        "probe_id": state.probe_id,
        "now_playing_song": {"artist": song.artist, "title": song.title or song.text} if song else None,
        "now_playing": now_playing,  # erkannter Song, im Radio-Modus nur vom Sender
        "now_playing_tags": now_playing_tags,
        "track_position": track_position,
        "christmas_markable": state.christmas_markable,
        "radio_box": radio_box,
        "radio_text": radio_text,
        "release_info": release_info,
        "tags_added": mp3_tagger.recent_notices(),
        "stations": station_list,
        "listeners": listeners,
        "stream_port": icecast_cfg.get("public_port"),
        "stream_ssl_port": icecast_cfg.get("public_ssl_port"),
        "stream_mount": icecast_cfg.get("mount"),
        "stream_url": state.stream_url,
        "filter_enabled": state.filter_enabled,
        "statistics_enabled": state.statistics_cfg["enabled"],
        "news_break_active": state.news_break_active,
        "news_break_unusable": bool(state.news_break_cfg.get("enabled") and state.news_folders
                                    and state.news_folders.status()["unusable"]),
        "stt_status": state.stt_status,
        "speech_probability": state.speech_probability,
        "audio_levels_dbfs": state.audio_levels,
        "stt_probability": state.stt_probability,
        "stt_language": state.stt_language,
        "fingerprint_activity": _fresh_fingerprint_activity(state),
        "fingerprint_last_learned_ts": state.fp_last_learned_ts,
        "fingerprint_last_match_ts": state.fp_last_match_ts,
        "mode": state.mode,
        "music": music,
        "music_library_paths": [
            _music_library_host_path(path, (host_paths or {}).get("music_library_folder")) or path
            for path in music_paths],
        "buffered": [] if state.mode == "music" else state.buffered(),
        "switch_error": state.switch_error(),
        "version": state.version,
    }


_USAGE = usage_report.Reporter(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "usage", "state.json"),
    version_number())

_USAGE_DIALOG = """
<dialog id="usage-prompt" aria-labelledby="usage-question" style="box-sizing:border-box;width:min(92vw,30rem);max-height:88vh;overflow:auto;padding:1.2rem;border:1px solid #536474;color:#f5f7fb;background:#15202e;border-radius:16px;text-align:start;line-height:1.45">
  <p data-i18n="usage_intro" style="margin:0 0 .8rem"></p>
  <strong id="usage-question" data-i18n="usage_question" style="font-size:1.1rem"></strong>
  <div data-i18n="usage_quote" style="color:#81e7c1;margin-top:.4rem"></div>
  <p data-i18n="usage_detail" style="color:#c6d6e5;font-size:.92rem;overflow-wrap:anywhere"></p>
  <label style="display:flex;align-items:start;gap:.45rem;margin-bottom:1rem;font-size:.92rem">
    <input id="usage-geo" type="checkbox" autocomplete="off"><span data-i18n="usage_geo"></span>
  </label>
  <div style="display:flex;gap:.5rem;flex-wrap:wrap">
    <button type="button" value="no" autofocus data-i18n="usage_no" style="flex:1 1 6rem;background:#33475d;color:white;border:0;border-radius:9px;padding:.7rem;font:inherit;cursor:pointer"></button>
    <button type="button" value="once" data-i18n="usage_once" style="flex:1 1 6rem;background:#81e7c1;color:#102220;border:0;border-radius:9px;padding:.7rem;font:inherit;cursor:pointer"></button>
    <button type="button" value="yes" data-i18n="usage_yes" style="flex:1 1 6rem;background:#81e7c1;color:#102220;border:0;border-radius:9px;padding:.7rem;font:inherit;cursor:pointer"></button>
  </div>
  <div id="usage-message" role="status"></div>
</dialog>"""

_USAGE_JS = """
(() => {
  const box = document.getElementById('usage-setting');
  const dialog = document.getElementById('usage-prompt');
  const message = document.getElementById('usage-message');
  const geo = document.getElementById('usage-geo');
  async function preference(action) {
    const response = await fetch('/api/usage', {method:'POST',
      headers:{'Content-Type':'application/json'}, body:JSON.stringify({action, geo:geo.checked && !geo.disabled})});
    if (!response.ok) throw new Error('HTTP ' + response.status);
    return response.json();
  }
  function failed(e) { message.textContent = t('common_error', {msg:e.message}); }
  if (box) {
    const mode = document.getElementById('usage-mode');
    const save = document.getElementById('usage-save');
    const done = document.getElementById('usage-done');
    let attempted = false;
    function refresh() {
      done.hidden = !(attempted && mode.value === 'single');
      geo.disabled = mode.value === 'off' || !done.hidden;
      message.textContent = '';
    }
    function render(data) {
      mode.value = data.enabled ? 'on' : data.once ? 'single' : 'off';
      geo.checked = data.geo;
      attempted = data.attempted;
      mode.disabled = save.disabled = false;
      refresh();
    }
    preference('status').then(render).catch(failed);
    mode.onchange = geo.onchange = refresh;
    save.onclick = async () => {
      mode.disabled = save.disabled = true;
      const result = preference(mode.value);
      geo.disabled = true;
      try {
        render(await result);
        message.textContent = t('cfg_saved');
      } catch(e) { mode.disabled = save.disabled = false; refresh(); failed(e); }
    };
  } else if (dialog && window.self === window.top && typeof dialog.showModal === 'function') {
    geo.checked = false;
    async function ask() {
      if (document.visibilityState !== 'visible') return;
      document.removeEventListener('visibilitychange', ask);
      try {
        if ((await preference('claim')).show) dialog.showModal();
      } catch(e) { console.warn(e); }
    }
    const buttons = dialog.querySelectorAll('button');
    for (const button of buttons) button.onclick = async () => {
      buttons.forEach(b => b.disabled = true);
      try { await preference(button.value); dialog.close(); }
      catch(e) { failed(e); buttons.forEach(b => b.disabled = false); }
    };
    dialog.addEventListener('cancel', () => preference('no').catch(console.warn));
    window.addEventListener('pagehide', () => dialog.close());
    document.addEventListener('visibilitychange', ask);
    ask();
  }
})();
"""


_UPDATE_BANNER_HTML = """<div id="update-banner" style="display:none; background:#2a5a8a; color:#fff; padding:.5rem 1rem; margin:.5rem auto; max-width:32rem; border-radius:6px; font-size:.85rem; text-align:center;">
  <span id="update-banner-text" role="status"></span>
  <a id="update-banner-link" href="#" target="_blank" rel="noopener" style="color:#cfe0f5; text-decoration:underline; margin-inline-start:.4rem;" data-i18n="update_banner_changelog_link">Was ist neu?</a>
  <button type="button" id="update-banner-btn" hidden style="display:block; margin:.5rem auto 0; padding:.45rem 1rem; border:0; border-radius:6px; background:#fff; color:#1d4468; font:inherit; font-weight:600; cursor:pointer;" data-i18n="update_btn">Jetzt aktualisieren</button>
</div>"""

# Auf allen drei Seiten gleich. Raw-String: Backslashes gehören dem Browser.
_UPDATE_JS = r"""
// Update-Hinweis und -Knopf. Ohne laufendes Update reicht ein Abruf je
// Seitenaufruf, die Prüfung selbst macht der Server alle 24 h.
const updateUi = {watching: false, timer: null};
function renderUpdate(d) {
  const text = document.getElementById('update-banner-text');
  const btn = document.getElementById('update-banner-btn');
  const active = d.state === 'requested' || d.state === 'running';
  const version = (d.last_known_remote_version || '').split(' ')[0];  // ohne "build …"
  let msg = '';
  if (active) {
    updateUi.watching = true;
    msg = t({build: 'update_step_build', restart: 'update_step_restart',
             rollback: 'update_step_restart'}[d.step] || 'update_step_fetch');
  } else if (updateUi.watching && d.state === 'ok') {
    updateUi.watching = false;
    msg = t('update_done', {version: d.to});
    setTimeout(() => location.reload(), 3000);
  } else if (d.state === 'rolled_back') {
    msg = t('update_rolled_back');
  } else if (d.state === 'failed') {
    msg = t('update_failed', {reason: t({network: 'update_reason_network', local: 'update_reason_local',
      build: 'update_reason_build'}[d.reason] || 'update_reason_other')});
  } else if (updateUi.watching) {
    msg = t('update_helper_silent');  // Anforderung verfallen, niemand hat sie abgeholt
  } else if (d.update_available) {
    msg = t(d.helper ? 'update_available' : 'update_banner_text', {version});
  }
  if (!active) updateUi.watching = false;
  text.textContent = msg;
  document.getElementById('update-banner-link').href = d.changelog_url;
  btn.hidden = active || !d.update_available || !d.can_install;
  btn.style.display = btn.hidden ? 'none' : 'block';
  const hint = document.getElementById('update-install-hint');  // nur Config-Seite
  if (hint) hint.hidden = d.helper;
  btn.dataset.version = version;
  document.getElementById('update-banner').style.display = msg ? 'block' : 'none';
  clearTimeout(updateUi.timer);
  if (active) updateUi.timer = setTimeout(pollUpdate, 2000);
}
async function pollUpdate() {
  try {
    const res = await fetch('/api/update_check');
    if (!res.ok) throw new Error(res.status);
    renderUpdate(await res.json());
  } catch (e) {
    // Beim Neustart ist die Seite kurz weg: weiter fragen, Text stehen lassen.
    if (updateUi.watching) updateUi.timer = setTimeout(pollUpdate, 2000);
  }
}
document.getElementById('update-banner-btn').addEventListener('click', async (ev) => {
  const btn = ev.currentTarget;
  if (!confirm(t('update_confirm', {version: btn.dataset.version}))) return;
  btn.disabled = true;
  try {
    await fetch('/api/update/start', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
    updateUi.watching = true;
  } catch (e) { /* der Abruf unten zeigt den Stand */ }
  btn.disabled = false;
  pollUpdate();
});
pollUpdate();
"""

# Startseite und /musik. Raw-String: Backslashes gehören dem Browser.
_MEDIA_SESSION_JS = r"""
// Titel und Medientasten für das Betriebssystem ("Aktuelle Wiedergabe" auf
// macOS, Sperrbildschirm, Kopfhörer). Ohne Media Session API passiert nichts.
const mediaSession = 'mediaSession' in navigator && window.MediaMetadata ? navigator.mediaSession : null;
const MEDIA_ICON = new URL('/icon-512.png?v=2', location.href).href;
let mediaMetaKey = '';
// meta = null räumt die Anzeige. Der Status kommt jede Sekunde, neu gesetzt
// wird nur bei einer Änderung.
function setMediaMetadata(meta) {
  if (!mediaSession) return;
  const key = JSON.stringify(meta);
  if (key === mediaMetaKey) return;
  mediaMetaKey = key;
  mediaSession.metadata = meta && new MediaMetadata({
    title: meta.title, artist: meta.artist, album: meta.album, artwork: [{src: meta.artwork}]});
}
// Geladen, aber noch nicht gespielt: so weit hinkt der Ton dem Stream nach.
// null, wenn hier kein Ton läuft.
function mediaDelay(el) {
  const loaded = el.buffered;
  if (el.paused || el.readyState < 3 || !loaded.length) return null;
  const delay = loaded.end(loaded.length - 1) - el.currentTime;
  return Number.isFinite(delay) ? Math.round(delay * 10) / 10 : null;
}
// Dauer und geschätzte Stelle im Song. Ohne Dauer suchen Programme wie Vorssaint
// keinen Liedtext. Das System zählt selbst weiter, neu gesetzt wird nur bei einem
// anderen Song oder ab 2 s Abweichung.
let mediaClock = null;
function setMediaPosition(el, track) {
  if (!mediaSession || !mediaSession.setPositionState) return;
  if (!track || el.paused) {
    if (mediaClock) mediaSession.setPositionState();
    mediaClock = null;
    return;
  }
  const key = mediaMetaKey.split('"artwork"')[0] + track.duration;
  const same = mediaClock && mediaClock.key === key;
  if (same && track.position === null) return;
  const heard = (track.position || 0) - (track.position === null ? 0 : mediaDelay(el) || 0);
  const position = Math.min(Math.max(heard, 0), track.duration);
  const start = Date.now() / 1000 - position;
  if (same && (heard >= track.duration || Math.abs(start - mediaClock.start) < 2)) return;
  try {
    mediaSession.setPositionState({duration: track.duration, position});
    mediaClock = {key, start};
  } catch (e) { /* ungültige Werte: dann eben ohne */ }
}
function setMediaActions(handlers) {
  if (!mediaSession) return;
  for (const [action, handler] of Object.entries(handlers)) {
    try { mediaSession.setActionHandler(action, handler); } catch (e) { /* Aktion hier unbekannt */ }
  }
}
"""


_PAGE_HTML = """<!doctype html>
<html lang="%%LANG%%" dir="%%DIR%%">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RadioSabbelNich</title>
<link rel="icon" href="/favicon.ico">
<link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#1abc9c">
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png?v=2">
<link rel="apple-touch-icon" href="/icon-192.png?v=2">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta name="apple-mobile-web-app-title" content="RadioSabbelNich">
<style>
  :root { color-scheme: light dark; }
  body {
    font-family: system-ui, -apple-system, sans-serif;
    max-width: 640px; margin: 2rem auto; padding: 0 1rem;
  }
  h1 { font-size: 1.4rem; margin-bottom: 1rem; }
  h2 { font-size: 1.05rem; margin-top: 2rem; }
  #now-playing-box {
    border-radius: .5rem; background: #eee; overflow: hidden; padding-bottom: .6rem;
  }
  #current {
    font-size: 1.1rem; padding: .75rem 1rem 0 1rem;
  }
  #stopped-row { display: flex; flex-wrap: wrap; align-items: center; gap: .75rem; padding: .5rem 1rem 0; }
  #stopped-row[hidden] { display: none; }
  #stopped-row button {
    min-height: 2.75rem; padding: .4rem .9rem; border-radius: .4rem; border: 1px solid #1abc9c;
    background: none; color: inherit; font: inherit; cursor: pointer;
  }
  #buffered-box {
    margin-top: .7rem; border-radius: .5rem; background: #eee; padding: .5rem 0 .2rem;
  }
  #buffered-box h2 { margin: 0; padding: 0 1rem .2rem; font-size: .85rem; font-weight: 600; opacity: .7; }
  #buffered-list { list-style: none; margin: 0; padding: 0; }
  #buffered-list button {
    display: flex; align-items: center; gap: .35rem; width: 100%; min-height: 2.75rem;
    padding: .3rem 1rem; border: 0; border-top: 1px solid #8883; background: none;
    color: inherit; font: inherit; font-size: .9rem; text-align: start; cursor: pointer;
  }
  #buffered-list button:active { background: #1abc9c33; }
  #buffered-list button:disabled { opacity: .5; cursor: default; }
  .buffered-name { flex: 0 1 auto; max-width: 55%; font-weight: 600; }
  .buffered-title { flex: 1 1 0; color: #555; }
  .buffered-name, .buffered-title { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .project-links {
    display: flex; flex-wrap: wrap; justify-content: center; gap: .3rem 1.2rem;
    margin-top: .5rem; font-size: .8rem;
  }
  #now-playing, #now-playing-song, #now-playing-title, #now-playing-subtitle, #tags-added, #news-break-unusable {
    font-size: .9rem; padding: .15rem 1rem 0 1rem; color: #555; min-height: 1.1em;
  }
  #now-playing:empty, #now-playing-song:empty, #now-playing-title:empty, #now-playing-subtitle:empty, #tags-added:empty, #news-break-unusable:empty { display: none; }
  #tags-added { white-space: pre-line; overflow-wrap: anywhere; font-size: .85rem; }
  #address-row { display: flex; gap: .6rem; margin-top: .6rem; }
  #address-row button {
    flex: 1; padding: .65rem; font-size: 1.65rem; border-radius: .5rem;
    border: 1px solid #999; background: none; color: inherit; cursor: pointer;
    display: flex; flex-direction: column; align-items: center; gap: .2rem;
  }
  #address-row button[hidden] { display: none; }
  #address-row button:active { opacity: .7; }
  #address-row img { width: 3.2rem; height: 3.2rem; object-fit: contain; }
  #address-row .icon-label { font-size: .83rem; color: #888; }
  @media (prefers-color-scheme: dark) {
    #now-playing-box, #buffered-box { background: #2a2a2a; }
    .buffered-title { color: #aaa; }
    #now-playing, #now-playing-song, #now-playing-title, #now-playing-subtitle, #tags-added, #news-break-unusable { color: #aaa; }
  }
  .config-frame {
    position: fixed; inset: 0; width: 100%; height: 100%; border: 0; z-index: 1000;
    background: Canvas;
  }
  .modal-overlay {
    position: fixed; inset: 0; background: #0009; display: flex;
    align-items: center; justify-content: center; padding: 1rem; z-index: 10;
  }
  .modal-overlay[hidden] { display: none; }
  .modal-box {
    background: #fff; color: #111; border-radius: .6rem; padding: 1.2rem;
    max-width: 320px; width: 100%; text-align: center; position: relative;
  }
  @media (prefers-color-scheme: dark) {
    .modal-box { background: #222; color: #eee; }
  }
  .modal-box h2 { margin: 0 0 .8rem 0; font-size: 1.05rem; }
  .modal-close {
    position: absolute; top: .5rem; inset-inline-end: .6rem; background: none; border: none;
    font-size: 1.1rem; cursor: pointer; color: inherit; opacity: .7;
  }
  .modal-close:hover { opacity: 1; }
  .manual-edit-field { text-align: start; margin-bottom: .6rem; }
  .manual-edit-field label { display: block; font-size: .8rem; color: #888; margin-bottom: .2rem; }
  .manual-edit-field input {
    width: 100%; box-sizing: border-box; padding: .4rem; border-radius: .3rem;
    border: 1px solid #999; background: none; color: inherit; font-size: 1rem;
  }
  .manual-edit-error { color: #c0392b; font-size: .8rem; margin: 0 0 .6rem; text-align: start; }
  .manual-edit-error[hidden] { display: none; }
  #qr-code-container {
    background: #fff; padding: .75rem; border-radius: .4rem; display: inline-block;
  }
  #qr-code-container svg { width: 100%; height: auto; display: block; max-width: 260px; }
  #qr-modal-url {
    font-size: .8rem; color: #888; margin-top: .8rem; word-break: break-all;
  }
  #qr-modal-copy {
    margin-top: .8rem; padding: .5rem 1rem; font-size: .9rem; border-radius: .4rem;
    border: 1px solid #999; background: none; color: inherit; cursor: pointer;
  }
  #player { display: none; }
  #btn-mute {
    display: block; width: 100%; margin-top: .8rem; min-height: 3rem; font-size: 1rem;
    border-radius: .6rem; border: 1px solid #999; background: none; color: inherit; cursor: pointer;
  }
  #btn-mute[aria-pressed="true"] { border-color: #c0392b; background: #c0392b26; }
  .meter-wrap { margin-top: 1rem; }
  .meter-label {
    display: flex; justify-content: space-between; font-size: .8rem; color: #888;
    margin-bottom: .3rem;
  }
  .meter-track {
    height: 1rem; border-radius: .6rem; background: #8882; overflow: hidden;
    border: 1px solid #8884;
  }
  .meter-fill {
    height: 100%; width: 0%; background: #2ecc71;
    transition: width .5s ease, background-color .5s ease, opacity .3s ease;
  }
  .meter-wrap.paused .meter-fill { opacity: .3; }
  /* VU-Meter: eigener, viel kürzerer Transition als .meter-fill (0.5s) --
     das Frontend setzt die Breite alle ~100ms neu (siehe animateVuMeter()
     im Skript unten), mit der 0.5s-Transition würde der Balken jedem
     Sprung nur träge hinterherziehen statt ihn sichtbar zu treffen. */
  #vu-meter-fill { transition: width .08s linear, background-color .08s linear; }
  #fp-chip {
    display: inline-block; padding: .25rem .7rem; border-radius: 1rem; font-size: .85rem;
    background: #8882; border: 1px solid #8884; color: inherit;
    transition: background-color .3s ease, border-color .3s ease, color .3s ease;
  }
  #fp-chip.state-match { background: #c0392b; border-color: #c0392b; color: #fff; }
  #fp-chip.state-learned { background: #27ae60; border-color: #27ae60; color: #fff; }
  #fp-history { font-size: .75rem; color: #888; margin-top: .35rem; }
  ul#stations { list-style: none; padding: 0; display: grid; gap: .5rem; }
  ul#stations li button {
    width: 100%; text-align: start; padding: .6rem .8rem; font-size: 1rem;
    border-radius: .4rem; border: 1px solid #999; background: none;
    color: inherit; cursor: pointer;
  }
  ul#stations li button.active { border-color: #2a7a4a; background: #2a7a4a33; font-weight: 600; }
  /* Sender-Infos: breit alles in einer Zeile, schmal die Angaben darunter. */
  ul#stations li button.with-info { display: flex; align-items: center; gap: .6rem; }
  .station-logo { width: 32px; height: 32px; object-fit: contain; flex-shrink: 0; }
  .station-main {
    flex: 1; min-width: 0; display: flex; flex-wrap: wrap; align-items: center;
    justify-content: space-between; gap: .15rem .6rem;
  }
  .station-meta {
    display: flex; align-items: center; gap: .4rem; font-size: .75rem; color: #888;
    font-weight: normal;
  }
  .station-meta img { height: .8rem; border: 1px solid #8886; }
  .chatter { width: .75rem; height: .75rem; border-radius: 50%; display: inline-block; }
  .chatter-green { background: #2ecc71; }
  .chatter-yellow { background: #f1c40f; }
  .chatter-red { background: #e74c3c; }
  .chatter-grey { background: #8886; }
  @media (max-width: 480px) { .station-meta { width: 100%; } }
  /* Box "Läuft gerade": Angaben unter dem Namen, Logo groß rechts oben. Ohne
     Logo fehlt die Klasse with-logo und damit auch der freigehaltene Platz. */
  #now-playing-box { position: relative; --logo: 104px; }
  #now-playing-box.with-logo { min-height: calc(var(--logo) + 1.4rem); }
  #now-playing-box.with-logo > div { padding-inline-end: calc(var(--logo) + 2rem); }
  #current { overflow-wrap: anywhere; }
  #current .station-logo {
    position: absolute; top: 1rem; inset-inline-end: 1rem; width: var(--logo); height: var(--logo);
    border-radius: .5rem;
  }
  #current .station-meta { width: 100%; margin-top: .25rem; flex-wrap: wrap; }
  @media (max-width: 480px) { #now-playing-box { --logo: 72px; } }
  ul#stations li button:disabled { opacity: .5; cursor: default; }
  table { width: 100%; border-collapse: collapse; margin-top: .5rem; font-size: .9rem; }
  /* Browser-Kennungen ohne Leerzeichen dürfen die Seite nicht verbreitern. */
  #listeners td:last-child, #listeners th:last-child { overflow-wrap: anywhere; }
  td, th { text-align: start; padding: .3rem .5rem; border-bottom: 1px solid #8884; }
  #meta { color: #888; font-size: .8rem; margin-top: 2rem; }
  img.banner { width: 100%; height: auto; display: block; border-radius: .5rem; margin-bottom: 1rem; }
  .version-tag { text-align: center; font-size: .7rem; color: #888; margin: -.6rem 0 1rem; }
  h1.sr-only {
    position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
    overflow: hidden; clip: rect(0,0,0,0); white-space: nowrap; border: 0;
  }
  /* Umbrechen: bis zu fünf Knöpfe mit je nach Sprache langen Texten passen
     auf dem Handy nicht in eine Zeile. */
  /* So breit wie die Karte darüber, Farben wie das Bedienpanel darunter. */
  #btn-gesabbel {
    display: block; width: 100%; min-height: 3.75rem; margin-top: .75rem; padding: .6rem 1rem;
    border: 1px solid #1abc9c; border-radius: .5rem; background: #1abc9c33; color: inherit;
    font: inherit; font-size: 1.35rem; font-weight: 700; letter-spacing: .03em; cursor: pointer;
  }
  #btn-gesabbel:active { background: #1abc9c66; }
  #btn-gesabbel:focus-visible { outline: 3px solid #1abc9c; outline-offset: 2px; }
  .action-buttons { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: .75rem; }
  .action-buttons button {
    flex: 1 1 8rem; padding: .6rem; font-size: .95rem; border-radius: .4rem;
    border: 1px solid #999; background: none; color: inherit; cursor: pointer;
  }
  .action-buttons button:active { opacity: .7; }
  /* Bedienpanel: vier bündige Kästen (2x2, gap 0, nur dünne Trennlinien) mit
     dem runden Start/Stop-Knopf exakt im Mittelpunkt. Große Touch-Ziele
     (Android-Empfehlung mind. 48x48dp) -- das ist der primäre Bedienweg
     "von unterwegs". Der Knopf liegt per absolute/z-index über den Kästen;
     der Ring um ihn ist ein box-shadow in Seitenhintergrundfarbe (Canvas,
     die Seite setzt color-scheme light dark) statt einer mask-image je Kasten:
     sieht gleich aus ("angeknabberte" Innenecken), braucht aber keine vier
     einzeln auf den jeweiligen Eckpunkt gerechneten Masken. Die äußeren Ecken
     rundet das Panel per overflow:hidden, die inneren bleiben eckig. Die
     Bilder und Beschriftungen sitzen außen (obere Reihe oben, untere unten),
     weil der Knopf mit Ring die Kastenmitte sonst überdeckt. Beide Reihen
     müssen gleich hoch sein (grid-auto-rows), sonst rutscht der Knopf aus
     dem Kreuzungspunkt. Die vier quadratischen Bilder sitzen neben dem Knopf,
     deshalb reicht als Kastenhöhe Bildhöhe plus Innenabstand. */
  .control-panel {
    position: relative; display: grid; grid-template-columns: 1fr 1fr; grid-auto-rows: 1fr; gap: 0;
    margin-top: .9rem; border: 1px solid #1abc9c; border-radius: .8rem; overflow: hidden;
  }
  .cp-side { justify-content: center; }
  .control-panel .cp-side {
    min-height: 6.8rem; padding: .4rem; font-size: 1.05rem; font-weight: 600;
    display: flex; border: 0; border-radius: 0;
    background: #1abc9c1a; color: inherit; cursor: pointer;
  }
  #mode-radio-btn, #mode-music-btn { align-items: flex-start; border-bottom: 1px solid #1abc9c; }
  #btn-prev-station, #btn-next-station { align-items: flex-end; }
  #mode-radio-btn, #btn-prev-station { border-inline-end: 1px solid #1abc9c; }
  .control-panel .cp-side:active { background: #1abc9c33; }
  .control-panel .cp-side:disabled { opacity: .5; cursor: default; }
  /* Neon-Bilder. Aktiver Modus: volle Farbe mit Leuchten, der andere grau. */
  .control-panel .cp-side img {
    display: block; height: auto; transition: transform .08s ease, filter .2s ease;
  }
  /* calc: auf sehr schmalen Handys (320px) bleibt der Knopf frei. */
  .control-panel .cp-side img { width: min(6rem, calc(100% - 2.9rem)); }
  .nav-text:lang(de) { display: none; }
  .control-panel .cp-side:focus-visible { outline: 3px solid #1abc9c; outline-offset: -5px; }
  .control-panel .cp-side:not(:disabled):active img { transform: scale(.95); }
  #mode-radio-btn:not(.active) img, #mode-music-btn:not(.active) img { filter: grayscale(1) opacity(.45); }
  #mode-radio-btn.active, #mode-music-btn.active { background: #1abc9c33; }
  #mode-radio-btn.active img, #mode-music-btn.active img { filter: drop-shadow(0 0 7px #1e90ff); }
  .control-panel .cp-side:disabled img { filter: grayscale(1); }
  @media (hover: hover) {
    .control-panel .cp-side:not(:disabled):hover img { filter: brightness(1.18); }
    #mode-radio-btn:not(.active):hover img, #mode-music-btn:not(.active):hover img { filter: grayscale(.4) opacity(.8); }
  }
  /* Die Bilder tragen deutsche Beschriftung: Jede andere Sprache bekommt die
     früheren Textknöpfe (flachere Kästen, inaktiver Modus blass). */
  .control-panel .cp-side:not(:lang(de)) { min-height: 5.5rem; padding: .9rem .5rem; }
  .control-panel .cp-side img:not(:lang(de)) { display: none; }
  #mode-radio-btn:not(:lang(de)), #mode-music-btn:not(:lang(de)) { opacity: .55; }
  #mode-radio-btn.active:not(:lang(de)), #mode-music-btn.active:not(:lang(de)) { opacity: 1; }
  /* Schmal: Bilder an die Außenkanten, neben den Knopf. */
  @media (max-width: 560px) {
    #mode-radio-btn:lang(de) { justify-content: flex-start; }
    #mode-music-btn:lang(de) { justify-content: flex-end; }
    #btn-prev-station:lang(de) { justify-content: flex-start; }
    #btn-next-station:lang(de) { justify-content: flex-end; }
  }
  @media (min-width: 561px) {
    .control-panel .cp-side { min-height: 8.4rem; }
    .control-panel .cp-side img { width: 7.5rem; }
  }
  #btn-start-stop {
    position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%); z-index: 2;
    width: 6rem; height: 6rem; border-radius: 50%; padding: 0; overflow: hidden;
    border: 3px solid #1abc9c; box-shadow: 0 0 0 6px Canvas;
    background: linear-gradient(#1abc9c1a, #1abc9c1a), Canvas;
    color: inherit; cursor: pointer; display: flex; align-items: center; justify-content: center;
  }
  #btn-start-stop svg { width: 100%; height: 100%; fill: currentColor; border-radius: 50%; }
  #btn-start-stop #half-start, #btn-start-stop #half-stop { opacity: .35; }
  #btn-start-stop:not(.running) #half-start, #btn-start-stop.running #half-stop { opacity: 1; }
  #btn-start-stop:active { background: linear-gradient(#1abc9c33, #1abc9c33), Canvas; }
  .filter-toggle-row { text-align: center; margin-top: .5rem; }
  .filter-toggle-row button {
    padding: .4rem 1rem; font-size: .85rem; border-radius: .4rem;
    border: 1px solid #999; background: none; color: inherit; cursor: pointer;
  }
  .filter-toggle-row button.disabled-state { border-color: #c33; color: #c33; }
  #action-msg { font-size: .85rem; margin-top: .4rem; min-height: 1.2em; color: #888; }
  /* Zahnrad oben rechts statt eines Text-Links am Seitenende -- fest
     positioniert (bleibt beim Scrollen sichtbar), immer über dem Banner. */
  a.gear-link {
    position: fixed; top: .75rem; inset-inline-end: .75rem; z-index: 20;
    width: 2.3rem; height: 2.3rem; border-radius: 50%;
    background: #0008; color: #fff; text-decoration: none;
    display: flex; align-items: center; justify-content: center;
    font-size: 1.3rem; box-shadow: 0 1px 4px #0006;
  }
  a.gear-link:active { background: #000c; }
  a.stats-link { inset-inline-end: 3.55rem; }
  a.stats-link[hidden] { display: none; }
</style>
</head>
<body>
<a class="gear-link stats-link" href="/stats" hidden title="Statistik" data-i18n-title="idx_stats_link"
   aria-label="Statistik" data-i18n-aria-label="idx_stats_link">📊</a>
<a class="gear-link" href="/config" title="⚙ Sender verwalten" data-i18n-title="idx_config_link"
   aria-label="Sender verwalten" data-i18n-aria-label="idx_config_link">⚙</a>
<img class="banner" src="/radiosabbelnich.webp" alt="RadioSabbelNich">
<div class="version-tag">%%VERSION%%</div>
%%UPDATE_BANNER%%
%%USAGE_DIALOG%%
<h1 class="sr-only">RadioSabbelNich</h1>
<div id="now-playing-box">
  <div id="current" data-i18n="common_loading">Lade …</div>
  <div id="stopped-row" hidden>
    <span data-i18n="idx_stopped">⏸ Angehalten</span>
    <button id="btn-resume" data-i18n="idx_resume_btn">▶ Fortsetzen</button>
  </div>
  <div id="now-playing"></div>
  <div id="now-playing-song"></div>
  <!-- Zwei-Zeilen-Tag-Anzeige (News-Break/Musik-Player, seit 2026-08-15,
       siehe audio_tags.py): Titel & Interpret / Album & Jahr. Bleiben
       für Live-Radio (ICY-now_playing-Fall) immer leer -> per :empty
       ausgeblendet, siehe CSS oben. -->
  <div id="now-playing-title"></div>
  <div id="now-playing-subtitle"></div>
  <!-- In Pausen-MP3s nachgetragene Tags, 15 Minuten lang (mp3_tagger.py). -->
  <div id="tags-added"></div>
  <div id="news-break-unusable" role="status"></div>
</div>
<!-- Direkt unter der Anzeige: der häufigste Griff, soll sofort zu treffen sein. -->
<button id="btn-gesabbel" title="Sofort weiterschalten, weil hier gerade geredet wird" data-i18n="idx_gesabbel_btn" data-i18n-title="idx_gesabbel_title">⚡ ZAPPEN!</button>
<!-- Neuer Tab, damit der eingebettete Player beim Anklicken weiterläuft. -->
<div class="control-panel">
  <button id="mode-radio-btn" class="cp-side" title="Radio" data-i18n-title="mode_radio_alt">
    <img class="nav-img" src="/icon-radio.webp?v=2" alt="Radio" data-i18n-alt="mode_radio_alt" width="256" height="246">
    <span class="nav-text" data-i18n="mode_radio_btn">📻 Radio</span>
  </button>
  <button id="mode-music-btn" class="cp-side" title="Player" data-i18n-title="mode_music_alt">
    <img class="nav-img" src="/icon-player.webp?v=2" alt="Player" data-i18n-alt="mode_music_alt" width="256" height="246">
    <span class="nav-text" data-i18n="mode_music_btn">🎵 Player</span>
  </button>
  <button id="btn-start-stop" class="cp-center" title="Starten" data-i18n-title="idx_start_title" aria-label="Starten" data-i18n-aria-label="idx_start_title">
    <!-- Ein Kreis, durch eine schräge Linie geteilt: links Start (Dreieck),
         rechts Stop (Quadrat). Beide Hälften sind immer sichtbar, die zur
         aktuellen Aktion passende ist hell, die andere gedimmt (Klasse
         .running am Knopf, siehe updateStartStop()). Klickfläche ist der
         ganze Knopf, nicht die einzelne Hälfte. -->
    <svg viewBox="0 0 100 100" aria-hidden="true">
      <defs>
        <clipPath id="cp-left"><polygon points="0,0 56,0 38,100 0,100"/></clipPath>
        <clipPath id="cp-right"><polygon points="56,0 100,0 100,100 38,100"/></clipPath>
      </defs>
      <g id="half-start" clip-path="url(#cp-left)"><polygon points="17,34 17,66 41,50"/></g>
      <g id="half-stop" clip-path="url(#cp-right)"><rect x="61" y="37" width="26" height="26"/></g>
      <line x1="56" y1="0" x2="38" y2="100" stroke="currentColor" stroke-width="3" opacity=".85"/>
    </svg>
  </button>
  <button id="btn-prev-station" class="cp-side" title="Letzter Sender" data-i18n-title="idx_prev_title">
    <img class="nav-img" src="/icon-last.webp?v=2" alt="Letzter Sender" data-i18n-alt="idx_prev_img_alt" width="256" height="246">
    <span class="nav-text" data-i18n="idx_prev_btn">⏮ Zurück</span>
  </button>
  <button id="btn-next-station" class="cp-side" title="Nächster Sender" data-i18n-title="idx_next_title">
    <img class="nav-img" src="/icon-next.webp?v=2" alt="Nächster Sender" data-i18n-alt="idx_next_img_alt" width="256" height="246">
    <span class="nav-text" data-i18n="idx_next_btn">Nächster ⏭</span>
  </button>
</div>
<button id="btn-mute" aria-pressed="false" data-i18n="idx_mute_btn">🔇 Stumm</button>
<nav class="project-links">
  <a href="https://radiosabbelnich.de" target="_blank" rel="noopener noreferrer">Radiosabbelnich.de</a>
  <a href="https://github.com/Blarks-de/radiosabbelnich" target="_blank" rel="noopener noreferrer">Github</a>
  <a href="https://github.com/Blarks-de/radiosabbelnich/blob/main/CHANGELOG.md" target="_blank" rel="noopener noreferrer">Changelog</a>
</nav>
<section id="buffered-box" hidden>
  <h2 data-i18n="idx_buffered_heading">Parallel gepuffert</h2>
  <ul id="buffered-list"></ul>
</section>
<div id="address-row">
  <button id="btn-qr-vlc" hidden title="QR-Code für die Stream-Adresse (VLC & Co.)" data-i18n-title="idx_qr_vlc_title">
    <img src="/icon-vlc.webp" alt="" width="40" height="40"><span class="icon-label" data-i18n="idx_qr_vlc_label">VLC Stream</span>
  </button>
  <button id="btn-qr-phone" title="QR-Code für dieses Web-Interface (zum Öffnen auf dem Handy)" data-i18n-title="idx_qr_phone_title">
    <img src="/icon-remote.webp" alt="" width="40" height="40"><span class="icon-label" data-i18n="idx_qr_phone_label">Handy Fernsteuerung</span>
  </button>
</div>
<audio id="player" preload="none"></audio>

<div id="qr-modal" class="modal-overlay" hidden>
  <div class="modal-box">
    <button id="qr-modal-close" class="modal-close" aria-label="Schließen" data-i18n-aria-label="idx_qr_modal_close_aria">✕</button>
    <h2 id="qr-modal-title" data-i18n="idx_qr_modal_title">Adresse zum Scannen</h2>
    <div id="qr-code-container"></div>
    <div id="qr-modal-url"></div>
    <button id="qr-modal-copy" data-i18n="idx_qr_modal_copy_btn">📋 Adresse kopieren</button>
  </div>
</div>

<div id="manual-edit-modal" class="modal-overlay" hidden>
  <div class="modal-box">
    <button id="manual-edit-modal-close" class="modal-close" aria-label="Schließen" data-i18n-aria-label="idx_manual_edit_modal_close_aria">✕</button>
    <h2 id="manual-edit-modal-title" data-i18n="idx_manual_edit_modal_title">Song manuell benennen</h2>
    <div class="manual-edit-field">
      <label for="manual-edit-title" data-i18n="idx_manual_edit_field_title">Titel</label>
      <input type="text" id="manual-edit-title" required>
    </div>
    <div class="manual-edit-field">
      <label for="manual-edit-artist" data-i18n="idx_manual_edit_field_artist">Interpret</label>
      <input type="text" id="manual-edit-artist" required>
    </div>
    <div class="manual-edit-field">
      <label for="manual-edit-year" data-i18n="idx_manual_edit_field_year">Erscheinungsjahr (optional)</label>
      <input type="number" id="manual-edit-year" min="1000" max="9999" step="1">
    </div>
    <p id="manual-edit-error" class="manual-edit-error" hidden></p>
    <button id="manual-edit-save" data-i18n="idx_manual_edit_save_btn">💾 Speichern</button>
    <button id="manual-edit-cancel" data-i18n="idx_manual_edit_cancel_btn">Abbrechen</button>
  </div>
</div>

<div class="action-buttons">
  <button id="btn-zapping-error" title="Letzten fälschlich erkannten Werbe-Clip aus der Datenbank löschen" data-i18n="idx_zapping_error_btn" data-i18n-title="idx_zapping_error_title">🛑 Zapping-Fehler</button>
  <button id="btn-xmas" title="Laufenden Titel als Weihnachtslied merken und weiterschalten" data-i18n-title="idx_xmas_title" disabled><svg viewBox="0 0 32 32" width="34" height="34" aria-hidden="true" style="vertical-align:middle;margin-inline-end:.35rem"><path fill="#2f8f4e" d="M16 2 9 11h3L6 19h4l-6 8h24l-6-8h4l-6-8h3z"/><path fill="#7a4a21" d="M13.5 27h5v4h-5z"/><path stroke="#111" stroke-width="1.8" stroke-linecap="round" fill="none" d="M10.5 14.5l4.5 2.2M21.5 14.5 17 16.7M12.5 24q3.500-3 7 0"/><circle cx="13.200" cy="18.5" r="1.3" fill="#fff"/><circle cx="18.8" cy="18.5" r="1.3" fill="#fff"/></svg><span data-i18n="idx_xmas_btn">Weihnachten!</span></button>
  <button id="btn-mark-german" title="Aktuell erkannten Song als deutschsprachig markieren (zum künftigen Ausblenden)" data-i18n="idx_mark_german_btn" data-i18n-title="idx_mark_german_title" hidden>🇩🇪 Deutsch!</button>
  <button id="btn-manual-edit" title="Titel/Interpret/Jahr des aktuellen Songs manuell eintragen oder korrigieren" data-i18n="idx_manual_edit_btn" data-i18n-title="idx_manual_edit_title" hidden>✏️ Manuell benennen</button>
  <button id="btn-news-break-skip" title="Andere MP3 während der Nachrichten-Pause (Pause bleibt aktiv)" data-i18n="idx_news_break_skip_btn" data-i18n-title="idx_news_break_skip_title" disabled>⏭ Andere Pause-MP3</button>
</div>
<div class="filter-toggle-row">
  <button id="btn-filter-toggle" title="Automatische Sprache-Erkennung komplett pausieren/wieder anschalten" data-i18n="idx_filter_disable_btn" data-i18n-title="idx_filter_toggle_title">Sabbelfilter deaktivieren</button>
</div>
<div id="action-msg"></div>

<div id="vu-meter-wrap" class="meter-wrap">
  <div class="meter-label">
    <span data-i18n="idx_vu_meter_label">🔊 Pegel</span>
    <span id="vu-meter-pct">–</span>
  </div>
  <div class="meter-track">
    <div id="vu-meter-fill" class="meter-fill"></div>
  </div>
</div>

<div id="bs-meter-wrap" class="meter-wrap">
  <div class="meter-label">
    <span data-i18n="idx_bs_meter_label">🤥 Bullshitometer</span>
    <span id="bs-meter-pct">–</span>
  </div>
  <div class="meter-track">
    <div id="bs-meter-fill" class="meter-fill"></div>
  </div>
</div>

<div id="stt-meter-wrap" class="meter-wrap">
  <div class="meter-label">
    <span data-i18n="idx_stt_meter_label">🗣 STT (Speech-to-Text)-Sprachfilter</span>
    <span id="stt-meter-pct">–</span>
  </div>
  <div class="meter-track">
    <div id="stt-meter-fill" class="meter-fill"></div>
  </div>
</div>

<div id="fp-indicator-wrap" class="meter-wrap">
  <div class="meter-label">
    <span data-i18n="idx_fp_indicator_label">🔎 Fingerprint</span>
  </div>
  <span id="fp-chip" data-i18n="idx_fp_state_idle">⚪ Idle</span>
  <div id="fp-history"></div>
</div>

<h2 data-i18n="idx_stations_heading">Sender</h2>
<ul id="stations"></ul>

<h2 data-i18n="idx_listeners_heading">Hörer</h2>
<div id="listeners" data-i18n="common_loading">Lade …</div>

<div id="meta"></div>

<script>
const LANG = "%%LANG%%";
const LOCALE = "%%LOCALE%%";
const I18N = %%I18N_JSON%%;
function t(key, vars) {
  let s = (I18N && I18N[key]) || key;
  // Rechts-nach-links: eingesetzte Werte (Sendernamen, Pfade, Zahlen) als
  // eigenen Textlauf kapseln, sonst wandern Klammern und Satzzeichen.
  const rtl = document.documentElement.dir === 'rtl';
  if (vars) for (const k in vars) s = s.split('{' + k + '}').join(rtl ? '\u2068' + vars[k] + '\u2069' : vars[k]);
  return s;
}
function applyStaticI18n() {
  document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.getAttribute('data-i18n')); });
  document.querySelectorAll('[data-i18n-html]').forEach((el) => { el.innerHTML = t(el.getAttribute('data-i18n-html')); });
  document.querySelectorAll('[data-i18n-title]').forEach((el) => { el.title = t(el.getAttribute('data-i18n-title')); });
  document.querySelectorAll('[data-i18n-alt]').forEach((el) => { el.alt = t(el.getAttribute('data-i18n-alt')); });
  document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => { el.placeholder = t(el.getAttribute('data-i18n-placeholder')); });
  document.querySelectorAll('[data-i18n-aria-label]').forEach((el) => { el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria-label'))); });
}
applyStaticI18n();
</script>
<script src="/qrcode.js"></script>
<script>
function esc(s) {
  const d = document.createElement('div');
  d.textContent = s == null ? '' : String(s);
  return d.innerHTML;
}

let switching = false;
let playerSrcSet = false;
let currentStreamUrl = '';
let playerUrl = '';
let lastVersion = 0;
// Letzter vollständiger /api/status-Stand, fürs optimistische UI-Update bei
// Vor/Zurück (siehe switchRelative()) -- die Zielstation muss VOR der
// Server-Antwort bekannt sein, sonst gäbe es dort nichts zu optimieren.
let lastStatus = null;

// VU-Meter-Animation: der Server liefert pro /api/status-Antwort mehrere
// dBFS-Werte für die letzte Sekunde (siehe VU_SLICES_PER_WINDOW/
// sub_window_dbfs() in radiosabbelnich.py), nicht nur einen -- vuQueue
// hält sie, vuTick() (unten per setInterval alle 100ms gestartet) poppt
// einen nach dem anderen und aktualisiert den Balken. Dadurch bewegt sich
// das Meter ~10x/Sekunde, obwohl neue Daten nur 1x/Sekunde vom Server
// kommen ("flüssig" trotz 1Hz-Produktionsrate im Hauptloop, siehe
// ARCHITECTURE.md/Audio-Pfad). Läuft die Queue leer (Netzwerkhänger), hält
// der zuletzt gesetzte Wert, statt auf 0 zu springen.
let vuQueue = [];

function vuLevelToStyle(dbfs) {
  // -50dBFS (deckt sich mit SILENCE_DBFS_THRESHOLD in radiosabbelnich.py)
  // -> 0%, 0dBFS (Vollausschlag) -> 100%, geclampt.
  const pct = Math.max(0, Math.min(100, Math.round((dbfs + 50) / 50 * 100)));
  // Grün (leise) -> Gelb (~-6dBFS) -> Rot (nahe 0dBFS/Clipping) --
  // Standard-VU-Konvention, umgekehrte Richtung zum Bullshitometer unten
  // (das zeigt grün=Musik -> rot=Sprache, nicht leise/laut).
  const hue = Math.max(0, 120 - pct * 1.2);
  return {pct, color: `hsl(${hue}, 70%, 45%)`};
}

function vuTick() {
  const fill = document.getElementById('vu-meter-fill');
  const pctLabel = document.getElementById('vu-meter-pct');
  if (!fill || vuQueue.length === 0) return;
  const dbfs = vuQueue.shift();
  const style = vuLevelToStyle(dbfs);
  fill.style.width = style.pct + '%';
  fill.style.backgroundColor = style.color;
  pctLabel.textContent = Math.round(dbfs) + ' dBFS';
}

function setSwitching(value) {
  switching = value;
  document.getElementById('btn-prev-station').disabled = value;
  document.getElementById('btn-next-station').disabled = value;
}

// navigator.clipboard.writeText() braucht einen "secure context" (HTTPS
// oder localhost) -- dieses Web-Interface läuft typischerweise per
// Netbird-Hostname über schlichtes HTTP, dort ist navigator.clipboard
// entweder undefined oder verweigert den Zugriff. Fallback über eine
// unsichtbare Textarea + execCommand('copy'), das funktioniert auch dort.
async function copyToClipboard(text) {
  if (window.isSecureContext && navigator.clipboard) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  document.execCommand('copy');
  document.body.removeChild(ta);
}

async function refresh() {
  let data;
  try {
    const res = await fetch('/api/status');
    data = await res.json();
  } catch (e) {
    showCurrent(t('idx_connection_lost'), null);
    return;
  }
  applyStatus(data);
}

// Long-Poll-Fast-Path (siehe /api/status/wait in webui.py): hängt am
// Server, bis sich etwas Wesentliches ändert (Senderwechsel, News-Break-
// Start/Ende, Filter-Toggle), statt stur alle paar Sekunden zu fragen --
// dadurch kommen genau diese Übergänge binnen Millisekunden statt erst
// beim nächsten Poll-Tick an. Das normale Intervall-Polling unten bleibt
// zusätzlich bestehen (Sicherheitsnetz + Bullshitometer/Hörerzahlen, die
// sich auch ohne Versionssprung ändern).
async function longPollLoop() {
  for (;;) {
    try {
      const res = await fetch('/api/status/wait?version=' + lastVersion);
      const data = await res.json();
      applyStatus(data);
    } catch (e) {
      // Verbindung weg (Server-Neustart, Netzwerk-Hänger) -- kurz warten
      // statt den Server/die Konsole mit einer engen Fehlerschleife
      // zuzumüllen, dann erneut versuchen.
      await new Promise(r => setTimeout(r, 2000));
    }
  }
}

function applyStatus(data) {
  document.querySelector('.stats-link').hidden = !data.statistics_enabled;
  lastVersion = data.version || 0;
  lastStatus = data;

  const musicMode = data.mode === 'music';
  document.getElementById('mode-radio-btn').classList.toggle('active', !musicMode);
  document.getElementById('mode-music-btn').classList.toggle('active', musicMode);

  showCurrent(musicMode
    ? t('idx_music_mode_active')
    : data.stopped && data.current_name ? data.current_name  // "Angehalten" steht darunter
    : data.probe_id && data.current_name ? t('idx_probe_playing', {name: data.current_name})
    : (data.current_name ? t('idx_current_playing', {name: data.current_name}) : t('idx_no_station_active')),
    musicMode ? null : data.stations.find((s) => s.id === data.current_id));
  updateMediaSession(data);  // erst hier: braucht das Logo aus showCurrent()
  document.getElementById('stopped-row').hidden = !data.stopped;
  // Radio-Modus: Zeile 1 🎵 roher Text des Senders, Zeile 2 💿 erkannter Song
  // mit Album.
  // Titel aus Fingerprint-Cache/AcoustID/manueller
  // Eingabe werden dort bewusst (noch) nicht gezeigt, bis der Cache
  // bereinigt und kalibriert ist.
  document.getElementById('now-playing').textContent = data.radio_text ? '🎵 ' + data.radio_text : '';
  const songLine = document.getElementById('now-playing-song');
  // Interpret und Titel stehen meist schon in Zeile 1: dann hier nur
  // Album/Jahr, sonst (Sender schickt Werbetext o.ä.) davor auch der Song.
  const song = data.now_playing_song;
  const radioText = (data.radio_text || '').toLowerCase();
  const repeated = song && [song.artist, song.title].every((s) => radioText.includes((s || '').toLowerCase()));
  const info = data.release_info;
  const release = data.now_playing && info
    ? (info.album ? `${info.album} (${info.year})` : t('idx_song_released', {year: info.year})) : '';
  const songText = [repeated ? '' : data.now_playing || t('idx_song_pending'), release].filter(Boolean).join(' - ');
  songLine.textContent = data.radio_box && songText ? '💿 ' + songText : '';

  // Zwei-Zeilen-Tag-Anzeige (News-Break/Musik-Player, seit 2026-08-15;
  // Radio-Song-Erkennung seit Phase 2) -- now_playing_tags ist nur in
  // diesen Fällen gesetzt (siehe _build_status() in webui.py), sonst
  // null -> beide Zeilen bleiben leer
  // und werden per :empty ausgeblendet (siehe CSS). Zeile 1: "Interpret –
  // Titel" (nur Titel, falls kein Interpret-Tag). Zeile 2: "Album (Jahr)",
  // nur Album bzw. nur Jahr falls jeweils das andere fehlt, komplett leer
  // falls beide fehlen -- keine Platzhalter wie "Album: – / Jahr: –".
  // duration_seconds (nur Radio-Song-Erkennung, siehe _build_status() --
  // News-Pause/Musiksammlung liefern es nicht) haengt sich als "m:ss" per
  // " · " an Zeile 2 an, unabhaengig von Album/Jahr.
  // Song-Erkennung ohne (noch) erkannten Titel liefert stattdessen
  // pending/paused_no_listeners (Debug-Zwischenzustände, siehe
  // _build_status()) -- Zeile 1 zeigt dann einen i18n-Platzhalter statt
  // leer zu bleiben, Zeile 2 bleibt in dem Fall leer (kein Album/Jahr).
  const npTags = data.now_playing_tags;
  const showTags = npTags && npTags.title && !data.radio_box;
  let npTitleText = '';
  if (showTags) {
    npTitleText = npTags.artist ? `${npTags.artist} – ${npTags.title}` : npTags.title;
  } else if (npTags && npTags.paused_no_listeners) {
    npTitleText = t('idx_song_paused_no_listeners');
  } else if (npTags && npTags.acoustid_problem === 'rate_limited') {
    npTitleText = t('idx_song_acoustid_rate_limited');
  } else if (npTags && npTags.acoustid_problem === 'network_error') {
    npTitleText = t('idx_song_acoustid_network');
  } else if (npTags && npTags.acoustid_problem === 'acoustid_error') {
    npTitleText = t('idx_song_acoustid_error', {code: npTags.acoustid_error_code ?? '?'});
  }
  document.getElementById('now-playing-title').textContent = npTitleText;
  let npSubtitleText = '';
  if (showTags) {
    const parts = [];
    if (npTags.album && npTags.year) parts.push(`${npTags.album} (${npTags.year})`);
    else if (npTags.album) parts.push(npTags.album);
    else if (npTags.year) parts.push(String(npTags.year));
    if (npTags.duration_seconds != null) {
      const m = Math.floor(npTags.duration_seconds / 60);
      const s = npTags.duration_seconds % 60;
      parts.push(`${m}:${String(s).padStart(2, '0')}`);
    }
    npSubtitleText = parts.join(' · ');
  }
  document.getElementById('now-playing-subtitle').textContent = npSubtitleText;
  document.getElementById('news-break-unusable').textContent = data.news_break_unusable ? t('news_break_unusable') : '';
  document.getElementById('tags-added').textContent = (data.tags_added || [])
    .map((n) => '🏷 ' + t('idx_tags_added', {file: n.file, tags: n.tags.join(', ')})).join('\\n');

  // "Deutsch!"-Button (siehe README.md, "Deutschsprachige Musik
  // ausblenden"): sichtbar, sobald der Hauptloop dem aktuellen Song
  // überhaupt eine song_id zugewiesen hat -- bewusst UNABHÄNGIG davon, ob
  // Titel/Interpret schon bekannt sind (Nutzer kann "das ist deutsch"
  // hören, lange bevor/ohne dass AcoustID den Song je identifiziert). Einmal
  // markiert: disabled statt komplett zu verschwinden, damit sichtbar
  // bleibt, dass die Markierung angekommen ist.
  document.getElementById('btn-xmas').disabled = !lastStatus || !lastStatus.christmas_markable;

  const markGermanBtn = document.getElementById('btn-mark-german');
  if (npTags && npTags.song_id != null) {
    markGermanBtn.hidden = false;
    markGermanBtn.disabled = !!npTags.is_german;
    markGermanBtn.textContent = npTags.is_german ? t('idx_mark_german_done_btn') : t('idx_mark_german_btn');
  } else {
    markGermanBtn.hidden = true;
  }

  // "Manuell benennen"-Button (siehe README.md, "Manuelle Song-
  // Kennzeichnung"): gleiches Gating wie der Deutsch-Button oben -- schon
  // sichtbar, sobald eine song_id existiert, unabhängig von einem bereits
  // bekannten Titel (der Nutzer soll auch einen noch komplett
  // unidentifizierten Song benennen können). Label wechselt auf
  // "Bearbeiten", sobald die Zeile schon source='manual' trägt, damit
  // klar ist, dass hier eine bestehende manuelle Eingabe korrigiert wird.
  const manualEditBtn = document.getElementById('btn-manual-edit');
  if (npTags && npTags.song_id != null) {
    manualEditBtn.hidden = false;
    manualEditBtn.textContent = npTags.source === 'manual'
      ? t('idx_manual_edit_done_btn') : t('idx_manual_edit_btn');
  } else {
    manualEditBtn.hidden = true;
  }

  const filterBtn = document.getElementById('btn-filter-toggle');
  if (data.filter_enabled === false) {
    filterBtn.textContent = t('idx_filter_enable_btn');
    filterBtn.classList.add('disabled-state');
  } else {
    filterBtn.textContent = t('idx_filter_disable_btn');
    filterBtn.classList.remove('disabled-state');
  }

  // Nur während einer laufenden Nachrichten-Pause sinnvoll -- sonst gibt
  // es keine "andere MP3", die dieser Knopf auswählen könnte.
  document.getElementById('btn-news-break-skip').disabled = !data.news_break_active;

  // VU-Meter: legt hier nur die neue Werte-Charge für die nächste Sekunde
  // in vuQueue, animiert wird unabhängig davon im 100ms-Tick (vuTick()
  // oben). Grau/leer nur, wenn wirklich kein Audio läuft (Musik-Modus ohne
  // aktiven Track) -- anders als das Bullshitometer läuft die Pegelmessung
  // auch während News-Break und bei deaktiviertem Sabbelfilter mit (siehe
  // Kommentar an der Aufrufstelle in radiosabbelnich.py).
  const vuWrap = document.getElementById('vu-meter-wrap');
  if (data.stopped || (musicMode && !(data.music && data.music.active))) {
    vuWrap.classList.add('paused');
    vuQueue = [];
    document.getElementById('vu-meter-fill').style.width = '0%';
    document.getElementById('vu-meter-pct').textContent = '–';
  } else {
    vuWrap.classList.remove('paused');
    if (Array.isArray(data.audio_levels_dbfs) && data.audio_levels_dbfs.length) {
      vuQueue = data.audio_levels_dbfs.slice();
    }
  }

  // Bullshitometer: Rohwert der VAD/Heuristik-Klassifikation (VOR der
  // STT-Verknüpfung, siehe radiosabbelnich.py/classify()) als Balken grün
  // (Musik) -> rot (Sprache/"Bullshit"). Während Nachrichten-Pause oder
  // deaktiviertem Sabbelfilter klassifiziert der Hauptloop gar nicht erst
  // -- Balken bleibt dann grau/eingefroren statt einen veralteten Wert
  // als aktuell auszugeben.
  const bsWrap = document.getElementById('bs-meter-wrap');
  const bsFill = document.getElementById('bs-meter-fill');
  const bsPct = document.getElementById('bs-meter-pct');
  if (data.stopped) {
    bsPct.textContent = '–';
    bsWrap.classList.add('paused');
  } else if (musicMode) {
    bsPct.textContent = t('idx_music_mode_short');
    bsWrap.classList.add('paused');
  } else if (data.news_break_active) {
    bsPct.textContent = t('idx_news_break');
    bsWrap.classList.add('paused');
  } else if (data.filter_enabled === false) {
    bsPct.textContent = t('idx_filter_off');
    bsWrap.classList.add('paused');
  } else {
    const pct = Math.round((data.speech_probability || 0) * 100);
    bsPct.textContent = pct + '%';
    bsFill.style.width = pct + '%';
    // Grün (Hue 120) bei 0% bis Rot (Hue 0) bei 100%, linear.
    const hue = Math.max(0, 120 - pct * 1.2);
    bsFill.style.backgroundColor = `hsl(${hue}, 70%, 45%)`;
    bsWrap.classList.remove('paused');
  }

  // STT-Balken: gleiches Muster wie das Bullshitometer, aber ein
  // zusätzlicher eingefrorener Zustand -- der STT-Filter kann unabhängig
  // vom Sabbelfilter aus sein oder (noch) keinen frischen Befund haben
  // (stt_probability dann null, siehe stt_filter.live_confidence()).
  const sttWrap = document.getElementById('stt-meter-wrap');
  const sttFill = document.getElementById('stt-meter-fill');
  const sttPct = document.getElementById('stt-meter-pct');
  if (musicMode) {
    sttPct.textContent = t('idx_music_mode_short');
    sttWrap.classList.add('paused');
  } else if (data.news_break_active) {
    sttPct.textContent = t('idx_news_break');
    sttWrap.classList.add('paused');
  } else if (data.filter_enabled === false) {
    sttPct.textContent = t('idx_filter_off');
    sttWrap.classList.add('paused');
  } else if (data.stt_probability === null || data.stt_probability === undefined) {
    sttPct.textContent = t('idx_stt_meter_off');
    sttWrap.classList.add('paused');
  } else {
    const pct = Math.round(data.stt_probability * 100);
    // Sprachkürzel neben dem Prozentwert (nur mit Teil 1/mehrsprachiger STT
    // aussagekräftig -- ohne konfigurierte Zusatzsprachen ist es immer "de",
    // dann trotzdem angezeigt statt versteckt, schadet nicht).
    sttPct.textContent = data.stt_language ? `${pct}% (${data.stt_language})` : pct + '%';
    sttFill.style.width = pct + '%';
    const hue = Math.max(0, 120 - pct * 1.2);
    sttFill.style.backgroundColor = `hsl(${hue}, 70%, 45%)`;
    sttWrap.classList.remove('paused');
  }

  // Fingerprint-Chip: kein Dauerwert wie die beiden Balken oben, sondern
  // ein diskretes Ereignis (Treffer/gelernter Clip), das der Server nur
  // FP_ACTIVITY_TTL Sekunden lang meldet (siehe webui.py) -- danach liefert
  // fingerprint_activity von selbst wieder null, die Anzeige fällt auf
  // "idle" zurück, ohne dass das Frontend eine eigene Altersprüfung braucht.
  const fpChip = document.getElementById('fp-chip');
  const fpAct = data.fingerprint_activity;
  fpChip.classList.remove('state-match', 'state-learned');
  if (fpAct && fpAct.status === 'match') {
    fpChip.textContent = t('idx_fp_state_match', {label: fpAct.label || t('common_unknown')});
    fpChip.classList.add('state-match');
  } else if (fpAct && fpAct.status === 'learned') {
    fpChip.textContent = t('idx_fp_state_learned');
    fpChip.classList.add('state-learned');
  } else {
    fpChip.textContent = t('idx_fp_state_idle');
  }

  // Historie unter dem Chip: anders als fpAct oben (blinkt nur kurz auf)
  // bleiben fingerprint_last_learned_ts/fingerprint_last_match_ts stehen,
  // bis der Prozess neu startet -- Nutzer-Feedback: "Fingerprint zeigt nur
  // Idle und gelernt, ich hab erkannt noch nie gesehen", ohne Historie war
  // nicht nachvollziehbar, ob "erkannt" je ausgelöst hatte. Epochen-
  // Sekunden vom Server, lokal per toLocaleTimeString() formatiert (gleiches
  // Muster wie beim "zuletzt aktualisiert"-Zeitstempel unten).
  const fmtTime = (epochSeconds) => {
    if (!epochSeconds) return t('idx_fp_never');
    const s = new Date(epochSeconds * 1000).toLocaleTimeString(LANG === 'en' ? 'en-GB' : LOCALE);
    // "Uhr"-Suffix ist eine deutsche Zeitangaben-Konvention, gehört an die
    // Zeit selbst (nicht ins Template, sonst stünde "nie Uhr" da, wenn das
    // Ereignis noch nie vorkam -- siehe idx_fp_never).
    return LANG === 'de' ? s + ' Uhr' : s;
  };
  document.getElementById('fp-history').textContent =
    t('idx_fp_last_learned', {time: fmtTime(data.fingerprint_last_learned_ts)}) + ' · ' +
    t('idx_fp_last_match', {time: fmtTime(data.fingerprint_last_match_ts)});

  // Player-Quelle nur einmal setzen, nicht bei jedem Poll -> sonst würde
  // die Wiedergabe alle 5s neu starten/stottern. Die Stream-Adresse ändert
  // sich ebenso wenig -> gleich mit erledigen.
  if (!playerSrcSet && data.stream_port && data.stream_mount) {
    // Eingebetteter Player nutzt IMMER die Adresse, über die der Browser
    // diese Seite selbst erreicht -- die ist garantiert erreichbar. Die
    // konfigurierbare stream_url (siehe /config) ist nur für die Anzeige/
    // zum Kopieren gedacht (z.B. eine andere öffentliche Adresse für VLC)
    // und könnte falsch/nicht erreichbar sein, ohne dass das den Player
    // hier mitreißen soll.
    //
    // Icecast hört HTTP und HTTPS auf ZWEI VERSCHIEDENEN Ports (siehe
    // ICECAST_PORT/ICECAST_SSL_PORT) -- location.protocol einfach mit dem
    // immer gleichen stream_port zu kombinieren ergäbe bei https://-Aufruf
    // dieser Seite ein ungültiges "https://host:8000/...", das niemand
    // beantwortet (Icecasts Port 8000 spricht kein TLS). Deshalb Schema
    // und Port als PAAR wählen: nur wenn die Seite selbst per HTTPS läuft
    // UND ein SSL-Port bekannt ist, beide zusammen nehmen -- sonst bleibt
    // es bei HTTP auf dem normalen Port, auch wenn die Seite selbst https
    // ist (ein http://-Stream in einem https://-eingebetteten Player kann
    // der Browser als "mixed content" blocken, aber ein sicher falscher
    // Port wäre garantiert kaputt, das hier nur möglicherweise).
    const pageIsHttps = location.protocol === 'https:';
    const useSsl = pageIsHttps && data.stream_ssl_port;
    const streamScheme = useSsl ? 'https:' : 'http:';
    const streamPort = useSsl ? data.stream_ssl_port : data.stream_port;
    const autoUrl = streamScheme + '//' + location.hostname + ':' + streamPort + data.stream_mount;
    // Quelle wird erst beim Start gesetzt (siehe btn-start-stop unten), nicht
    // schon hier: ein gestoppter Live-Stream soll keine Verbindung offen
    // halten und beim nächsten Start wieder am Live-Punkt einsteigen.
    playerUrl = autoUrl;
    playerSrcSet = true;
    currentStreamUrl = data.stream_url || autoUrl;
    document.getElementById('btn-qr-vlc').hidden = false;
  }

  // Nach einem Klick nicht mit dem alten Stand überschreiben, den der Server
  // noch meldet, bevor der Hauptloop gewechselt hat.
  const failed = data.switch_error;
  if (pendingSwitch && failed && failed.id === pendingSwitch.id) {
    pendingSwitch = null;
    setActionMsg(t('idx_buffered_gone', {name: failed.name}));
  } else if (pendingSwitch && (data.current_id === pendingSwitch.id || Date.now() > pendingSwitch.until)) {
    pendingSwitch = null;
  }
  if (!pendingSwitch) renderBuffered(data.buffered || []);

  const list = document.getElementById('stations');
  list.innerHTML = '';
  for (const s of data.stations) {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    if (s.info) fillStationButton(btn, s);
    else btn.textContent = s.name;
    if (s.weight > 0) addWeightStar(btn, s.weight);
    btn.dataset.id = s.id;
    if (s.id === data.current_id) btn.classList.add('active');
    btn.disabled = switching || musicMode;
    btn.addEventListener('click', () => switchStation(s.id));
    li.appendChild(btn);
    list.appendChild(li);
  }
  document.getElementById('btn-prev-station').disabled = switching || musicMode || data.stations.length === 0;
  document.getElementById('btn-next-station').disabled = switching || musicMode || data.stations.length === 0;

  const listenersEl = document.getElementById('listeners');
  if (data.listeners === null) {
    listenersEl.textContent = t('idx_listeners_unavailable');
  } else if (data.listeners.length === 0) {
    listenersEl.textContent = t('idx_listeners_none');
  } else {
    let out = `<table><tr><th>${t('idx_listeners_col_ip')}</th><th>${t('idx_listeners_col_since')}</th><th>${t('idx_listeners_col_client')}</th></tr>`;
    for (const l of data.listeners) {
      const mins = Math.floor(l.connected_seconds / 60);
      const secs = l.connected_seconds % 60;
      out += `<tr><td>${esc(l.ip)}</td><td>${mins}m ${secs}s</td>` +
             `<td>${esc((l.user_agent || '').slice(0, 40))}</td></tr>`;
    }
    out += '</table>';
    listenersEl.innerHTML = out;
  }

  document.getElementById('meta').textContent =
    t('idx_meta_updated', {time: new Date().toLocaleTimeString(LANG === 'en' ? 'en-GB' : LOCALE)});
}

// Zusatzangaben aus /api/status (nur bei eingeschalteten Sender-Infos).
// Alle Bilder kommen vom eigenen Server.
const countryNames = window.Intl && Intl.DisplayNames
  ? new Intl.DisplayNames([LOCALE], {type: 'region'}) : null;
function countryName(code) {
  try { return (countryNames && countryNames.of(code)) || code; } catch (e) { return code; }
}
function infoImage(src, label) {
  const img = document.createElement('img');
  img.src = src;
  img.alt = label;
  img.title = label;
  img.onerror = () => img.remove();
  return img;
}
function addWeightStar(btn, weight) {
  const star = document.createElement('span');
  star.className = 'station-weight';
  star.textContent = ' ★' + weight;
  star.title = t('idx_weight_title', {weight});
  (btn.querySelector('.station-main > span') || btn).appendChild(star);
}
function fillStationButton(btn, s) {
  const info = s.info;
  btn.classList.add('with-info');
  const logo = info.logo ? infoImage(info.logo, '') : document.createElement('span');
  logo.className = 'station-logo';
  btn.appendChild(logo);
  const main = document.createElement('span');
  main.className = 'station-main';
  const name = document.createElement('span');
  name.textContent = s.name;
  main.appendChild(name);
  main.appendChild(stationMeta(info));
  btn.appendChild(main);
}
function stationMeta(info) {
  const meta = document.createElement('span');
  meta.className = 'station-meta';
  const text = (value) => {
    const span = document.createElement('span');
    span.textContent = value;
    meta.appendChild(span);
  };
  if (info.country || info.state) text('📍');
  if (info.country) {
    meta.appendChild(infoImage('/flags/' + info.country.toLowerCase() + '.svg', countryName(info.country)));
  }
  if (info.state) {
    const stateKey = 'si_state_' + info.state;
    const stateName = t(stateKey);
    meta.appendChild(infoImage('/flags/de-' + info.state + '.svg', stateName));
    text(stateName);
  }
  const format = [info.codec, info.bitrate ? info.bitrate + ' kbit/s' : ''].filter(Boolean).join(' ');
  if (format) text(format);
  const dot = document.createElement('span');
  dot.className = 'chatter chatter-' + info.chatter;
  dot.title = info.zaps_per_hour === null
    ? t('si_chatter_unknown')
    : t('si_chatter_value', {value: info.zaps_per_hour.toLocaleString(LOCALE)});
  dot.setAttribute('role', 'img');
  dot.setAttribute('aria-label', dot.title);
  meta.appendChild(dot);
  return meta;
}
// "Läuft gerade": Text wie bisher, mit Sender-Infos zusätzlich Logo und Angaben.
function showCurrent(text, station) {
  const el = document.getElementById('current');
  const info = station && station.info;
  const box = el.parentElement;
  box.classList.toggle('with-logo', !!(info && info.logo));
  el.textContent = info ? '' : text;
  if (!info) return;
  if (info.logo) {
    const logo = infoImage(info.logo, '');
    logo.className = 'station-logo';
    logo.onerror = () => { logoArtwork.set(logo.src, MEDIA_ICON); logo.remove(); box.classList.remove('with-logo'); };
    logo.onload = () => rememberArtwork(logo);
    el.appendChild(logo);
  }
  const main = document.createElement('span');
  const name = document.createElement('span');
  name.textContent = text;
  main.appendChild(name);
  main.appendChild(stationMeta(info));
  el.appendChild(main);
}

let pendingSwitch = null;
function renderBuffered(rows) {
  const list = document.getElementById('buffered-list');
  document.getElementById('buffered-box').hidden = rows.length === 0;
  // Unverändert: Knöpfe stehen lassen, sonst geht ein Tipp zwischen zwei
  // Status-Updates ins Leere.
  const signature = JSON.stringify(rows);
  if (list.dataset.signature !== signature) {
    list.dataset.signature = signature;
    list.innerHTML = '';
    for (const row of rows) {
      const btn = document.createElement('button');
      const part = (cls, text) => {
        const span = document.createElement('span');
        span.className = cls;
        span.textContent = text;
        btn.appendChild(span);
        return span;
      };
      if (row.back) part('', '↩').title = t('idx_buffered_back_title');
      part('buffered-name', row.name + ':');
      if (row.weight > 0) {
        part('station-weight', '★' + row.weight).title = t('idx_weight_title', {weight: row.weight});
      }
      part('buffered-title', row.title || '–');
      btn.title = row.name + ': ' + (row.title || '–');
      btn.addEventListener('click', () => switchStation(row.id, true));
      const li = document.createElement('li');
      li.appendChild(btn);
      list.appendChild(li);
    }
  }
  list.querySelectorAll('button').forEach((btn) => { btn.disabled = switching; });
}
// Kasten beim Klick sofort umstellen: Ziel raus, bisheriger Sender oben rein.
function optimisticBuffered(newId) {
  const rows = (lastStatus && lastStatus.buffered) || [];
  const old = lastStatus && lastStatus.stations.find((s) => s.id === lastStatus.current_id);
  if (!rows.length || !old || old.id === newId) return;
  const next = rows.filter((r) => r.id !== newId && r.id !== old.id).map((r) => ({...r, back: false}));
  if (!lastStatus.news_break_active) {
    next.unshift({id: old.id, name: old.name, title: lastStatus.now_playing, weight: old.weight, back: true});
  }
  lastStatus.buffered = next.slice(0, 5);
  renderBuffered(lastStatus.buffered);
}

// Zeigt einen Sender-Wechsel sofort im UI an, ohne auf die Server-Antwort
// oder den nächsten Long-Poll/Intervall-Tick zu warten -- Sekunden-Verzug
// wäre bei "von unterwegs zappen" spürbar unangenehm. Wird per
// state.set_current() im Hauptloop ohnehin bald bestätigt (oder per
// nachfolgendem refresh() unten); trifft die optimistische Annahme mal
// nicht zu (z.B. Sender inzwischen deaktiviert), korrigiert sich das beim
// nächsten Status-Update von selbst.
function applyOptimistic(station) {
  if (!station) return;
  showCurrent(t('idx_current_playing', {name: station.name}), station);
  updateMediaSession({current_name: station.name});  // der alte Titel gilt nicht mehr
  document.getElementById('now-playing').textContent = '';
  document.getElementById('now-playing-song').textContent = '';
  document.getElementById('now-playing-title').textContent = '';
  document.getElementById('now-playing-subtitle').textContent = '';
  document.getElementById('tags-added').textContent = '';
  if (lastStatus) lastStatus.current_id = station.id;
  document.querySelectorAll('#stations li button').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.id === station.id);
  });
}

async function switchStation(id, fromBuffer = false) {
  if (switching) return;
  setSwitching(true);
  pendingSwitch = {id, until: Date.now() + 12000};
  const station = lastStatus && lastStatus.stations ? lastStatus.stations.find((s) => s.id === id) : null;
  optimisticBuffered(id);  // vor applyOptimistic: braucht noch den alten Sender
  applyOptimistic(station);
  try {
    const res = await fetch('/api/switch', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({id, from: fromBuffer ? 'buffer' : undefined}),
    });
    if (res.status === 409) {
      pendingSwitch = null;
      setActionMsg(t('idx_buffered_gone', {name: station ? station.name : id}));
    }
  } finally {
    setSwitching(false);
  }
  refresh();
}

// Wohin "Weiter" und "Zurück" führen, entscheidet der Server (Fahrplan bzw.
// Wiedergabe-Historie, siehe rotation.py) und steht in /api/status.
function computeNeighbor(direction) {
  if (!lastStatus || !lastStatus.stations) return null;
  const id = direction > 0 ? lastStatus.next_id : lastStatus.prev_id;
  return lastStatus.stations.find((s) => s.id === id) || null;
}

async function switchRelative(direction) {
  if (switching) return;
  setSwitching(true);
  const target = computeNeighbor(direction);
  if (target) {
    pendingSwitch = {id: target.id, until: Date.now() + 12000};
    optimisticBuffered(target.id);
  }
  applyOptimistic(target);
  try {
    const res = await fetch(direction > 0 ? '/api/switch/next' : '/api/switch/prev', {method: 'POST'});
    const data = await res.json();
    if (!data.ok) setActionMsg(t('common_error', {msg: data.error || t('common_unknown')}));
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  } finally {
    setSwitching(false);
  }
  refresh();
}

// Start/Stop des eingebauten Players (ersetzt die native <audio controls>-
// Leiste). player.play() muss synchron im Klick-Handler laufen (Autoplay-
// Regeln, siehe btn-play-stop auf der Musik-Seite). Stop entlädt die Quelle
// komplett statt nur zu pausieren, weil pause() bei einem Live-Stream
// weiter puffert und beim Fortsetzen veraltetes Audio spielt.
%%MEDIA_SESSION_JS%%
// Chromium (Chrome, Brave) verwirft Cover unter 71 px, unsere Logos haben
// höchstens 64 px. Deshalb im Browser vergrößern, auf ein quadratisches Bild.
const logoArtwork = new Map();  // Logo-Adresse -> Cover (Icon, wenn es nicht lädt)
function rememberArtwork(logo) {
  const known = logoArtwork.get(logo.src);
  if (!mediaSession || (known && known !== MEDIA_ICON)) return;
  const size = 256;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const scale = size / Math.max(logo.naturalWidth, logo.naturalHeight);
  const w = logo.naturalWidth * scale;
  const h = logo.naturalHeight * scale;
  try {
    canvas.getContext('2d').drawImage(logo, (size - w) / 2, (size - h) / 2, w, h);
    logoArtwork.set(logo.src, canvas.toDataURL());
  } catch (e) { logoArtwork.set(logo.src, MEDIA_ICON); }
}
function updateMediaSession(data) {
  if (!mediaSession || !data) return;
  // Ohne Quelle (nie gestartet oder gestoppt) gibt es nichts anzuzeigen.
  if (!wantPlaying && !audioEl.hasAttribute('src')) {
    setMediaMetadata(null);
    setMediaPosition(audioEl, null);
    return;
  }
  const song = data.now_playing_song;
  const tags = data.now_playing_tags;
  const release = data.release_info;
  // Im Player-Modus nennt current_name noch den letzten Radiosender.
  const station = (data.mode !== 'music' && data.current_name) || 'RadioSabbelNich';
  const source = song && song.title ? song
    : tags && tags.title ? tags
    : {title: data.radio_text || station};
  const logo = document.querySelector('#current .station-logo');
  setMediaMetadata({
    title: source.title,
    artist: source.artist || station,
    album: (release && release.album) || (tags && tags.album) || station,
    artwork: logo ? logoArtwork.get(logo.src) || logo.src : MEDIA_ICON,
  });
  setMediaPosition(audioEl, data.track_position);
}

const audioEl = document.getElementById('player');
let wantPlaying = false;   // Nutzer will hören, auch während neu verbunden wird
function updateStartStop() {
  const running = wantPlaying || !audioEl.paused;
  const btn = document.getElementById('btn-start-stop');
  btn.classList.toggle('running', running);
  const label = t(running ? 'idx_stop_title' : 'idx_start_title');
  btn.title = label;
  btn.setAttribute('aria-label', label);
  if (mediaSession) {
    // Wie der Knopf: beim Neuverbinden "playing", sonst böte das System
    // "play" an, das hier nichts tun darf.
    mediaSession.playbackState = running ? 'playing' : audioEl.hasAttribute('src') ? 'paused' : 'none';
    updateMediaSession(lastStatus);
  }
}
['play', 'pause', 'emptied'].forEach((ev) => audioEl.addEventListener(ev, updateStartStop));
document.getElementById('btn-start-stop').addEventListener('click', () => {
  if (wantPlaying || !audioEl.paused) {
    endStall('given_up');
    stopReconnect();
    heardAudio = false;
    audioEl.pause();
    audioEl.removeAttribute('src');
    audioEl.load();
    return;
  }
  if (!playerUrl) return;
  wantPlaying = true;
  reconnectTries = 0;
  connectPlayer();
});

// Stockt die Wiedergabe, erfährt das der Server (Ereignis playback_stall in der
// Lese-API). WLAN oder Mobilfunk weiß nur der Browser, und davon nur Chrome auf
// Android. Ohne Netz bleibt die Meldung im localStorage, bis es wieder geht.
const REPORT_KEY = 'playbackReports';
let stall = null;          // {at, connection, ...} solange es stockt
let heardAudio = false;    // das erste Puffern nach dem Start ist kein Aussetzer
let sendingReports = false;
function loadReports() {
  try { return JSON.parse(localStorage.getItem(REPORT_KEY)) || []; } catch (e) { return []; }
}
function storeReports(list) {
  try { localStorage.setItem(REPORT_KEY, JSON.stringify(list.slice(-50))); } catch (e) { /* privater Modus */ }
}
function connectionType() {
  return (navigator.connection && navigator.connection.type) || 'unknown';
}
function beginStall() {
  if (!heardAudio || stall) return;
  const c = navigator.connection || {};
  stall = {id: Date.now() + '-' + Math.random().toString(36).slice(2), at: Date.now(),
           connection: connectionType(), downlink_mbit: c.downlink, rtt_ms: c.rtt, online: navigator.onLine};
}
function endStall(outcome) {
  if (!stall) return;
  const {reconnected, ...s} = stall;
  stall = null;
  if (reconnected && outcome === 'recovered') outcome = 'reconnected';
  s.seconds = (Date.now() - s.at) / 1000;
  if (s.seconds < 0.3 && outcome === 'recovered') return;  // nicht hörbar
  s.outcome = outcome;
  s.connection_after = connectionType();
  storeReports([...loadReports(), s]);
  sendReports();
}
async function sendReports() {
  const batch = loadReports().slice(0, 20);
  if (sendingReports || !batch.length) return;
  sendingReports = true;
  try {
    const res = await fetch('/api/playback-report', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({reports: batch.map(({at, ...r}) =>
        ({...r, ago_seconds: Math.max(0, (Date.now() - at) / 1000)}))}),
    });
    if (res.ok || res.status === 400) {  // 400: käme auch beim nächsten Mal nicht an
      const done = new Set(batch.map((r) => r.id));
      storeReports(loadReports().filter((r) => !done.has(r.id)));
    }
  } catch (e) { /* kein Netz: der Zeitgeber versucht es wieder */ }
  sendingReports = false;
}
audioEl.addEventListener('waiting', beginStall);
audioEl.addEventListener('playing', () => {
  heardAudio = true;
  connectedAt = 0;
  reconnectTries = 0;
  endStall('recovered');
});
audioEl.addEventListener('pause', () => {
  // Chrome schickt auch bei Verbindungsende und nach einem Fehler ein pause.
  if (audioEl.ended || audioEl.error || reconnectTimer) return;
  stall = null;               // etwa ein Anruf: nicht gegen das Gerät anspielen
  stopReconnect();
});
audioEl.addEventListener('play', () => {  // auch über Kopfhörer oder Sperrbildschirm
  if (audioEl.src) wantPlaying = true;
  updateStartStop();
});
['ended', 'error'].forEach((ev) => audioEl.addEventListener(ev, scheduleReconnect));
// Seite geschlossen, während es stockt: Meldung wenigstens für später merken.
window.addEventListener('pagehide', () => endStall('given_up'));
window.addEventListener('online', sendReports);
setInterval(sendReports, 30000);
sendReports();


// Icecast trennt Hörer, die zu weit zurückliegen (langsamer Mobilfunk), und ein
// Netzwechsel kappt die Verbindung ebenfalls. Der Browser verbindet von sich aus
// nicht neu. `wantPlaying` bleibt gesetzt, bis der Nutzer oder das Gerät stoppt.
const RECONNECT_DELAYS = [1, 2, 4, 8, 15, 30];  // Sekunden, danach alle 30 s
const HANG_SECONDS = 20;   // so lange ohne Ton gilt die Verbindung als tot
let reconnectTimer = null;
let reconnectTries = 0;
let connectedAt = 0;       // Beginn des laufenden Verbindungsversuchs, 0 = Ton läuft
function connectPlayer() {
  clearTimeout(reconnectTimer);
  reconnectTimer = null;
  connectedAt = Date.now();
  audioEl.src = playerUrl;  // auch bei gleicher Adresse: verwirft den alten Puffer
  audioEl.play().catch((err) => {
    if (err.name !== 'NotAllowedError') return;  // Netzfehler meldet das error-Event
    // Ohne Nutzergeste nicht erlaubt: weitere Versuche brächten dasselbe.
    endStall('error');
    stopReconnect();
    setActionMsg(t('common_error', {msg: err.name}));
  });
  updateStartStop();
}
function scheduleReconnect() {
  if (!wantPlaying || reconnectTimer) return;
  beginStall();
  if (stall) stall.reconnected = true;
  setActionMsg(t('idx_connection_lost'));
  const delay = RECONNECT_DELAYS[Math.min(reconnectTries, RECONNECT_DELAYS.length - 1)];
  reconnectTries += 1;
  connectedAt = 0;
  reconnectTimer = setTimeout(connectPlayer, delay * 1000);
  updateStartStop();
}
function stopReconnect() {
  wantPlaying = false;
  clearTimeout(reconnectTimer);
  reconnectTimer = null;
  connectedAt = 0;
  updateStartStop();
}
// Bricht das Netz weg, bleibt die Verbindung oft einfach stehen, ohne Fehler.
setInterval(() => {
  const since = Math.max(connectedAt, stall ? stall.at : 0);
  if (wantPlaying && !reconnectTimer && since && Date.now() - since > HANG_SECONDS * 1000) scheduleReconnect();
}, 2000);
window.addEventListener('online', () => {
  if (reconnectTimer) connectPlayer();
});

document.getElementById('btn-mute').addEventListener('click', () => {
  audioEl.muted = !audioEl.muted;
  document.getElementById('btn-mute').setAttribute('aria-pressed', String(audioEl.muted));
});

document.getElementById('btn-prev-station').addEventListener('click', () => switchRelative(-1));
document.getElementById('btn-next-station').addEventListener('click', () => switchRelative(1));
// Über die Knöpfe statt direkt: click() auf einem gesperrten Knopf tut nichts.
// Start/Stopp ist ein Umschalter, deshalb vorher den Zustand prüfen.
setMediaActions({
  previoustrack: () => document.getElementById('btn-prev-station').click(),
  nexttrack: () => document.getElementById('btn-next-station').click(),
  play: () => { if (!wantPlaying && audioEl.paused) document.getElementById('btn-start-stop').click(); },
  pause: () => { if (wantPlaying || !audioEl.paused) document.getElementById('btn-start-stop').click(); },
});

function setActionMsg(text) {
  const el = document.getElementById('action-msg');
  el.textContent = text;
  setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, 5000);
}

// Zwei Icon-Buttons teilen sich denselben Modal-Dialog, kodieren aber
// unterschiedliche Adressen (Stream-URL fürs VLC-Icon, die Adresse dieser
// Seite selbst fürs Handy-Icon) -- qrModalUrl merkt sich, welche der
// beiden gerade angezeigt wird, damit der Kopieren-Knopf im Modal weiß,
// was er kopieren soll (statt hart an currentStreamUrl gebunden zu sein).
let qrModalUrl = '';

function closeQrModal() {
  document.getElementById('qr-modal').hidden = true;
}

function openQrModal(url, title) {
  if (!url || typeof qrcode !== 'function') return;
  qrModalUrl = url;
  const qr = qrcode(0, 'M');
  qr.addData(url);
  qr.make();
  document.getElementById('qr-code-container').innerHTML = qr.createSvgTag({cellSize: 5, margin: 4});
  document.getElementById('qr-modal-title').textContent = title;
  document.getElementById('qr-modal-url').textContent = url;
  document.getElementById('qr-modal').hidden = false;
}

// Nur EIN Icecast-Mount für die gesamte Rotation (siehe CLAUDE.md,
// "IcecastOutput besteht über Senderwechsel hinweg") -- der QR-Code
// kodiert also immer dieselbe currentStreamUrl, unabhängig davon, welcher
// Sender gerade läuft. Kein Bezug zur Senderliste nötig.
document.getElementById('btn-qr-vlc').addEventListener('click', () => {
  openQrModal(currentStreamUrl, t('idx_qr_vlc_modal_title'));
});

// location.origin statt einer fest einprogrammierten Adresse -- dieselbe
// Begründung wie beim eingebetteten Player oben: garantiert die Adresse,
// über die DIESER Browser die Seite gerade selbst erreicht, unabhängig von
// Hostname/Port des jeweiligen Deployments.
document.getElementById('btn-qr-phone').addEventListener('click', () => {
  openQrModal(location.origin + '/', t('idx_qr_phone_modal_title'));
});

document.getElementById('qr-modal-close').addEventListener('click', closeQrModal);
document.getElementById('qr-modal').addEventListener('click', (ev) => {
  if (ev.target.id === 'qr-modal') closeQrModal();
});
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') closeQrModal();
});
document.getElementById('qr-modal-copy').addEventListener('click', async () => {
  try {
    await copyToClipboard(qrModalUrl);
    setActionMsg(t('idx_address_copied'));
  } catch (e) {
    setActionMsg(t('idx_copy_failed', {msg: e.message}));
  }
});

document.getElementById('btn-zapping-error').addEventListener('click', async () => {
  try {
    const res = await fetch('/api/fingerprint/undo', {method: 'POST'});
    const data = await res.json();
    if (data.ok) {
      let msg = t('idx_clip_deleted') + (data.label ? (': ' + data.label) : '');
      if (data.switched_back_to) msg += t('idx_switched_back_to', {name: data.switched_back_to});
      setActionMsg(msg);
      setTimeout(refresh, 1000);
    } else {
      setActionMsg('– ' + data.error);
    }
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});

document.getElementById('btn-xmas').addEventListener('click', async () => {
  try {
    await fetch('/api/song/mark-christmas', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
    setActionMsg(t('idx_xmas_saved'));
    setTimeout(refresh, 800);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});

// Wie weit dieser Player dem Stream hinterherhinkt: geladen, aber noch nicht
// gespielt. null, wenn der Ton hier nicht läuft (VLC, anderes Gerät).
function playerDelay() {
  return mediaDelay(audioEl);
}

document.getElementById('btn-gesabbel').addEventListener('click', async () => {
  try {
    await fetch('/api/skip', {method: 'POST', headers: {'Content-Type': 'application/json'},
                              body: JSON.stringify({player_delay: playerDelay()})});
    setActionMsg(t('idx_zap_switching'));
    setTimeout(refresh, 1500);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});

document.getElementById('btn-mark-german').addEventListener('click', async () => {
  const songId = lastStatus && lastStatus.now_playing_tags && lastStatus.now_playing_tags.song_id;
  if (songId == null) return;
  try {
    const res = await fetch('/api/song/mark-german', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({song_id: songId, is_german: true}),
    });
    const data = await res.json();
    if (data.ok) {
      setActionMsg(t('idx_mark_german_saved'));
      setTimeout(refresh, 800);
    } else {
      setActionMsg('– ' + data.error);
    }
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});

// "Manuell benennen"-Modal: song_id kommt wie beim Deutsch-Button aus dem
// zuletzt empfangenen /api/status (lastStatus), nicht neu abgefragt -- die
// Erkennung selbst läuft unverändert im Hintergrund weiter, dieser Dialog
// überschreibt nur die DB-Zeile zur bereits bekannten song_id.
function closeManualEditModal() {
  document.getElementById('manual-edit-modal').hidden = true;
}

function openManualEditModal() {
  const npTags = lastStatus && lastStatus.now_playing_tags;
  const songId = npTags && npTags.song_id;
  if (songId == null) return;
  document.getElementById('manual-edit-title').value = npTags.title || '';
  document.getElementById('manual-edit-artist').value = npTags.artist || '';
  document.getElementById('manual-edit-year').value = npTags.year != null ? npTags.year : '';
  const err = document.getElementById('manual-edit-error');
  err.hidden = true;
  err.textContent = '';
  document.getElementById('manual-edit-modal').hidden = false;
}

document.getElementById('btn-manual-edit').addEventListener('click', openManualEditModal);
document.getElementById('manual-edit-modal-close').addEventListener('click', closeManualEditModal);
document.getElementById('manual-edit-cancel').addEventListener('click', closeManualEditModal);
document.getElementById('manual-edit-modal').addEventListener('click', (ev) => {
  if (ev.target.id === 'manual-edit-modal') closeManualEditModal();
});
document.addEventListener('keydown', (ev) => {
  if (ev.key === 'Escape') closeManualEditModal();
});

document.getElementById('manual-edit-save').addEventListener('click', async () => {
  const npTags = lastStatus && lastStatus.now_playing_tags;
  const songId = npTags && npTags.song_id;
  if (songId == null) return;
  const errEl = document.getElementById('manual-edit-error');
  const showErr = (msg) => { errEl.textContent = msg; errEl.hidden = false; };
  const title = document.getElementById('manual-edit-title').value.trim();
  const artist = document.getElementById('manual-edit-artist').value.trim();
  const yearRaw = document.getElementById('manual-edit-year').value.trim();
  if (!title || !artist) {
    showErr(t('idx_manual_edit_required_error'));
    return;
  }
  let year = null;
  if (yearRaw !== '') {
    year = parseInt(yearRaw, 10);
    if (!Number.isInteger(year) || yearRaw.length !== 4 || year < 1000 || year > 9999) {
      showErr(t('idx_manual_edit_year_error'));
      return;
    }
  }
  try {
    const res = await fetch('/api/song/manual-edit', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({song_id: songId, title, artist, year}),
    });
    const data = await res.json();
    if (data.ok) {
      closeManualEditModal();
      setActionMsg(t('idx_manual_edit_saved'));
      setTimeout(refresh, 800);
    } else {
      showErr(data.error);
    }
  } catch (e) {
    showErr(t('common_error', {msg: e.message}));
  }
});

document.getElementById('btn-resume').addEventListener('click', async () => {
  try {
    await fetch('/api/playback/resume', {method: 'POST'});  // Anzeige folgt per Long-Poll
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});

document.getElementById('btn-news-break-skip').addEventListener('click', async () => {
  try {
    await fetch('/api/news-break/skip', {method: 'POST'});
    setActionMsg(t('idx_news_break_skip_switching'));
    setTimeout(refresh, 1500);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});

document.getElementById('btn-filter-toggle').addEventListener('click', async () => {
  try {
    await fetch('/api/filter/toggle', {method: 'POST'});
    setActionMsg(t('idx_filter_switching'));
    setTimeout(refresh, 1200);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});

// Modus-Umschalter -- der eigentliche Übergang (Sender/Track stoppen, ggf.
// neu verbinden) läuft im Hauptloop und braucht einen Moment; die Buttons
// spiegeln den bestätigten Zustand erst über den nächsten /api/status-
// Poll/Long-Poll wider, kein optimistisches Umschalten hier (anders als
// beim Senderwechsel: ein falsch angenommener Modus wäre hier deutlich
// sichtbarer als ein falscher Sendername).
//
// redirectTo: die Musiksammlung-Steuerung (Play/Stop/Zurück/Nächster) lebt
// nur auf /musik, nicht hier -- ein Wechsel dorthin ohne Weiterleitung würde
// bloß den Radio-Sender pausieren, ohne dass auf dieser Seite irgendwo eine
// Bedienmöglichkeit für den neuen Modus sichtbar wird (wirkte bisher wie
// "Button ohne Funktion", siehe SESSION.md).
async function setMode(mode, redirectTo) {
  try {
    await fetch('/api/mode', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({mode}),
    });
    if (redirectTo) {
      location.href = redirectTo;
      return;
    }
    setActionMsg(t('idx_mode_switching'));
    setTimeout(refresh, 1200);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
}
document.getElementById('mode-radio-btn').addEventListener('click', () => setMode('radio'));
document.getElementById('mode-music-btn').addEventListener('click', () => setMode('music', '/musik'));

refresh();
longPollLoop();
%%UPDATE_JS%%
// Sicherheitsnetz zusätzlich zum Long-Poll oben: Bullshitometer/Hörerzahlen
// ändern sich auch ohne Versionssprung (kein request/pop-Ereignis), und
// falls der Long-Poll je hängen bleibt (Proxy/Browser-Eigenheiten), holt
// das hier trotzdem regelmäßig den aktuellen Stand. 1000ms statt vormals
// 3000ms -- passt zur tatsächlichen 1Hz-Produktionsrate der Analysewerte
// im Hauptloop (WINDOW_SECONDS), schnelleres Pollen brächte für die Werte
// selbst nichts, macht die Oberfläche insgesamt aber spürbar reaktionsschneller.
setInterval(refresh, 1000);
// VU-Meter-Animation (siehe vuTick()/vuQueue oben), unabhängig vom
// Status-Polling -- läuft die Queue mal leer, tut der Tick einfach nichts.
setInterval(vuTick, 100);

// PWA: Service Worker fürs Offline-Fallback der Oberflächen-Hülle (siehe
// sw.js) -- Registrierung selbst ist Voraussetzung für "Zum Home-Bildschirm
// hinzufügen" unter Chrome/Android, nicht nur fürs Offline-Verhalten.
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((e) => {
      console.warn('Service-Worker-Registrierung fehlgeschlagen:', e);
    });
  });
}

// Config-Seite als Fenster ÜBER dieser Seite öffnen: ein echter Seitenwechsel
// würde das <audio>-Element entladen, das Radio verstummte. Der Eintrag im
// Verlauf sorgt dafür, dass auch die Zurück-Taste (Handy) nur das Fenster
// schließt.
let configFrame = null;
function removeConfigFrame() {
  if (!configFrame) return;
  // Eine Probe endet mit der Config-Seite. Von hier aus, weil Anfragen des
  // Rahmens (auch sendBeacon) verloren gehen, sobald er entfernt wird.
  const takeProbe = configFrame.contentWindow && configFrame.contentWindow.takeProbe;
  if (takeProbe && takeProbe()) fetch('/api/config/probe/stop', {method: 'POST'}).catch(() => {});
  configFrame.remove();
  configFrame = null;
  document.body.style.overflow = '';
  refresh();
}
window.closeConfig = () => history.back();
window.addEventListener('popstate', removeConfigFrame);
document.querySelectorAll('.gear-link').forEach((link) => link.addEventListener('click', (ev) => {
  if (ev.button !== 0 || ev.ctrlKey || ev.metaKey || ev.shiftKey) return;  // "in neuem Tab" bleibt
  ev.preventDefault();
  if (configFrame) return;
  configFrame = document.createElement('iframe');
  configFrame.className = 'config-frame';
  configFrame.src = link.getAttribute('href');
  configFrame.title = link.getAttribute('aria-label');
  document.body.appendChild(configFrame);
  document.body.style.overflow = 'hidden';
  history.pushState({config: true}, '');
}));
</script>
</body>
</html>
"""


_MUSIC_PAGE_HTML = """<!doctype html>
<html lang="%%LANG%%" dir="%%DIR%%">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RadioSabbelNich — Player</title>
<link rel="icon" href="/favicon.ico">
<meta name="theme-color" content="#1abc9c">
<style>
  :root { color-scheme: light dark; }
  body {
    font-family: system-ui, -apple-system, sans-serif;
    max-width: 640px; margin: 2rem auto; padding: 0 1rem;
  }
  img.banner { width: 100%; height: auto; display: block; border-radius: .5rem; margin-bottom: 1rem; }
  .version-tag { text-align: center; font-size: .7rem; color: #888; margin: -.6rem 0 1rem; }
  .mode-toggle { display: flex; gap: .5rem; margin-bottom: 1.2rem; }
  .mode-toggle button {
    flex: 1; padding: .6rem; font-size: .95rem; font-weight: 600;
    border-radius: .5rem; border: 1px solid #999; background: none;
    color: inherit; cursor: pointer; opacity: .55;
  }
  .mode-toggle button.active {
    border-color: #1abc9c; background: #1abc9c1a; opacity: 1;
  }
  /* Bilder nur auf Deutsch (Schrift im Bild), sonst Text. */
  .mode-toggle img:not(:lang(de)) { display: none; }
  .nav-text:lang(de) { display: none; }
  .mode-toggle img:lang(de) {
    display: block; width: 6rem; height: auto; margin: 0 auto;
    transition: transform .08s ease, filter .2s ease;
  }
  .mode-toggle button:not(.active) img { filter: grayscale(1) opacity(.8); }
  .mode-toggle button.active img { filter: drop-shadow(0 0 7px #1e90ff); }
  .mode-toggle button:active img { transform: scale(.95); }
  .mode-toggle button:focus-visible { outline: 3px solid #1abc9c; outline-offset: 2px; }
  @media (hover: hover) {
    .mode-toggle button:hover img { filter: brightness(1.18); }
    .mode-toggle button:not(.active):hover img { filter: grayscale(.4); }
  }
  h1 {
    font-size: 1.3rem; text-align: center; padding: .8rem; border-radius: .5rem;
    background: #1abc9c1a; border: 1px solid #1abc9c;
  }
  #root-path-box {
    padding: .75rem 1rem; border-radius: .5rem; background: #eee; margin-top: 1rem;
    font-size: .85rem; word-break: break-all;
  }
  #root-path-box a { font-size: .8rem; }
  @media (prefers-color-scheme: dark) { #root-path-box { background: #2a2a2a; } }
  .category-group { margin-top: 1.2rem; }
  .category-group-heading {
    font-size: .75rem; text-transform: uppercase; letter-spacing: .03em;
    color: #888; margin-bottom: .35rem;
  }
  .category-row { display: flex; flex-wrap: wrap; gap: .5rem; }
  /* Seit Phase 3 (music_bpm.py) sind alle sechs Kategorie-/Favoriten-
     Buttons echte Query-Buttons (music_query.py), keine reinen
     Platzhalter mehr -- eine "disabled/ausgegraut"-Variante gibt es in
     dieser Reihe deshalb nicht mehr, gleiche Akzentfarbe wie Play/Stop
     und Zurück/Nächster. */
  .category-row button {
    flex: 1 1 28%; padding: .6rem .4rem; font-size: .85rem; border-radius: .4rem;
    border: 1px solid #1abc9c; background: #1abc9c1a; color: inherit; cursor: pointer;
  }
  .category-row button:active { background: #1abc9c33; }
  #player { display: none; }
  .change-path-btn {
    display: inline-block; margin-top: .5rem; padding: .45rem .9rem; font-size: .85rem;
    border-radius: .4rem; border: 1px solid #1abc9c; background: #1abc9c1a;
    color: inherit; text-decoration: none; cursor: pointer;
  }
  .change-path-btn:active { background: #1abc9c33; }
  .play-stop-row { text-align: center; margin-top: 1.5rem; }
  #btn-play-stop {
    width: 6.5rem; height: 6.5rem; border-radius: 50%; font-size: 2.4rem;
    border: 3px solid #1abc9c; background: #1abc9c1a; color: inherit; cursor: pointer;
    display: inline-flex; align-items: center; justify-content: center;
  }
  #btn-play-stop:active { background: #1abc9c33; }
  #btn-play-stop:disabled { opacity: .4; cursor: default; }
  .zap-nav { display: flex; gap: .6rem; margin-top: 1.2rem; }
  .zap-nav button {
    flex: 1; padding: 1rem .5rem; font-size: 1.1rem; font-weight: 600;
    border-radius: .6rem; border: 1px solid #1abc9c; background: #1abc9c1a;
    color: inherit; cursor: pointer; min-height: 3.2rem;
  }
  .zap-nav button:active { background: #1abc9c33; }
  .zap-nav button:disabled { opacity: .5; cursor: default; }
  #track-status { text-align: center; font-size: .9rem; color: #888; margin-top: 1rem; min-height: 1.2em; }
  #track-title { text-align: center; font-size: 1rem; font-weight: 600; margin-top: .3rem; min-height: 1.2em; }
  #track-title:empty { display: none; }
  #track-subtitle { text-align: center; font-size: .85rem; color: #888; min-height: 1.1em; }
  #track-subtitle:empty { display: none; }
  #action-msg { font-size: .85rem; margin-top: .4rem; min-height: 1.2em; color: #888; text-align: center; }
  a.config-link { display: inline-block; margin-top: 1.5rem; font-size: .9rem; }
  /* Gleiches Bar-Meter-Muster wie auf "/" (dort ausführlich, siehe
     Kommentare dort) -- hier nur das VU-Meter, kein Bullshitometer/STT
     (keine Sprache-Klassifikation im Musik-Modus). */
  .meter-wrap { margin-top: 1.2rem; }
  .meter-label {
    display: flex; justify-content: space-between; font-size: .8rem; color: #888;
    margin-bottom: .3rem;
  }
  .meter-track {
    height: 1rem; border-radius: .6rem; background: #8882; overflow: hidden;
    border: 1px solid #8884;
  }
  .meter-fill {
    height: 100%; width: 0%; background: #2ecc71;
    transition: width .5s ease, background-color .5s ease, opacity .3s ease;
  }
  .meter-wrap.paused .meter-fill { opacity: .3; }
  #vu-meter-fill { transition: width .08s linear, background-color .08s linear; }
</style>
</head>
<body>
<div class="version-tag">%%VERSION%%</div>
%%UPDATE_BANNER%%
%%USAGE_DIALOG%%
<div class="mode-toggle">
  <button id="mode-radio-btn" title="Radio" data-i18n-title="mode_radio_alt">
    <img class="nav-img" src="/icon-radio.webp?v=2" alt="Radio" data-i18n-alt="mode_radio_alt" width="256" height="246">
    <span class="nav-text" data-i18n="mode_radio_btn">📻 Radio</span>
  </button>
  <button id="mode-music-btn" title="Player" data-i18n-title="mode_music_alt">
    <img class="nav-img" src="/icon-player.webp?v=2" alt="Player" data-i18n-alt="mode_music_alt" width="256" height="246">
    <span class="nav-text" data-i18n="mode_music_btn">🎵 Player</span>
  </button>
</div>
<h1 data-i18n="music_heading">🎵 Player</h1>

<div id="root-path-box">
  <div data-i18n="music_root_label">Musik-Ordner:</div>
  <strong id="root-path">–</strong><br>
  <a class="change-path-btn" href="/config" data-i18n="music_root_change_link">Pfad ändern</a>
</div>

<!-- Kein <audio controls> hier -- der eine große Play/Stop-Button unten ist
     der einzige sichtbare Play-Knopf (siehe applyStatus(): das Element hier
     folgt automatisch dem musicActive-Status, statt ein zweites, eigenes
     Play/Pause zu zeigen, das dem großen Button in die Quere kommen würde). -->
<audio id="player" preload="none"></audio>

<!-- Kategorie-/Favoriten-Buttons (Phase 2, music_query.py): rock/klassik
     Queen/Pavarotti/rock/klassik lösen eine echte Query gegen
     music_library.db aus (Artist-/Genre-Teilstring-Match, siehe
     music_query.py). schnell/langsam seit Phase 3 (music_bpm.py) über
     die "bpm"-Spalte -- Schwellwerte in music_query.py
     (FAST_BPM_MIN/SLOW_BPM_MAX). -->
<div class="category-group">
  <div class="category-group-heading" data-i18n="music_categories_heading">Kategorien</div>
  <div class="category-row">
    <button class="music-query-btn" data-query-type="tempo" data-query-value="fast" disabled>schnell</button>
    <button class="music-query-btn" data-query-type="tempo" data-query-value="slow" disabled>langsam</button>
    <button class="music-query-btn" data-query-type="genre" data-query-value="rock" disabled>rock</button>
    <button class="music-query-btn" data-query-type="genre" data-query-value="klassik" disabled>klassik</button>
  </div>
</div>
<div class="category-group">
  <div class="category-group-heading" data-i18n="music_favorites_heading">Favoriten</div>
  <div class="category-row">
    <button class="music-query-btn" data-query-type="artist" data-query-value="Queen" disabled>Queen</button>
    <button class="music-query-btn" data-query-type="artist" data-query-value="Pavarotti" disabled>Pavarotti</button>
  </div>
</div>

<div class="play-stop-row">
  <!-- disabled per Default: verhindert einen Klick, bevor der erste
       refresh() (siehe Skript unten) player.src gesetzt hat -- sonst
       wirft player.play() ein NotSupportedError (leere Quelle), live
       reproduziert bei einem schnellen Klick direkt nach der Navigation
       von "/" auf "/musik" (siehe SESSION.md). applyStatus() aktiviert
       den Knopf wieder, NACHDEM player.src gesetzt ist. -->
  <button id="btn-play-stop" title="Play" data-i18n-title="music_play_title" disabled>▶</button>
</div>
<div class="zap-nav">
  <button id="btn-prev-track" title="Vorheriger Track" data-i18n-title="music_prev_title" disabled>⏮</button>
  <button id="btn-next-track" title="Nächster Track" data-i18n-title="music_next_title" disabled>⏭</button>
</div>
<div id="track-status"></div>
<!-- Zwei-Zeilen-Tag-Anzeige (seit 2026-08-15, siehe audio_tags.py):
     Titel & Interpret / Album & Jahr, format-übergreifend via mutagen.
     Bleibt leer -> per :empty ausgeblendet, wenn nichts läuft. -->
<div id="track-title"></div>
<div id="track-subtitle"></div>

<div id="vu-meter-wrap" class="meter-wrap">
  <div class="meter-label">
    <span data-i18n="idx_vu_meter_label">🔊 Pegel</span>
    <span id="vu-meter-pct">–</span>
  </div>
  <div class="meter-track">
    <div id="vu-meter-fill" class="meter-fill"></div>
  </div>
</div>

<div id="action-msg"></div>

<a class="config-link" href="/"><span class="back-arrow" aria-hidden="true">←</span> <span data-i18n="music_back_link">zurück zum Radio-Player</span></a>

<script>
const LANG = "%%LANG%%";
const LOCALE = "%%LOCALE%%";
const I18N = %%I18N_JSON%%;
function t(key, vars) {
  let s = (I18N && I18N[key]) || key;
  // Rechts-nach-links: eingesetzte Werte (Sendernamen, Pfade, Zahlen) als
  // eigenen Textlauf kapseln, sonst wandern Klammern und Satzzeichen.
  const rtl = document.documentElement.dir === 'rtl';
  if (vars) for (const k in vars) s = s.split('{' + k + '}').join(rtl ? '\u2068' + vars[k] + '\u2069' : vars[k]);
  return s;
}
function applyStaticI18n() {
  document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.getAttribute('data-i18n')); });
  document.querySelectorAll('[data-i18n-title]').forEach((el) => { el.title = t(el.getAttribute('data-i18n-title')); });
  document.querySelectorAll('[data-i18n-alt]').forEach((el) => { el.alt = t(el.getAttribute('data-i18n-alt')); });
}
applyStaticI18n();

let lastVersion = 0;
let musicActive = false;
let playerSrcSet = false;

// VU-Meter-Animation: identisches Muster wie auf "/" (dort ausführlich
// begründet) -- eigene Kopie hier, weil diese Seite ein komplett
// separates Template ist, kein gemeinsamer Code mit "/".
let vuQueue = [];

function vuLevelToStyle(dbfs) {
  const pct = Math.max(0, Math.min(100, Math.round((dbfs + 50) / 50 * 100)));
  const hue = Math.max(0, 120 - pct * 1.2);
  return {pct, color: `hsl(${hue}, 70%, 45%)`};
}

function vuTick() {
  const fill = document.getElementById('vu-meter-fill');
  const pctLabel = document.getElementById('vu-meter-pct');
  if (!fill || vuQueue.length === 0) return;
  const dbfs = vuQueue.shift();
  const style = vuLevelToStyle(dbfs);
  fill.style.width = style.pct + '%';
  fill.style.backgroundColor = style.color;
  pctLabel.textContent = Math.round(dbfs) + ' dBFS';
}

function setActionMsg(text, ms) {
  const el = document.getElementById('action-msg');
  el.textContent = text;
  setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, ms || 5000);
}

// Diagnose für "Anzeige sagt 'läuft', aber kein Ton" (siehe SESSION.md):
// bisher wurden sowohl play()-Ablehnungen als auch Lade-/Netzwerkfehler
// des <audio>-Elements lautlos verschluckt (.catch(() => {})) -- dadurch
// war von außen nicht unterscheidbar, ob der Browser Autoplay blockiert,
// die Stream-URL/das TLS-Zertifikat nicht geladen werden konnte, oder
// etwas anderes schiefging. Beides jetzt sichtbar (Action-Feld + Konsole),
// 15s statt der üblichen 5s, weil das Melden eines Fehlers länger dauert
// als das Lesen eines normalen Kurzhinweises.
document.getElementById('player').addEventListener('error', () => {
  const err = document.getElementById('player').error;
  const msg = 'Audio-Ladefehler' + (err ? ' (Code ' + err.code + ')' : '');
  console.error(msg, err, 'src=', document.getElementById('player').src);
  setActionMsg(msg, 15000);
});

%%MEDIA_SESSION_JS%%
// Cover aus den Musikdateien haben keinen Endpunkt, deshalb immer das Icon.
// Die Quelle bleibt hier auch nach Stop gesetzt, also nie ganz räumen.
function updateMediaSession(music, track) {
  const tags = music.active ? music.tags || {} : {};
  setMediaMetadata({
    title: (music.active && (tags.title || music.label || music.file)) || 'RadioSabbelNich',
    artist: tags.artist || '',
    album: tags.album || '',
    artwork: MEDIA_ICON,
  });
  setMediaPosition(document.getElementById('player'), track);
}
['play', 'pause'].forEach((ev) => document.getElementById('player').addEventListener(ev, (e) => {
  if (mediaSession) mediaSession.playbackState = e.target.paused ? 'paused' : 'playing';
}));

async function refresh() {
  let data;
  try {
    const res = await fetch('/api/status');
    data = await res.json();
  } catch (e) {
    return;
  }
  applyStatus(data);
}

// Gleiches Long-Poll-Fast-Path-Muster wie die Player-Seite (siehe dortige
// Begründung) -- derselbe /api/status/wait-Endpoint, kein eigener nötig.
async function longPollLoop() {
  for (;;) {
    try {
      const res = await fetch('/api/status/wait?version=' + lastVersion);
      const data = await res.json();
      applyStatus(data);
    } catch (e) {
      await new Promise(r => setTimeout(r, 2000));
    }
  }
}

function applyStatus(data) {
  lastVersion = data.version || 0;
  const musicMode = data.mode === 'music';
  document.getElementById('mode-radio-btn').classList.toggle('active', !musicMode);
  document.getElementById('mode-music-btn').classList.toggle('active', musicMode);

  // Gleiche Player-Quelle-Logik wie auf der Radio-Seite (dort ausführlich
  // begründet: nur einmal setzen, Schema/Port als Paar wählen wegen
  // HTTP/HTTPS auf unterschiedlichen Icecast-Ports) -- Musiksammlung-Modus
  // sendet über denselben Icecast-Mount, nur eben andere Quelle.
  if (!playerSrcSet && data.stream_port && data.stream_mount) {
    const pageIsHttps = location.protocol === 'https:';
    const useSsl = pageIsHttps && data.stream_ssl_port;
    const streamScheme = useSsl ? 'https:' : 'http:';
    const streamPort = useSsl ? data.stream_ssl_port : data.stream_port;
    document.getElementById('player').src =
      streamScheme + '//' + location.hostname + ':' + streamPort + data.stream_mount;
    playerSrcSet = true;
  }

  // Host-Pfad (aus .env, siehe host_paths in webui.py) bevorzugt vor dem
  // Container-Pfad -- Letzterer (/app/music_library/...) ist zwar korrekt,
  // aber für den Nutzer bedeutungslos, der kennt nur seinen echten
  // NAS/Host-Pfad. Fallback auf den Container-Pfad nur, falls host_paths
  // beim Start nicht mitgegeben wurde (siehe cfg_host_path_unknown-Fall
  // auf der Config-Seite).
  document.getElementById('root-path').textContent =
    (data.music_library_paths || []).join(', ') || t('common_unknown');

  const m = data.music || {active: false, file: null, label: null, index: -1, total: 0, tags: null};
  musicActive = !!m.active;
  updateMediaSession(musicMode ? m : {active: false}, musicMode ? data.track_position : null);

  // Einziger sichtbarer Play/Pause-Knopf ist der große Button unten --
  // das <audio>-Element (ohne "controls", siehe HTML oben) folgt dessen
  // Zustand hier automatisch, statt selbst ein zweites, unabhängiges
  // Play/Pause anzubieten. Vorher gab es zwei Play-Knöpfe (großer Button
  // fürs Backend + nativer Player-Button fürs Zuhören), die sich nicht
  // kannten -- Klick auf den einen ließ den anderen unverändert.
  const player = document.getElementById('player');
  if (musicMode && musicActive) {
    // Nur zur Diagnose auf der Konsole geloggt (kein setActionMsg) --
    // dieser Aufruf läuft bei jedem Status-Poll (bis zu alle paar
    // Sekunden), ohne Nutzer-Geste blockiert der Browser ihn evtl.
    // erwartungsgemäß; die Klick-Handler unten sind die Stelle, die dem
    // Nutzer tatsächlich etwas melden soll.
    if (player.paused) player.play().catch((err) => console.warn('applyStatus(): player.play() abgelehnt:', err));
  } else if (!player.paused) {
    player.pause();
  }

  const playBtn = document.getElementById('btn-play-stop');
  playBtn.textContent = musicActive ? '⏹' : '▶';
  playBtn.title = musicActive ? t('music_stop_title') : t('music_play_title');
  playBtn.disabled = !musicMode;

  document.getElementById('btn-prev-track').disabled = !musicMode || !musicActive;
  document.getElementById('btn-next-track').disabled = !musicMode || !musicActive;
  // Query-Buttons (Phase 2) nur im Musiksammlung-Modus klickbar -- gleiches
  // Gating wie der große Play/Stop-Button oben.
  document.querySelectorAll('.music-query-btn').forEach((btn) => { btn.disabled = !musicMode; });

  const statusEl = document.getElementById('track-status');
  if (!musicMode) {
    statusEl.textContent = t('music_switch_hint');
  } else if (musicActive && m.file) {
    // label ("Artist – Titel") hat Vorrang vor dem reinen Dateinamen, wenn
    // aus einer Query-Wiedergabe bekannt (Phase 2) -- sonst wie bisher.
    statusEl.textContent = t('music_now_playing', {file: m.label || m.file, index: m.index + 1, total: m.total});
  } else {
    statusEl.textContent = t('music_idle');
  }

  // Zwei-Zeilen-Tag-Anzeige (seit 2026-08-15) -- m.tags ist nur gesetzt,
  // solange ein Track läuft (siehe set_music_status() in webui.py),
  // sonst null -> beide Zeilen leer, per :empty ausgeblendet. Gleiche
  // Formatierung wie auf "/" (dort ausführlich begründet).
  const tags = musicActive ? m.tags : null;
  document.getElementById('track-title').textContent =
    tags ? (tags.artist ? `${tags.artist} – ${tags.title}` : tags.title) : '';
  document.getElementById('track-subtitle').textContent =
    tags ? (tags.album && tags.year ? `${tags.album} (${tags.year})` : (tags.album || (tags.year ? String(tags.year) : ''))) : '';

  // VU-Meter: siehe vuTick()/vuQueue oben, gleiches Muster wie auf "/".
  // Grau/leer, solange kein Track läuft.
  const vuWrap = document.getElementById('vu-meter-wrap');
  if (!musicActive) {
    vuWrap.classList.add('paused');
    vuQueue = [];
    document.getElementById('vu-meter-fill').style.width = '0%';
    document.getElementById('vu-meter-pct').textContent = '–';
  } else {
    vuWrap.classList.remove('paused');
    if (Array.isArray(data.audio_levels_dbfs) && data.audio_levels_dbfs.length) {
      vuQueue = data.audio_levels_dbfs.slice();
    }
  }
}

// redirectTo: die Radio-Sender-Steuerung lebt nur auf "/", nicht hier --
// symmetrisch zum entsprechenden Wechsel auf der Player-Seite (siehe dort).
async function setMode(mode, redirectTo) {
  try {
    await fetch('/api/mode', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({mode}),
    });
    if (redirectTo) {
      location.href = redirectTo;
      return;
    }
    setActionMsg(t('idx_mode_switching'));
    setTimeout(refresh, 1200);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
}
document.getElementById('mode-radio-btn').addEventListener('click', () => setMode('radio', '/'));
document.getElementById('mode-music-btn').addEventListener('click', () => setMode('music'));

document.getElementById('btn-play-stop').addEventListener('click', async () => {
  // player.play() MUSS synchron hier im Klick-Handler passieren (echte
  // Nutzer-Geste), noch VOR dem await fetch() -- sonst bleibt das spätere
  // programmatische player.play() aus applyStatus() (ausgelöst vom
  // asynchronen Status-Poll, keine Nutzer-Geste mehr) auf einem frischen
  // Origin ohne Autoplay-Freigabe stumm blockiert (.catch() dort
  // verschluckt den Fehler, siehe applyStatus() oben) -- reproduziert:
  // Wiedergabe lief laut Backend/Icecast einwandfrei, aber ohne vorherigen
  // manuellen Play-Klick auf "/" (der das Origin für Audio "freischaltet")
  // blieb der Browser auf /musik stumm.
  if (!musicActive) {
    document.getElementById('player').play().catch((err) => {
      console.error('btn-play-stop: player.play() abgelehnt:', err);
      setActionMsg('Wiedergabe blockiert (' + err.name + ')', 15000);
    });
  }
  try {
    await fetch(musicActive ? '/api/music/stop' : '/api/music/play', {method: 'POST'});
    setTimeout(refresh, 800);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});
document.getElementById('btn-prev-track').addEventListener('click', async () => {
  try {
    await fetch('/api/music/prev', {method: 'POST'});
    setTimeout(refresh, 800);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});
document.getElementById('btn-next-track').addEventListener('click', async () => {
  try {
    await fetch('/api/music/next', {method: 'POST'});
    setTimeout(refresh, 800);
  } catch (e) {
    setActionMsg(t('common_error', {msg: e.message}));
  }
});
// Über die Knöpfe statt direkt: click() auf einem gesperrten Knopf tut nichts.
// Der Umschalter richtet sich nach musicActive, also muss es die Prüfung auch.
setMediaActions({
  previoustrack: () => document.getElementById('btn-prev-track').click(),
  nexttrack: () => document.getElementById('btn-next-track').click(),
  play: () => {
    if (!musicActive && document.getElementById('player').paused) document.getElementById('btn-play-stop').click();
  },
  pause: () => { if (musicActive) document.getElementById('btn-play-stop').click(); },
});
// Kategorie-/Favoriten-Buttons (Phase 2, music_query.py) -- derselbe
// /api/music/play-Endpoint wie der große Play-Button oben, nur mit
// zusätzlichem "query"-Body. Der Server antwortet bei 0 Treffern sofort
// mit ok:false (kein Request geht an den Hauptloop, siehe webui.py/
// _handle_music_play()) -- die Fehlermeldung landet 1:1 im Action-Feld.
document.querySelectorAll('.music-query-btn').forEach((btn) => {
  btn.addEventListener('click', async () => {
    // Gleicher Grund wie beim großen Play-Button oben: player.play() muss
    // synchron als Teil dieser Nutzer-Geste passieren, sonst bleibt die
    // Wiedergabe auf einem frischen Origin stumm.
    document.getElementById('player').play().catch((err) => {
      console.error('music-query-btn: player.play() abgelehnt:', err);
      setActionMsg('Wiedergabe blockiert (' + err.name + ')', 15000);
    });
    const query = {type: btn.dataset.queryType, value: btn.dataset.queryValue};
    try {
      const res = await fetch('/api/music/play', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({query}),
      });
      const data = await res.json();
      setActionMsg(data.ok ? '' : (data.error || t('music_query_failed')));
      setTimeout(refresh, 800);
    } catch (e) {
      setActionMsg(t('common_error', {msg: e.message}));
    }
  });
});

refresh();
longPollLoop();
%%UPDATE_JS%%
setInterval(refresh, 1000);
setInterval(vuTick, 100);
</script>
</body>
</html>
"""


_CONFIG_PAGE_HTML = """<!doctype html>
<html lang="%%LANG%%" dir="%%DIR%%">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RadioSabbelNich — Sender verwalten</title>
<link rel="icon" href="/favicon.ico">
<style>
  :root { color-scheme: light dark; }
  body {
    font-family: system-ui, -apple-system, sans-serif;
    max-width: 720px; margin: 0 auto; padding: 0 1rem 4rem;
  }
  [hidden] { display: none !important; }
  .topbar {
    position: sticky; top: 0; z-index: 10; background: Canvas;
    border-bottom: 1px solid #8884; padding-top: .5rem;
  }
  .topbar-row { display: flex; align-items: center; flex-wrap: wrap; gap: .3rem .6rem; }
  .topbar img.banner { height: 2rem; width: auto; border-radius: .3rem; }
  .topbar h1 { font-size: 1.05rem; margin: 0; }
  .version-tag { font-size: .7rem; color: #888; }
  a.back { margin-inline-start: auto; font-size: .9rem; }
  .tabs, .subtabs { display: flex; gap: .2rem; overflow-x: auto; scrollbar-width: none; }
  .tabs { margin-top: .4rem; }
  .tabs button, .subtabs button {
    flex-shrink: 0; background: none; border: 0; border-bottom: 3px solid transparent;
    color: inherit; font: inherit; font-size: .9rem; padding: .45rem .7rem; cursor: pointer;
  }
  .tabs button[aria-selected=true], .subtabs button[aria-selected=true] {
    border-bottom-color: #2a7a4a; font-weight: 600;
  }
  .subtabs { border-bottom: 1px solid #8884; margin-bottom: .8rem; }
  .card {
    position: relative; margin-top: 1rem; padding: 1rem; border: 1px solid #8884; border-radius: .5rem;
  }
  .card-head { display: flex; align-items: center; flex-wrap: wrap; gap: .5rem; }
  .card-head h2 { font-size: 1.05rem; margin: 0; }
  .card > .card-head { padding-inline-end: 2rem; }
  .desc { font-size: .85rem; color: #888; margin: .3rem 0 .6rem; }
  details.info { margin: 0 0 .6rem; }
  details.info:not([open]) { margin: 0; }
  details.info summary {
    cursor: pointer; list-style: none; display: inline-block; color: #888;
    font-size: 1.1rem; padding: 0 .2rem;
  }
  /* In Karten sitzt das ⓘ oben rechts, damit es keine eigene Zeile kostet. */
  .card > details.info > summary { position: absolute; top: .8rem; inset-inline-end: .8rem; }
  details.info summary::-webkit-details-marker { display: none; }
  details.info[open] summary { color: inherit; }
  .hint { font-size: .8rem; color: #888; margin: .3rem 0; }
  .badge {
    display: inline-block; font-size: .7rem; font-weight: 600; padding: .05rem .4rem;
    border-radius: .3rem; background: #8882; color: #888; white-space: nowrap;
  }
  .badge.restart { background: #c8801f33; color: inherit; }
  /* Lange Host-Pfade haben sonst eine riesige Mindestbreite und schieben in
     den längeren Sprachen die ganze Seite auf dem Handy seitlich. */
  .mount-line { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: .5rem; }
  .mount-line > * { min-width: 0; overflow-wrap: anywhere; }
  .card form { display: grid; gap: .6rem; }
  /* minmax(0, …): lange Wörter ("Betrouwbaarheidsdrempel") brechen um,
     statt die Spalte über den Handyrand zu schieben. */
  .card label, dialog label { display: grid; grid-template-columns: minmax(0, 1fr); min-width: 0;
    overflow-wrap: break-word; gap: .25rem; font-size: .9rem; }
  .card label.checkbox, dialog label.checkbox { display: flex; align-items: center; gap: .4rem; }
  .lang-choices {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(11rem, 1fr)); gap: .4rem;
    border: 0; margin: 0; padding: 0;
  }
  .lang-choices legend { font-size: .9rem; margin-bottom: .25rem; padding: 0; }
  .card label.lang-choice {
    display: flex; align-items: center; gap: .45rem; padding: .45rem .55rem;
    border: 1px solid #999; border-radius: .4rem; cursor: pointer;
  }
  .card label.lang-choice:has(input:checked) { border-color: #1abc9c; background: #1abc9c26; }
  .lang-choice img { border: 1px solid #8888; object-fit: cover; }
  input, select, textarea { font: inherit; font-size: .95rem; box-sizing: border-box; }
  .card input:not([type=checkbox]):not([type=radio]), .card form select, .card textarea,
  dialog input:not([type=checkbox]), dialog select {
    padding: .45rem; width: 100%; min-width: 0;
  }
  .grid2 {
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .6rem; align-items: end;
  }
  button { cursor: pointer; }
  .card button, dialog button { font-size: .9rem; padding: .45rem .9rem; }
  .card form button[type=submit], dialog form button[type=submit] { justify-self: start; }
  .folder-list { list-style: none; margin: 0 0 .4rem; padding: 0; }
  .folder-list li { display: flex; align-items: center; gap: .5rem; padding: .35rem 0; border-bottom: 1px solid #8884; }
  .folder-list span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .folder-list small { display: block; opacity: .8; }
  .folder-list .bad small { font-weight: bold; opacity: 1; }
  .card .folder-list button { flex: none; width: auto; min-width: 2.4rem; margin: 0; padding: .35rem .6rem; }
  .folder-browser { border: 1px solid #8884; border-radius: .4rem; padding: .5rem; }
  .folder-browser-breadcrumb { font-size: .85rem; margin-bottom: .4rem; }
  .folder-browser-breadcrumb a { cursor: pointer; text-decoration: underline; }
  .folder-browser-list { display: flex; flex-wrap: wrap; gap: .4rem; max-height: 8rem; overflow-y: auto; }
  .card .folder-browser-list button {
    font-size: .85rem; padding: .3rem .6rem; border-radius: .3rem; border: 1px solid #999;
    background: none; color: inherit;
  }
  /* Senderliste */
  h3.category-header {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap;
    gap: .5rem; font-size: .95rem; margin: 1.2rem 0 .2rem;
  }
  details.category-details { margin-top: 1.2rem; }
  details.category-details summary { cursor: pointer; font-weight: 600; font-size: .95rem; }
  .card .disable-all-btn {
    font-size: .75rem; font-weight: normal; padding: .2rem .5rem; margin-inline-start: auto;
    border-radius: .4rem; border: 1px solid #999; background: none; color: inherit;
  }
  table.station-table {
    width: 100%; table-layout: fixed; border-collapse: collapse; font-size: .9rem;
  }
  table.station-table th {
    text-align: start; font-size: .7rem; font-weight: normal; color: #888; padding: .2rem .3rem;
  }
  table.station-table td {
    padding: .3rem; border-top: 1px solid #8882; vertical-align: middle; overflow-wrap: anywhere;
  }
  .col-on { width: 1.8rem; }
  .col-origin { width: 9rem; }
  .col-format { width: 7rem; }
  .col-lang { width: 3rem; }
  .col-weight { width: 5.4rem; }
  td.col-weight { white-space: nowrap; }
  .card table.station-table td.col-weight .icon-btn { margin: 0; padding: .1rem .35rem; }
  .weight-value { display: inline-block; width: 1.8rem; text-align: center; }
  .col-actions { width: 8.4rem; }
  td.col-origin, td.col-format { font-size: .8rem; color: #888; }
  td.col-origin img { width: 1.2rem; height: .9rem; vertical-align: middle; margin-inline-end: .25rem; }
  td.col-actions { white-space: nowrap; text-align: end; }
  td.col-lang .badge { text-transform: uppercase; }
  tr.station-row { cursor: pointer; }
  tr.station-row.disabled .col-name { opacity: .5; }
  .name-toggle {
    background: none; border: 0; color: inherit; text-align: start; font: inherit;
  }
  .card .name-toggle { padding: 0; font-size: .9rem; }
  .card .icon-btn, dialog .icon-btn {
    background: none; border: 1px solid #8886; border-radius: .3rem; color: inherit;
    padding: .2rem .4rem; margin-inline-start: .2rem;
  }
  /* Feste Breite: "Probe" und "STOP" sollen die Zeile nicht verschieben. */
  .card table.station-table .probe-btn { width: 3.4rem; padding-inline: 0; font-size: .75rem; }
  .card table.station-table .probe-btn.on { background: #c33; border-color: #c33; color: #fff; }
  tr.station-detail td { border-top: 0; font-size: .8rem; color: #888; word-break: break-all; }
  .detail-format, .name-lang, .name-weight { display: none; }
  .edit-fields { display: grid; gap: .3rem; margin-bottom: .4rem; }
  .edit-label { display: grid; gap: .1rem; min-width: 0; }
  .edit-label > span { font-size: .8rem; opacity: .75; }
  .empty { color: #888; font-size: .85rem; font-style: italic; margin: .6rem 0 0; }
  #import-progress, #import-progress-list { font-size: .85rem; }
  #import-progress:empty, #import-progress-list:empty { display: none; }
  dialog {
    width: min(30rem, calc(100vw - 1.5rem)); max-height: 90vh; box-sizing: border-box;
    border: 1px solid #8886; border-radius: .6rem; background: Canvas; color: CanvasText;
  }
  dialog::backdrop { background: #0009; }
  dialog .card-head { justify-content: space-between; margin-bottom: .5rem; }
  dialog form { display: grid; gap: .6rem; }
  #csv-preview { margin-top: .8rem; }
  #csv-groups ul { max-height: 16rem; overflow-y: auto; margin: .3rem 0 .6rem;
                   padding-inline-start: 1.2rem; font-size: .85rem; overflow-wrap: anywhere; }
  .csv-info dl { display: grid; grid-template-columns: max-content minmax(0, 1fr);
                 gap: .2rem .8rem; margin: .4rem 0; font-size: .85rem; }
  .csv-info dd { margin: 0; overflow-wrap: anywhere; }
  /* Spracherkennung */
  #stt-status-line { font-size: .85rem; font-weight: 600; }
  .table-scroll { overflow-x: auto; }
  table#stt-lang-table, table#stt-cat-lang-table, table#night-scan-suggestions-table,
  table#stt-calib-summary-table {
    width: 100%; border-collapse: collapse; font-size: .9rem; margin-top: .5rem;
  }
  table#stt-lang-table th, table#stt-lang-table td, table#stt-cat-lang-table td,
  table#night-scan-suggestions-table th, table#night-scan-suggestions-table td,
  table#origin-proposals-table th, table#origin-proposals-table td,
  table#stt-calib-summary-table td {
    text-align: start; padding: .3rem .4rem; border-bottom: 1px solid #8884;
  }
  table#stt-lang-table td.status-ok, table#night-scan-suggestions-table td.label-detected { color: #2a7a4a; }
  table#stt-lang-table td.status-error, table#night-scan-suggestions-table td.label-unreachable { color: #d33; }
  table#night-scan-suggestions-table td.label-music { color: #888; }
  .card table#stt-lang-table button, .card table#night-scan-suggestions-table button {
    font-size: .85rem; padding: .25rem .5rem; margin-inline-end: .3rem;
  }
  .card form#stt-lang-add-form, #stt-lang-download-fields {
    margin-top: .8rem; padding-top: .8rem; border-top: 1px solid #8884;
  }
  #stt-lang-add-form .fields {
    display: grid; grid-template-columns: 5rem minmax(0, 1fr) 5rem; gap: .5rem;
  }
  #stt-lang-download-fields { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; }
  .card #stt-lang-download-fields select { flex: 1; width: auto; min-width: 12rem; padding: .4rem; }
  #stt-lang-download-progress { margin-top: .6rem; }
  #stt-lang-download-progress .bar-track {
    width: 100%; height: .6rem; border-radius: .3rem; background: #8883; overflow: hidden;
  }
  #stt-lang-download-progress .bar-fill {
    height: 100%; background: #2a7a4a; width: 0%; transition: width .3s ease;
  }
  #stt-lang-download-progress p { font-size: .85rem; color: #888; margin: .3rem 0 0; }
  #night-scan-controls { display: flex; gap: .5rem; margin-top: .8rem; }
  #night-scan-progress-text:empty { display: none; }
  #stt-calib-idle .fields { display: flex; flex-wrap: wrap; gap: .5rem; align-items: center; }
  .card #stt-calib-idle input { width: 6rem; }
  #stt-calib-stage-buttons { display: flex; flex-wrap: wrap; gap: .5rem; margin: .6rem 0; }
  #stt-calib-stage-buttons button.active-stage {
    border-color: #2a7a4a; background: #2a7a4a33; font-weight: 600;
  }
  #stt-calib-suggestion {
    margin-top: .8rem; padding: .8rem; border: 1px solid #2a7a4a; border-radius: .4rem;
  }
  #stt-calib-suggestion.warn { border-color: #d33; }
  #stt-calib-samples-details { margin-top: .6rem; font-size: .85rem; }
  #stt-calib-samples-list {
    font-size: .8rem; color: #888; max-height: 10rem; overflow-y: auto; padding-inline-start: 1.2rem;
  }
  #title-log-details { margin-top: .8rem; font-size: .9rem; }
  .card #btn-clear-fingerprints {
    border-radius: .4rem; border: 1px solid #c33; color: #c33; background: none;
  }
  /* Kennzahlen */
  #song-stats-section h3 { font-size: 1rem; margin: 1.2rem 0 .3rem; }
  #song-stats-section #song-stats-content details { margin-top: .8rem; }
  #song-stats-content summary { cursor: pointer; font-size: .9rem; color: #888; }
  table#resource-table, table.stats-table {
    width: 100%; border-collapse: collapse; font-size: .9rem; margin-top: .5rem;
  }
  table#resource-table td, table.stats-table td { padding: .3rem 0; border-bottom: 1px solid #8882; }
  table#resource-table td.label, table.stats-table td.label { color: #888; }
  table#resource-table td.value, table.stats-table td.value {
    text-align: end; font-variant-numeric: tabular-nums;
  }
  table.stats-table.small td { padding: .15rem .4rem; font-size: .85rem; }
  .hist-row { display: grid; grid-template-columns: 5rem 1fr 1fr; gap: .4rem; align-items: center;
    font-size: .8rem; margin: .15rem 0; }
  .hist-bar-track { position: relative; height: .9rem; background: #8882; border-radius: .2rem; }
  .hist-bar-hit { position: absolute; inset-inline-start: 0; top: 0; height: 100%; background: #2a7a4a; border-radius: .2rem; }
  .hist-bar-miss { position: absolute; inset-inline-start: 0; top: 0; height: 100%; background: #c33; border-radius: .2rem; }
  #msg {
    position: fixed; left: 50%; bottom: 1rem; transform: translateX(-50%); z-index: 20;
    width: max-content; max-width: calc(100vw - 2rem); box-sizing: border-box;
    padding: .5rem .9rem; border-radius: .4rem; border: 1px solid; background: Canvas; font-size: .9rem;
  }
  #msg:empty { display: none; }
  #msg.error { color: #d33; }
  #msg.ok { color: #2a7a4a; }
  @media (max-width: 560px) {
    body { padding-left: .5rem; padding-right: .5rem; }
    .card { padding: .7rem; }
    .col-format, .col-weight, .col-lang, table.station-table thead { display: none; }
    .col-on { width: 1.7rem; }
    .col-origin { width: 3rem; }
    .col-actions { width: 7.2rem; }
    table.station-table td { padding: .3rem .15rem; }
    .card table.station-table .icon-btn { padding: .2rem .3rem; margin-inline-start: .1rem; }
    td.col-origin img { width: 1.1rem; height: .82rem; margin-inline-end: .15rem; }
    td.col-origin .state-name { display: none; }
    .detail-format { display: block; }
    .name-lang, .name-weight { display: inline-block; margin-inline-start: .35rem; text-transform: uppercase; }
    /* 20 Sprachen: zwei Spalten statt einer langen Liste. Den Auswahlpunkt
       ersetzt die grüne Umrandung, sonst reicht der Platz für
       "Schwiizerdütsch" nicht; bedienbar bleibt das Feld trotzdem. */
    .lang-choices { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .card label.lang-choice { position: relative; gap: .3rem; padding: .45rem .3rem; font-size: .8rem; }
    .card label.lang-choice input { position: absolute; opacity: 0; }
    .card label.lang-choice:has(input:focus-visible) { outline: 2px solid #1abc9c; }
    .lang-choice img { width: 22px; height: 16px; flex: none; }
  }
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-row">
    <img class="banner" src="/radiosabbelnich.webp" alt="RadioSabbelNich">
    <h1 data-i18n="cfg_heading">⚙ Sender verwalten</h1>
    <span class="version-tag">%%VERSION%%</span>
    <a class="back" href="/" data-i18n="cfg_back_link">← zurück zum Player</a>
  </div>
  <nav class="tabs" role="tablist">
    <button type="button" role="tab" data-tab="sender" aria-controls="tab-sender" data-i18n="cfg_tab_stations">Sender</button>
    <button type="button" role="tab" data-tab="pausen" aria-controls="tab-pausen" data-i18n="cfg_tab_breaks">Pausen &amp; Zappen</button>
    <button type="button" role="tab" data-tab="sprache" aria-controls="tab-sprache" data-i18n="cfg_tab_speech">Spracherkennung</button>
    <button type="button" role="tab" data-tab="musik" aria-controls="tab-musik" data-i18n="cfg_tab_music">Musik</button>
    <button type="button" role="tab" data-tab="system" aria-controls="tab-system" data-i18n="cfg_tab_system">System</button>
  </nav>
</header>
%%UPDATE_BANNER%%

<div class="tab-panel" id="tab-sender" role="tabpanel" hidden>
<section class="card" id="stations-card">
  <div class="card-head">
    <h2 data-i18n="cfg_stations_heading">📻 Senderliste</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_stations">Der Haken nimmt einen Sender in die Rotation. Ein Klick auf die Zeile zeigt die Stream-URL.</p>
  <button type="button" class="primary" id="btn-add-open" data-i18n="cfg_add_open_btn">＋ Sender hinzufügen</button>
  <p class="hint" id="import-progress-list"></p>
  <div id="categories" data-i18n="common_loading">Lade …</div>
</section>

<section class="card" id="si-card">
  <div class="card-head">
    <h2 data-i18n="cfg_si_heading">🏷 Sender-Infos</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_si">Flagge, Logo, Codec/Bitrate und Sabbel-Ampel in der Senderliste.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_si_hint">Zeigt in der Senderliste Flagge, Logo, Codec/Bitrate und die Sabbel-Ampel. Beim Einschalten fragt der Server radio-browser.info und die Logo-Adressen ab; der Browser lädt alles nur vom eigenen Server. Werte pro Sender lassen sich unter „Bearbeiten“ von Hand setzen.</p>
  </details>
<form id="si-form">
  <label class="checkbox">
    <input type="checkbox" id="si-enabled"> <span data-i18n="cfg_si_checkbox">Sender-Infos anzeigen</span>
  </label>
  <div class="grid2">
  <label><span data-i18n="cfg_si_green">Ampel grün bis (Zapps pro Stunde)</span>
    <input type="number" id="si-green" min="0" max="1000" step="0.1"></label>
  <label><span data-i18n="cfg_si_red">Ampel rot ab (Zapps pro Stunde)</span>
    <input type="number" id="si-red" min="0" max="1000" step="0.1"></label>
  <label><span data-i18n="cfg_si_min_hours">Grau unter (Stunden Daten in 30 Tagen)</span>
    <input type="number" id="si-min-hours" min="0" max="1000" step="0.5"></label>
  </div>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>
</div>

<div class="tab-panel" id="tab-pausen" role="tabpanel" hidden>
<section class="card" id="news-break-card">
  <div class="card-head">
    <h2 data-i18n="cfg_news_break_heading">📰 Musik in der Nachrichtenpause</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_news">Zur vollen und halben Stunde läuft eine eigene MP3 statt Radio.</p>
  <p class="hint"><span data-i18n="cfg_nb_not_player">Diese Ordner gelten nur für die Pause. Die Ordner des Players stehen unter</span>
    <a href="#musik" data-card="player-card" data-i18n="cfg_music_library_heading">🎵 Musiksammlung (Player)</a></p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_news_break_hint">Spielt zur vollen/halben Stunde statt eines Radiosenders
    eine zufällige lokale MP3 ab. Der Ordner unten liegt unter einem
    <strong>Container-internen Pfad</strong> — der eigentliche Host-Ordner
    (z.B. ein SMB-Mount) wird über <code>NEWS_MP3_FOLDER</code> in
    <code>.env</code> nach <code>/app/news_mp3</code> gemountet und braucht
    dafür einen Neustart des Containers. Darunter kannst du per Klick den
    gewünschten Unterordner auswählen.</p>
    <p class="hint" data-i18n="cfg_nb_folders_hint">Gespielt wird zufällig aus allen Ordnern samt Unterordnern. Ein Titel kommt erst wieder dran, wenn alle einmal liefen. ✕ entfernt nur den Eintrag, nie Dateien. Änderungen gelten nach dem Speichern.</p>
    <p class="hint" data-i18n="cfg_nb_adskip_hint">Verbindet sich in den letzten Sekunden der Pause-MP3 schon im
    Hintergrund mit dem Sender und hört auf Musik — wird sie rechtzeitig erkannt, steigt die Wiedergabe direkt
    in der Musik ein statt in einem live laufenden Werbeblock. Best-Effort: ein Live-Radiostream lässt sich
    nicht vorspulen, ein längerer Werbeblock läuft dann wie bisher live weiter.</p>
    <p class="hint" data-i18n="cfg_nb_speechgate_hint">Startet die Pause nur noch, wenn zur Zeitfenster-Grenze
    ZUSÄTZLICH gerade Sprache auf dem Live-Sender erkannt wird — verhindert, dass rein zeitbasiert
    ausgelöst wird, während noch Musik läuft. Ohne erkannte Sprache verstreicht das Zeitfenster einfach,
    die Pause fällt für diesen Termin aus.</p>
  </details>
<form id="news-break-form">
  <label class="checkbox">
    <input type="checkbox" id="nb-enabled"> <span data-i18n="cfg_active_label">aktiv</span>
  </label>
  <label><span data-i18n="cfg_nb_folder_label">MP3-Ordner (Container-Pfade)</span></label>
  <ul class="folder-list" id="nb-folders"></ul>
  <p class="hint" id="nb-folders-total" role="status"></p>
  <div class="folder-picker" id="nb-folder-picker"></div>
  <button type="button" id="nb-folder-add" data-i18n="cfg_nb_folder_add">Ordner hinzufügen</button>
  <div class="mount-line">
    <p class="hint" id="nb-mp3-folder-host"></p>
    <span class="badge restart" data-i18n="cfg_restart_badge" data-i18n-title="cfg_restart_mount_title">Neustart nötig</span>
  </div>
  <div class="grid2">
  <label><span data-i18n="cfg_nb_window_label">Zeitfenster (Minuten)</span>
    <input type="number" id="nb-window" min="0.1" max="15" step="0.1" required>
  </label>
  </div>
  <label class="checkbox">
    <input type="checkbox" id="nb-hours-enabled"> <span data-i18n="cfg_nb_hours_enabled_label">nur zu bestimmten Stunden aktiv</span>
  </label>
  <div class="grid2">
    <label><span data-i18n="cfg_nb_hour_start_label">von Stunde</span>
      <input type="number" id="nb-hour-start" min="0" max="24" step="1">
    </label>
    <label><span data-i18n="cfg_nb_hour_end_label">bis Stunde</span>
      <input type="number" id="nb-hour-end" min="0" max="24" step="1">
    </label>
  </div>
  <label class="checkbox">
    <input type="checkbox" id="nb-adskip-enabled"> <span data-i18n="cfg_nb_adskip_enabled_label">Werbeblock nach der Pause überspringen (experimentell)</span>
  </label>
  <div class="grid2">
  <label><span data-i18n="cfg_nb_adskip_lead_label">Vorlaufzeit vor Pause-Ende (Sekunden)</span>
    <input type="number" id="nb-adskip-lead" min="1" max="120" step="1">
  </label>
  </div>
  <label class="checkbox">
    <input type="checkbox" id="nb-speechgate-enabled"> <span data-i18n="cfg_nb_speechgate_enabled_label">Pause nur bei erkannter Sprache starten (experimentell)</span>
  </label>
  <div class="grid2">
  <label><span data-i18n="cfg_nb_speechgate_window_label">Toleranzfenster um :00/:30 (Minuten)</span>
    <input type="number" id="nb-speechgate-window" min="0.1" max="15" step="0.1">
  </label>
  <label><span data-i18n="cfg_nb_speechgate_streak_label">Nötige Sprache-Fenster am Stück</span>
    <input type="number" id="nb-speechgate-streak" min="1" max="20" step="1">
  </label>
  </div>
  <label class="checkbox">
    <input type="checkbox" id="nb-tag-missing"> <span data-i18n="cfg_nb_tag_label">Fehlende Tags in die MP3s schreiben</span>
  </label>
  <p class="hint" data-i18n="cfg_nb_tag_hint">Trägt nach dem Abspielen fehlende Angaben (Interpret, Titel, Album, Jahr) in die Datei ein. Vorhandene Angaben bleiben, umbenannt wird nichts. Interpret und Titel gehen dafür an Apple/iTunes und MusicBrainz.</p>
  <p class="hint" id="nb-tag-readonly" hidden data-i18n="cfg_nb_tag_readonly">⚠ Der MP3-Ordner ist nur lesend eingebunden. Zum Schreiben NEWS_MP3_MODE=rw in die .env eintragen und den Container neu erstellen.</p>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="protect-card">
  <div class="card-head">
    <h2 data-i18n="cfg_protect_heading">🛡 Hier wird nicht gezappt</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_protect">Bei diesen Interpreten wird nicht automatisch weitergeschaltet.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_protect_hint">Damit nicht gezappt wird, wenn der Moderator meint, in den Song sabbeln zu müssen: Läuft laut Sender gerade einer dieser Interpreten, wird nicht automatisch weitergeschaltet. Der ZAPPEN!-Knopf wirkt immer.</p>
  </details>
<form id="protect-form">
  <label class="checkbox">
    <input type="checkbox" id="protect-enabled"> <span data-i18n="cfg_protect_checkbox">Schutzliste aktiv</span>
  </label>
  <label for="protect-artists" data-i18n="cfg_protect_artists_label">Interpreten, einer pro Zeile</label>
  <textarea id="protect-artists" rows="5" style="width:100%; box-sizing:border-box"></textarea>
  <div class="grid2">
  <label><span data-i18n="cfg_protect_minutes_label">Höchstdauer in Minuten, wenn die Songlänge unbekannt ist</span>
    <input type="number" id="protect-max-minutes" min="1" max="30" step="1"></label>
  </div>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="german-card">
  <div class="card-head">
    <h2 data-i18n="cfg_german_heading">🇩🇪 Deutsche Songs überspringen</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_german">Schaltet bei deutschsprachigen Songs weiter.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_song_auto_language_hint">Prüft jeden noch nicht klassifizierten Song per
      Whisper und markiert ihn ab der Konfidenz-Schwelle als deutsch. Kostet pro neuem Song etwas CPU, das Modell
      wird beim ersten Gebrauch heruntergeladen. Manuelle Markierungen gewinnen immer.</p>
  </details>
<form id="song-skip-german-form">
    <label class="checkbox">
      <input type="checkbox" id="song-skip-german-enabled">
      <span data-i18n="cfg_song_skip_german_label">Als Deutsch markierte Songs überspringen</span>
    </label>
    <label class="checkbox">
      <input type="checkbox" id="song-auto-language-enabled">
      <span data-i18n="cfg_song_auto_language_label">Deutschen Gesang automatisch erkennen (Whisper)</span>
    </label>
    <div class="grid2">
    <label><span data-i18n="cfg_song_auto_language_model">Whisper-Modell</span>
      <select id="song-auto-language-model">
        <option value="tiny">tiny</option>
        <option value="base">base</option>
        <option value="small">small</option>
      </select>
    </label>
    <label><span data-i18n="cfg_song_auto_language_confidence">Konfidenz-Schwelle (0–1)</span>
      <input type="number" id="song-auto-language-confidence" min="0" max="1" step="0.05">
    </label>
    </div>
    <button type="submit" data-i18n="common_save">Speichern</button>
  </form>
</section>

<section class="card" id="christmas-card">
  <div class="card-head">
    <h2 data-i18n="cfg_xmas_heading">🎄 Weihnachtslieder überspringen</h2>
  </div>
  <form id="christmas-form">
    <label><span data-i18n="cfg_xmas_mode">Überspringen</span>
      <select id="xmas-mode">
        <option value="off" data-i18n="cfg_xmas_mode_off">aus</option>
        <option value="period" data-i18n="cfg_xmas_mode_period">nur im Zeitraum</option>
        <option value="always" data-i18n="cfg_xmas_mode_always">immer</option>
      </select>
    </label>
    <div class="grid2">
      <label><span data-i18n="cfg_xmas_start">Von (Tag.Monat.)</span>
        <input type="text" id="xmas-start" placeholder="01.11.">
      </label>
      <label><span data-i18n="cfg_xmas_end">Bis (Tag.Monat.)</span>
        <input type="text" id="xmas-end" placeholder="31.01.">
      </label>
    </div>
    <label class="checkbox">
      <input type="checkbox" id="xmas-online">
      <span data-i18n="cfg_xmas_online">Unbekannte Titel online prüfen (Interpret und Titel gehen an Apple/iTunes)</span>
    </label>
    <button type="submit" data-i18n="common_save">Speichern</button>
  </form>
</section>

<section class="card" id="buffer-card">
  <div class="card-head">
    <h2 data-i18n="cfg_buffer_heading">⏱ Puffer-Einstellungen</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_buffer">Wie viele Sender für flüssige Wechsel vorgehalten werden.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_buffer_hint">Die nächsten Sender in Rotationsreihenfolge laufen im
    Hintergrund mit und halten Audio vor, damit Wechsel flüssig ablaufen.
    Mehr Sekunden/Sender = flüssiger, aber mehr Bandbreite/CPU.</p>
  </details>
<form id="settings-form">
  <div class="grid2">
  <label><span data-i18n="cfg_buffer_seconds_label">Sekunden pro gepuffertem Sender</span>
    <input type="number" id="settings-seconds" min="0" max="60" step="0.5" required>
  </label>
  <label><span data-i18n="cfg_buffer_count_label">Anzahl vorausgepufferter Sender</span>
    <input type="number" id="settings-count" min="0" max="20" step="1" required>
  </label>
  </div>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>
</div>

<div class="tab-panel" id="tab-sprache" role="tabpanel" hidden>
<section class="card" id="stt-card">
  <div class="card-head">
    <h2 data-i18n="cfg_stt_heading">🗣 STT-Sprachfilter</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_stt">Erkennt per Speech-to-Text echte Moderation.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_stt_hint">Zusätzliches Signal per Speech-to-Text: erkennt, ob
    gerade zusammenhängender Text in der jeweils erwarteten Sprache zu hören
    ist (echte Moderation) oder nicht (auch in dieser Sprache gesungene
    Musik zählt dann als "keine Sprache") — ergänzt VAD/Heuristik, die
    reinen Gesang oft fälschlich als Sprache werten. <strong>Vosk</strong>
    ist leichtgewichtig und Pi-tauglich, <strong>Whisper</strong> genauer,
    aber deutlich ressourcenhungriger. Welche Sprache für welchen Sender
    gilt, wird unten über die Sender-Kategorie festgelegt.</p>
  </details>
<form id="stt-form">
  <p id="stt-status-line" class="hint" data-i18n="cfg_stt_status_loading">Lade Status …</p>
  <label class="checkbox">
    <input type="checkbox" id="stt-enabled"> <span data-i18n="cfg_active_label">aktiv</span>
  </label>
  <label><span data-i18n="cfg_stt_engine_label">Engine</span>
    <select id="stt-engine">
      <option value="vosk" data-i18n="cfg_stt_engine_vosk_option">Vosk (leichtgewicht, Pi-tauglich)</option>
      <option value="whisper" data-i18n="cfg_stt_engine_whisper_option">Whisper (genauer, ressourcenhungriger)</option>
    </select>
  </label>
  <div class="grid2">
  <label><span data-i18n="cfg_stt_whisper_size_label">Whisper-Modellgröße</span>
    <input type="text" id="stt-whisper-size" placeholder="tiny">
  </label>
  <label><span data-i18n="cfg_stt_interval_label">Sample-Intervall (Sekunden)</span>
    <input type="number" id="stt-interval" min="2" max="60" step="0.5" required>
  </label>
  </div>
  <label><span data-i18n="cfg_stt_combine_label">Verknüpfung mit VAD/Heuristik</span>
    <select id="stt-combine">
      <option value="and" data-i18n="cfg_stt_combine_and_option">UND — beide müssen "Sprache" sagen (empfohlen)</option>
      <option value="or" data-i18n="cfg_stt_combine_or_option">ODER — eines reicht</option>
    </select>
  </label>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="stt-lang-section">
  <div class="card-head">
    <h2 data-i18n="cfg_stt_lang_heading">🌐 STT-Sprachen</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_stt_lang">Modelle und Schwellen je Sprache.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_stt_lang_hint">Pro Sprache ein Vosk-Modellpfad (nur bei Engine
    "Vosk" relevant, jede Sprache braucht ein eigenes Modell) und eine
    empirisch ermittelte Konfidenz-Schwelle (siehe README). Ein bereits
    vorhandener Sprachcode wird beim erneuten Eintragen aktualisiert statt
    doppelt angelegt.</p>
    <p class="hint" data-i18n="cfg_stt_lang_download_hint">Lädt ein bekanntes Vosk-Modell automatisch
    herunter, entpackt es und trägt es hier ein — kein Konsolenzugriff nötig. Die
    Konfidenz-Schwelle wird mit einem Platzhalter angelegt und sollte danach über die
    Kalibrierung unten eingemessen werden.</p>
  </details>
  <div class="mount-line">
    <p class="hint" id="stt-lang-vosk-host-hint"></p>
    <span class="badge restart" data-i18n="cfg_restart_badge" data-i18n-title="cfg_restart_mount_title">Neustart nötig</span>
  </div>
  <div class="table-scroll"><table id="stt-lang-table">
    <thead><tr>
      <th data-i18n="cfg_stt_lang_col_code">Sprache</th>
      <th data-i18n="cfg_stt_lang_col_vosk_path">Vosk-Modellpfad</th>
      <th data-i18n="cfg_stt_lang_col_threshold">Schwelle</th>
      <th data-i18n="cfg_stt_lang_col_status">Status</th>
      <th></th>
    </tr></thead>
    <tbody id="stt-lang-tbody"></tbody>
  </table></div>
  <form id="stt-lang-add-form">
    <div class="fields">
      <input type="text" id="stt-lang-code" data-i18n-placeholder="cfg_stt_lang_code_placeholder" placeholder="z.B. en" required>
      <input type="text" id="stt-lang-vosk-path" placeholder="/app/vosk-model-en">
      <input type="number" id="stt-lang-threshold" min="0" max="1" step="0.05" value="0.6" required>
    </div>
    <button type="submit" data-i18n="cfg_stt_lang_add_btn">+ Sprache hinzufügen/aktualisieren</button>
  </form>
  <div id="stt-lang-download-fields">
    <select id="stt-lang-download-select"></select>
    <button type="button" id="btn-stt-lang-download" data-i18n="cfg_stt_lang_download_btn">⬇️ Herunterladen</button>
  </div>
  <div id="stt-lang-download-progress" hidden>
    <div class="bar-track"><div class="bar-fill" id="stt-lang-download-bar"></div></div>
    <p id="stt-lang-download-status-text"></p>
  </div>
</section>

<section class="card" id="stt-cat-lang-section">
  <div class="card-head">
    <h2 data-i18n="cfg_stt_cat_lang_heading">🏷 Kategorie-Sprachen</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_cat_lang">Welche Sprache je Kategorie geprüft wird. Speichert beim Auswählen.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_stt_cat_lang_hint">Legt fest, welche der oben konfigurierten Sprachen für
    Sender welcher Kategorie geprüft wird. Kategorien ohne Auswahl gelten als
    Deutsch.</p>
  </details>
  <table id="stt-cat-lang-table"><tbody id="stt-cat-lang-tbody"></tbody></table>
</section>

<section class="card" id="stt-calib-section">
  <div class="card-head">
    <h2 data-i18n="cfg_stt_calib_heading">🧪 Schwellwert-Kalibrierung</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_calib">Ermittelt eine passende Konfidenz-Schwelle für eine Sprache.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_stt_calib_hint">Ermittelt einen Vorschlag für
    <code>confidence_threshold</code> einer Sprache, nach derselben Methode wie die
    ursprüngliche Deutsch-Kalibrierung (siehe README): erst ein paar Minuten einen
    Sender mit garantiert echtem Sprachtext dieser Sprache mithören lassen, dann
    einen Musiksender derselben Sprache. Sender dafür manuell auf der
    <a href="/">Player-Seite</a> auswählen — die Kalibrierung selbst schaltet nichts
    um. Voraussetzung: STT-Filter und Sabbelfilter oben sind aktiv. Für Vosk muss die
    Sprache mit Modellpfad bereits in "🌐 STT-Sprachen" angelegt sein (bei Whisper
    nicht nötig).</p>
  </details>

  <div id="stt-calib-idle">
    <div class="fields">
      <input type="text" id="stt-calib-lang" data-i18n-placeholder="cfg_stt_lang_code_placeholder" placeholder="z.B. en">
      <button type="button" id="btn-stt-calib-start" data-i18n="cfg_stt_calib_start_btn">🧪 Kalibrierung starten</button>
    </div>
  </div>

  <div id="stt-calib-active" hidden>
    <p><span data-i18n="cfg_stt_calib_active_label">Kalibriere:</span>
       <strong id="stt-calib-active-lang"></strong></p>
    <div id="stt-calib-stage-buttons">
      <button type="button" id="btn-stt-calib-stage-speech" data-i18n="cfg_stt_calib_stage_speech_btn">🗣 Sprache-Stufe</button>
      <button type="button" id="btn-stt-calib-stage-music" data-i18n="cfg_stt_calib_stage_music_btn">🎵 Musik-Stufe</button>
      <button type="button" id="btn-stt-calib-stop" data-i18n="cfg_stt_calib_stop_btn">Abbrechen</button>
    </div>
    <table id="stt-calib-summary-table">
      <tr><td data-i18n="cfg_stt_calib_col_speech">🗣 Sprache-Samples</td><td id="stt-calib-speech-summary">–</td></tr>
      <tr><td data-i18n="cfg_stt_calib_col_music">🎵 Musik-Samples</td><td id="stt-calib-music-summary">–</td></tr>
    </table>
    <div id="stt-calib-suggestion" hidden>
      <p id="stt-calib-suggestion-text"></p>
      <button type="button" id="btn-stt-calib-apply" data-i18n="cfg_stt_calib_apply_btn">Übernehmen</button>
    </div>
    <details id="stt-calib-samples-details">
      <summary data-i18n="cfg_stt_calib_samples_summary">Letzte Samples anzeigen</summary>
      <ul id="stt-calib-samples-list"></ul>
    </details>
  </div>
</section>

<section class="card" id="night-scan-section">
  <div class="card-head">
    <h2 data-i18n="cfg_night_scan_heading">🌙 Nächtlicher Sender-Scan</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_night">Schlägt die Sprache je Sender vor; du bestätigst jeden Vorschlag.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_night_scan_hint">Erkennt automatisch per Whisper (kein
    sprachspezifisches Modell nötig, anders als Vosk oben) die gesprochene Sprache je Sender und
    schlägt sie vor — NIE automatisch scharf geschaltet, jeder Vorschlag muss unten bestätigt
    werden. Läuft am ressourcenschonendsten nachts, wenn das konfigurierte Zeitfenster erreicht
    ist; der "Jetzt scannen"-Knopf funktioniert unabhängig davon jederzeit.</p>
  </details>

  <form id="night-scan-form">
    <label class="checkbox">
      <input type="checkbox" id="night-scan-enabled"> <span data-i18n="cfg_active_label">aktiv</span>
    </label>
    <label class="checkbox">
      <input type="checkbox" id="night-scan-hours-enabled"> <span data-i18n="cfg_night_scan_hours_enabled_label">nur zu bestimmten Stunden aktiv (automatischer Lauf)</span>
    </label>
    <div class="grid2">
      <label><span data-i18n="cfg_nb_hour_start_label">von Stunde</span>
        <input type="number" id="night-scan-hour-start" min="0" max="24" step="1">
      </label>
      <label><span data-i18n="cfg_nb_hour_end_label">bis Stunde</span>
        <input type="number" id="night-scan-hour-end" min="0" max="24" step="1">
      </label>
    </div>
    <div class="grid2">
    <label><span data-i18n="cfg_night_scan_whisper_size_label">Whisper-Modellgröße</span>
      <input type="text" id="night-scan-whisper-size" placeholder="tiny">
    </label>
    <label><span data-i18n="cfg_night_scan_timeout_label">Max. Wartezeit pro Sender (Sekunden)</span>
      <input type="number" id="night-scan-timeout" min="10" max="600" step="5" required>
    </label>
    <label><span data-i18n="cfg_night_scan_min_speech_label">Mindest-Sprachanteil (Sekunden)</span>
      <input type="number" id="night-scan-min-speech" min="5" max="120" step="1" required>
    </label>
    <label><span data-i18n="cfg_night_scan_concurrency_label">Sender gleichzeitig</span>
      <input type="number" id="night-scan-concurrency" min="1" max="8" step="1" required>
    </label>
    </div>
    <button type="submit" data-i18n="common_save">Speichern</button>
  </form>

  <div id="night-scan-controls">
    <button type="button" id="btn-night-scan-start" data-i18n="cfg_night_scan_start_btn">🌙 Jetzt scannen</button>
    <button type="button" id="btn-night-scan-stop" hidden data-i18n="cfg_night_scan_stop_btn">Stoppen</button>
  </div>
  <p class="hint" id="night-scan-progress-text"></p>
  <p class="hint" id="night-scan-coverage-text"></p>

  <div class="table-scroll"><table id="night-scan-suggestions-table">
    <thead><tr>
      <th data-i18n="cfg_night_scan_col_station">Sender</th>
      <th data-i18n="cfg_night_scan_col_status">Status</th>
      <th data-i18n="cfg_night_scan_col_result">Ergebnis</th>
      <th></th>
    </tr></thead>
    <tbody id="night-scan-suggestions-tbody"></tbody>
  </table></div>
  <p class="hint empty" id="night-scan-suggestions-empty" data-i18n="cfg_night_scan_no_suggestions">Keine offenen Vorschläge.</p>

  <h3 data-i18n="cfg_origin_heading">Herkunft: Abweichungen (radio-browser.info)</h3>
  <div class="table-scroll"><table id="origin-proposals-table" hidden>
    <thead><tr>
      <th data-i18n="cfg_night_scan_col_station">Sender</th>
      <th data-i18n="cfg_origin_col_stored">Gespeichert</th>
      <th data-i18n="cfg_origin_col_found">Gefunden</th>
      <th></th>
    </tr></thead>
    <tbody id="origin-proposals-tbody"></tbody>
  </table></div>
  <p class="hint empty" id="origin-proposals-empty" data-i18n="cfg_night_scan_no_suggestions">Keine offenen Vorschläge.</p>
</section>

<section class="card" id="fingerprint-section">
  <div class="card-head">
    <h2 data-i18n="cfg_fingerprint_heading">🗑 Fingerprint-Datenbank</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_fingerprint">Gelernte Jingles und Werbespots.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_fingerprint_hint">Löscht alle gelernten Jingle-/Werbespot-Clips (nicht
    die Senderliste). Danach lernt die Erkennung wieder bei Null.</p>
  </details>
  <button type="button" id="btn-clear-fingerprints" data-i18n="cfg_fingerprint_clear_btn">Clip-DB leeren</button>
</section>
</div>

<div class="tab-panel" id="tab-musik" role="tabpanel" hidden>
<section class="card" id="player-card">
  <div class="card-head">
    <h2 data-i18n="cfg_music_library_heading">🎵 Musiksammlung (Player)</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_player">Ordner mit deiner Musiksammlung.</p>
  <p class="hint"><span data-i18n="cfg_ml_not_break">Diese Ordner gelten nur für den Player. Die Ordner der Pause stehen unter</span>
    <a href="#pausen" data-card="news-break-card" data-i18n="cfg_news_break_heading">📰 Musik in der Nachrichtenpause</a></p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_music_library_hint">Der Player spielt die Ordner in der Reihenfolge der Liste, darin alphabetisch, jede Datei nur einmal. Unterordner zählen mit. ✕ entfernt nur den Eintrag, nie Dateien. Änderungen gelten nach dem Speichern, für die laufende Wiedergabe ab dem nächsten Start.</p>
  </details>
<form id="music-library-form">
  <label><span data-i18n="cfg_music_library_folder_label">Musikordner (Container-Pfade)</span></label>
  <ul class="folder-list" id="ml-folders"></ul>
  <p class="hint" id="ml-folders-total" role="status"></p>
  <div class="folder-picker" id="ml-folder-picker"></div>
  <button type="button" id="ml-folder-add" data-i18n="cfg_nb_folder_add">Ordner hinzufügen</button>
  <div class="mount-line">
    <p class="hint" id="ml-folder-host"></p>
    <span class="badge restart" data-i18n="cfg_restart_badge" data-i18n-title="cfg_restart_mount_title">Neustart nötig</span>
  </div>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="title-log-card">
  <div class="card-head">
    <h2 data-i18n="cfg_log_heading">📒 Titel-Logbuch</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_log">Notiert, welche Songs liefen.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_log_hint">Notiert, welche Songs auf dem gerade gehörten Sender liefen. Die Daten bleiben auf deinem Server.</p>
  </details>
<form id="title-log-form">
  <label class="checkbox">
    <input type="checkbox" id="title-log-enabled"> <span data-i18n="cfg_log_checkbox">Logbuch führen</span>
  </label>
  <div class="grid2">
  <label><span data-i18n="cfg_log_days_label">Aufbewahrung in Tagen</span>
    <input type="number" id="title-log-days" min="1" max="3650" step="1"></label>
  </div>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
<details id="title-log-details">
  <summary data-i18n="cfg_log_show">Letzte 100 Einträge anzeigen</summary>
  <div style="overflow-x:auto"><table style="width:100%; font-size:.85rem"><tbody id="title-log-rows"></tbody></table></div>
</details>
</section>

<section class="card" id="stats-card">
  <div class="card-head">
    <h2 data-i18n="cfg_stats_heading">📊 Statistik</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_stats">Sabbel-Ranking und Top-Songs auf der Startseite.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_stats_hint">Zeigt auf der Startseite den Knopf 📊 mit Sabbel-Ranking und Top-Songs. Gezählt wird immer, auch wenn die Seite ausgeschaltet ist.</p>
  </details>
<form id="stats-form">
  <label class="checkbox">
    <input type="checkbox" id="stats-enabled"> <span data-i18n="cfg_stats_checkbox">Statistik-Seite anzeigen</span>
  </label>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="gaps-card">
  <div class="card-head">
    <h2 data-i18n="cfg_gaps_heading">🔇 Lückenprüfung</h2>
  </div>
  <p class="desc" data-i18n="cfg_gaps_hint">Merkt sich Stille beim laufenden Sender für die Statistik-Seite. Pausen unter der Mindestdauer zählen nicht, Netzaussetzer stehen getrennt.</p>
<form id="gaps-form">
  <label class="checkbox">
    <input type="checkbox" id="gaps-enabled"> <span data-i18n="cfg_gaps_checkbox">Lücken erfassen</span>
  </label>
  <div class="grid2">
    <label><span data-i18n="cfg_gaps_threshold">Stille unter (dBFS)</span>
      <input type="number" id="gaps-threshold" min="-90" max="-20" step="1" required>
    </label>
    <label><span data-i18n="cfg_gaps_min">Mindestdauer (Sekunden)</span>
      <input type="number" id="gaps-min" min="0.3" max="30" step="0.1" required>
    </label>
  </div>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="song-stats-section">
  <div class="card-head">
    <h2 data-i18n="cfg_songstats_heading">🎵 Song-Erkennung – Statistik</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_songstats">Kennzahlen zum Beobachten und Kalibrieren.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_songstats_hint">Kennzahlen aus den bestehenden Song-Erkennungs-Tabellen, zum
    Beobachten/Kalibrieren -- der Rest dieser Sektion ist rein informativ, bis auf den Schalter unten.</p>
  </details>



  <p id="song-stats-disabled" data-i18n="cfg_songstats_disabled" hidden>Song-Erkennung ist deaktiviert -- keine
    Statistik verfügbar.</p>

  <div id="song-stats-content" hidden>
    <h3 data-i18n="cfg_songstats_local_heading">Lokales Fingerprinting (Phase 1)</h3>
    <table class="stats-table">
      <tr><td class="label" data-i18n="cfg_songstats_entries">Einträge in DB</td><td class="value" id="song-stats-entries">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_matchlog">Protokollierte Vergleiche</td><td class="value" id="song-stats-matchlog">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_period">Sammelzeitraum</td><td class="value" id="song-stats-period">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_hitrate">Hit-Rate <span class="hint" style="font-size:.75em">(*)</span></td><td class="value" id="song-stats-hitrate">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_threshold">Aktueller Threshold</td><td class="value" id="song-stats-threshold">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_gap">Trennschärfe Hit/Miss</td><td class="value" id="song-stats-gap">–</td></tr>
    </table>
    <p class="hint" data-i18n="cfg_songstats_hitrate_hint">(*) Tautologisch -- Hit/Miss wird direkt aus dem
      Vergleich mit dem aktuellen Threshold abgeleitet, keine unabhängige Ground Truth.</p>

    <details id="song-stats-percentiles-details">
      <summary data-i18n="cfg_songstats_percentiles_summary">Similarity-Perzentile &amp; Histogramm</summary>
      <table class="stats-table small">
        <tr><td></td><td>p10</td><td>p25</td><td>p50</td><td>p75</td><td>p90</td></tr>
        <tr><td data-i18n="cfg_songstats_hits">Hits</td>
          <td id="pct-hit-10">–</td><td id="pct-hit-25">–</td><td id="pct-hit-50">–</td>
          <td id="pct-hit-75">–</td><td id="pct-hit-90">–</td></tr>
        <tr><td data-i18n="cfg_songstats_misses">Misses</td>
          <td id="pct-miss-10">–</td><td id="pct-miss-25">–</td><td id="pct-miss-50">–</td>
          <td id="pct-miss-75">–</td><td id="pct-miss-90">–</td></tr>
      </table>
      <div id="song-stats-histogram" style="margin-top:.6rem"></div>
    </details>

    <details id="song-stats-stations-details">
      <summary data-i18n="cfg_songstats_stations_summary">Top-Sender</summary>
      <table class="stats-table small" id="song-stats-stations-table"></table>
    </details>

    <details id="song-stats-songs-details">
      <summary data-i18n="cfg_songstats_songs_summary">Meistgespielte erkannte Songs</summary>
      <table class="stats-table small" id="song-stats-songs-table"></table>
    </details>

    <h3 data-i18n="cfg_songstats_acoustid_heading">AcoustID Cloud-Fallback (Phase 2)</h3>
    <table class="stats-table">
      <tr><td class="label" data-i18n="cfg_songstats_acoustid_key">API-Key konfiguriert</td><td class="value" id="song-stats-acoustid-key">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_acoustid_laststatus">Letzter Status</td><td class="value" id="song-stats-acoustid-laststatus">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_acoustid_today">Requests heute</td><td class="value" id="song-stats-acoustid-today">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_acoustid_week">Requests letzte 7 Tage</td><td class="value" id="song-stats-acoustid-week">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_acoustid_total">Requests gesamt</td><td class="value" id="song-stats-acoustid-total">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_acoustid_outcomes">Ergebnisse (Treffer/kein Treffer/Rate-Limit/Fehler/Netzwerk)</td><td class="value" id="song-stats-acoustid-outcomes">–</td></tr>
      <tr><td class="label" data-i18n="cfg_songstats_acoustid_successrate">Erfolgsquote</td><td class="value" id="song-stats-acoustid-successrate">–</td></tr>
    </table>
    <p class="hint" id="song-stats-acoustid-hint"></p>
  </div>
</section>
</div>

<div class="tab-panel" id="tab-system" role="tabpanel" hidden>
<section class="card" id="tls-card">
  <div class="card-head">
    <h2 data-i18n="cfg_tls_heading">🔒 HTTPS</h2>
    <span class="badge restart" data-i18n="cfg_restart_badge" data-i18n-title="cfg_restart_badge_title">Neustart nötig</span>
  </div>
  <p class="desc" data-i18n="cfg_desc_tls">Verschlüsselter Zugriff aufs Web-Interface.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_tls_hint">Verschlüsselt den Zugriff aufs Web-Interface (Player-
    Seite und diese Config-Seite) per TLS. Braucht ein Zertifikat unter
    <code>TLS_CERT_FILE</code>/<code>TLS_KEY_FILE</code> in <code>.env</code>
    (Host-Pfade zu PEM-Dateien, z.B. per <code>certbot</code>
    erzeugt) — ohne die bleibt der Haken hier wirkungslos, das
    Web-Interface läuft dann weiter über HTTP. <strong>Wirkt erst nach
    einem Neustart des Containers</strong> (<code>docker compose up -d
    --build radiosabbelnich</code>), nicht sofort wie die meisten anderen
    Einstellungen hier. Der Icecast-Stream selbst bekommt unabhängig davon
    automatisch einen zusätzlichen HTTPS-Port, sobald dieselben
    Zertifikate in <code>.env</code> eingetragen sind — dafür gibt es
    keinen eigenen Schalter.</p>
  </details>
<form id="tls-form">
  <label class="checkbox">
    <input type="checkbox" id="tls-enabled"> <span data-i18n="cfg_tls_checkbox_label">HTTPS fürs Web-Interface aktiv</span>
  </label>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="stream-url-card">
  <div class="card-head">
    <h2 data-i18n="cfg_stream_heading">🔗 Streaming-Adresse</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_stream">Adresse für externe Player wie VLC.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_stream_hint">Adresse, die auf der Startseite unter "Streaming via VLC"
    angezeigt wird (zum Eintragen in einen externen Player). Leer lassen,
    um sie automatisch aus der Adresse zu bilden, über die die Startseite
    gerade im Browser aufgerufen wird.</p>
  </details>
<form id="stream-url-form">
  <label><span data-i18n="cfg_stream_url_label">Stream-URL</span>
    <input type="url" id="stream-url-input"
           placeholder="http://dockfish.netbird.selfhosted:8000/radiosabbelnich.mp3">
  </label>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="usage-setting">
  <label><span data-i18n="usage_toggle"></span>
    <select id="usage-mode" disabled>
      <option value="off" data-i18n="usage_no"></option>
      <option value="single" data-i18n="usage_once"></option>
      <option value="on" data-i18n="usage_yes"></option>
    </select>
  </label>
  <p class="hint" data-i18n="usage_detail"></p>
  <p id="usage-done" hidden data-i18n="usage_done"></p>
  <label class="checkbox"><input type="checkbox" id="usage-geo" disabled> <span data-i18n="usage_geo"></span></label>
  <button type="button" id="usage-save" disabled data-i18n="common_save"></button>
  <div id="usage-message" role="status"></div>
</section>
<section class="card" id="update-check-card">
  <div class="card-head">
    <h2 data-i18n="cfg_update_check_heading">🔄 Automatische Update-Prüfung</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_update">Weist auf neue Versionen hin und installiert sie auf Knopfdruck.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_update_check_hint">Prüft alle 24h per reinem Lesezugriff
    gegen GitHub, ob der <code>main</code>-Branch weiter ist als diese
    Installation. Es gibt für die Docker-Installation aktuell KEIN
    Image-Registry-Deployment — das Update läuft über
    <code>./radiosabbelnich.sh update</code> im Repo-Verzeichnis
    (git pull plus Rebuild in einem Schritt). Kein
    Auto-Update, keine automatische Installation — bei Verfügbarkeit
    erscheint nur ein Hinweis oben auf dieser Seite und der Player-Seite.</p>
  </details>
<form id="update-check-form">
  <label class="checkbox">
    <input type="checkbox" id="update-check-enabled"> <span data-i18n="cfg_update_check_checkbox">Automatisch nach Updates suchen</span>
  </label>
  <button type="submit" data-i18n="common_save">Speichern</button>
  <button type="button" id="update-check-now" data-i18n="cfg_update_check_now">Jetzt nach Updates suchen</button>
</form>
  <p class="hint" id="update-install-hint" hidden data-i18n-html="cfg_update_install_hint">Damit Updates per Knopfdruck gehen, einmal auf dem Server ausführen: <code>./radiosabbelnich.sh install-updater</code></p>
</section>

<section class="card" id="language-card">
  <div class="card-head">
    <h2 data-i18n="cfg_language_heading">🌐 Sprache</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_language">Sprache der Web-Oberfläche.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_language_hint">Sprache der Web-Oberfläche (Player- und Config-Seite). Wirkt
    sofort für neue Seitenaufrufe; diese Seite lädt nach dem Speichern
    automatisch neu. Startwert kommt aus <code>UI_LANGUAGE</code> in
    <code>.env</code>, danach gewinnt immer die hier gespeicherte
    Einstellung.</p>
  </details>
<form id="language-form">
  <fieldset class="lang-choices">
    <legend data-i18n="cfg_language_label">Sprache der Oberfläche</legend>
%%LANGUAGE_OPTIONS%%
  </fieldset>
  <button type="submit" data-i18n="common_save">Speichern</button>
</form>
</section>

<section class="card" id="resource-section">
  <div class="card-head">
    <h2 data-i18n="cfg_resources_heading">💾 Ressourcen-Verbrauch</h2>
  </div>
  <p class="desc" data-i18n="cfg_desc_resources">Verbrauch von RadioSabbelNich selbst.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n="cfg_resources_hint">Aktueller Verbrauch von RadioSabbelNich selbst (nicht des Hosts),
    alle 5 Sekunden aktualisiert.</p>
  </details>
  <table id="resource-table">
    <tr><td class="label" data-i18n="cfg_resources_ram_total">RAM gesamt</td><td class="value" id="res-ram-total">–</td></tr>
    <tr><td class="label" data-i18n="cfg_resources_ram_breakdown">davon Python / ffmpeg</td><td class="value" id="res-ram-breakdown">–</td></tr>
    <tr><td class="label" data-i18n="cfg_resources_cpu_total">CPU gesamt</td><td class="value" id="res-cpu-total">–</td></tr>
    <tr><td class="label" data-i18n="cfg_resources_ffmpeg_count">Laufende ffmpeg-Prozesse</td><td class="value" id="res-ffmpeg-count">–</td></tr>
    <tr><td class="label" data-i18n="cfg_resources_fingerprint_db">Fingerprint-DB</td><td class="value" id="res-fingerprint-db">–</td></tr>
    <tr><td class="label" data-i18n="cfg_resources_log">Logdatei (inkl. Rotation)</td><td class="value" id="res-log">–</td></tr>
    <tr><td class="label" data-i18n="cfg_resources_whisper_cache">Whisper-Modell-Cache</td><td class="value" id="res-whisper-cache">–</td></tr>
  </table>
</section>
</div>

<dialog id="add-dialog">
  <div class="card-head">
    <h2 data-i18n="cfg_add_dialog_heading">Sender hinzufügen</h2>
    <button type="button" class="icon-btn" id="btn-add-close" data-i18n-title="cfg_close" data-i18n-aria-label="cfg_close">✕</button>
  </div>
  <div class="subtabs" role="tablist">
    <button type="button" role="tab" data-addtab="single" data-i18n="cfg_add_tab_single">Einzeln</button>
    <button type="button" role="tab" data-addtab="import" data-i18n="cfg_add_tab_import">M3U-Import</button>
    <button type="button" role="tab" data-addtab="csv" data-i18n="cfg_add_tab_csv">CSV-Datei</button>
  </div>
  <div id="addtab-single">
  <form id="add-form">
  <input type="text" id="add-name" placeholder="Name" data-i18n-placeholder="cfg_add_name_placeholder" required>
  <input type="url" id="add-url" placeholder="Stream-URL (https://...)" data-i18n-placeholder="cfg_add_url_placeholder" required>
  <select id="add-category"></select>
  <select id="add-language" title="STT-Sprache (Standard: Kategorie)" data-i18n-title="cfg_station_lang_label"></select>
  <label class="checkbox"><input type="checkbox" id="add-enabled" checked> <span data-i18n="cfg_enabled_label">aktiviert</span></label>
  <button type="submit" data-i18n="cfg_add_btn">Hinzufügen</button>
</form>
  </div>
  <div id="addtab-import" hidden>
  <p class="desc" data-i18n="cfg_desc_import">Prüft eine M3U-Playlist und legt neue Sender deaktiviert unter „Unsortiert“ ab.</p>
  <details class="info"><summary data-i18n-title="cfg_info_toggle" data-i18n-aria-label="cfg_info_toggle">ⓘ</summary>
    <p class="hint" data-i18n-html="cfg_import_hint">Lädt eine M3U-Playlist und hört bei jedem Sender ein
    paar Sekunden mit: übernommen wird nur, wer dabei durchgehend Audio
    liefert (nicht bloß beim Verbinden). Neue Sender landen
    <strong>deaktiviert</strong> in der Kategorie "Unsortiert" — du
    entscheidest per Haken, wer in die Rotation darf. Kann bei einer
    langen Liste einige Minuten dauern.</p>
  </details>
  <form id="import-form">
  <label><span data-i18n="cfg_import_url_label">Playlist-URL</span>
    <input type="url" id="import-url" placeholder="http://...">
  </label>
  <button type="submit" id="btn-import" data-i18n="cfg_import_btn">Sender importieren</button>
</form>
  <div id="import-progress"></div>
  </div>
  <div id="addtab-csv" hidden>
  <p class="desc" data-i18n="cfg_csv_desc">Vergleicht eine CSV-Datei mit der Senderliste. Neue Sender landen deaktiviert unter „Unsortiert“, vorhandene bekommen Herkunft und Zusatzangaben. Gelöscht wird nichts.</p>
  <form id="csv-form">
  <label><span data-i18n="cfg_csv_file_label">CSV-Datei (UTF-8, höchstens 2 MB)</span>
    <input type="file" id="csv-file" accept=".csv,text/csv" required>
  </label>
  <button type="submit" id="btn-csv-preview" data-i18n="cfg_csv_preview_btn">Vorschau</button>
</form>
  <div id="csv-preview" hidden>
    <div id="csv-groups"></div>
    <button type="button" id="btn-csv-apply" data-i18n="cfg_csv_apply_btn">Übernehmen</button>
  </div>
  </div>
</dialog>

<div id="msg"></div>

<script>
const LANG = "%%LANG%%";
const LOCALE = "%%LOCALE%%";
const I18N = %%I18N_JSON%%;
function t(key, vars) {
  let s = (I18N && I18N[key]) || key;
  // Rechts-nach-links: eingesetzte Werte (Sendernamen, Pfade, Zahlen) als
  // eigenen Textlauf kapseln, sonst wandern Klammern und Satzzeichen.
  const rtl = document.documentElement.dir === 'rtl';
  if (vars) for (const k in vars) s = s.split('{' + k + '}').join(rtl ? '\u2068' + vars[k] + '\u2069' : vars[k]);
  return s;
}
function applyStaticI18n() {
  document.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.getAttribute('data-i18n')); });
  document.querySelectorAll('[data-i18n-html]').forEach((el) => { el.innerHTML = t(el.getAttribute('data-i18n-html')); });
  document.querySelectorAll('[data-i18n-title]').forEach((el) => { el.title = t(el.getAttribute('data-i18n-title')); });
  document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => { el.placeholder = t(el.getAttribute('data-i18n-placeholder')); });
  document.querySelectorAll('[data-i18n-aria-label]').forEach((el) => { el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria-label'))); });
}
applyStaticI18n();
function selectLanguage(code) {
  const radio = document.querySelector('input[name="ui-language"][value="' + code + '"]');
  if (radio) radio.checked = true;
}
selectLanguage(LANG);

function esc(s) {
  const d = document.createElement('div');
  d.textContent = s == null ? '' : String(s);
  return d.innerHTML;
}

let categories = [];
// Zuletzt geladene Senderliste (data.stations) -- gecacht, damit
// renderStationsList() (Sprache-Dropdown braucht lastSttCfg.languages,
// siehe dortiger Aufruf) auch dann neu rendern kann, wenn loadSettings()
// NACH loadStations() fertig wird, ohne einen weiteren API-Request
// auszulösen (gleicher Grund/gleiches Muster wie lastSttCfg unten).
let lastStationsData = null;
// "Unsortiert" landet nach einem Import oft mit hunderten Sendern (siehe
// CLAUDE.md, "Config-Seite skaliert nicht auf mehrere hundert Sender") --
// standardmäßig eingeklappt hinter einem <details>. loadStations() baut die
// Kategorie-Liste bei praktisch jeder Aktion (Haken setzen, Bearbeiten,
// Löschen, "Alle deaktivieren", ...) komplett neu auf; ohne dieses Merken
// würde <details> dabei jedes Mal wieder zuklappen.
let unsortedExpanded = false;
let stationInfos = {};
const expandedIds = new Set();
let editingId = null;
let msgTimer = null;

function showMsg(text, isError) {
  const el = document.getElementById('msg');
  // Ein modaler Dialog verdeckt alles außerhalb seiner selbst.
  const dialog = document.getElementById('add-dialog');
  const host = dialog.open ? dialog : document.body;
  if (el.parentNode !== host) host.appendChild(el);
  el.textContent = text;
  el.className = isError ? 'error' : 'ok';
  if (msgTimer) clearTimeout(msgTimer);
  msgTimer = setTimeout(() => { el.textContent = ''; el.className = ''; }, 4000);
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  let data;
  try {
    data = await res.json();
  } catch (e) {
    throw new Error(t('cfg_invalid_response'));
  }
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || ('HTTP ' + res.status));
  }
  return data;
}

async function loadStations() {
  let data;
  try {
    data = await api('/api/config/stations');
  } catch (e) {
    showMsg(t('cfg_load_stations_failed', {msg: e.message}), true);
    return;
  }
  // Land/Codec/Bitrate liefert nur /api/status, und nur für aktive Sender bei
  // eingeschalteten Sender-Infos -- ein Fehlschlag lässt die Spalten leer.
  const status = await api('/api/status').catch(() => null);
  stationInfos = {};
  for (const s of (status && status.stations) || []) {
    if (s.info) stationInfos[s.id] = s.info;
  }
  if (status && !probeMine) setProbing(status.probe_id);
  lastStationsData = data;
  categories = data.categories;
  renderSttCategoryLanguages();  // categories jetzt bekannt -- siehe dortiger Docstring
  renderStationsList();
}

// Getrennt von loadStations() (Fetch), damit loadSettings() nach seinem
// eigenen Laden neu rendern kann, sobald lastSttCfg.languages (fürs
// Sprache-Dropdown pro Sender) bereitsteht -- gleiches Timing-Problem/
// gleiche Lösung wie bei renderSttCategoryLanguages() oben.
function renderStationsList() {
  const data = lastStationsData;
  if (!data) return;

  renderNightScanSuggestions();  // braucht Sender-Namen aus lastStationsData, siehe dort
  renderNightScanCoverage();     // ebenso, siehe dort

  const addCategorySelect = document.getElementById('add-category');
  const prevAddCategory = addCategorySelect.value;
  addCategorySelect.innerHTML = categories.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
  if (categories.includes(prevAddCategory)) addCategorySelect.value = prevAddCategory;

  const addLangSelect = document.getElementById('add-language');
  const prevAddLang = addLangSelect.value;
  const addLangCodes = Object.keys((lastSttCfg && lastSttCfg.languages) || {}).sort();
  addLangSelect.innerHTML = ['<option value="">' + esc(t('cfg_station_lang_default')) + '</option>']
    .concat(addLangCodes.map(code => `<option value="${esc(code)}">${esc(code)}</option>`)).join('');
  if (addLangCodes.includes(prevAddLang)) addLangSelect.value = prevAddLang;

  const container = document.getElementById('categories');
  container.innerHTML = '';
  const emptyCategories = [];
  for (const cat of categories) {
    const stations = data.stations
      .filter(s => s.category === cat)
      .sort((a, b) => a.name.localeCompare(b.name, LOCALE));
    if (stations.length === 0) {
      emptyCategories.push(cat);
      continue;
    }

    const header = document.createElement(cat === 'Unsortiert' ? 'summary' : 'h3');
    const label = document.createElement('span');
    label.textContent = cat;
    header.appendChild(label);

    // "Unsortiert" ist die einzige Kategorie, die typischerweise durch einen
    // Import mit hunderten Sendern gefüllt wird -- hinter <details> versteckt,
    // alle anderen Kategorien bleiben unverändert immer sichtbar.
    let parent = container;
    if (cat === 'Unsortiert') {
      const badge = document.createElement('span');
      badge.className = 'badge';
      badge.textContent = stations.length;
      header.append(' ', badge);
      const details = document.createElement('details');
      details.className = 'category-details';
      details.open = unsortedExpanded;
      details.addEventListener('toggle', () => { unsortedExpanded = details.open; });
      details.appendChild(header);
      container.appendChild(details);
      parent = details;
    } else {
      header.className = 'category-header';
      container.appendChild(header);
    }

    const enabledCount = stations.filter(s => s.enabled).length;
    if (enabledCount > 0) {
      const disableAllBtn = document.createElement('button');
      disableAllBtn.type = 'button';
      disableAllBtn.className = 'disable-all-btn';
      disableAllBtn.textContent = t('cfg_disable_all_btn');
      disableAllBtn.title = t('cfg_disable_all_title', {count: enabledCount, cat});
      disableAllBtn.addEventListener('click', async (ev) => {
        ev.preventDefault(); // sonst schließt der Klick im <summary> zusätzlich das <details>
        if (!confirm(t('cfg_disable_all_confirm', {count: enabledCount, cat}))) return;
        try {
          const data = await api('/api/config/categories/' + encodeURIComponent(cat) + '/disable-all', {method: 'POST'});
          showMsg(t('cfg_disable_all_done', {count: data.changed, cat}), false);
          loadStations();
        } catch (e) {
          showMsg(t('common_error', {msg: e.message}), true);
        }
      });
      header.append(' ', disableAllBtn);
    }

    const table = document.createElement('table');
    table.className = 'station-table';
    const headRow = table.createTHead().insertRow();
    for (const [cls, key] of [['col-on', ''], ['col-name', 'cfg_col_name'], ['col-origin', 'cfg_col_origin'],
                              ['col-format', 'cfg_col_format'], ['col-weight', 'cfg_col_weight'], ['col-lang', 'cfg_col_lang'], ['col-actions', '']]) {
      const th = document.createElement('th');
      th.className = cls;
      th.textContent = key ? t(key) : '';
      headRow.appendChild(th);
    }
    const body = table.createTBody();
    for (const s of stations) {
      body.append(...renderStationRows(s));
    }
    parent.appendChild(table);
  }
  if (emptyCategories.length) {
    const p = document.createElement('p');
    p.className = 'empty';
    p.textContent = t('cfg_empty_categories', {list: emptyCategories.join(', ')});
    container.appendChild(p);
  }
}

const countryNames = window.Intl && Intl.DisplayNames
  ? new Intl.DisplayNames([LOCALE], {type: 'region'}) : null;
function countryName(code) {
  try { return (countryNames && countryNames.of(code)) || code; } catch (e) { return code; }
}

// Von Hand gesetztes Land gilt auch ohne /api/status (deaktivierte Sender).
function originCell(s) {
  const td = document.createElement('td');
  td.className = 'col-origin';
  const info = stationInfos[s.id] || {};
  const manual = s.info_override || {};
  const country = info.country || manual.country || '';
  const state = info.state || manual.state || '';
  if (!country) {
    td.textContent = '–';
    return td;
  }
  const flag = (src, label) => {
    const img = document.createElement('img');
    img.src = src;
    img.alt = label;
    img.title = label;
    img.onerror = () => img.replaceWith(label);
    td.appendChild(img);
  };
  flag('/flags/' + country.toLowerCase() + '.svg', countryName(country));
  if (state) {
    const name = t(`si_state_${state}`);
    flag('/flags/de-' + state + '.svg', name);
    const span = document.createElement('span');
    span.className = 'state-name';
    span.textContent = name;
    td.appendChild(span);
  }
  return td;
}

// Probehören läuft über den normalen Stream, also für alle Hörer.
let probingId = null;
let probeMine = false;  // nur wer die Probe gestartet hat, beendet sie beim Verlassen
let probeTimer = null;
function showProbe(btn) {
  const on = btn.dataset.id === probingId;
  btn.textContent = t(on ? 'cfg_probe_stop' : 'cfg_probe');
  btn.classList.toggle('on', on);
  btn.setAttribute('aria-pressed', on);
}
function setProbing(id) {
  probingId = id || null;
  if (!probingId) probeMine = false;
  // Nur die Knöpfe, nicht die Liste: sonst wären offene Eingaben weg.
  document.querySelectorAll('.probe-btn').forEach(showProbe);
  clearTimeout(probeTimer);
  if (probingId) probeTimer = setTimeout(checkProbe, 2000);
}
// Die Probe kann auch anders enden: Sender stumm, auf der Startseite umgeschaltet.
async function checkProbe() {
  const before = probingId;
  const status = await api('/api/status').catch(() => null);
  if (probingId !== before) return;  // inzwischen geklickt
  if (status && !status.probe_id && status.switch_error && status.switch_error.id === before) {
    showMsg(t('idx_buffered_gone', {name: status.switch_error.name}), true);
  }
  setProbing(status ? status.probe_id : before);
}
async function toggleProbe(s) {
  const start = probingId !== s.id;
  const before = probingId;
  const mineBefore = probeMine;
  setProbing(start ? s.id : null);
  probeMine = start;
  try {
    await api(start ? '/api/config/stations/' + encodeURIComponent(s.id) + '/probe' : '/api/config/probe/stop',
              {method: 'POST'});
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
    setProbing(before);
    probeMine = mineBefore;
  }
}
// Ohne offene Config-Seite gäbe es keinen STOP-Knopf mehr.
window.addEventListener('pagehide', () => {
  if (probeMine) navigator.sendBeacon('/api/config/probe/stop');
});
window.takeProbe = () => {  // für die Startseite, siehe removeConfigFrame()
  const mine = probeMine;
  probeMine = false;
  return mine;
};

// Liefert die Zeile und, aufgeklappt oder beim Bearbeiten, die Detailzeile.
function renderStationRows(s) {
  const row = document.createElement('tr');
  row.className = 'station-row' + (s.enabled ? '' : ' disabled');
  const cell = (cls) => {
    const td = document.createElement('td');
    td.className = cls;
    row.appendChild(td);
    return td;
  };
  const info = stationInfos[s.id] || {};
  const format = [info.codec, info.bitrate ? info.bitrate + ' kbit/s' : ''].filter(Boolean).join(' ');

  const checkbox = document.createElement('input');
  checkbox.type = 'checkbox';
  checkbox.checked = s.enabled;
  checkbox.title = t('cfg_enabled_label');
  checkbox.setAttribute('aria-label', t('cfg_enabled_label') + ': ' + s.name);
  checkbox.onchange = async () => {
    const wanted = checkbox.checked;
    try {
      await api('/api/config/stations/' + encodeURIComponent(s.id) + '/toggle', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({enabled: wanted}),
      });
      loadStations();
    } catch (e) {
      showMsg(t('common_error', {msg: e.message}), true);
      checkbox.checked = !wanted;
    }
  };
  cell('col-on').appendChild(checkbox);

  const nameBtn = document.createElement('button');
  nameBtn.type = 'button';
  nameBtn.className = 'name-toggle';
  nameBtn.textContent = s.name;
  const nameCell = cell('col-name');
  nameCell.appendChild(nameBtn);
  row.appendChild(originCell(s));
  cell('col-format').textContent = format || '–';
  renderWeightStepper(s, cell('col-weight'), nameCell);
  const langCell = cell('col-lang');
  if (s.language) {
    const badge = document.createElement('span');
    badge.className = 'badge';
    badge.textContent = s.language;
    badge.title = t('cfg_station_lang_badge_title');
    langCell.appendChild(badge);
    const small = badge.cloneNode(true);  // schmale Ansicht: Spalte "Sprache" fehlt dort
    small.classList.add('name-lang');
    nameCell.appendChild(small);
  }

  const actions = cell('col-actions');
  const iconButton = (icon, key, onclick) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'icon-btn';
    btn.textContent = icon;
    btn.title = t(key);
    btn.setAttribute('aria-label', t(key) + ': ' + s.name);
    btn.onclick = onclick;
    actions.appendChild(btn);
    return btn;
  };
  const probeBtn = iconButton('', 'cfg_probe_title', () => toggleProbe(s));
  probeBtn.classList.add('probe-btn');
  probeBtn.dataset.id = s.id;
  showProbe(probeBtn);
  iconButton('✎', 'common_edit', () => { editingId = s.id; renderStationsList(); });
  iconButton('🗑', 'common_delete', async () => {
    if (!confirm(t('cfg_delete_confirm', {name: s.name}))) return;
    try {
      await api('/api/config/stations/' + encodeURIComponent(s.id) + '/delete', {method: 'POST'});
      showMsg(t('cfg_deleted'), false);
      loadStations();
    } catch (e) {
      showMsg(t('common_error', {msg: e.message}), true);
    }
  });

  const detail = document.createElement('tr');
  detail.className = 'station-detail';
  const detailCell = detail.insertCell();
  detailCell.colSpan = 7;
  if (editingId === s.id) {
    renderEditFields(s, detailCell);
  } else {
    const url = document.createElement('div');
    url.textContent = s.url;
    const small = document.createElement('div');
    small.className = 'detail-format';
    small.textContent = format;
    detailCell.append(url, small);
  }
  const setOpen = (open) => {
    detail.hidden = !open;
    nameBtn.setAttribute('aria-expanded', open);
  };
  setOpen(editingId === s.id || expandedIds.has(s.id));
  row.addEventListener('click', (ev) => {
    if (ev.target.closest('input, .icon-btn') || editingId === s.id) return;
    if (expandedIds.has(s.id)) expandedIds.delete(s.id); else expandedIds.add(s.id);
    setOpen(expandedIds.has(s.id));
  });

  return [row, detail];
}

// − Zahl + direkt in der Zeile. Der neue Wert gilt sofort lokal, damit
// schnelles Mehrfachklicken keine Schritte verschluckt.
function renderWeightStepper(s, td, nameCell) {
  const weight = s.weight || 0;
  const step = (label, delta, key) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'icon-btn';
    btn.textContent = label;
    btn.title = t(key);
    btn.setAttribute('aria-label', t(key) + ': ' + s.name);
    btn.disabled = weight + delta < 0 || weight + delta > 9;
    btn.onclick = async () => {
      s.weight = weight + delta;
      renderStationsList();
      try {
        await api('/api/config/stations/' + encodeURIComponent(s.id) + '/weight', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({weight: s.weight}),
        });
      } catch (e) {
        showMsg(t('common_error', {msg: e.message}), true);
        loadStations();
      }
    };
    return btn;
  };
  const value = document.createElement('span');
  value.className = 'weight-value';
  if (weight) {
    const badge = document.createElement('span');
    badge.className = 'badge';
    badge.textContent = weight;
    value.appendChild(badge);
    const small = badge.cloneNode(true);  // schmale Ansicht: Spalte "Gewicht" fehlt dort
    small.textContent = '★' + weight;
    small.classList.add('name-weight');
    nameCell.appendChild(small);
  }
  td.append(step('−', -1, 'cfg_weight_less'), value, step('+', 1, 'cfg_weight_more'));
}

// Sichtbare Beschriftung über dem Feld: "de" bei der Sprache wurde sonst für
// das Land gehalten.
function labelled(key, control) {
  const label = document.createElement('label');
  label.className = 'edit-label';
  const text = document.createElement('span');
  text.textContent = t(key);
  label.append(text, control);
  return label;
}

const STATE_CODES = ['bw', 'by', 'be', 'bb', 'hb', 'hh', 'he', 'mv', 'ni', 'nw', 'rp', 'sl', 'sn', 'st', 'sh', 'th'];

// Spalten des CSV-Imports, die am Sender nur zur Ansicht stehen.
const CSV_FIELDS = ['homepage', 'country', 'state', 'city', 'language', 'jahrzehnt', 'genre', 'programm',
  'wortanteil', 'werbung', 'quelle', 'sicherheit', 'geprueft_am', 'status', 'bemerkung'];

// Erst beim Bearbeiten geholt: für alle Sender zusammen wären es einige
// hundert Kilobyte bei jedem Laden der Liste.
async function appendCsvInfo(stationId, fields) {
  const box = document.createElement('details');
  box.className = 'csv-info';
  box.hidden = true;
  const summary = document.createElement('summary');
  summary.textContent = t('cfg_csv_details');
  const list = document.createElement('dl');
  box.append(summary, list);
  fields.appendChild(box);
  let data;
  try {
    data = (await api('/api/config/stations/' + encodeURIComponent(stationId) + '/csv')).csv;
  } catch (e) {
    return;  // reine Zusatzanzeige
  }
  for (const key of CSV_FIELDS) {
    if (!data[key]) continue;
    const dt = document.createElement('dt');
    dt.textContent = t(`cfg_csv_f_${key}`);
    const dd = document.createElement('dd');
    if ((key === 'homepage' || key === 'quelle') && /^https?:[/][/]/i.test(data[key])) {
      const link = document.createElement('a');
      link.href = data[key];
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = data[key];
      dd.appendChild(link);
    } else {
      const code = data[key].toLowerCase();
      dd.textContent = key === 'state' && STATE_CODES.includes(code) ? t(`si_state_${code}`) : data[key];
    }
    list.append(dt, dd);
    box.hidden = false;
  }
}

function renderEditFields(s, parent) {
  const fields = document.createElement('div');
  fields.className = 'edit-fields';

  const nameInput = document.createElement('input');
  nameInput.type = 'text';
  nameInput.value = s.name;
  nameInput.placeholder = t('cfg_add_name_placeholder');

  const urlInput = document.createElement('input');
  urlInput.type = 'url';
  urlInput.value = s.url;
  urlInput.placeholder = t('cfg_field_url_placeholder');

  const catSelect = document.createElement('select');
  catSelect.innerHTML = categories.map(c =>
    `<option value="${esc(c)}"${c === s.category ? ' selected' : ''}>${esc(c)}</option>`).join('');

  // Sprache-Override pro Sender (siehe stations_store.py-Moduldocstring):
  // Optionen kommen aus lastSttCfg.languages -- ggf. noch nicht geladen
  // (siehe renderStationsList()-Docstring), dann bleibt nur "Standard".
  const langCodes = Object.keys((lastSttCfg && lastSttCfg.languages) || {}).sort();
  const langSelect = document.createElement('select');
  langSelect.innerHTML = ['<option value="">' + esc(t('cfg_station_lang_default')) + '</option>']
    .concat(langCodes.map(code =>
      `<option value="${esc(code)}"${code === (s.language || '') ? ' selected' : ''}>${esc(code)}</option>`))
    .join('');

  const weightLabel = document.createElement('label');
  weightLabel.className = 'weight-field';
  weightLabel.textContent = t('cfg_weight_label');
  const weightSelect = document.createElement('select');
  weightSelect.innerHTML = Array.from({length: 10}, (_, i) =>
    `<option value="${i}"${i === (s.weight || 0) ? ' selected' : ''}>${i}</option>`).join('');
  weightLabel.appendChild(weightSelect);
  const weightInfo = document.createElement('details');
  weightInfo.className = 'info';
  const weightSummary = document.createElement('summary');
  weightSummary.textContent = 'ⓘ';
  weightSummary.title = t('cfg_info_toggle');
  const weightHint = document.createElement('p');
  weightHint.className = 'hint';
  weightHint.textContent = t('cfg_weight_hint');
  weightInfo.append(weightSummary, weightHint);

  fields.append(nameInput, urlInput, catSelect,
                labelled('cfg_station_lang_label', langSelect), weightLabel, weightInfo);

  // Sender-Infos von Hand: haben Vorrang vor den geholten Werten.
  const manual = s.info_override || {country: '', state: '', logo_url: ''};
  const countryInput = document.createElement('input');
  countryInput.type = 'text';
  countryInput.maxLength = 2;
  countryInput.value = manual.country;
  countryInput.placeholder = t('cfg_si_country_placeholder');
  const stateSelect = document.createElement('select');
  stateSelect.innerHTML = ['<option value="">' + esc(t('cfg_si_state_auto')) + '</option>']
    .concat(STATE_CODES
      .map(c => `<option value="${c}"${c === manual.state ? ' selected' : ''}>${esc(t(`si_state_${c}`))}</option>`))
    .join('');
  const logoInput = document.createElement('input');
  logoInput.type = 'url';
  logoInput.value = manual.logo_url;
  logoInput.placeholder = t('cfg_si_logo_placeholder');
  const refreshBtn = document.createElement('button');
  refreshBtn.type = 'button';
  refreshBtn.textContent = t('cfg_si_refresh_btn');
  refreshBtn.onclick = async () => {
    try {
      await api('/api/config/stations/' + encodeURIComponent(s.id) + '/info', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({refresh: true}),
      });
      showMsg(t('cfg_si_refresh_started'), false);
    } catch (e) {
      showMsg(t('common_error', {msg: e.message}), true);
    }
  };
  fields.append(labelled('cfg_si_country_label', countryInput),
                labelled('cfg_si_state_label', stateSelect), logoInput, refreshBtn);
  appendCsvInfo(s.id, fields);
  parent.appendChild(fields);

  const saveBtn = document.createElement('button');
  saveBtn.type = 'button';
  saveBtn.textContent = t('common_save');
  saveBtn.onclick = async () => {
    try {
      await api('/api/config/stations/' + encodeURIComponent(s.id), {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          name: nameInput.value, url: urlInput.value,
          category: catSelect.value, enabled: s.enabled,
          language: langSelect.value, weight: Number(weightSelect.value),
        }),
      });
      await api('/api/config/stations/' + encodeURIComponent(s.id) + '/info', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          country: countryInput.value, state: stateSelect.value, logo_url: logoInput.value,
        }),
      });
      editingId = null;
      showMsg(t('cfg_saved'), false);
      loadStations();
    } catch (e) {
      showMsg(t('common_error', {msg: e.message}), true);
    }
  };

  const cancelBtn = document.createElement('button');
  cancelBtn.type = 'button';
  cancelBtn.textContent = t('common_cancel');
  cancelBtn.onclick = () => { editingId = null; renderStationsList(); };
  parent.append(saveBtn, ' ', cancelBtn);
}

document.getElementById('add-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const name = document.getElementById('add-name').value;
  const url = document.getElementById('add-url').value;
  const category = document.getElementById('add-category').value;
  const language = document.getElementById('add-language').value;
  const enabled = document.getElementById('add-enabled').checked;
  try {
    await api('/api/config/stations', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({name, url, category, enabled, language}),
    });
    document.getElementById('add-form').reset();
    document.getElementById('add-enabled').checked = true;
    showMsg(t('cfg_added'), false);
    loadStations();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

// loadStations() (Kategorien) und loadSettings() (STT-Konfiguration) laufen
// beim Seitenaufruf parallel, ohne aufeinander zu warten -- die Kategorie-
// Sprachen-Tabelle braucht aber Daten aus BEIDEN. Statt eine Ladereihenfolge
// zu erzwingen, merkt sich renderSttCategoryLanguages() den zuletzt
// geladenen Stand hier und wird von beiden Ladefunktionen aufgerufen;
// solange eine der beiden Quellen noch fehlt, ist der Aufruf ein No-Op.
let lastSttCfg = null;
let lastSttLangStatus = {};

function renderSttLanguages(hostPaths) {
  const stt = lastSttCfg;
  if (!stt) return;
  document.getElementById('stt-lang-vosk-host-hint').textContent = hostPaths.stt_filter_vosk_model_path
    ? t('cfg_host_path_mounted', {path: hostPaths.stt_filter_vosk_model_path, envVar: 'VOSK_MODEL_FOLDER'})
    : t('cfg_host_path_unknown');

  const tbody = document.getElementById('stt-lang-tbody');
  tbody.innerHTML = '';
  const langs = stt.languages || {};
  for (const code of Object.keys(langs).sort()) {
    const entry = langs[code];
    const err = lastSttLangStatus[code];
    let statusText, statusClass;
    if (err === undefined) { statusText = t('cfg_stt_lang_status_unknown'); statusClass = ''; }
    else if (err === null) { statusText = t('cfg_stt_lang_status_ok'); statusClass = 'status-ok'; }
    else { statusText = t('cfg_stt_lang_status_error', {error: err}); statusClass = 'status-error'; }
    const tr = document.createElement('tr');
    const actionsTd = document.createElement('td');
    tr.innerHTML = `<td>${esc(code)}</td><td>${esc(entry.vosk_model_path || '')}</td>` +
      `<td>${esc(entry.confidence_threshold)}</td><td class="${statusClass}">${esc(statusText)}</td>`;
    tr.appendChild(actionsTd);
    tbody.appendChild(tr);

    async function doDelete(deleteFiles) {
      const confirmMsg = deleteFiles
        ? t('cfg_stt_lang_delete_files_confirm', {code})
        : t('cfg_stt_lang_delete_confirm', {code});
      if (!confirm(confirmMsg)) return;
      try {
        await api('/api/config/stt-languages/' + encodeURIComponent(code) + '/delete', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({delete_files: deleteFiles}),
        });
        showMsg(t('cfg_stt_lang_deleted'), false);
        loadSettings();
      } catch (e) {
        showMsg(t('common_error', {msg: e.message}), true);
      }
    }

    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.textContent = entry.source === 'downloaded' ? t('cfg_stt_lang_delete_entry_only') : t('common_delete');
    delBtn.onclick = () => doDelete(false);
    actionsTd.appendChild(delBtn);

    // Datei-Löschoption nur für per Download entstandene Modelle -- ein
    // manuell eingetragener Pfad (z.B. der alte, read-only gemountete
    // Ordner) kann/darf hier nicht angefasst werden, siehe
    // webui._handle_stt_language_action()-Kommentar.
    if (entry.source === 'downloaded') {
      const delFilesBtn = document.createElement('button');
      delFilesBtn.type = 'button';
      delFilesBtn.textContent = t('cfg_stt_lang_delete_files_btn');
      delFilesBtn.onclick = () => doDelete(true);
      actionsTd.appendChild(delFilesBtn);
    }
  }
}

function renderSttCategoryLanguages() {
  if (!categories.length || !lastSttCfg) return;  // siehe Kommentar oben
  const tbody = document.getElementById('stt-cat-lang-tbody');
  tbody.innerHTML = '';
  const catLangs = lastSttCfg.category_languages || {};
  const langCodes = Object.keys(lastSttCfg.languages || {}).sort();
  for (const cat of categories) {
    const current = catLangs[cat] || '';
    const options = ['<option value="">' + esc(t('cfg_stt_cat_lang_default')) + '</option>']
      .concat(langCodes.map(code =>
        `<option value="${esc(code)}"${code === current ? ' selected' : ''}>${esc(code)}</option>`));
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${esc(cat)}</td><td><select>${options.join('')}</select></td>`;
    tbody.appendChild(tr);
    tr.querySelector('select').onchange = async (ev) => {
      try {
        await api('/api/config/stt-category-language', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({category: cat, lang_code: ev.target.value}),
        });
        showMsg(t('cfg_stt_cat_lang_saved'), false);
      } catch (e) {
        showMsg(t('common_error', {msg: e.message}), true);
      }
    };
  }
}

document.getElementById('stt-lang-add-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const lang_code = document.getElementById('stt-lang-code').value;
  const vosk_model_path = document.getElementById('stt-lang-vosk-path').value;
  const confidence_threshold = parseFloat(document.getElementById('stt-lang-threshold').value);
  try {
    await api('/api/config/stt-languages', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({lang_code, vosk_model_path, confidence_threshold}),
    });
    document.getElementById('stt-lang-add-form').reset();
    document.getElementById('stt-lang-threshold').value = '0.6';
    showMsg(t('cfg_stt_lang_saved'), false);
    loadSettings();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

// Katalog bekannter Vosk-Modelle fürs Download-Dropdown (siehe
// vosk_catalog.py) -- neu geladen bei jedem loadSettings()-Durchlauf
// (Aufruf am Ende von renderSttLanguages() unten), weil sich die "schon
// installiert"-Filterung mit jeder Sprachänderung verschiebt.
async function loadVoskCatalog() {
  const select = document.getElementById('stt-lang-download-select');
  let data;
  try {
    data = await api('/api/config/stt-languages/catalog');
  } catch (e) {
    return; // still bleiben -- kein kritischer Pfad, Formular bleibt einfach leer
  }
  const prev = select.value;
  select.innerHTML = data.catalog.map(e =>
    `<option value="${esc(e.key)}">${esc(e.display_name)} (~${e.size_mb} MB)</option>`).join('');
  if (data.catalog.some(e => e.key === prev)) select.value = prev;
}

let voskDownloadPolling = null;

function formatMb(bytes) {
  return (bytes / (1024 * 1024)).toFixed(0);
}

function setVoskDownloadUiRunning(running) {
  document.getElementById('btn-stt-lang-download').disabled = running;
  document.getElementById('stt-lang-download-select').disabled = running;
  document.getElementById('stt-lang-download-progress').hidden = !running;
}

async function pollVoskDownloadStatus() {
  let data;
  try {
    data = await api('/api/config/stt-languages/download/status');
  } catch (e) {
    return;
  }

  if (data.running) {
    const bar = document.getElementById('stt-lang-download-bar');
    const text = document.getElementById('stt-lang-download-status-text');
    if (data.phase === 'downloading' && data.total > 0) {
      const pct = Math.min(100, Math.round((data.downloaded / data.total) * 100));
      bar.style.width = pct + '%';
      text.textContent = t('cfg_stt_lang_download_progress_bytes',
        {done: formatMb(data.downloaded), total: formatMb(data.total), pct});
    } else if (data.phase === 'downloading') {
      bar.style.width = '0%';
      text.textContent = t('cfg_stt_lang_download_progress_unknown', {done: formatMb(data.downloaded)});
    } else if (data.phase === 'extracting') {
      bar.style.width = '100%';
      text.textContent = t('cfg_stt_lang_download_extracting');
    } else if (data.phase === 'installing') {
      bar.style.width = '100%';
      text.textContent = t('cfg_stt_lang_download_installing');
    }
    return;
  }

  if (voskDownloadPolling) {
    clearInterval(voskDownloadPolling);
    voskDownloadPolling = null;
  }
  setVoskDownloadUiRunning(false);
  if (data.phase === 'error') {
    showMsg(t('cfg_stt_lang_download_failed', {error: data.error}), true);
  } else if (data.phase === 'done' && data.result) {
    showMsg(t('cfg_stt_lang_download_done', {code: data.result.code}), false);
  }
  loadSettings();
}

document.getElementById('btn-stt-lang-download').addEventListener('click', async () => {
  const select = document.getElementById('stt-lang-download-select');
  const catalog_key = select.value;
  if (!catalog_key) return;
  try {
    setVoskDownloadUiRunning(true);
    document.getElementById('stt-lang-download-bar').style.width = '0%';
    document.getElementById('stt-lang-download-status-text').textContent = '';
    await api('/api/config/stt-languages/download', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({catalog_key}),
    });
    if (voskDownloadPolling) clearInterval(voskDownloadPolling);
    voskDownloadPolling = setInterval(pollVoskDownloadStatus, 1000);
    pollVoskDownloadStatus();
  } catch (e) {
    setVoskDownloadUiRunning(false);
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('night-scan-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const night_scan_enabled = document.getElementById('night-scan-enabled').checked;
  const hoursEnabled = document.getElementById('night-scan-hours-enabled').checked;
  let night_scan_enabled_hours = null;
  if (hoursEnabled) {
    const start = parseInt(document.getElementById('night-scan-hour-start').value, 10);
    const end = parseInt(document.getElementById('night-scan-hour-end').value, 10);
    night_scan_enabled_hours = [start, end];
  }
  const night_scan_whisper_model_size = document.getElementById('night-scan-whisper-size').value;
  const night_scan_capture_timeout_seconds = parseFloat(document.getElementById('night-scan-timeout').value);
  const night_scan_min_speech_seconds = parseFloat(document.getElementById('night-scan-min-speech').value);
  const night_scan_concurrency = parseInt(document.getElementById('night-scan-concurrency').value, 10);
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        night_scan_enabled, night_scan_enabled_hours, night_scan_whisper_model_size,
        night_scan_capture_timeout_seconds, night_scan_min_speech_seconds, night_scan_concurrency,
      }),
    });
    showMsg(t('cfg_night_scan_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

// station_id -> {label, language, confidence, scanned_at}, zuletzt aus
// settings.night_scan.suggestions geladen (siehe loadSettings()).
let lastNightScanSuggestions = {};
// station_id -> Unix-Timestamp, zuletzt aus settings.night_scan.scanned_at
// geladen -- getrennt von lastNightScanSuggestions (siehe
// settings_store.py-DEFAULTS-Kommentar: überlebt Bestätigen/Verwerfen),
// hier nur für die Fortschrittsanzeige (renderNightScanCoverage()) gebraucht.
let lastNightScanScannedAt = {};
let nightScanPolling = null;
// station_id -> true/false laut radio-browser, Zweitmeinung zum eigenen Ergebnis.
let lastDirectoryStatus = {};

async function loadOriginProposals() {
  let data;
  try {
    data = await api('/api/config/origin-proposals');
  } catch (e) {
    return;
  }
  lastDirectoryStatus = data.directory_status;
  renderNightScanSuggestions();
  const tbody = document.getElementById('origin-proposals-tbody');
  tbody.innerHTML = '';
  document.getElementById('origin-proposals-table').hidden = data.proposals.length === 0;
  document.getElementById('origin-proposals-empty').hidden = data.proposals.length !== 0;
  const place = (country, state) =>
    country ? countryName(country) + (state ? ', ' + state.toUpperCase() : '') : '–';
  for (const p of data.proposals) {
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${esc(p.name)}</td>` +
      `<td>${esc(place(p.old_country, p.old_state))}</td>` +
      `<td>${esc(place(p.new_country, p.new_state))}</td>`;
    const actionsTd = document.createElement('td');
    for (const [action, label] of [['accept', 'cfg_night_scan_confirm_btn'],
                                   ['dismiss', 'cfg_night_scan_dismiss_btn']]) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = t(label);
      btn.onclick = async () => {
        try {
          await api('/api/config/origin-proposals/' + encodeURIComponent(p.id) + '/' + action,
            {method: 'POST'});
          loadOriginProposals();
          if (action === 'accept') loadStations();
        } catch (e) {
          showMsg(t('common_error', {msg: e.message}), true);
        }
      };
      actionsTd.appendChild(btn);
    }
    tr.appendChild(actionsTd);
    tbody.appendChild(tr);
  }
}

function nightScanResultText(suggestion) {
  if (suggestion.label === 'detected') {
    const pct = Math.round((suggestion.confidence || 0) * 100);
    return t('cfg_night_scan_result_detected', {language: suggestion.language, pct});
  }
  if (suggestion.label === 'music') return t('cfg_night_scan_result_music');
  if (suggestion.label === 'unreachable') return t('cfg_night_scan_result_unreachable');
  return suggestion.label;
}

// Reine Frontend-Berechnung (Daten sind über lastStationsData/
// lastNightScanScannedAt schon da, kein eigener Endpoint nötig): wie viele
// der noch offenen (kein eigenes language-Feld) Sender wurden schon
// mindestens einmal gescannt -- getrennt nach aktiv/deaktiviert, weil das
// genau die zwei Fragen beantwortet, die bei 350+ Sendern sonst schwer zu
// überblicken sind: "ist der Aktiv-Durchlauf durch?" und "wie weit ist
// der große Rest?".
function renderNightScanCoverage() {
  const el = document.getElementById('night-scan-coverage-text');
  if (!lastStationsData) { el.textContent = ''; return; }
  const eligible = lastStationsData.stations.filter(s => !s.language);
  const active = eligible.filter(s => s.enabled);
  const disabled = eligible.filter(s => !s.enabled);
  const scannedCount = list => list.filter(s => lastNightScanScannedAt[s.id] !== undefined).length;
  el.textContent = t('cfg_night_scan_coverage', {
    activeScanned: scannedCount(active), activeTotal: active.length,
    disabledScanned: scannedCount(disabled), disabledTotal: disabled.length,
  });
}

function renderNightScanSuggestions() {
  const tbody = document.getElementById('night-scan-suggestions-tbody');
  const emptyHint = document.getElementById('night-scan-suggestions-empty');
  tbody.innerHTML = '';
  const ids = Object.keys(lastNightScanSuggestions);
  document.getElementById('night-scan-suggestions-table').hidden = ids.length === 0;
  emptyHint.hidden = ids.length !== 0;

  const stationsById = {};
  if (lastStationsData) {
    for (const s of lastStationsData.stations) stationsById[s.id] = s;
  }
  // Aktive Sender zuerst (gleiche Priorität wie beim Scan selbst, siehe
  // NightScanScheduler._run_scan()), sonst nach Namen -- bei 350+
  // möglichen Zeilen sonst unübersichtlich in Zufallsreihenfolge (Objekt-
  // Key-Reihenfolge folgt der Scan-Fertigstellung, nicht der Relevanz).
  ids.sort((a, b) => {
    const sa = stationsById[a], sb = stationsById[b];
    const enabledDiff = (sb ? sb.enabled : true) - (sa ? sa.enabled : true);
    if (enabledDiff !== 0) return enabledDiff;
    return (sa ? sa.name : a).localeCompare(sb ? sb.name : b, LOCALE);
  });

  for (const id of ids) {
    const suggestion = lastNightScanSuggestions[id];
    const station = stationsById[id];
    const name = station ? station.name : id;
    const statusText = station && !station.enabled
      ? t('cfg_night_scan_status_disabled') : t('cfg_night_scan_status_active');
    const tr = document.createElement('tr');
    tr.innerHTML = `<td>${esc(name)}</td>` +
      `<td>${esc(statusText)}</td>` +
      `<td class="label-${esc(suggestion.label)}">${esc(nightScanResultText(suggestion))}` +
      (suggestion.label === 'unreachable' && id in lastDirectoryStatus
        ? '<br><small>' + esc(t(lastDirectoryStatus[id] ? 'cfg_origin_rb_online' : 'cfg_origin_rb_offline')) + '</small>'
        : '') + '</td>';
    const actionsTd = document.createElement('td');
    tr.appendChild(actionsTd);
    tbody.appendChild(tr);

    async function act(action) {
      try {
        await api('/api/config/night-scan/suggestions/' + encodeURIComponent(id) + '/' + action,
          {method: 'POST'});
        delete lastNightScanSuggestions[id];
        renderNightScanSuggestions();
        if (action === 'confirm') { showMsg(t('cfg_night_scan_confirmed'), false); loadStations(); }
      } catch (e) {
        showMsg(t('common_error', {msg: e.message}), true);
      }
    }

    if (suggestion.label === 'detected') {
      const confirmBtn = document.createElement('button');
      confirmBtn.type = 'button';
      confirmBtn.textContent = t('cfg_night_scan_confirm_btn');
      confirmBtn.onclick = () => act('confirm');
      actionsTd.appendChild(confirmBtn);
    }
    const dismissBtn = document.createElement('button');
    dismissBtn.type = 'button';
    dismissBtn.textContent = t('cfg_night_scan_dismiss_btn');
    dismissBtn.onclick = () => act('dismiss');
    actionsTd.appendChild(dismissBtn);
  }
}

function setNightScanUiRunning(running) {
  document.getElementById('btn-night-scan-start').disabled = running;
  document.getElementById('btn-night-scan-stop').hidden = !running;
}

async function pollNightScanStatus() {
  let data;
  try {
    data = await api('/api/config/night-scan/status');
  } catch (e) {
    return;
  }

  const text = document.getElementById('night-scan-progress-text');
  if (data.running) {
    text.textContent = data.total
      ? t('cfg_night_scan_progress', {checked: data.checked, total: data.total, current: data.current || ''})
      : t('cfg_night_scan_starting');
    return;
  }

  if (nightScanPolling) {
    clearInterval(nightScanPolling);
    nightScanPolling = null;
  }
  setNightScanUiRunning(false);
  if (data.phase === 'error') {
    text.textContent = '';
    showMsg(t('cfg_night_scan_failed', {error: data.error}), true);
  } else if (data.phase === 'done' && data.result) {
    text.textContent = '';
    showMsg(t('cfg_night_scan_done', {scanned: data.result.scanned, total: data.result.total}), false);
    loadSettings();  // neue Vorschläge sichtbar machen
  }
}

document.getElementById('btn-night-scan-start').addEventListener('click', async () => {
  try {
    setNightScanUiRunning(true);
    document.getElementById('night-scan-progress-text').textContent = t('cfg_night_scan_starting');
    await api('/api/config/night-scan/start', {method: 'POST'});
    if (nightScanPolling) clearInterval(nightScanPolling);
    nightScanPolling = setInterval(pollNightScanStatus, 2000);
    pollNightScanStatus();
  } catch (e) {
    setNightScanUiRunning(false);
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('btn-night-scan-stop').addEventListener('click', async () => {
  try {
    await api('/api/config/night-scan/stop', {method: 'POST'});
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

async function loadSettings() {
  try {
    const settings = await api('/api/config/settings');
    document.getElementById('settings-seconds').value = settings.prebuffer_seconds;
    document.getElementById('settings-count').value = settings.prebuffer_count;
    document.getElementById('import-url').value = settings.import_url;
    document.getElementById('stream-url-input').value = settings.stream_url || '';
    document.getElementById('tls-enabled').checked = !!settings.tls_enabled;
    document.getElementById('update-check-enabled').checked =
      !!(settings.update_check && settings.update_check.enabled);
    selectLanguage(settings.language || LANG);

    const hostPaths = settings._host_paths || {};
    function hostPathHint(hostPath, envVar) {
      return hostPath
        ? t('cfg_host_path_mounted', {path: hostPath, envVar})
        : t('cfg_host_path_unknown');
    }

    const nb = settings.news_break || {};
    document.getElementById('nb-enabled').checked = !!nb.enabled;
    folderLists.nb.set(nb.mp3_folders || []);
    document.getElementById('nb-mp3-folder-host').textContent =
      hostPathHint(hostPaths.news_break_mp3_folders, 'NEWS_MP3_FOLDER');
    document.getElementById('nb-window').value = nb.window_minutes;
    const hours = nb.enabled_hours;
    document.getElementById('nb-hours-enabled').checked = !!hours;
    document.getElementById('nb-hour-start').value = hours ? hours[0] : '';
    document.getElementById('nb-hour-end').value = hours ? hours[1] : '';
    document.getElementById('nb-adskip-enabled').checked = !!nb.ad_prebuffer_enabled;
    document.getElementById('nb-adskip-lead').value = nb.ad_prebuffer_lead_seconds;
    document.getElementById('nb-speechgate-enabled').checked = !!nb.require_speech_in_window;
    document.getElementById('nb-speechgate-window').value = nb.speech_gate_window_minutes;
    document.getElementById('nb-speechgate-streak').value = nb.speech_gate_streak;
    document.getElementById('nb-tag-missing').checked = !!nb.tag_missing;
    document.getElementById('nb-tag-readonly').hidden = settings._news_break_writable !== false;

    const ml = settings.music_library || {};
    folderLists.ml.set(ml.paths || []);
    document.getElementById('ml-folder-host').textContent =
      hostPathHint(hostPaths.music_library_path, 'MUSIC_LIBRARY_FOLDER');

    const stt = settings.stt_filter || {};
    document.getElementById('stt-enabled').checked = !!stt.enabled;
    document.getElementById('stt-engine').value = stt.engine || 'vosk';
    document.getElementById('stt-whisper-size').value = stt.whisper_model_size || '';
    document.getElementById('stt-interval').value = stt.sample_interval_seconds;
    document.getElementById('stt-combine').value = stt.combine_mode || 'and';

    lastSttCfg = stt;
    lastSttLangStatus = settings._stt_language_status || {};
    renderSttLanguages(hostPaths);
    renderSttCategoryLanguages();  // siehe Docstring dort (categories ggf. noch nicht da)
    renderStationsList();  // Sprache-Dropdown pro Sender braucht lastSttCfg.languages, siehe dort
    if (!voskDownloadPolling) loadVoskCatalog();  // während eines laufenden Downloads nicht überschreiben

    const titleLog = settings.title_log || {};
    document.getElementById('title-log-enabled').checked = !!titleLog.enabled;
    document.getElementById('title-log-days').value = titleLog.retention_days ?? 30;

    document.getElementById('stats-enabled').checked = !!(settings.statistics || {}).enabled;

    const gapCheck = settings.gap_check || {};
    document.getElementById('gaps-enabled').checked = !!gapCheck.enabled;
    document.getElementById('gaps-threshold').value = gapCheck.threshold_dbfs;
    document.getElementById('gaps-min').value = gapCheck.min_seconds;

    const stationInfo = settings.station_info || {};
    document.getElementById('si-enabled').checked = !!stationInfo.enabled;
    document.getElementById('si-green').value = stationInfo.green_max;
    document.getElementById('si-red').value = stationInfo.red_min;
    document.getElementById('si-min-hours').value = stationInfo.min_hours;

    const protection = settings.artist_protection || {};
    document.getElementById('protect-enabled').checked = !!protection.enabled;
    document.getElementById('protect-artists').value = (protection.artists || []).join('\\n');
    document.getElementById('protect-max-minutes').value = protection.max_minutes ?? 5;

    const songRecognition = settings.song_recognition || {};
    document.getElementById('song-skip-german-enabled').checked = !!songRecognition.skip_german_enabled;
    const xmas = settings.christmas || {};
    const dayMonth = v => v ? v.slice(3) + '.' + v.slice(0, 2) + '.' : '';
    document.getElementById('xmas-mode').value = xmas.mode || 'off';
    document.getElementById('xmas-start').value = dayMonth(xmas.start);
    document.getElementById('xmas-end').value = dayMonth(xmas.end);
    document.getElementById('xmas-online').checked = !!xmas.online_check;
    document.getElementById('song-auto-language-enabled').checked = !!songRecognition.auto_language_detect_enabled;
    document.getElementById('song-auto-language-model').value = songRecognition.auto_language_whisper_model_size || 'small';
    document.getElementById('song-auto-language-confidence').value =
      songRecognition.auto_language_min_confidence ?? 0.8;

    const nightScan = settings.night_scan || {};
    document.getElementById('night-scan-enabled').checked = !!nightScan.enabled;
    const nsHours = nightScan.enabled_hours;
    document.getElementById('night-scan-hours-enabled').checked = !!nsHours;
    document.getElementById('night-scan-hour-start').value = nsHours ? nsHours[0] : '';
    document.getElementById('night-scan-hour-end').value = nsHours ? nsHours[1] : '';
    document.getElementById('night-scan-whisper-size').value = nightScan.whisper_model_size || '';
    document.getElementById('night-scan-timeout').value = nightScan.capture_timeout_seconds;
    document.getElementById('night-scan-min-speech').value = nightScan.min_speech_seconds;
    document.getElementById('night-scan-concurrency').value = nightScan.concurrency;
    lastNightScanSuggestions = nightScan.suggestions || {};
    lastNightScanScannedAt = nightScan.scanned_at || {};
    renderNightScanSuggestions();
    renderNightScanCoverage();
  } catch (e) {
    showMsg(t('cfg_load_settings_failed', {msg: e.message}), true);
  }

  try {
    const status = await api('/api/status');
    const stt = status.stt_status || {};
    const line = document.getElementById('stt-status-line');
    if (!stt.engine) {
      line.textContent = t('cfg_stt_status_disabled');
    } else if (stt.available) {
      line.textContent = t('cfg_stt_status_active', {engine: stt.engine});
    } else {
      line.textContent = t('cfg_stt_status_error', {error: stt.error || t('cfg_stt_status_model_not_loadable')});
    }
  } catch (e) {
    // Statuszeile ist rein informativ -- ein Fehlschlag hier soll das
    // Laden der übrigen Einstellungen (oben) nicht als Fehler melden.
  }
}

document.getElementById('settings-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const prebuffer_seconds = parseFloat(document.getElementById('settings-seconds').value);
  const prebuffer_count = parseInt(document.getElementById('settings-count').value, 10);
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({prebuffer_seconds, prebuffer_count}),
    });
    showMsg(t('cfg_buffer_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('stream-url-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const stream_url = document.getElementById('stream-url-input').value;
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({stream_url}),
    });
    showMsg(t('cfg_stream_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('tls-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const tls_enabled = document.getElementById('tls-enabled').checked;
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({tls_enabled}),
    });
    showMsg(t('cfg_tls_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('update-check-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const update_check_enabled = document.getElementById('update-check-enabled').checked;
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({update_check_enabled}),
    });
    showMsg(t('cfg_update_check_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('update-check-now').addEventListener('click', async (ev) => {
  ev.currentTarget.disabled = true;
  const btn = ev.currentTarget;
  try {
    const d = await api('/api/update/check', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}',
    });
    renderUpdate(d);
    showMsg(d.update_available ? t('update_available', {version: d.last_known_remote_version.split(' ')[0]}) : t('cfg_update_none'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
  btn.disabled = false;
});

document.getElementById('title-log-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        title_log_enabled: document.getElementById('title-log-enabled').checked,
        title_log_retention_days: parseInt(document.getElementById('title-log-days').value, 10),
      }),
    });
    showMsg(t('cfg_log_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('si-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        station_info_enabled: document.getElementById('si-enabled').checked,
        station_info_green_max: document.getElementById('si-green').value,
        station_info_red_min: document.getElementById('si-red').value,
        station_info_min_hours: document.getElementById('si-min-hours').value,
      }),
    });
    showMsg(t('cfg_saved'), false);
    loadStations();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('stats-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({statistics_enabled: document.getElementById('stats-enabled').checked}),
    });
    showMsg(t('cfg_stats_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('gaps-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        gap_check_enabled: document.getElementById('gaps-enabled').checked,
        gap_check_threshold_dbfs: parseFloat(document.getElementById('gaps-threshold').value),
        gap_check_min_seconds: parseFloat(document.getElementById('gaps-min').value),
      }),
    });
    showMsg(t('cfg_gaps_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

// Beim Aufklappen frisch laden; Zellen per textContent, Titel kommen von außen.
document.getElementById('title-log-details').addEventListener('toggle', async (ev) => {
  if (!ev.target.open) return;
  const body = document.getElementById('title-log-rows');
  try {
    const data = await api('/api/title-log');
    body.textContent = '';
    for (const entry of data.entries) {
      const row = body.insertRow();
      const when = new Date(entry.started_at * 1000).toLocaleString([], {dateStyle: 'short', timeStyle: 'short'});
      for (const value of [when, entry.station_name, entry.artist, entry.title]) {
        row.insertCell().textContent = value;
      }
    }
    if (!data.entries.length) body.insertRow().insertCell().textContent = t('cfg_log_empty');
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('protect-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        artist_protection_enabled: document.getElementById('protect-enabled').checked,
        artist_protection_artists: document.getElementById('protect-artists').value,
        artist_protection_max_minutes: parseInt(document.getElementById('protect-max-minutes').value, 10),
      }),
    });
    showMsg(t('cfg_protect_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('christmas-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        christmas_mode: document.getElementById('xmas-mode').value,
        christmas_start: document.getElementById('xmas-start').value,
        christmas_end: document.getElementById('xmas-end').value,
        christmas_online_check: document.getElementById('xmas-online').checked,
      }),
    });
    showMsg(t('cfg_xmas_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('song-skip-german-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const song_recognition_skip_german_enabled = document.getElementById('song-skip-german-enabled').checked;
  const song_recognition_auto_language_detect_enabled = document.getElementById('song-auto-language-enabled').checked;
  const song_recognition_auto_language_whisper_model_size = document.getElementById('song-auto-language-model').value;
  const song_recognition_auto_language_min_confidence =
    parseFloat(document.getElementById('song-auto-language-confidence').value);
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        song_recognition_skip_german_enabled,
        song_recognition_auto_language_detect_enabled,
        song_recognition_auto_language_whisper_model_size,
        song_recognition_auto_language_min_confidence,
      }),
    });
    showMsg(t('cfg_song_skip_german_saved'), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('language-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const language = document.querySelector('input[name="ui-language"]:checked').value;
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({language}),
    });
    showMsg(t('cfg_language_saved'), false);
    setTimeout(() => location.reload(), 600);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('news-break-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const news_break_enabled = document.getElementById('nb-enabled').checked;
  const news_break_mp3_folders = folderLists.nb.folders;
  const news_break_window_minutes = parseFloat(document.getElementById('nb-window').value);
  const hoursEnabled = document.getElementById('nb-hours-enabled').checked;
  let news_break_enabled_hours = null;
  if (hoursEnabled) {
    const start = parseInt(document.getElementById('nb-hour-start').value, 10);
    const end = parseInt(document.getElementById('nb-hour-end').value, 10);
    news_break_enabled_hours = [start, end];
  }
  const news_break_ad_prebuffer_enabled = document.getElementById('nb-adskip-enabled').checked;
  const news_break_ad_prebuffer_lead_seconds = parseFloat(document.getElementById('nb-adskip-lead').value);
  const news_break_require_speech_in_window = document.getElementById('nb-speechgate-enabled').checked;
  const news_break_speech_gate_window_minutes = parseFloat(document.getElementById('nb-speechgate-window').value);
  const news_break_tag_missing = document.getElementById('nb-tag-missing').checked;
  const news_break_speech_gate_streak = parseInt(document.getElementById('nb-speechgate-streak').value, 10);
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        news_break_enabled, news_break_mp3_folders, news_break_window_minutes,
        news_break_enabled_hours,
        news_break_ad_prebuffer_enabled, news_break_ad_prebuffer_lead_seconds,
        news_break_require_speech_in_window, news_break_speech_gate_window_minutes,
        news_break_speech_gate_streak, news_break_tag_missing,
      }),
    });
    showMsg(t('cfg_news_break_saved'), false);
    folderLists.nb.refresh();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('music-library-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const music_library_paths = folderLists.ml.folders;
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({music_library_paths}),
    });
    showMsg(t('cfg_music_library_saved'), false);
    folderLists.ml.refresh();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

// Gemeinsamer Baustein für die Breadcrumb-Ordnerauswahl (siehe
// folder_browse.py/CLAUDE.md) -- EIN Satz Funktionen, zwei unabhängige
// Einbindungen (News-Break-MP3-Pfad, Musiksammlung-Root). Welcher der
// beiden hidden inputs (nb-folder-value/ml-folder-value) mit dem Ergebnis
// beschrieben wird, entscheidet nur, welches "els"-Objekt initFolderBrowser()
// für die jeweilige Instanz zusammenstellt -- browseFolder() selbst kennt
// keinen der beiden Config-Keys.
async function browseFolder(target, relPath, els, updateSelection) {
  let data;
  try {
    const res = await fetch('/api/browse-folder?target=' + encodeURIComponent(target) +
                             '&path=' + encodeURIComponent(relPath));
    data = await res.json();
  } catch (e) {
    els.list.textContent = t('common_error', {msg: e.message});
    return;
  }
  if (updateSelection !== false) {
    els.hiddenInput.value = data.absolute_path;
    els.selectedHint.textContent = t('cfg_folder_selected', {path: data.absolute_path});
  }
  els.breadcrumb.innerHTML = '';
  data.breadcrumb.forEach((seg, i) => {
    if (i > 0) els.breadcrumb.appendChild(document.createTextNode(' / '));
    const a = document.createElement('a');
    a.href = '#';
    a.textContent = seg.name;
    a.addEventListener('click', (ev) => {
      ev.preventDefault();
      browseFolder(target, seg.path, els, true);
    });
    els.breadcrumb.appendChild(a);
  });
  els.list.innerHTML = '';
  if (data.error) {
    const p = document.createElement('p');
    p.className = 'hint';
    p.textContent = t('cfg_folder_error', {msg: data.error});
    els.list.appendChild(p);
  } else if (data.folders.length === 0) {
    const p = document.createElement('p');
    p.className = 'hint';
    p.textContent = t('cfg_folder_empty');
    els.list.appendChild(p);
  } else {
    data.folders.forEach((name) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = '📁 ' + name;
      btn.addEventListener('click', () => {
        const newPath = data.path ? data.path + '/' + name : name;
        browseFolder(target, newPath, els, true);
      });
      els.list.appendChild(btn);
    });
  }
}

function initFolderBrowser(target, prefix) {
  document.getElementById(prefix + '-folder-picker').innerHTML =
    `<p class="hint" id="${prefix}-folder-selected"></p>` +
    `<div class="folder-browser"><div class="folder-browser-breadcrumb" id="${prefix}-folder-breadcrumb"></div>` +
    `<div class="folder-browser-list" id="${prefix}-folder-list"></div></div>` +
    `<input type="hidden" id="${prefix}-folder-value">`;
  const els = {
    breadcrumb: document.getElementById(prefix + '-folder-breadcrumb'),
    list: document.getElementById(prefix + '-folder-list'),
    hiddenInput: document.getElementById(prefix + '-folder-value'),
    selectedHint: document.getElementById(prefix + '-folder-selected'),
  };
  // updateSelection=false: nur zum Navigieren rendern, den per loadSettings()
  // gesetzten gespeicherten Wert NICHT mit dem Root überschreiben -- sonst
  // würde ein Klick auf "Speichern" ohne vorheriges Durchklicken den Ordner
  // stillschweigend auf den Root zurücksetzen.
  browseFolder(target, '', els, false);
}

// Die Ordnerliste unter dem Browser, je einmal für Nachrichten-Pause und Player.
// `folders` ist der Stand im Formular (gilt erst nach "Speichern"), `status` der
// des Dienstes. `texts` sind die Stellen, an denen sich beide unterscheiden.
function folderList(target, prefix, url, texts) {
  initFolderBrowser(target, prefix);
  const list = {folders: []};
  let status = {folders: [], total: 0}, timer;
  function row(path) {
    const info = status.folders.find((f) => f.path === path);
    const li = document.createElement('li');
    const text = document.createElement('span');
    const state = document.createElement('small');
    const remove = document.createElement('button');
    text.textContent = path;
    // Ausgeschrieben, sonst fände die Prüfung der Übersetzungen die Texte nicht.
    state.textContent = !info ? t('cfg_nb_folder_unsaved') : {
      ok: texts.count(info.count),
      empty: texts.empty(),
      missing: t('cfg_nb_folder_missing'),
      forbidden: t('cfg_nb_folder_forbidden'),
      pending: t('cfg_nb_folder_pending'),
    }[info.state];
    if (info && !['ok', 'pending'].includes(info.state)) li.className = 'bad';
    remove.type = 'button';
    remove.textContent = '✕';
    remove.title = t('cfg_nb_folder_remove');
    remove.setAttribute('aria-label', t('cfg_nb_folder_remove') + ': ' + path);
    remove.addEventListener('click', () => {
      list.folders = list.folders.filter((p) => p !== path);
      render();
    });
    text.append(state);
    li.append(text, remove);
    return li;
  }
  function render() {
    document.getElementById(prefix + '-folders').replaceChildren(...list.folders.map(row));
    document.getElementById(prefix + '-folders-total').textContent = status.unusable
      ? texts.unusable() : t('cfg_nb_folders_total', {n: status.total});
  }
  list.refresh = async () => {
    clearTimeout(timer);
    try {
      status = await api(url);
    } catch (e) {
      return;
    }
    render();
    if (status.folders.some((f) => f.state === 'pending' || f.scanning)) timer = setTimeout(list.refresh, 2000);
  };
  list.set = (folders) => {
    list.folders = folders;
    render();
    list.refresh();
  };
  document.getElementById(prefix + '-folder-add').addEventListener('click', () => {
    const path = document.getElementById(prefix + '-folder-value').value;
    if (!path) showMsg(t('cfg_nb_folder_choose'), true);
    else if (list.folders.includes(path)) showMsg(t('cfg_nb_folder_known'), true);
    else {
      list.folders = list.folders.concat(path);
      render();
    }
  });
  return list;
}
const folderLists = {
  nb: folderList('news_break', 'nb', '/api/config/news-folders', {
    count: (n) => t('cfg_nb_folder_count', {n}), empty: () => t('cfg_nb_folder_empty'),
    unusable: () => t('news_break_unusable')}),
  ml: folderList('music_library', 'ml', '/api/config/music-folders', {
    count: (n) => t('cfg_ml_folder_count', {n}), empty: () => t('cfg_ml_folder_empty'),
    unusable: () => t('cfg_ml_unusable')}),
};

document.getElementById('stt-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const stt_filter_enabled = document.getElementById('stt-enabled').checked;
  const stt_filter_engine = document.getElementById('stt-engine').value;
  const stt_filter_whisper_model_size = document.getElementById('stt-whisper-size').value;
  const stt_filter_sample_interval_seconds = parseFloat(document.getElementById('stt-interval').value);
  const stt_filter_combine_mode = document.getElementById('stt-combine').value;
  try {
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        stt_filter_enabled, stt_filter_engine,
        stt_filter_whisper_model_size, stt_filter_sample_interval_seconds,
        stt_filter_combine_mode,
      }),
    });
    showMsg(t('cfg_stt_saved'), false);
    loadSettings();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

let importPolling = null;

function setImportProgress(text) {
  document.getElementById('import-progress').textContent = text;
  // Auch in der Senderliste, damit ein Import bei geschlossenem Dialog sichtbar bleibt.
  document.getElementById('import-progress-list').textContent = text;
}

async function pollImportStatus() {
  let data;
  try {
    data = await api('/api/config/import/status');
  } catch (e) {
    setImportProgress(t('cfg_import_progress_error', {msg: e.message}));
    return;
  }

  if (data.phase === 'downloading') {
    setImportProgress(t('cfg_import_loading_playlist'));
  } else if (data.phase === 'checking') {
    setImportProgress(t('cfg_import_checking', {checked: data.checked, total: data.total}));
  }

  if (!data.running) {
    clearInterval(importPolling);
    importPolling = null;
    document.getElementById('btn-import').disabled = false;
    if (data.phase === 'error') {
      setImportProgress('');
      showMsg(t('cfg_import_failed', {error: data.error}), true);
    } else if (data.phase === 'done' && data.result) {
      const r = data.result;
      setImportProgress('');
      showMsg(t('cfg_import_result', {checked: r.checked, working: r.working, added: r.added}), false);
      loadStations();
    }
  }
}

document.getElementById('import-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const import_url = document.getElementById('import-url').value;
  const btn = document.getElementById('btn-import');
  try {
    // URL mitspeichern, falls geändert, bevor der Import losläuft
    await api('/api/config/settings', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({import_url}),
    });
    btn.disabled = true;
    setImportProgress(t('cfg_import_starting'));
    await api('/api/config/import/start', {method: 'POST'});
    if (importPolling) clearInterval(importPolling);
    importPolling = setInterval(pollImportStatus, 1000);
    pollImportStatus();
  } catch (e) {
    btn.disabled = false;
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

// CSV-Import: dieselbe Datei geht zweimal zum Server, erst für die Vorschau,
// dann mit deren Prüfsumme zum Übernehmen.
const CSV_MAX_BYTES = 2 * 1024 * 1024;
let csvFile = null;
let csvDigest = '';

function resetCsvPreview() {
  csvFile = null;
  document.getElementById('csv-preview').hidden = true;
  document.getElementById('csv-groups').replaceChildren();
}

function csvOrigin(origin) {
  const [country, state] = origin;
  return (country || '–') + (state ? ' / ' + t(`si_state_${state}`) : '');
}

function csvLine(entry) {
  const parts = [];
  if (entry.reason) parts.push(t(`cfg_csv_r_${entry.reason}`, {status: entry.status || ''}));
  for (const note of entry.notes || []) parts.push(t(`cfg_csv_r_${note}`, {status: entry.status || ''}));
  if (entry.origin && entry.old_origin) {
    parts.push(csvOrigin(entry.old_origin) + ' → ' + csvOrigin(entry.origin));
  } else if (entry.origin && entry.origin[0]) {
    parts.push(csvOrigin(entry.origin));
  }
  const li = document.createElement('li');
  li.textContent = t('cfg_csv_line', {line: entry.line}) + ': ' + (entry.name || '–')
    + (parts.length ? ' (' + parts.join('; ') + ')' : '');
  return li;
}

function csvUpload(path) {
  return api('/api/config/csv-import/' + path, {
    method: 'POST', headers: {'Content-Type': 'text/csv'}, body: csvFile,
  });
}

document.getElementById('csv-file').addEventListener('change', resetCsvPreview);

document.getElementById('csv-form').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  resetCsvPreview();
  const file = document.getElementById('csv-file').files[0];
  const btn = document.getElementById('btn-csv-preview');
  if (!file) return;
  if (file.size > CSV_MAX_BYTES) {
    showMsg(t('cfg_csv_too_big'), true);
    return;
  }
  btn.disabled = true;
  try {
    csvFile = file;
    const data = await csvUpload('preview');
    if (csvFile !== file) return;  // inzwischen eine andere Datei gewählt
    csvDigest = data.digest;
    const titles = {
      new: t('cfg_csv_new', {n: data.new.length}),
      existing: t('cfg_csv_existing', {n: data.existing.length}),
      skipped: t('cfg_csv_skipped', {n: data.skipped.length}),
      invalid: t('cfg_csv_invalid', {n: data.invalid.length}),
    };
    for (const [group, title] of Object.entries(titles)) {
      const box = document.createElement('details');
      const summary = document.createElement('summary');
      summary.textContent = title;
      const list = document.createElement('ul');
      list.append(...data[group].map(csvLine));
      box.append(summary, list);
      box.open = group !== 'existing' && data[group].length > 0;
      document.getElementById('csv-groups').appendChild(box);
    }
    document.getElementById('btn-csv-apply').disabled = !data.writes;
    document.getElementById('csv-preview').hidden = false;
  } catch (e) {
    resetCsvPreview();
    showMsg(t('common_error', {msg: e.message}), true);
  } finally {
    btn.disabled = false;
  }
});

document.getElementById('btn-csv-apply').addEventListener('click', async () => {
  const btn = document.getElementById('btn-csv-apply');
  btn.disabled = true;
  try {
    const r = await csvUpload('apply?digest=' + encodeURIComponent(csvDigest));
    showMsg(t('cfg_csv_result', {added: r.added, updated: r.updated}), false);
    document.getElementById('csv-form').reset();
    loadStations();
    loadOriginProposals();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
  // Auch nach einem Fehler: die Vorschau gilt dann nicht mehr.
  resetCsvPreview();
});

document.getElementById('btn-clear-fingerprints').addEventListener('click', async () => {
  if (!confirm(t('cfg_fingerprint_clear_confirm'))) {
    return;
  }
  try {
    const data = await api('/api/fingerprint/clear', {method: 'POST'});
    showMsg(t('cfg_fingerprint_cleared', {cleared: data.cleared}), false);
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

function formatBytes(n) {
  if (!n) return '0 MB';
  const mb = n / (1024 * 1024);
  return (mb >= 1000 ? (mb / 1024).toFixed(2) + ' GB' : mb.toFixed(1) + ' MB');
}

async function loadResources() {
  try {
    const r = await api('/api/resources');
    document.getElementById('res-ram-total').textContent = formatBytes(r.total_rss_bytes);
    document.getElementById('res-ram-breakdown').textContent =
      formatBytes(r.main_rss_bytes) + ' / ' + formatBytes(r.ffmpeg_rss_bytes);
    document.getElementById('res-cpu-total').textContent = r.total_cpu_percent.toFixed(1) + ' %';
    document.getElementById('res-ffmpeg-count').textContent = r.ffmpeg_count;
    document.getElementById('res-fingerprint-db').textContent = formatBytes(r.fingerprint_db_bytes);
    document.getElementById('res-log').textContent = formatBytes(r.log_bytes);
    document.getElementById('res-whisper-cache').textContent = formatBytes(r.whisper_cache_bytes);
  } catch (e) {
    // Rein informatives Panel -- ein Fehlschlag hier soll den Rest der
    // Config-Seite nicht als Fehler melden (gleiches Muster wie die
    // STT-Statuszeile in loadSettings()).
  }
}

function formatPct(x) {
  return x == null ? '–' : (x * 100).toFixed(1) + ' %';
}

function acoustidStatusLabel(status) {
  if (!status || !status.state) return t('cfg_songstats_acoustid_status_none');
  const when = status.checked_at ? new Date(status.checked_at * 1000).toLocaleString() : '';
  const labels = {
    ok: t('cfg_songstats_acoustid_status_ok'),
    rate_limited: t('cfg_songstats_acoustid_status_rate_limited'),
    network_error: t('cfg_songstats_acoustid_status_network'),
    acoustid_error: t('cfg_songstats_acoustid_status_error', {code: status.error_code ?? '?'}),
  };
  const label = labels[status.state] || status.state;
  return when ? `${label} (${when})` : label;
}

function renderHistogram(buckets) {
  const el = document.getElementById('song-stats-histogram');
  el.innerHTML = '';
  const maxCount = Math.max(1, ...buckets.map(b => Math.max(b.hits, b.misses)));
  for (const b of buckets) {
    if (b.hits === 0 && b.misses === 0) continue;
    const row = document.createElement('div');
    row.className = 'hist-row';
    const rangeLabel = document.createElement('span');
    rangeLabel.textContent = b.lo.toFixed(2) + '–' + b.hi.toFixed(2);
    const hitTrack = document.createElement('div');
    hitTrack.className = 'hist-bar-track';
    hitTrack.title = `${b.hits} Hits`;
    const hitBar = document.createElement('div');
    hitBar.className = 'hist-bar-hit';
    hitBar.style.width = (b.hits / maxCount * 100) + '%';
    hitTrack.appendChild(hitBar);
    const missTrack = document.createElement('div');
    missTrack.className = 'hist-bar-track';
    missTrack.title = `${b.misses} Misses`;
    const missBar = document.createElement('div');
    missBar.className = 'hist-bar-miss';
    missBar.style.width = (b.misses / maxCount * 100) + '%';
    missTrack.appendChild(missBar);
    row.append(rangeLabel, hitTrack, missTrack);
    el.appendChild(row);
  }
}

function renderStatsTable(tableEl, rows, cols) {
  tableEl.innerHTML = '';
  for (const row of rows) {
    const tr = document.createElement('tr');
    for (const col of cols) {
      const td = document.createElement('td');
      td.textContent = row[col];
      tr.appendChild(td);
    }
    tableEl.appendChild(tr);
  }
}

// Eigener Renderer statt renderStatsTable() oben: braucht pro Zeile einen
// Klick-Button (Korrektur-UI für is_german_language, siehe README.md,
// "Deutschsprachige Musik ausblenden") -- renderStatsTable() kann nur
// Text-Zellen, keine Event-Handler.
async function markSongGerman(songId, isGerman) {
  try {
    const res = await fetch('/api/song/mark-german', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({song_id: songId, is_german: isGerman}),
    });
    const data = await res.json();
    if (data.ok) {
      loadSongRecognitionStats();
    } else {
      showMsg(data.error, true);
    }
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
}

function renderSongsTable(tableEl, rows) {
  tableEl.innerHTML = '';
  for (const row of rows) {
    const tr = document.createElement('tr');

    const songTd = document.createElement('td');
    songTd.textContent = `${row.artist} – ${row.title}`;
    tr.appendChild(songTd);

    const playsTd = document.createElement('td');
    playsTd.textContent = row.play_count;
    tr.appendChild(playsTd);

    const stationTd = document.createElement('td');
    stationTd.textContent = row.station_id || '–';
    tr.appendChild(stationTd);

    const langTd = document.createElement('td');
    const stateSpan = document.createElement('span');
    stateSpan.textContent = row.is_german === true ? t('cfg_songstats_lang_german')
      : row.is_german === false ? t('cfg_songstats_lang_not_german')
      : t('cfg_songstats_lang_unknown');
    langTd.appendChild(stateSpan);

    const markBtn = document.createElement('button');
    markBtn.type = 'button';
    markBtn.textContent = t('cfg_songstats_mark_german_btn');
    markBtn.disabled = row.is_german === true;
    markBtn.addEventListener('click', () => markSongGerman(row.song_id, true));
    langTd.appendChild(document.createTextNode(' '));
    langTd.appendChild(markBtn);

    const unmarkBtn = document.createElement('button');
    unmarkBtn.type = 'button';
    unmarkBtn.textContent = t('cfg_songstats_unmark_german_btn');
    unmarkBtn.disabled = row.is_german === false;
    unmarkBtn.addEventListener('click', () => markSongGerman(row.song_id, false));
    langTd.appendChild(document.createTextNode(' '));
    langTd.appendChild(unmarkBtn);

    const xmasBtn = document.createElement('button');
    xmasBtn.type = 'button';
    xmasBtn.textContent = t(row.is_christmas ? 'cfg_xmas_unmark_btn' : 'cfg_xmas_mark_btn');
    xmasBtn.addEventListener('click', async () => {
      try {
        await api('/api/song/mark-christmas', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({song_id: row.song_id, is_christmas: !row.is_christmas}),
        });
        loadSongRecognitionStats();
      } catch (e) {
        showMsg(t('common_error', {msg: e.message}), true);
      }
    });
    langTd.appendChild(document.createTextNode(' '));
    langTd.appendChild(xmasBtn);

    tr.appendChild(langTd);
    tableEl.appendChild(tr);
  }
}

async function loadSongRecognitionStats() {
  try {
    const s = await api('/api/song-recognition/stats');
    document.getElementById('song-stats-disabled').hidden = s.enabled;
    document.getElementById('song-stats-content').hidden = !s.enabled;
    if (!s.enabled) return;

    const loc = s.local, aud = s.acoustid, ml = loc.match_log;
    document.getElementById('song-stats-entries').textContent =
      `${loc.total_entries} (${loc.with_title} ${t('cfg_songstats_with_title')} / ${loc.without_title} ${t('cfg_songstats_without_title')})`;
    document.getElementById('song-stats-matchlog').textContent = ml.total;
    document.getElementById('song-stats-period').textContent =
      ml.first_ts ? `${ml.first_ts} – ${ml.last_ts}` : '–';
    document.getElementById('song-stats-hitrate').textContent =
      ml.total ? `${formatPct(ml.hit_rate)} (${ml.hits}/${ml.misses})` : '–';
    document.getElementById('song-stats-threshold').textContent = ml.current_threshold;
    if (ml.separation) {
      document.getElementById('song-stats-gap').textContent = ml.separation.clean_gap
        ? t('cfg_songstats_gap_clean', {value: ml.separation.suggested_threshold.toFixed(4)})
        : t('cfg_songstats_gap_overlap', {miss: ml.separation.miss_max.toFixed(4), hit: ml.separation.hit_min.toFixed(4)});
    } else {
      document.getElementById('song-stats-gap').textContent = t('cfg_songstats_gap_insufficient');
    }

    const hp = ml.hit_percentiles || {}, mp = ml.miss_percentiles || {};
    for (const p of [10, 25, 50, 75, 90]) {
      document.getElementById('pct-hit-' + p).textContent = hp[p] != null ? hp[p].toFixed(4) : '–';
      document.getElementById('pct-miss-' + p).textContent = mp[p] != null ? mp[p].toFixed(4) : '–';
    }
    renderHistogram(ml.histogram || []);

    renderStatsTable(
      document.getElementById('song-stats-stations-table'),
      loc.top_stations.map(row => ({
        station: row.station_id || '–', entries: row.entries,
        titled: row.with_title, plays: row.plays,
      })),
      ['station', 'entries', 'titled', 'plays'],
    );
    renderSongsTable(document.getElementById('song-stats-songs-table'), loc.top_songs);

    document.getElementById('song-stats-acoustid-key').textContent =
      aud.key_configured ? t('cfg_songstats_yes') : t('cfg_songstats_no');
    document.getElementById('song-stats-acoustid-laststatus').textContent = acoustidStatusLabel(aud.last_status);
    document.getElementById('song-stats-acoustid-today').textContent = aud.requests_today;
    document.getElementById('song-stats-acoustid-week').textContent = aud.requests_last_7_days;
    document.getElementById('song-stats-acoustid-total').textContent =
      aud.counting_since ? `${aud.requests_total} (${t('cfg_songstats_acoustid_since')} ${aud.counting_since})` : '0';
    const o = aud.outcomes;
    document.getElementById('song-stats-acoustid-outcomes').textContent =
      `${o.hit} / ${o.no_match} / ${o.rate_limited} / ${o.acoustid_error} / ${o.network_error}`;
    document.getElementById('song-stats-acoustid-successrate').textContent = formatPct(aud.success_rate);
    document.getElementById('song-stats-acoustid-hint').textContent =
      aud.legacy_audd_requests_total > 0
        ? t('cfg_songstats_acoustid_hint_legacy', {legacy: aud.legacy_audd_requests_total})
        : t('cfg_songstats_acoustid_hint');
  } catch (e) {
    // Rein informatives Panel, gleiches Muster wie loadResources() oben.
  }
}

let lastCalibSnapshot = null;

function formatConfidenceSummary(samples) {
  if (!samples.length) return t('cfg_stt_calib_no_samples');
  const confs = samples.map(s => s.confidence);
  const min = Math.min(...confs), max = Math.max(...confs);
  const mean = confs.reduce((a, b) => a + b, 0) / confs.length;
  return t('cfg_stt_calib_summary', {
    count: samples.length, min: min.toFixed(2), max: max.toFixed(2), mean: mean.toFixed(2),
  });
}

function renderCalibration(s) {
  lastCalibSnapshot = s;
  const idle = document.getElementById('stt-calib-idle');
  const active = document.getElementById('stt-calib-active');
  if (!s.active) {
    idle.hidden = false;
    active.hidden = true;
    return;
  }
  idle.hidden = true;
  active.hidden = false;
  document.getElementById('stt-calib-active-lang').textContent = s.language;

  document.getElementById('btn-stt-calib-stage-speech').classList.toggle('active-stage', s.stage === 'speech');
  document.getElementById('btn-stt-calib-stage-music').classList.toggle('active-stage', s.stage === 'music');

  document.getElementById('stt-calib-speech-summary').textContent = formatConfidenceSummary(s.speech_samples);
  document.getElementById('stt-calib-music-summary').textContent = formatConfidenceSummary(s.music_samples);

  const suggestionBox = document.getElementById('stt-calib-suggestion');
  if (s.suggestion) {
    suggestionBox.hidden = false;
    suggestionBox.classList.toggle('warn', !s.suggestion.clean_separation);
    const key = s.suggestion.clean_separation ? 'cfg_stt_calib_suggestion_clean' : 'cfg_stt_calib_suggestion_warn';
    document.getElementById('stt-calib-suggestion-text').textContent = t(key, {threshold: s.suggestion.threshold});
  } else {
    suggestionBox.hidden = true;
  }

  // Nur die Samples der GERADE aktiven Stufe anzeigen, jüngste zuerst --
  // die andere Stufe bleibt in ihrer eigenen Zusammenfassungszeile oben
  // sichtbar, muss hier nicht doppelt aufgelistet werden.
  const currentSamples = s.stage === 'speech' ? s.speech_samples : s.music_samples;
  document.getElementById('stt-calib-samples-list').innerHTML = currentSamples.slice(-15).reverse()
    .map((sample) => `<li>${sample.confidence.toFixed(2)} — ${esc(sample.text || t('cfg_stt_calib_no_text'))}</li>`)
    .join('');
}

async function pollCalibration() {
  try {
    renderCalibration(await api('/api/config/stt-calibration/status'));
  } catch (e) {
    // Rein informativ -- kein Fehlerhinweis auf der ganzen Config-Seite.
  }
}

document.getElementById('btn-stt-calib-start').addEventListener('click', async () => {
  const language = document.getElementById('stt-calib-lang').value.trim().toLowerCase();
  if (!language) {
    showMsg(t('cfg_stt_calib_lang_required'), true);
    return;
  }
  try {
    await api('/api/config/stt-calibration/start', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({language}),
    });
    pollCalibration();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

async function setCalibStage(stage) {
  try {
    await api('/api/config/stt-calibration/stage', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({stage}),
    });
    pollCalibration();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
}
document.getElementById('btn-stt-calib-stage-speech').addEventListener('click', () => setCalibStage('speech'));
document.getElementById('btn-stt-calib-stage-music').addEventListener('click', () => setCalibStage('music'));

document.getElementById('btn-stt-calib-stop').addEventListener('click', async () => {
  try {
    await api('/api/config/stt-calibration/stop', {method: 'POST'});
    pollCalibration();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

document.getElementById('btn-stt-calib-apply').addEventListener('click', async () => {
  if (!lastCalibSnapshot || !lastCalibSnapshot.suggestion) return;
  try {
    // Bestehender Upsert-Endpoint statt eines eigenen "apply" -- eine
    // Sprache mit neuer Schwelle speichern ist exakt derselbe Vorgang wie
    // manuell in der "🌐 STT-Sprachen"-Tabelle, nur mit vorausgefüllten
    // Werten aus der Kalibrierung.
    await api('/api/config/stt-languages', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        lang_code: lastCalibSnapshot.language,
        confidence_threshold: lastCalibSnapshot.suggestion.threshold,
      }),
    });
    showMsg(t('cfg_stt_calib_applied'), false);
    loadSettings();
  } catch (e) {
    showMsg(t('common_error', {msg: e.message}), true);
  }
});

// Reiter. Der Hash wird mit replaceState gesetzt: die Seite läuft auch als
// Fenster über dem Player, dessen "zurück" history.back() benutzt -- jeder
// zusätzliche Verlaufseintrag würde nur den Reiter statt des Fensters schließen.
const TABS = Array.from(document.querySelectorAll('.tabs [data-tab]'), (b) => b.dataset.tab);
function showTab(name) {
  if (!TABS.includes(name)) name = TABS[0];
  for (const tab of TABS) {
    const button = document.querySelector(`.tabs [data-tab="${tab}"]`);
    button.setAttribute('aria-selected', tab === name);
    document.getElementById('tab-' + tab).hidden = tab !== name;
    if (tab === name) button.scrollIntoView({block: 'nearest', inline: 'nearest'});
  }
}
document.querySelectorAll('.tabs [data-tab]').forEach((button) => button.addEventListener('click', () => {
  history.replaceState(history.state, '', '#' + button.dataset.tab);
  showTab(button.dataset.tab);
  window.scrollTo(0, 0);
}));
// Verweis auf einen Kasten in einem anderen Reiter
document.querySelectorAll('a[data-card]').forEach((link) => link.addEventListener('click', (ev) => {
  ev.preventDefault();
  const tab = link.hash.slice(1);
  history.replaceState(history.state, '', '#' + tab);
  showTab(tab);
  document.getElementById(link.dataset.card).scrollIntoView();
}));
window.addEventListener('hashchange', () => showTab(location.hash.slice(1)));
showTab(location.hash.slice(1));

// Dialog "Sender hinzufügen"
const addDialog = document.getElementById('add-dialog');
function showAddTab(name) {
  document.querySelectorAll('[data-addtab]').forEach((button) => {
    button.setAttribute('aria-selected', button.dataset.addtab === name);
    document.getElementById('addtab-' + button.dataset.addtab).hidden = button.dataset.addtab !== name;
  });
}
document.querySelectorAll('[data-addtab]').forEach((button) =>
  button.addEventListener('click', () => showAddTab(button.dataset.addtab)));
document.getElementById('btn-add-open').addEventListener('click', () => {
  showAddTab(importPolling ? 'import' : 'single');
  addDialog.showModal();
});
document.getElementById('btn-add-close').addEventListener('click', () => addDialog.close());
addDialog.addEventListener('close', () => document.body.appendChild(document.getElementById('msg')));

loadStations();
loadSettings();
loadOriginProposals();
loadResources();
loadSongRecognitionStats();
pollCalibration();
// Nur relevant, solange die Config-Seite offen ist -- kein Long-Poll nötig,
// das ist kein zeitkritischer Wert (anders als der Bullshitometer auf der
// Player-Seite).
setInterval(loadResources, 5000);
setInterval(pollCalibration, 2000);

// Falls die Seite neu geladen wird, während ein Import noch läuft (z.B.
// nach einem Reload), sofort den Fortschritt abfragen und ggf. weiter pollen.
(async () => {
  const data = await api('/api/config/import/status').catch(() => null);
  if (data && data.running) {
    document.getElementById('btn-import').disabled = true;
    importPolling = setInterval(pollImportStatus, 1000);
    pollImportStatus();
  }
})();

// Gleiches Resume-Muster wie beim Import direkt oben, für einen noch
// laufenden Vosk-Modell-Download.
(async () => {
  const data = await api('/api/config/stt-languages/download/status').catch(() => null);
  if (data && data.running) {
    setVoskDownloadUiRunning(true);
    voskDownloadPolling = setInterval(pollVoskDownloadStatus, 1000);
    pollVoskDownloadStatus();
  }
})();

// Gleiches Resume-Muster wie beim Import/Vosk-Download oben, für einen noch
// laufenden nächtlichen Sender-Scan (z.B. automatisch nachts gestartet,
// Config-Seite wird morgens zum ersten Mal seither aufgerufen).
(async () => {
  const data = await api('/api/config/night-scan/status').catch(() => null);
  if (data && data.running) {
    setNightScanUiRunning(true);
    nightScanPolling = setInterval(pollNightScanStatus, 2000);
    pollNightScanStatus();
  }
})();

%%UPDATE_JS%%

// Läuft diese Seite als Fenster über dem Player (siehe dort), schließen die
// "zurück"-Links nur das Fenster, statt den Player ins Fenster zu laden.
if (window.parent !== window && window.parent.closeConfig) {
  document.addEventListener('click', (ev) => {
    if (!ev.target.closest('a[href="/"]')) return;
    ev.preventDefault();
    window.parent.closeConfig();
  });
}
</script>
</body>
</html>
"""

_I18N_KEY_RE = re.compile(
    r'data-i18n(?:-[\w-]+)?="([^"]+)"'      # data-i18n/-html/-title/-placeholder/-aria-label="key"
    r"|(?<![A-Za-z0-9_])t\('([^']+)'"       # t('key' ...) in JS -- Lookbehind gegen Fehltreffer
                                             # wie document.createElemen[t('div')] oder spli[t('{')]
)


def _check_i18n_coverage(template: str, template_name: str):
    """Sicherheitsnetz gegen vergessene/vertippte Übersetzungs-Keys: kein
    Test-Framework im Projekt (siehe CLAUDE.md), das übernimmt diese Rolle.
    Läuft einmal beim Modul-Import -- ein fehlender Key wirft sofort beim
    Start, statt als leerer/falscher Text erst zur Laufzeit im Browser
    aufzufallen."""
    keys = {a or b for a, b in _I18N_KEY_RE.findall(template)}
    missing = keys - set(i18n.STRINGS)
    if missing:
        raise AssertionError(
            f"{template_name}: i18n-Keys ohne Eintrag in i18n.STRINGS: {sorted(missing)}"
        )


def _escape_html_text(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# Sprachauswahl auf der Config-Seite (%%LANGUAGE_OPTIONS%% in _CONFIG_PAGE_HTML)
# kommt aus i18n -- eine neue Sprache (.lng-Datei plus Flagge) taucht dadurch
# ohne Codeänderung auf. Kacheln statt <select>, weil <option> keine Bilder
# darstellen kann, und SVG statt Emoji-Flaggen, weil Windows diese nur als
# Buchstaben zeigt. Nach Anzeigename sortiert, nicht nach Code.
def _language_sort_key(name: str) -> str:
    # Reine Codepunkt-Sortierung stellt "Čeština" hinter "Türkçe" -- ohne die
    # diakritischen Zeichen steht es bei C. Nicht-lateinische Schriften
    # bleiben, wie sie sind, und landen dadurch hinter den lateinischen.
    return "".join(c for c in unicodedata.normalize("NFKD", name)
                   if not unicodedata.combining(c)).casefold()


def _language_choice(code: str, name: str) -> str:
    flag = i18n.LANGUAGE_FLAGS.get(code, "")
    img = (f'<img src="/flags/{flag}.svg" alt="" width="28" height="21">'
           if _FLAG_PATH_RE.fullmatch(f"/flags/{flag}.svg") else "")
    code = _escape_html_text(code)
    return (f'    <label class="lang-choice"><input type="radio" name="ui-language" value="{code}">'
            f'{img}<span lang="{code}">{_escape_html_text(name)}</span></label>')


_LANGUAGE_OPTIONS_HTML = "\n".join(
    _language_choice(code, name)
    for code, name in sorted(i18n.LANGUAGE_NAMES.items(), key=lambda kv: _language_sort_key(kv[1]))
)


# Für Datum, Zahlen und Ländernamen (Intl) im Browser. Plattdeutsch und
# Schwiizerdütsch kennen nicht alle Browser -- dort gelten die Formate der
# jeweiligen Hochsprache. Arabisch mit westlichen Ziffern, damit Uhrzeiten
# und Zahlen zu den übrigen (vom Server stammenden) Ziffern passen.
_JS_LOCALES = {"nds": "de-DE", "gsw": "de-CH", "ar": "ar-u-nu-latn"}


# Gemeinsame Regeln für Schriften und Schreibrichtung, an das <style> jeder
# Seite angehängt. Wirkt nur bei den Sprachen, die sie betrifft.
_I18N_CSS = """
  /* Ohne ausdrückliche CJK-Schriften wählt manches System japanische Formen;
     nichts davon wird mitgeliefert, es zählt, was das Gerät hat. */
  body:lang(zh-Hans), body:lang(zh-Hans) :is(button, input, select, textarea) {
    font-family: system-ui, "PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", sans-serif; }
  body:lang(zh-Hant), body:lang(zh-Hant) :is(button, input, select, textarea) {
    font-family: system-ui, "PingFang TC", "Microsoft JhengHei", "Noto Sans CJK TC", "Noto Sans TC", sans-serif; }
  body:lang(ar), body:lang(ar) :is(button, input, select, textarea) {
    font-family: system-ui, "Segoe UI", "Geeza Pro", "Noto Sans Arabic", "Noto Naskh Arabic", Tahoma, sans-serif; }
  /* Arabisch wirkt bei gleicher Punktgröße kleiner und braucht mehr Höhe. */
  html:lang(ar) { font-size: 106.25%; }
  body:lang(ar) { line-height: 1.6; }
  body:lang(zh) { line-height: 1.5; }
  /* Sperrung würde die Verbindungen der arabischen Schrift zerreißen. */
  [dir="rtl"] * { letter-spacing: normal !important; }
  /* Sendernamen, Titel, Pfade: Richtung aus dem Inhalt, Ausrichtung zur Seite. */
  [dir="rtl"] :where(td, th, li, input, textarea, button, label),
  [dir="rtl"] :is(#now-playing, #now-playing-song, #now-playing-title, #now-playing-subtitle,
                  #track-title, #track-subtitle, .sub, .name),
  [dir="rtl"] :is(ul#stations, #buffered-list) span { unicode-bidi: plaintext; }
  [dir="rtl"] :where(td, th, li, input, textarea), [dir="rtl"] td:first-child,
  [dir="rtl"] ul#stations li button, [dir="rtl"] #buffered-list button,
  [dir="rtl"] :is(#now-playing, #now-playing-song, #now-playing-title, #now-playing-subtitle, #tags-added) { text-align: right; }
  [dir="rtl"] :is(code, #qr-modal-url) { direction: ltr; unicode-bidi: isolate; }
  /* Abspieltasten folgen wie bei jedem Gerät der Zeitachse, nicht der Leserichtung. */
  [dir="rtl"] :is(.play-stop-row, .zap-nav) { direction: ltr; }
  [dir="rtl"] .back-arrow { display: inline-block; transform: scaleX(-1); }
  [dir="rtl"] .bar span:last-child { border-radius: 4px 0 0 4px; }
"""


def _render_i18n_variants(template: str, template_name: str) -> dict:
    template = (template.replace("%%UPDATE_BANNER%%", _UPDATE_BANNER_HTML)
                .replace("%%USAGE_DIALOG%%", _USAGE_DIALOG)
                .replace("%%UPDATE_JS%%", _UPDATE_JS + "\n" + _USAGE_JS)
                .replace("%%MEDIA_SESSION_JS%%", _MEDIA_SESSION_JS))
    _check_i18n_coverage(template, template_name)
    variants = {}
    for lang in i18n.LANGUAGES:
        strings_json = json.dumps({k: v[lang] for k, v in i18n.STRINGS.items()}, ensure_ascii=False)
        html = (template.replace("</style>", _I18N_CSS + "</style>", 1)
                .replace("%%LANG%%", lang)
                .replace("%%DIR%%", i18n.LANGUAGE_DIRS.get(lang, "ltr")).replace("%%I18N_JSON%%", strings_json)
                .replace("%%VERSION%%", _VERSION_STRING)
                .replace("%%LOCALE%%", _JS_LOCALES.get(lang, lang))
                .replace("%%LANGUAGE_OPTIONS%%", _LANGUAGE_OPTIONS_HTML))
        variants[lang] = html.encode("utf-8")
    return variants


# Einmal pro Sprache vorgerechnet (wie _MANIFEST_JSON_BYTES etc. oben) --
# do_GET wählt anhand von state.language nur noch per Dict-Lookup aus, keine
# Pro-Request-Stringarbeit. state.language kann sich zur Laufzeit ändern
# (Config-Seite), die vorgerechneten Varianten für BEIDE Sprachen liegen
# aber schon bereit -- kein Neustart nötig, anders als z.B. tls_enabled.
_PAGE_HTML_BYTES = _render_i18n_variants(_PAGE_HTML, "_PAGE_HTML")
_MUSIC_PAGE_HTML_BYTES = _render_i18n_variants(_MUSIC_PAGE_HTML, "_MUSIC_PAGE_HTML")
_CONFIG_PAGE_HTML_BYTES = _render_i18n_variants(_CONFIG_PAGE_HTML, "_CONFIG_PAGE_HTML")
_STATS_PAGE_HTML_BYTES = _render_i18n_variants(STATS_PAGE_HTML, "STATS_PAGE_HTML")
_AI_REVIEW_PAGE_HTML_BYTES = _render_i18n_variants(AI_REVIEW_PAGE_HTML, "AI_REVIEW_PAGE_HTML")
_TRAILER_PAGE_HTML_BYTES = _render_i18n_variants(TRAILER_PAGE_HTML, "TRAILER_PAGE_HTML")


def make_handler(state: SwitcherState, icecast_cfg: dict, fingerprint_db_path: str,
                  host_paths: dict = None, log_file_path: str = None,
                  music_library_db_path: str = music_scan.MUSIC_LIBRARY_DB_FILE,
                  music_library_covers_dir: str = music_scan.MUSIC_LIBRARY_COVERS_DIR):
    """Baut eine BaseHTTPRequestHandler-Subklasse mit state/icecast_cfg im
    Closure — so bleibt der Handler selbst zustandslos und threadsicher.

    host_paths: rein informative Host-Pfade (NEWS_MP3_FOLDER/
    VOSK_MODEL_FOLDER aus .env), NUR fürs Anzeigen auf der Config-Seite --
    der Container selbst kennt nur seine eigenen Pfade (/app/news_mp3 o.ä.),
    dorthin gemountet wird schon vor dem Start in docker-compose.yml. Ohne
    diesen expliziten Durchreich-Weg hätte der laufende Prozess keine
    Möglichkeit, den echten Host-Pfad überhaupt zu kennen (siehe CLAUDE.md)."""
    host_paths = host_paths or {}

    import_state = ImportState()
    library_scan_state = LibraryScanState()
    vosk_download_state = VoskDownloadState()
    night_scan_state = NightScanState()
    # Anders als update_check.UpdateChecker (dort bewusst erst in
    # start_server() gestartet, siehe dortiger Kommentar) hier direkt
    # gestartet: make_handler() hat ohnehin KEINEN anderen Aufrufer als
    # start_server() (siehe dessen Docstring-Verweis), der Effekt ist
    # identisch ("--webui-port 0"-Testläufe rufen start_server() gar
    # nicht erst auf) -- hier aber einfacher, weil night_scan_scheduler
    # in denselben Closures wie die Handler-Endpunkte unten leben muss
    # (_handle_night_scan_start() ruft start_now() auf).
    night_scan_scheduler = NightScanScheduler(night_scan_state)
    night_scan_scheduler.start()
    # Einmalig pro Server-Instanz statt pro Request, analog zu import_state:
    # ResourceMonitor hält psutil-Process-Handles über Requests hinweg am
    # Leben, damit cpu_percent() über die Zeit aussagekräftige Deltas liefert
    # statt bei jedem Request neu bei 0.0 anzufangen (siehe resource_monitor.py).
    res_mon = resource_monitor.ResourceMonitor(fingerprint_db_path, log_file_path)

    remote = remote_api.RemoteApi.from_env(
        state, lambda: _build_status(state, icecast_cfg, host_paths))
    playback_reports = listener_watch.PlaybackReports(
        lambda *report: state.events and state.events.playback_stall(*report))
    reader = read_api.ReadApi.from_env(
        state, lambda: _build_status(state, icecast_cfg, host_paths))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            # Nicht mehr komplett verwerfen: auf DEBUG, damit die Requests in
            # der Logdatei nachvollziehbar sind (wer hat wann was geklickt),
            # ohne die Konsole mit einem Eintrag pro /api/status-Poll alle
            # 5 Sekunden zuzumüllen.
            log.debug("[http] %s %s", self.address_string(), fmt % args)

        def _send(self, body: bytes, content_type: str, status: int = 200):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, obj, status: int = 200):
            self._send(json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8", status=status)

        def _update_info(self) -> dict:
            data = settings_store.load()["update_check"]
            # Der gespeicherte Stand ist direkt nach einem Update noch der alte.
            available = bool(data.get("update_available")) and update_check.is_newer(
                data.get("last_known_remote_version"), _VERSION_STRING)
            return {**data, "update_available": available,
                    "changelog_url": update_check.CHANGELOG_URL, **update_check.helper_status()}

        def _is_json_request(self) -> bool:
            """Fremde Webseiten können den Browser eines Hörers nur einfache
            Formulare abschicken lassen, kein JSON -- das reicht, damit keine
            andere Seite hier ein Update auslöst."""
            return (self.headers.get("Content-Type") or "").split(";")[0].strip() == "application/json"

        def _handle_update_start(self):
            info = self._update_info()
            if not self._is_json_request() or not info["update_available"] or not info["can_install"]:
                self._send_json({"ok": False, "error": "Kein Update möglich."}, status=409)
                return
            try:
                update_check.request_install()
            except OSError as e:
                log.warning("🔄 Update-Anforderung nicht ablegbar: %s", e)
                self._send_json({"ok": False, "error": str(e)}, status=500)
                return
            log.info("🔄 Web-Interface: Update auf %s angefordert.", info["last_known_remote_version"])
            self._send_json({"ok": True})

        def _handle_update_check_now(self):
            """Sofort nachsehen. Der einzige Request, der auf GitHub wartet --
            nur auf ausdrücklichen Knopfdruck, höchstens einmal je Minute."""
            last = settings_store.load()["update_check"].get("last_checked_at") or 0
            if self._is_json_request() and time.time() - last >= 60:
                try:
                    result = update_check.check_now(_VERSION_STRING)
                    settings_store.record_update_check_result(
                        result["remote_version"], result["update_available"], result["checked_at"])
                except (OSError, ValueError) as e:
                    self._send_json({"ok": False, "error": str(e)}, status=502)
                    return
            self._send_json({"ok": True, **self._update_info()})

        def _send_file(self, folder, name: str, content_type: str):
            """name ist vorher per Muster geprüft, enthält also keinen Pfad."""
            try:
                with open(os.path.join(folder, name), "rb") as f:
                    body = f.read()
            except (OSError, TypeError):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=604800")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length", 0) or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                return json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                return {}

        def do_GET(self):
            if self.path in ("/", ""):
                self._send(_PAGE_HTML_BYTES[state.language], "text/html; charset=utf-8")
            elif self.path == "/config":
                self._send(_CONFIG_PAGE_HTML_BYTES[state.language], "text/html; charset=utf-8")
            elif self.path == "/stats":
                if state.statistics_cfg["enabled"]:
                    self._send(_STATS_PAGE_HTML_BYTES[state.language], "text/html; charset=utf-8")
                else:
                    self.send_error(404)
            elif self.path == "/api/stats" or self.path.startswith("/api/stats?"):
                self._handle_stats()
            elif self.path == "/trailer":
                self._send(_TRAILER_PAGE_HTML_BYTES[state.language], "text/html; charset=utf-8")
            elif self.path == "/api/trailer":
                self._handle_trailer()
            elif re.fullmatch(r"/api/trailer/(recording|trailer|hit)/[a-z0-9_-]{1,90}", self.path):
                self._handle_trailer_audio(*self.path.split("/")[3:])
            elif self.path == "/ki-test":
                self._send(_AI_REVIEW_PAGE_HTML_BYTES[state.language], "text/html; charset=utf-8")
            elif self.path == "/api/ki-test":
                self._handle_ai_review()
            elif re.fullmatch(r"/api/ki-test/audio/[0-9]{1,9}", self.path):
                self._handle_ai_review_audio(int(self.path.rsplit("/", 1)[1]))
            elif self.path == "/musik":
                self._send(_MUSIC_PAGE_HTML_BYTES[state.language], "text/html; charset=utf-8")
            elif self.path == "/radiosabbelnich.webp":
                if _BANNER_BYTES is None:
                    self.send_error(404)
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/webp")
                    self.send_header("Content-Length", str(len(_BANNER_BYTES)))
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self.end_headers()
                    self.wfile.write(_BANNER_BYTES)
            elif self.path.partition("?")[0] in _ICON_WEBP_BYTES:
                # "?v=2" in den Seiten umgeht den Browser-Cache nach neuen Bildern.
                icon_bytes = _ICON_WEBP_BYTES[self.path.partition("?")[0]]
                if icon_bytes is None:
                    self.send_error(404)
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/webp")
                    self.send_header("Content-Length", str(len(icon_bytes)))
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self.end_headers()
                    self.wfile.write(icon_bytes)
            elif _FLAG_PATH_RE.fullmatch(self.path):
                self._send_file(_FLAG_DIR, _FLAG_PATH_RE.fullmatch(self.path)[1] + ".svg",
                                "image/svg+xml")
            elif _LOGO_PATH_RE.fullmatch(self.path):
                self._send_file(state.station_info and state.station_info.logo_dir,
                                _LOGO_PATH_RE.fullmatch(self.path)[1], "image/png")
            elif self.path == "/qrcode.js":
                if _QRCODE_JS_BYTES is None:
                    self.send_error(404)
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript; charset=utf-8")
                    self.send_header("Content-Length", str(len(_QRCODE_JS_BYTES)))
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self.end_headers()
                    self.wfile.write(_QRCODE_JS_BYTES)
            elif self.path == "/manifest.json":
                if _MANIFEST_JSON_BYTES is None:
                    self.send_error(404)
                else:
                    self._send(_MANIFEST_JSON_BYTES, "application/manifest+json; charset=utf-8")
            elif self.path == "/sw.js":
                if _SERVICE_WORKER_JS_BYTES is None:
                    self.send_error(404)
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript; charset=utf-8")
                    self.send_header("Content-Length", str(len(_SERVICE_WORKER_JS_BYTES)))
                    # Bewusst KEIN langes Caching wie bei /qrcode.js -- ein
                    # veralteter Service Worker im Browser-Cache würde eine
                    # neu ausgerollte sw.js (z.B. geänderte SHELL_URLS) erst
                    # nach bis zu 24h (Chromes eingebautes SW-Update-Limit)
                    # statt beim nächsten Seitenaufruf bemerken.
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    self.wfile.write(_SERVICE_WORKER_JS_BYTES)
            elif self.path == "/favicon.ico":
                if _FAVICON_ICO_BYTES is None:
                    self.send_error(404)
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/x-icon")
                    self.send_header("Content-Length", str(len(_FAVICON_ICO_BYTES)))
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self.end_headers()
                    self.wfile.write(_FAVICON_ICO_BYTES)
            elif self.path.split("?")[0] in _APP_ICON_BYTES:
                # "?v=2" in Seite und Manifest umgeht alte Zwischenspeicher,
                # installierte Apps erkennen ein neues Icon an der Adresse.
                icon_bytes = _APP_ICON_BYTES[self.path.split("?")[0]]
                if icon_bytes is None:
                    self.send_error(404)
                else:
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(icon_bytes)))
                    self.send_header("Cache-Control", "public, max-age=86400")
                    self.end_headers()
                    self.wfile.write(icon_bytes)
            elif self.path.startswith(remote_api.PREFIX):
                self._handle_remote_api()
            elif self.path.startswith(read_api.PREFIX):
                self._handle_read_api()
            elif self.path == "/api/status":
                self._send_json(_build_status(state, icecast_cfg, host_paths))
            elif self.path.startswith("/api/status/wait"):
                self._handle_status_wait()
            elif self.path == "/api/config/stations":
                # bewusst frisch von der Platte, nicht state.all_stations:
                # das ist nur ein Cache für die Rotation im Hauptloop und
                # wird erst beim nächsten Reload-Poll dort aktualisiert —
                # die Config-Seite muss aber eigene Änderungen sofort sehen
                stations = stations_store.load_all()
                if state.station_info:
                    for s in stations:
                        s["info_override"] = state.station_info.override(s["id"])
                self._send_json({
                    "stations": stations,
                    "categories": stations_store.CATEGORIES,
                })
            elif self.path.startswith("/api/config/stations/") and self.path.endswith("/csv"):
                station_id = urllib.parse.unquote(self.path[len("/api/config/stations/"):-len("/csv")])
                infos = state.station_info
                self._send_json({"csv": infos.csv_data(station_id) if infos else {}})
            elif self.path == "/api/config/settings":
                data = settings_store.load()
                # Rein informativ, kein Settings-Feld -- siehe make_handler()-
                # Docstring. Die Config-Seite zeigt das read-only neben den
                # jeweiligen Container-Pfad-Feldern an.
                data["_news_break_writable"] = mp3_tagger.can_write(_BROWSE_ROOTS["news_break"])
                data["_host_paths"] = {
                    "news_break_mp3_folders": host_paths.get("news_mp3_folder"),
                    "stt_filter_vosk_model_path": host_paths.get("vosk_model_folder"),
                    "music_library_path": host_paths.get("music_library_folder"),
                }
                # Ladezustand pro Sprache (nur für engine="vosk"
                # aussagekräftig, siehe SttFilter.language_status()) -- für
                # die ✅/⚠-Anzeige pro Zeile in der Sprachen-Tabelle.
                data["_stt_language_status"] = state.stt_language_status
                self._send_json(data)
            elif self.path == "/api/config/music-folders":
                if state.music_folders:
                    state.music_folders.refresh()
                self._send_json(state.music_folders.status() if state.music_folders
                                else {"folders": [], "total": 0, "unusable": False})
            elif self.path == "/api/config/news-folders":
                self._send_json(state.news_folders.status() if state.news_folders
                                else {"folders": [], "total": 0, "unusable": False})
            elif self.path == "/api/config/import/status":
                self._send_json(import_state.snapshot())
            elif self.path == "/api/config/stt-languages/catalog":
                installed = settings_store.load()["stt_filter"]["languages"].keys()
                self._send_json({"catalog": vosk_catalog.available_entries(installed)})
            elif self.path == "/api/config/stt-languages/download/status":
                self._send_json(vosk_download_state.snapshot())
            elif self.path == "/api/config/night-scan/status":
                self._send_json(night_scan_state.snapshot())
            elif self.path == "/api/config/origin-proposals":
                infos = state.station_info
                self._send_json({
                    "proposals": infos.proposals(stations_store.load_all()) if infos else [],
                    "directory_status": infos.directory_status() if infos else {},
                })
            elif self.path == "/api/library/scan/status":
                self._send_json(library_scan_state.snapshot())
            elif self.path == "/api/library/duplicates":
                self._handle_library_duplicates()
            elif self.path == "/api/config/stt-calibration/status":
                self._send_json(_build_calibration_status(state))
            elif self.path == "/api/title-log":
                log_db = state.title_log
                self._send_json({"entries": log_db.entries() if log_db else []})
            elif self.path == "/api/song-recognition/stats":
                self._send_json(_build_song_recognition_stats(state))
            elif self.path == "/api/resources":
                self._send_json(res_mon.snapshot())
            elif self.path == "/api/update_check":
                # Bewusst ein eigener, schlanker Endpoint statt Teil von
                # /api/config/settings: läuft auch auf der Player-Seite
                # (die sonst nie das komplette Settings-Objekt lädt) für
                # die kleine Update-Banner-Anzeige. Liest nur den
                # gecachten State aus settings.json -- KEIN Live-
                # Netzwerk-Request hier, der eigentliche GitHub-Check
                # läuft ausschließlich im Hintergrund-Thread (siehe
                # update_check.UpdateChecker), ein Seitenaufruf wartet
                # also nie auf GitHub.
                self._send_json(self._update_info())
            elif self.path.startswith("/api/browse-folder"):
                self._handle_browse_folder()
            else:
                self.send_error(404)

        def _usage(self):
            if not self._is_json_request() or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
                return self._send_json({"ok": False}, status=403)
            try:
                if not 0 < int(self.headers.get("Content-Length", "0")) <= 128:
                    raise ValueError
                data = self._read_json_body()
                if not isinstance(data, dict) or not isinstance(data.get("action"), str):
                    raise ValueError
                result = _USAGE.preference(data["action"], data.get("geo", False))
            except ValueError:
                return self._send_json({"ok": False}, status=400)
            except OSError:
                return self._send_json({"ok": False}, status=503)
            self._send_json(result)

        def do_POST(self):
            if self.path == "/api/usage":
                self._usage()
            elif self.path.startswith(remote_api.PREFIX):
                self._handle_remote_api()
            elif self.path.startswith(read_api.PREFIX):
                self._handle_read_api()
            elif self.path == "/api/playback-report":
                self._handle_playback_report()
            elif self.path == "/api/playback/resume":
                log.info("🎛  Web-Interface: Fortsetzen gedrückt.")
                state.request_playback("play")
                self._send_json({"ok": True})
            elif self.path == "/api/update/start":
                self._handle_update_start()
            elif self.path == "/api/update/check":
                self._handle_update_check_now()
            elif self.path == "/api/switch":
                self._handle_switch()
            elif self.path == "/api/switch/next":
                self._handle_switch_relative(1)
            elif self.path == "/api/switch/prev":
                self._handle_switch_relative(-1)
            elif self.path == "/api/skip":
                self._handle_skip()
            elif self.path == "/api/song/mark-christmas":
                self._handle_mark_christmas()
            elif self.path == "/api/song/mark-german":
                self._handle_mark_german()
            elif self.path == "/api/song/manual-edit":
                self._handle_manual_edit()
            elif self.path == "/api/news-break/skip":
                self._handle_news_break_skip()
            elif self.path == "/api/filter/toggle":
                self._handle_filter_toggle()
            elif self.path == "/api/trailer/mark":
                self._handle_trailer(lambda db, body: db.mark(body.get("name"), body.get("start")))
            elif self.path == "/api/trailer/remove":
                self._handle_trailer(lambda db, body: db.remove(body.get("id")))
            elif self.path == "/api/trailer/hit":
                self._handle_trailer(lambda db, body: db.rate_hit(body.get("id"), body.get("correct")))
            elif self.path == "/api/ki-test/rate":
                self._handle_ai_review(lambda db, body: db.rate(body.get("id"), body.get("rating")))
            elif self.path == "/api/ki-test/threshold":
                self._handle_ai_review(self._set_ai_review_threshold)
            elif self.path == "/api/fingerprint/undo":
                self._handle_fingerprint_undo()
            elif self.path == "/api/fingerprint/clear":
                self._handle_fingerprint_clear()
            elif self.path == "/api/config/stations":
                self._handle_add_station()
            elif self.path.startswith("/api/config/stations/"):
                self._handle_station_action()
            elif self.path.startswith("/api/config/categories/"):
                self._handle_category_action()
            elif self.path == "/api/config/probe/stop":
                state.request_probe(False)
                self._send_json({"ok": True})
            elif self.path == "/api/config/settings":
                self._handle_update_settings()
            elif self.path == "/api/config/stt-languages":
                self._handle_add_stt_language()
            elif self.path == "/api/config/stt-languages/download":
                self._handle_stt_language_download()
            elif self.path.startswith("/api/config/stt-languages/"):
                self._handle_stt_language_action()
            elif self.path == "/api/config/stt-category-language":
                self._handle_set_category_language()
            elif self.path == "/api/config/stt-calibration/start":
                self._handle_calibration_start()
            elif self.path == "/api/config/stt-calibration/stage":
                self._handle_calibration_stage()
            elif self.path == "/api/config/stt-calibration/stop":
                self._handle_calibration_stop()
            elif self.path == "/api/config/import/start":
                self._handle_import_start()
            elif self.path.startswith("/api/config/csv-import/"):
                self._handle_csv_import()
            elif self.path == "/api/config/night-scan/start":
                self._handle_night_scan_start()
            elif self.path == "/api/config/night-scan/stop":
                night_scan_state.request_stop()
                self._send_json({"ok": True})
            elif self.path.startswith("/api/config/night-scan/suggestions/"):
                self._handle_night_scan_suggestion_action()
            elif self.path.startswith("/api/config/origin-proposals/"):
                self._handle_origin_proposal_action()
            elif self.path == "/api/library/scan":
                self._handle_library_scan_start()
            elif self.path == "/api/mode":
                self._handle_mode_change()
            elif self.path == "/api/music/play":
                self._handle_music_play()
            elif self.path == "/api/music/stop":
                state.request_music_stop()
                self._send_json({"ok": True})
            elif self.path == "/api/music/next":
                state.request_music_skip(1)
                self._send_json({"ok": True})
            elif self.path == "/api/music/prev":
                state.request_music_skip(-1)
                self._send_json({"ok": True})
            else:
                self.send_error(404)

        def _handle_remote_api(self):
            status, body = remote.handle(self.command, self.path, self.headers,
                                         self.client_address[0], self.rfile)
            self._send_json(body, status=status)

        def _handle_playback_report(self):
            try:
                if not 0 < int(self.headers.get("Content-Length") or 0) <= 16384:
                    raise ValueError("Meldung fehlt oder ist zu groß.")
                accepted = playback_reports.add(self._read_json_body(), self.client_address[0],
                                                self.headers.get("User-Agent") or "", time.time())
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)
                return
            self._send_json({"ok": accepted}, status=200 if accepted else 429)

        def _handle_read_api(self):
            status, body = reader.handle(self.command, self.path, self.headers, self.client_address[0])
            self._send_json(body, status=status)

        def _handle_category_action(self):
            # Pfadschema: /api/config/categories/<category>/disable-all
            # ("Alle deaktivieren"-Knopf hinter jeder Kategorie-Überschrift
            # auf der Config-Seite — erspart hunderte Einzel-Klicks bei
            # großen Kategorien wie "Unsortiert" nach einem Import.)
            rest = self.path[len("/api/config/categories/"):]
            parts = [p for p in rest.split("/") if p]
            if len(parts) != 2 or parts[1] != "disable-all":
                self.send_error(404)
                return
            category = urllib.parse.unquote(parts[0])
            if category not in stations_store.CATEGORIES:
                self._send_json({"ok": False, "error": "Unbekannte Kategorie."}, status=400)
                return
            changed = stations_store.set_category_enabled(category, False)
            log.info("🎛  Config: Kategorie '%s' komplett deaktiviert (%d Sender).",
                     category, changed)
            state.request_reload()
            self._send_json({"ok": True, "changed": changed})

        def _check_folders(self, folders, saved, root):
            """Neue Ordner nur unter dem Mount. Schon gespeicherte dürfen bleiben:
            ein übernommener alter Pfad außerhalb soll das Speichern der übrigen
            Felder nicht verhindern, gelesen wird er ohnehin nicht."""
            if not isinstance(folders, list):
                return  # den Typ prüft settings_store
            for folder in folders:
                if isinstance(folder, str) and folder.strip() and folder not in saved:
                    if "\0" in folder or not folder_scan.is_allowed(folder.strip(), root):
                        raise ValueError(f"Ordner nicht erlaubt, nur unter {root}: {folder}")

        def _handle_update_settings(self):
            payload = self._read_json_body()
            try:
                saved = settings_store.load()
                self._check_folders(payload.get("news_break_mp3_folders"),
                                    saved["news_break"]["mp3_folders"], news_folders.ROOT)
                self._check_folders(payload.get("music_library_paths"),
                                    saved["music_library"]["paths"], music_folders.ROOT)
                settings = settings_store.update(
                    prebuffer_seconds=payload.get("prebuffer_seconds"),
                    prebuffer_count=payload.get("prebuffer_count"),
                    import_url=payload.get("import_url"),
                    stream_url=payload.get("stream_url"),
                    tls_enabled=payload.get("tls_enabled"),
                    language=payload.get("language"),
                    music_library_paths=payload.get("music_library_paths"),
                    news_break_enabled=payload.get("news_break_enabled"),
                    news_break_mp3_folders=payload.get("news_break_mp3_folders"),
                    news_break_window_minutes=payload.get("news_break_window_minutes"),
                    # payload.get(...) allein würde "Feld fehlt" und "Feld
                    # ist null" nicht unterscheiden können — beides ergäbe
                    # Python None. settings_store.update() braucht aber
                    # genau diese Unterscheidung (None = aktiv zurücksetzen,
                    # UNSET = unverändert lassen), siehe dortiger Docstring.
                    news_break_enabled_hours=(
                        payload["news_break_enabled_hours"]
                        if "news_break_enabled_hours" in payload
                        else settings_store.UNSET
                    ),
                    news_break_ad_prebuffer_enabled=payload.get("news_break_ad_prebuffer_enabled"),
                    news_break_ad_prebuffer_lead_seconds=payload.get("news_break_ad_prebuffer_lead_seconds"),
                    news_break_require_speech_in_window=payload.get("news_break_require_speech_in_window"),
                    news_break_speech_gate_window_minutes=payload.get("news_break_speech_gate_window_minutes"),
                    news_break_speech_gate_streak=payload.get("news_break_speech_gate_streak"),
                    news_break_tag_missing=payload.get("news_break_tag_missing"),
                    stt_filter_enabled=payload.get("stt_filter_enabled"),
                    stt_filter_engine=payload.get("stt_filter_engine"),
                    stt_filter_whisper_model_size=payload.get("stt_filter_whisper_model_size"),
                    stt_filter_sample_interval_seconds=payload.get("stt_filter_sample_interval_seconds"),
                    stt_filter_combine_mode=payload.get("stt_filter_combine_mode"),
                    song_recognition_skip_german_enabled=payload.get("song_recognition_skip_german_enabled"),
                    song_recognition_auto_language_detect_enabled=payload.get(
                        "song_recognition_auto_language_detect_enabled"),
                    song_recognition_auto_language_whisper_model_size=payload.get(
                        "song_recognition_auto_language_whisper_model_size"),
                    song_recognition_auto_language_min_confidence=payload.get(
                        "song_recognition_auto_language_min_confidence"),
                    update_check_enabled=payload.get("update_check_enabled"),
                    title_log_enabled=payload.get("title_log_enabled"),
                    title_log_retention_days=payload.get("title_log_retention_days"),
                    statistics_enabled=payload.get("statistics_enabled"),
                    gap_check_enabled=payload.get("gap_check_enabled"),
                    gap_check_threshold_dbfs=payload.get("gap_check_threshold_dbfs"),
                    gap_check_min_seconds=payload.get("gap_check_min_seconds"),
                    christmas_mode=payload.get("christmas_mode"),
                    christmas_start=payload.get("christmas_start"),
                    christmas_end=payload.get("christmas_end"),
                    christmas_online_check=payload.get("christmas_online_check"),
                    station_info_enabled=payload.get("station_info_enabled"),
                    station_info_green_max=payload.get("station_info_green_max"),
                    station_info_red_min=payload.get("station_info_red_min"),
                    station_info_min_hours=payload.get("station_info_min_hours"),
                    artist_protection_enabled=payload.get("artist_protection_enabled"),
                    artist_protection_artists=payload.get("artist_protection_artists"),
                    artist_protection_max_minutes=payload.get("artist_protection_max_minutes"),
                    night_scan_enabled=payload.get("night_scan_enabled"),
                    night_scan_enabled_hours=(
                        payload["night_scan_enabled_hours"]
                        if "night_scan_enabled_hours" in payload
                        else settings_store.UNSET
                    ),
                    night_scan_whisper_model_size=payload.get("night_scan_whisper_model_size"),
                    night_scan_capture_timeout_seconds=payload.get("night_scan_capture_timeout_seconds"),
                    night_scan_min_speech_seconds=payload.get("night_scan_min_speech_seconds"),
                    night_scan_concurrency=payload.get("night_scan_concurrency"),
                )
                state.request_reload()
                if state.news_folders:
                    # Nicht erst über das Neuladen: das ruht im Musik-Modus.
                    state.news_folders.configure(settings["news_break"])
                if state.music_folders:
                    state.music_folders.set_folders(settings["music_library"]["paths"])
                self._send_json({"ok": True, "settings": settings})
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)

        def _handle_stats(self):
            if not state.statistics_cfg["enabled"] or state.title_log is None:
                self._send_json({"error": "Statistik ist ausgeschaltet."}, status=404)
                return
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            days = {"7": 7, "30": 30, "all": None}.get(query.get("range", ["30"])[0], 30)
            try:
                data = stats.build(state.title_log.db_path, days, time.time(),
                                   query.get("tz", [""])[0])
            except sqlite3.Error as e:
                log.warning("📊 Statistik nicht lesbar: %s", e)
                self._send_json({"error": f"Datenbankfehler: {e}"}, status=500)
                return
            data["gap_check"] = state.gap_check_cfg
            self._send_json(data)

        def _handle_browse_folder(self):
            # Gemeinsamer Baustein für die Breadcrumb-Ordnerauswahl (siehe
            # folder_browse.py) -- EIN Endpoint, "target" wählt nur die
            # feste Mount-Grenze (_BROWSE_ROOTS), beschreibt aber selbst
            # gar keinen Config-Wert. Welcher der beiden Config-Keys
            # (news_break_mp3_folders/music_library_paths) am Ende mit dem
            # zurückgelieferten absolute_path gespeichert wird, entscheidet
            # ausschließlich das Formular im Frontend, das diesen Endpoint
            # aufgerufen hat.
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            target = (qs.get("target") or [""])[0]
            rel_path = (qs.get("path") or [""])[0]
            root = _BROWSE_ROOTS.get(target)
            if root is None:
                self._send_json({"error": f"unbekanntes target: {target!r}"}, status=400)
                return
            self._send_json(folder_browse.list_subfolders(root, rel_path))

        def _handle_mode_change(self):
            payload = self._read_json_body()
            mode = payload.get("mode")
            if mode not in settings_store.CURRENT_MODES:
                self._send_json(
                    {"ok": False, "error": f"mode muss eine von {sorted(settings_store.CURRENT_MODES)} sein."},
                    status=400,
                )
                return
            # Request/pop, kein direktes state.set_mode(): der tatsächliche
            # Übergang (Sender/Track stoppen, ggf. neu verbinden) darf nur
            # der Hauptloop machen (siehe SwitcherState.request_mode_change()-
            # Docstring). Die Antwort bestätigt also nur "angenommen", nicht
            # "schon umgeschaltet" -- das Frontend erkennt den echten
            # Übergang am geänderten "mode"-Feld beim nächsten /api/status.
            state.request_mode_change(mode)
            self._send_json({"ok": True})

        def _handle_add_stt_language(self):
            # set_stt_language() ist ein Upsert (siehe settings_store.py) --
            # ein einziger Endpoint für Anlegen UND Bearbeiten, anders als
            # bei Sendern (dort zwei getrennte Endpoints), weil eine Sprache
            # keine eigene stabile ID neben ihrem Code braucht.
            payload = self._read_json_body()
            try:
                # source bewusst NICHT explizit gesetzt: für einen neuen
                # Sprachcode greift der "manual"-Default in
                # settings_store.set_stt_language(); bearbeitet dieses
                # Formular eine per Download entstandene Sprache weiter
                # (z.B. nur die Konfidenz-Schwelle nachjustiert), bleibt
                # deren "downloaded"-Herkunft erhalten -- sonst würde ein
                # simples Nachjustieren die Datei-Löschoption unbemerkt
                # wieder wegnehmen (siehe _handle_stt_language_action()).
                entry = settings_store.set_stt_language(
                    payload.get("lang_code", ""),
                    vosk_model_path=payload.get("vosk_model_path"),
                    confidence_threshold=payload.get("confidence_threshold"),
                )
                state.request_reload()
                self._send_json({"ok": True, "language": entry})
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)

        def _handle_stt_language_action(self):
            # Pfadschema: /api/config/stt-languages/<lang_code>/delete
            rest = self.path[len("/api/config/stt-languages/"):]
            parts = [p for p in rest.split("/") if p]
            if len(parts) != 2 or parts[1] != "delete":
                self.send_error(404)
                return
            lang_code = urllib.parse.unquote(parts[0])
            payload = self._read_json_body()
            delete_files = bool(payload.get("delete_files", False))
            try:
                deleted = settings_store.delete_stt_language(lang_code)
            except KeyError:
                self._send_json({"ok": False, "error": "Sprache nicht gefunden"}, status=404)
                return
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)
                return
            state.request_reload()
            files_deleted = False
            if delete_files:
                # Nur Modelle löschen, die über den Download-Flow entstanden
                # UND nachweislich unter VOSK_MODELS_DIR liegen (Herkunfts-
                # UND Pfad-Check, nicht nur einer von beiden -- siehe
                # settings_store.set_stt_language()-Docstring und
                # ARCHITECTURE.md: ein manuell eingetragener Pfad, auch
                # wenn er zufällig "downloaded" markiert wäre, darf nie
                # blind per rmtree() angefasst werden. Alte, read-only
                # gemountete Sprachen (source="manual") sind dadurch
                # automatisch ausgeschlossen -- rmtree() würde dort ohnehin
                # an der fehlenden Schreibberechtigung scheitern.
                path = deleted.get("vosk_model_path") or ""
                real_path = os.path.realpath(path) if path else ""
                real_root = os.path.realpath(VOSK_MODELS_DIR)
                if (deleted.get("source") == "downloaded" and real_path
                        and (real_path == real_root or real_path.startswith(real_root + os.sep))
                        and os.path.isdir(real_path)):
                    shutil.rmtree(real_path, ignore_errors=True)
                    files_deleted = True
                    log.info("🗑 Modell-Dateien von '%s' gelöscht (%s).", lang_code, real_path)
                else:
                    log.warning("⚠ Modell-Dateien von '%s' NICHT gelöscht (Pfad %r liegt nicht "
                                "unter dem verwalteten Download-Ordner oder ist kein "
                                "heruntergeladenes Modell) -- nur der Konfigurationseintrag "
                                "wurde entfernt.", lang_code, path)
            self._send_json({"ok": True, "files_deleted": files_deleted})

        def _handle_stt_language_download(self):
            payload = self._read_json_body()
            catalog_key = payload.get("catalog_key", "")
            entry = vosk_catalog.CATALOG_BY_KEY.get(catalog_key)
            if entry is None:
                self._send_json({"ok": False, "error": "Unbekannter Katalog-Eintrag."}, status=400)
                return
            if entry["code"] in settings_store.load()["stt_filter"]["languages"]:
                self._send_json({"ok": False, "error": "Sprache ist bereits konfiguriert."}, status=409)
                return
            if not vosk_download_state.start(catalog_key):
                self._send_json({"ok": False, "error": "Es läuft bereits ein Modell-Download."},
                                 status=409)
                return

            def worker():
                try:
                    result = vosk_download.download_and_install(
                        catalog_key, VOSK_MODELS_DIR, progress=vosk_download_state)
                    settings_store.set_stt_language(
                        result["code"], vosk_model_path=result["path"],
                        confidence_threshold=DEFAULT_DOWNLOADED_CONFIDENCE_THRESHOLD,
                        source="downloaded")
                    vosk_download_state.finish(result)
                    state.request_reload()
                except Exception as e:
                    log.exception("⚠ Vosk-Modell-Download fehlgeschlagen (%s).", catalog_key)
                    vosk_download_state.fail(str(e))

            threading.Thread(target=worker, daemon=True, name="vosk-download").start()
            self._send_json({"ok": True})

        def _handle_set_category_language(self):
            payload = self._read_json_body()
            category = payload.get("category", "")
            if category not in stations_store.CATEGORIES:
                self._send_json({"ok": False, "error": "Unbekannte Kategorie."}, status=400)
                return
            try:
                settings_store.set_category_language(category, payload.get("lang_code", ""))
                state.request_reload()
                self._send_json({"ok": True})
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)

        def _handle_calibration_start(self):
            # Voraussetzungen NICHT automatisch gesetzt (z.B. Sabbelfilter
            # stillschweigend aktivieren) -- der Nutzer soll bewusst
            # entscheiden, den Player kurz für die Kalibrierung zu nutzen,
            # siehe Hinweistext auf der Config-Seite.
            payload = self._read_json_body()
            language = (payload.get("language") or "").strip().lower()
            if not language:
                self._send_json({"ok": False, "error": "Sprachcode darf nicht leer sein."}, status=400)
                return
            if not state.stt_filter_cfg.get("enabled", False):
                self._send_json({"ok": False, "error": "STT-Filter ist deaktiviert — oben zuerst aktivieren."},
                                 status=400)
                return
            if not state.filter_enabled:
                self._send_json({"ok": False, "error": "Sabbelfilter ist aus — STT sampelt sonst nicht."},
                                 status=400)
                return
            state.start_calibration(language)
            log.info("🧪 Kalibrierung gestartet: Sprache '%s', Stufe 'speech'.", language)
            self._send_json({"ok": True})

        def _handle_calibration_stage(self):
            payload = self._read_json_body()
            stage = payload.get("stage")
            if stage not in ("speech", "music"):
                self._send_json({"ok": False, "error": "stage muss 'speech' oder 'music' sein."}, status=400)
                return
            state.set_calibration_stage(stage)
            log.info("🧪 Kalibrierung: Stufe gewechselt zu '%s'.", stage)
            self._send_json({"ok": True})

        def _handle_calibration_stop(self):
            state.stop_calibration()
            log.info("🧪 Kalibrierung beendet.")
            self._send_json({"ok": True})

        def _handle_fingerprint_clear(self):
            # "Clip-DB leeren"-Knopf: löscht ALLE gelernten Fingerprint-
            # Clips (nicht stations.json!). Sicherheitsabfrage passiert im
            # Frontend (confirm()) — hier keine weitere Rückfrage nötig.
            try:
                cleared = fingerprint.clear_all(fingerprint_db_path)
            except Exception as e:
                # z.B. "database is locked", wenn der Hauptloop gerade selbst
                # schreibt — als saubere Fehlermeldung zurückgeben statt als
                # abgebrochener Request ohne Antwort.
                log.exception("⚠ Clip-DB leeren fehlgeschlagen.")
                self._send_json({"ok": False, "error": f"Datenbankfehler: {e}"}, status=500)
                return
            self._send_json({"ok": True, "cleared": cleared})

        def _handle_mark_christmas(self):
            # Ohne song_id: Knopf auf der Player-Seite (laufender Titel).
            # Mit song_id: Liste auf der Config-Seite, auch als "nein".
            payload = self._read_json_body()
            song_id, flag = payload.get("song_id"), payload.get("is_christmas")
            if song_id is None:
                state.request_christmas_mark()
                self._send_json({"ok": True})
                return
            recognizer = getattr(state, "song_recognizer", None)
            if (not recognizer or not isinstance(song_id, int) or isinstance(song_id, bool)
                    or not isinstance(flag, bool)):
                self._send_json({"ok": False, "error": "song_id (int) und is_christmas (bool) "
                                                       "erforderlich."}, status=400)
                return
            names = recognizer.db.set_christmas(song_id, flag)
            if names is None:
                self._send_json({"ok": False, "error": "Unbekannte song_id."}, status=404)
                return
            if state.christmas_marks:
                state.christmas_marks.set(names[0], names[1], flag)
            self._send_json({"ok": True})

        def _handle_mark_german(self):
            # "Deutsch!"-Button auf der Player-Seite UND die Korrektur-
            # Buttons in der Song-Statistik auf der Config-Seite (siehe
            # README.md, "Deutschsprachige Musik ausblenden") -- beide
            # rufen denselben Endpoint, `is_german` unterscheidet Markieren/
            # Zurücknehmen. Schreibt direkt in song_fingerprints, unabhängig
            # vom aktuell laufenden Song (die Config-Seite kann jeden der
            # Top-Songs klassifizieren, nicht nur den gerade erkannten).
            song_recognizer = getattr(state, "song_recognizer", None)
            if not song_recognizer:
                self._send_json({"ok": False, "error": "Song-Erkennung ist nicht aktiv."}, status=400)
                return
            payload = self._read_json_body()
            song_id = payload.get("song_id")
            is_german = payload.get("is_german")
            if not isinstance(song_id, int) or isinstance(song_id, bool) or not isinstance(is_german, bool):
                self._send_json(
                    {"ok": False, "error": "song_id (int) und is_german (bool) erforderlich."}, status=400)
                return
            try:
                found = song_recognizer.db.set_language(song_id, is_german)
            except Exception as e:
                log.exception("⚠ Sprach-Markierung für Song #%s fehlgeschlagen.", song_id)
                self._send_json({"ok": False, "error": f"Datenbankfehler: {e}"}, status=500)
                return
            if not found:
                self._send_json({"ok": False, "error": "Unbekannte song_id."}, status=404)
                return
            log.info("🇩🇪 Song #%d manuell als %s markiert.",
                     song_id, "deutsch" if is_german else "nicht deutsch")
            self._send_json({"ok": True})

        def _handle_manual_edit(self):
            # "Manuell benennen"-Button auf der Player-Seite (siehe
            # README.md, "Manuelle Song-Kennzeichnung"): schreibt Titel/
            # Interpret/Jahr direkt in song_fingerprints und markiert die
            # Zeile als source='manual' -- gewinnt danach dauerhaft gegen
            # jeden AcoustID-Treffer (Schutz sitzt in
            # SongFingerprintDB.set_cloud_metadata(), nicht hier). Gleiches
            # song_id-Gating wie _handle_mark_german() oben: braucht keine
            # eigene Fingerprint-Identifikation, song_id kommt bereits aus
            # der laufenden Erkennung (now_playing_tags.song_id).
            song_recognizer = getattr(state, "song_recognizer", None)
            if not song_recognizer:
                self._send_json({"ok": False, "error": "Song-Erkennung ist nicht aktiv."}, status=400)
                return
            payload = self._read_json_body()
            song_id = payload.get("song_id")
            title = payload.get("title")
            artist = payload.get("artist")
            year = payload.get("year")
            if not isinstance(song_id, int) or isinstance(song_id, bool):
                self._send_json({"ok": False, "error": "song_id (int) erforderlich."}, status=400)
                return
            title = title.strip() if isinstance(title, str) else ""
            artist = artist.strip() if isinstance(artist, str) else ""
            if not title or not artist:
                self._send_json({"ok": False, "error": "Titel und Interpret sind Pflichtfelder."}, status=400)
                return
            if year is not None:
                if not isinstance(year, int) or isinstance(year, bool) or not (1000 <= year <= 9999):
                    self._send_json(
                        {"ok": False, "error": "Jahr muss eine vierstellige Zahl sein (oder leer)."}, status=400)
                    return
            try:
                found = song_recognizer.db.set_manual_metadata(song_id, title, artist, year)
            except Exception as e:
                log.exception("⚠ Manuelle Song-Kennzeichnung für Song #%s fehlgeschlagen.", song_id)
                self._send_json({"ok": False, "error": f"Datenbankfehler: {e}"}, status=500)
                return
            if not found:
                self._send_json({"ok": False, "error": "Unbekannte song_id."}, status=404)
                return
            log.info("✏️ Song #%d manuell benannt: '%s' – '%s' (Jahr: %s).",
                     song_id, artist, title, year if year is not None else "unbekannt")
            self._send_json({"ok": True})

        def _handle_csv_import(self):
            url = urllib.parse.urlsplit(self.path)
            action = url.path[len("/api/config/csv-import/"):]
            if action not in ("preview", "apply"):
                self.send_error(404)
                return
            # text/csv darf eine fremde Webseite nicht ohne Vorabfrage schicken
            # (die hier niemand beantwortet): Schutz ohne Anmeldung.
            if self.headers.get_content_type() != "text/csv":
                self._send_json({"ok": False, "error": "Nur text/csv."}, status=415)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0:
                self._send_json({"ok": False, "error": "Die Datei ist leer."}, status=400)
                return
            if length > csv_import.MAX_BYTES:
                self._send_json({"ok": False, "error": "Die Datei ist zu groß."}, status=413)
                return
            data = self.rfile.read(length)
            try:
                if state.station_info is None:
                    raise ValueError("Sender-Infos sind nicht verfügbar.")
                if action == "preview":
                    result = csv_import.preview(data, state.station_info)
                else:
                    digest = urllib.parse.parse_qs(url.query).get("digest", [""])[0]
                    result = csv_import.apply(data, digest, state.station_info)
                    if result["added"]:
                        state.request_reload()
            except csv_import.PreviewOutdated as e:
                self._send_json({"ok": False, "error": str(e)}, status=409)
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)
            except Exception as e:
                log.exception("⚠ CSV-Import fehlgeschlagen.")
                self._send_json({"ok": False, "error": str(e)}, status=500)
            else:
                self._send_json({"ok": True, **result})

        def _handle_import_start(self):
            # "Sender importieren"-Knopf: laden+prüfen kann bei einer
            # langen Playlist mehrere Minuten dauern -> läuft in einem
            # Hintergrund-Thread, die Config-Seite pollt
            # /api/config/import/status für den Fortschritt.
            if not import_state.start():
                self._send_json({
                    "ok": False,
                    "error": "Es läuft bereits ein Import.",
                }, status=409)
                return

            settings = settings_store.load()
            import_url = settings["import_url"]

            def worker():
                try:
                    result = station_import.run_import(import_url, progress=import_state)
                    import_state.finish(result)
                    if result["added"]:
                        state.request_reload()
                except Exception as e:
                    log.exception("⚠ Sender-Import fehlgeschlagen (%s).", import_url)
                    import_state.fail(str(e))

            threading.Thread(target=worker, daemon=True, name="import").start()
            self._send_json({"ok": True})

        def _handle_night_scan_start(self):
            # "🌙 Jetzt scannen"-Knopf: manueller Trigger, ignoriert
            # enabled_hours/last_run_date (siehe
            # NightScanScheduler.start_now()). night_scan.enabled selbst
            # wird NICHT verlangt -- ein manueller Testlauf soll auch bei
            # deaktiviertem Feature möglich sein, genau wie die
            # STT-Kalibrierung unabhängig vom STT-Filter-Schalter lief.
            if not night_scan_scheduler.start_now():
                self._send_json({
                    "ok": False,
                    "error": "Es läuft bereits ein nächtlicher Sender-Scan.",
                }, status=409)
                return
            self._send_json({"ok": True})

        def _handle_origin_proposal_action(self):
            # Pfadschema: /api/config/origin-proposals/<id>/accept|dismiss
            parts = self.path[len("/api/config/origin-proposals/"):].split("/")
            if len(parts) != 2 or parts[1] not in ("accept", "dismiss"):
                self.send_error(404)
                return
            try:
                if not state.station_info:
                    raise KeyError(parts[0])
                state.station_info.resolve_proposal(
                    urllib.parse.unquote(parts[0]), parts[1] == "accept")
            except KeyError:
                self._send_json({"ok": False, "error": "Kein Vorschlag für diesen Sender."},
                                status=404)
                return
            self._send_json({"ok": True})

        def _handle_night_scan_suggestion_action(self):
            # Pfadschema: /api/config/night-scan/suggestions/<id>/confirm|dismiss
            rest = self.path[len("/api/config/night-scan/suggestions/"):]
            parts = [p for p in rest.split("/") if p]
            if len(parts) != 2 or parts[1] not in ("confirm", "dismiss"):
                self.send_error(404)
                return
            station_id = urllib.parse.unquote(parts[0])
            action = parts[1]

            suggestions = settings_store.load()["night_scan"]["suggestions"]
            suggestion = suggestions.get(station_id)
            if suggestion is None:
                self._send_json({"ok": False, "error": "Kein Vorschlag für diesen Sender."}, status=404)
                return

            if action == "confirm":
                if suggestion["label"] != "detected":
                    # "Vorwiegend Musik"/"nicht erreichbar" haben keine
                    # Sprache zum Übernehmen -- fürs Frontend zeigt genau
                    # deshalb nur label="detected" einen "Übernehmen"-Knopf,
                    # das hier ist nur die serverseitige Absicherung.
                    self._send_json({"ok": False, "error": "Dieser Vorschlag hat keine Sprache "
                                                             "zum Übernehmen."}, status=400)
                    return
                try:
                    stations_store.set_language(station_id, suggestion["language"])
                except KeyError:
                    self._send_json({"ok": False, "error": "Sender nicht gefunden"}, status=404)
                    return
                state.request_reload()

            settings_store.clear_night_scan_suggestion(station_id)
            self._send_json({"ok": True})

        def _handle_library_scan_start(self):
            # Backend-Trigger für Phase 1 der Musik-Library-Roadmap (siehe
            # README/CLAUDE.md): rekursiver ID3-Scan der aktuell unter
            # music_library.paths konfigurierten Musiksammlung in
            # music_library.db. Bewusst OHNE UI-Anschluss in dieser Phase --
            # nur der Endpoint, siehe SESSION.md. Gleiches Hintergrund-
            # Thread-/Progress-Poll-Muster wie _handle_import_start() oben.
            if not library_scan_state.start():
                self._send_json({
                    "ok": False,
                    "error": "Es läuft bereits ein Musik-Scan.",
                }, status=409)
                return

            roots = state.music_library_paths

            def worker():
                try:
                    result = music_scan.scan_library(
                        roots, db_path=music_library_db_path,
                        covers_dir=music_library_covers_dir, progress=library_scan_state)
                    library_scan_state.finish(result)
                except Exception as e:
                    log.exception("⚠ Musik-Scan fehlgeschlagen (%s).", roots)
                    library_scan_state.fail(str(e))

            threading.Thread(target=worker, daemon=True, name="libscan").start()
            self._send_json({"ok": True})

        def _handle_library_duplicates(self):
            # Duplikat-Erkennung (siehe music_query.find_duplicates(),
            # README/CLAUDE.md) -- reiner Lese-Endpoint, bewusst OHNE
            # UI-Anschluss in dieser Runde (Nutzerwunsch: erst nur
            # anzeigen/melden, keine Lösch-Aktion). Gleiches Muster wie
            # die anderen Query-Aufrufe in _handle_music_play(): kurzlebige
            # SQLite-Connection direkt im Webserver-Thread.
            duplicates = music_query.find_duplicates(music_library_db_path)
            self._send_json({"ok": True, "count": len(duplicates), "duplicates": duplicates})

        def _handle_music_play(self):
            # Ein Endpoint für beide Fälle (Grundgerüst-Ordner-Play UND
            # Phase-2-Query-Play), Unterscheidung über den optionalen
            # "query"-Body -- kein zweiter Endpoint, siehe CLAUDE.md/
            # SESSION.md zu Phase 2. Die eigentliche SQLite-Abfrage läuft
            # HIER synchron im Webserver-Thread (kurzlebige Connection,
            # gleicher Grund wie bei fingerprint.delete_clip() -- sqlite3-
            # Connections sind nicht thread-übergreifend sicher), NICHT im
            # Hauptloop: der ~1s-Analysetakt darf nie auf eine Query
            # warten. Dadurch kann diese Methode "keine Treffer" auch
            # SOFORT beantworten, ohne überhaupt einen Request an den
            # Hauptloop zu schicken.
            payload = self._read_json_body()
            query = payload.get("query")
            if not query:
                state.request_music_play()
                self._send_json({"ok": True})
                return

            q_type = query.get("type")
            q_value = str(query.get("value") or "")
            if q_type == "artist":
                tracks = music_query.query_by_artist(music_library_db_path, q_value)
            elif q_type == "genre":
                tracks = music_query.query_by_genre(music_library_db_path, q_value)
            elif q_type == "tempo":
                try:
                    tracks = music_query.query_by_tempo(music_library_db_path, q_value)
                except ValueError as e:
                    self._send_json({"ok": False, "error": str(e)}, status=400)
                    return
            else:
                self._send_json({"ok": False, "error": f"Unbekannter Query-Typ: {q_type!r}"}, status=400)
                return

            if not tracks:
                # Bei "tempo" ist q_value "fast"/"slow" (music_query.py-
                # interner Modus-Name) -- fürs Frontend die deutsche
                # Button-Beschriftung zeigen, nicht den rohen Modus-String.
                shown_value = {"fast": "schnell", "slow": "langsam"}.get(q_value, q_value) \
                    if q_type == "tempo" else q_value
                self._send_json({"ok": False, "error": f"Keine Treffer für '{shown_value}'."})
                return
            state.request_music_play(tracks=tracks)
            self._send_json({"ok": True, "track_count": len(tracks)})

        def _handle_status_wait(self):
            """Long-Poll-Fast-Path für die Web-UI: blockiert bis zu
            _STATUS_WAIT_TIMEOUT Sekunden, bis state.version sich ändert
            (Senderwechsel, News-Break-Start/Ende, Filter-Toggle -- siehe
            SwitcherState.wait_for_change()), oder gibt nach Timeout einfach
            den aktuellen Stand zurück (Heartbeat, falls sich in der
            Wartezeit gar nichts tut). Das Frontend hängt sofort den
            nächsten Long-Poll mit der zurückgegebenen Version dran ->
            ein echter Zustandswechsel kommt so binnen Millisekunden an,
            statt frühestens beim nächsten Intervall-Poll-Tick."""
            query = urllib.parse.urlsplit(self.path).query
            params = urllib.parse.parse_qs(query)
            try:
                known_version = int(params.get("version", ["0"])[0])
            except ValueError:
                known_version = 0
            state.wait_for_change(known_version, timeout=_STATUS_WAIT_TIMEOUT)
            self._send_json(_build_status(state, icecast_cfg, host_paths))

        def _handle_skip(self):
            # "ZAPPEN!"-Knopf: Nutzer hat selbst Sprache erkannt, auch
            # wenn VAD/Heuristik (noch) nicht angeschlagen haben -> sofort
            # weiterschalten, ohne auf die automatische Erkennung zu warten.
            log.info("🎛  Web-Interface: '⚡ ZAPPEN!' gedrückt.")
            body = self._read_json_body()
            state.request_skip(body.get("player_delay") if isinstance(body, dict) else None)
            self._send_json({"ok": True})

        def _handle_news_break_skip(self):
            # Eigener Skip-Knopf NUR für eine laufende Nachrichten-Pause
            # (Nutzer-Wunsch, siehe SESSION.md) -- wählt nur eine ANDERE
            # MP3 aus demselben Ordner, anders als "ZAPPEN!" oben (das die
            # Pause komplett beendet). Kein Guard auf news_break_active
            # hier -- der Hauptloop ignoriert die Anfrage selbst, falls
            # gerade keine Pause läuft (siehe radiosabbelnich.py), und der
            # Button ist im Web-Interface ohnehin nur während einer Pause
            # aktiv.
            log.info("🎛  Web-Interface: Nachrichten-Pause-Skip gedrückt.")
            state.request_news_break_skip()
            self._send_json({"ok": True})

        def _handle_filter_toggle(self):
            # "Sabbelfilter (de)aktivieren"-Knopf: automatische Erkennung
            # komplett pausieren/wieder anschalten. Der Hauptloop wendet
            # den Request an (inkl. Zurücksetzen der Streak-Buchhaltung),
            # der tatsächliche neue Zustand kommt beim nächsten
            # /api/status-Poll an.
            log.info("🎛  Web-Interface: Sabbelfilter-Umschaltung angefordert "
                     "(aktuell %s).", "an" if state.filter_enabled else "aus")
            state.request_filter_toggle()
            self._send_json({"ok": True})

        def _handle_trailer(self, change=None):
            """Seite /trailer (trailer.py). `change(db, body)` wirft ValueError
            mit dem Schlüssel eines Textes, den die Seite übersetzt."""
            try:
                body = self._read_json_body() if change else None
                with trailer.TrailerDB() as db:
                    if change:
                        if not isinstance(body, dict):
                            raise ValueError("invalid")
                        change(db, body)
                        if state.trailer_watch:
                            state.trailer_watch.reload()
                    self._send_json(db.build())
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=409)
            except (OSError, sqlite3.Error, subprocess.SubprocessError) as e:
                log.warning("⚠ Trailer: %s", e)
                self._send_json({"ok": False, "error": str(e)}, status=500)

        def _handle_trailer_audio(self, kind: str, name: str):
            folder, sub = {"recording": (zap_recorder.FOLDER, ""), "trailer": (trailer.FOLDER, "clips"),
                           "hit": (trailer.FOLDER, "hits")}[kind]
            self._send_file(os.path.join(folder, sub), name + ".flac", "audio/flac")

        def _handle_ai_review(self, change=None):
            """Testseite /ki-test (ai_review.py). `change(db, body)` -> bool."""
            try:
                body = self._read_json_body() if change else None
                if change and (not self._is_json_request() or not isinstance(body, dict)):
                    self._send_json({"ok": False, "error": "JSON erwartet"}, status=400)
                    return
                with ai_review.ReviewDB() as db:
                    if change and not change(db, body):
                        self._send_json({"ok": False, "error": "Schon bewertet oder ungültige Angabe."}, status=409)
                        return
                    self._send_json(db.build(self._stored_samples()))
            except FileNotFoundError:  # noch keine Auswahl
                self._send_json({"samples": [], "threshold": ai_review.DEFAULT_THRESHOLD},
                                status=404 if change else 200)
            except sqlite3.Error as e:
                log.warning("⚠ KI-Test: %s", e)
                self._send_json({"ok": False, "error": f"Datenbankfehler: {e}"}, status=500)

        @staticmethod
        def _set_ai_review_threshold(db, body: dict) -> bool:
            value = body.get("threshold")
            if type(value) is not int or not 50 <= value <= 100:
                return False
            db.threshold = value
            return True

        @staticmethod
        def _stored_samples() -> int:
            conn = sqlite3.connect(f"file:{fingerprint_db_path}?mode=ro", uri=True, timeout=5)
            try:
                return conn.execute("SELECT COUNT(*) FROM clips").fetchone()[0]
            finally:
                conn.close()

        def _handle_ai_review_audio(self, sample_id: int):
            try:
                with ai_review.ReviewDB() as db:
                    name = db.audio_file(sample_id)
            except (FileNotFoundError, sqlite3.Error):
                name = None
            if not name:
                self.send_error(404)
                return
            self._send_file(os.path.join(ai_review.FOLDER, ai_review.AUDIO_FOLDER), name, "audio/flac")

        def _handle_fingerprint_undo(self):
            # "Zapping-Fehler"-Knopf: der letzte automatische Wechsel kam
            # von einem Fingerprint-Treffer, der sich im Nachhinein als
            # falsch/unerwünscht rausstellt -> den zugrundeliegenden Clip
            # aus der DB werfen (damit er nicht weiter fälschlich matcht)
            # UND zurück zu dem Sender schalten, der vor dem Treffer lief.
            log.info("🎛  Web-Interface: '🛑 Zapping-Fehler' gedrückt.")
            clip = state.pop_last_fingerprint_clip()
            if clip is None:
                self._send_json({
                    "ok": False,
                    "error": "Kein kürzlicher Fingerprint-Treffer zum Zurücknehmen.",
                }, status=404)
                return

            try:
                label = fingerprint.delete_clip(fingerprint_db_path, clip["clip_id"])
            except Exception as e:
                log.exception("⚠ Clip #%s löschen fehlgeschlagen.", clip["clip_id"])
                self._send_json({"ok": False, "error": f"Datenbankfehler: {e}"}, status=500)
                return

            switched_back_to = None
            prev_id = clip.get("previous_station_id")
            if prev_id:
                station = next((s for s in state.active_stations if s["id"] == prev_id), None)
                if station is not None:
                    state.request_switch(prev_id)
                    switched_back_to = station["name"]

            if label is None and switched_back_to is None:
                self._send_json({
                    "ok": False,
                    "error": "Clip war schon nicht mehr in der Datenbank, und der "
                             "vorherige Sender ist nicht mehr aktiv.",
                }, status=404)
                return
            self._send_json({"ok": True, "label": label, "switched_back_to": switched_back_to})

        def _handle_switch(self):
            payload = self._read_json_body()
            station_id = payload.get("id")
            active_ids = {s["id"] for s in state.active_stations}
            from_buffer = payload.get("from") == "buffer"
            if from_buffer and (station_id not in active_ids or state.is_dead(station_id)):
                self._send_json({"ok": False, "error": "gone"}, status=409)
            elif isinstance(station_id, str) and station_id in active_ids:
                log.info("🎛  Web-Interface: manueller Switch auf '%s' angefordert.", station_id)
                state.mark_buffer_click(station_id if from_buffer else None)
                state.request_switch(station_id)
                self._send_json({"ok": True})
            else:
                self._send_json({"ok": False, "error": "invalid id"}, status=400)

        def _handle_switch_relative(self, direction: int):
            # Für die mobile/PWA-Ansicht: "Vorheriger/Nächster Sender" ohne
            # dass das Frontend die Rotation kennen muss -- läuft über
            # denselben request_switch()-Pfad wie jeder andere manuelle
            # Wechsel, ermittelt hier nur vorab die Ziel-ID.
            target = state.request_switch_relative(direction)
            if target is None:
                self._send_json({"ok": False, "error": "keine aktiven Sender"}, status=400)
                return
            self._send_json({"ok": True, "id": target})

        def _handle_add_station(self):
            payload = self._read_json_body()
            try:
                station = stations_store.add(
                    payload.get("name", ""), payload.get("url", ""),
                    payload.get("category", ""), payload.get("enabled", True),
                    payload.get("language", ""), payload.get("weight", 0),
                )
                state.request_reload()
                self._send_json({"ok": True, "station": station})
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)

        def _handle_station_action(self):
            # Pfadschema: /api/config/stations/<id>[/delete|/toggle|/weight|/info|/probe]
            rest = self.path[len("/api/config/stations/"):]
            parts = [p for p in rest.split("/") if p]
            if not parts:
                self.send_error(404)
                return
            station_id = parts[0]
            action = parts[1] if len(parts) > 1 else None
            payload = self._read_json_body()

            try:
                if action is None:
                    station = stations_store.update(
                        station_id, payload.get("name", ""), payload.get("url", ""),
                        payload.get("category", ""), payload.get("enabled", True),
                        payload.get("language", ""), payload.get("weight"),
                    )
                    state.request_reload()
                    self._send_json({"ok": True, "station": station})
                elif action == "toggle":
                    station = stations_store.set_enabled(station_id, bool(payload.get("enabled", True)))
                    state.request_reload()
                    self._send_json({"ok": True, "station": station})
                elif action == "weight":
                    station = stations_store.set_weight(station_id, payload.get("weight"))
                    state.request_reload()
                    self._send_json({"ok": True, "station": station})
                elif action == "info":
                    station = next((s for s in stations_store.load_all() if s["id"] == station_id), None)
                    if station is None:
                        raise KeyError(station_id)
                    if state.station_info is None:
                        raise ValueError("Sender-Infos sind nicht verfügbar.")
                    if payload.get("refresh"):
                        if not state.station_info_cfg["enabled"]:
                            raise ValueError("Sender-Infos sind ausgeschaltet.")
                        state.station_info.refresh(station)
                    else:
                        state.station_info.set_override(
                            station_id, str(payload.get("country") or ""),
                            str(payload.get("state") or ""), str(payload.get("logo_url") or ""))
                    self._send_json({"ok": True})
                elif action == "probe":
                    # Aus der Datei, nicht aus state: auch deaktivierte und eben
                    # erst angelegte Sender.
                    station = next((s for s in stations_store.load_all() if s["id"] == station_id), None)
                    if station is None:
                        raise KeyError(station_id)
                    state.request_probe(station)
                    self._send_json({"ok": True})
                elif action == "delete":
                    stations_store.delete(station_id)
                    if state.station_info:
                        state.station_info.forget(station_id)
                    state.request_reload()
                    self._send_json({"ok": True})
                else:
                    self.send_error(404)
            except KeyError:
                self._send_json({"ok": False, "error": "Sender nicht gefunden"}, status=404)
            except ValueError as e:
                self._send_json({"ok": False, "error": str(e)}, status=400)

    return Handler


def start_server(port: int, state: SwitcherState, icecast_cfg: dict,
                  fingerprint_db_path: str, tls_cert_file: str = None,
                  tls_key_file: str = None, host_paths: dict = None,
                  log_file_path: str = None,
                  music_library_db_path: str = music_scan.MUSIC_LIBRARY_DB_FILE,
                  music_library_covers_dir: str = music_scan.MUSIC_LIBRARY_COVERS_DIR
                  ) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("0.0.0.0", port),
                                 make_handler(state, icecast_cfg, fingerprint_db_path,
                                              host_paths, log_file_path,
                                              music_library_db_path, music_library_covers_dir))
    # Nur hier gestartet, nicht in make_handler() -- start_server() läuft
    # laut radiosabbelnich.py main() ohnehin nur bei webui_port != 0 (siehe
    # "if args.webui_port:"), ein isolierter Testlauf mit --webui-port 0
    # (siehe CLAUDE.md-Testmuster) bekommt dadurch automatisch auch KEINEN
    # Update-Check-Hintergrund-Thread -- kein ungewollter echter
    # Internet-Request bei einem lokalen Testlauf.
    _USAGE.start()
    update_check.UpdateChecker(
        get_settings=lambda: settings_store.load()["update_check"],
        get_local_version=lambda: _VERSION_STRING,
        on_result=settings_store.record_update_check_result,
    ).start()
    scheme = "http"
    if tls_cert_file and tls_key_file:
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(certfile=tls_cert_file, keyfile=tls_key_file)
            httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
            scheme = "https"
        except (ssl.SSLError, OSError) as e:
            # tls_enabled ist an, aber TLS_CERT_FILE/TLS_KEY_FILE sind in
            # .env nicht (oder falsch) gesetzt -- Docker mountet dann
            # /dev/null an die erwarteten Pfade (siehe docker-compose.yml),
            # load_cert_chain() scheitert daran. Lieber mit Klartext-HTTP
            # weiterlaufen als den ganzen Container abstürzen zu lassen.
            log.warning("⚠ TLS-Zertifikat (%s) nicht nutzbar (%s) — "
                        "Web-Interface läuft nur über HTTP.", tls_cert_file, e)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True, name="webui")
    thread.start()
    log.info("🌐 Web-Interface läuft auf Port %d (%s)", port, scheme)
    log.debug("Webserver-Thread gestartet (Port %d, Icecast-Admin: %s)",
              port, icecast_cfg.get("admin_url") or "nicht konfiguriert")
    return httpd
