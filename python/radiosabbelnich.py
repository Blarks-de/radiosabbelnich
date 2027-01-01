#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
radiosabbelnich.py — Internetradio abspielen, bei Moderation (Sprache) auf
den nächsten Sender in der Liste umschalten.

Erkennung pro Analysefenster (~1 Sekunde), in dieser Reihenfolge:
  1. Silero VAD (neuronales Netz, siehe speech_detector.py) — der Normalfall.
  2. Fällt VAD aus (Modell nicht ladbar o.ä.), springt die Signal-Heuristik
     weiter unten in dieser Datei ein: Zero-Crossing-Rate, spektrale
     Flachheit, Energie-Modulation, Bass-Veto. Das ist KEINE ML-
     Klassifikation, sondern Schwellwert-Heuristik, und liegt entsprechend
     öfter daneben (A-cappella, Rap, sehr perkussive Musik).
  3. Parallel Audio-Fingerprinting (fingerprint.py) gegen bereits gehörte
     Jingles/Werbespots -> Treffer schaltet sofort um.

Audio läuft intern als Stereo-PCM zum Output (Icecast/Soundkarte); die
Analyse rechnet auf einem parallel abgegriffenen Mono-Downmix.

Robustheit gegen tote Sender: liefert die aktuelle Quelle mehrfach
hintereinander kein Audio mehr, wird sie für STATION_DEAD_COOLDOWN
Sekunden aus der Rotation genommen und automatisch weitergeschaltet
(siehe Watchdog im Hauptloop) — ein einzelner hängender Stream darf den
Loop nicht anhalten. Derselbe Mechanismus greift auch, wenn eine Quelle
zwar weiter Daten liefert, aber senderseitig nur noch Stille/Rauschen
sendet (SILENCE_DBFS_THRESHOLD/SILENCE_DURATION_LIMIT, "Totluft"), weil
der reine Leere-Reads-Check das nicht erkennen kann.

Abhängigkeiten:
    sudo apt install ffmpeg libportaudio2
    pip install numpy silero-vad-lite sounddevice --break-system-packages
    (sounddevice nur für die lokale Wiedergabe ohne --icecast-url)

Nutzung:
    python3 radiosabbelnich.py
    (Sender-Liste in stations.json pflegen, oder über die Config-Seite
    des Web-Interfaces unter /config — siehe stations_store.py)

Logging: alles läuft über das logging-Modul (Konsole + rotierende
Logdatei, siehe logging_setup.py und --log-file/--verbose).
"""

import collections
import glob
import logging
import os
import subprocess
import sys
import threading
import time
import wave
import numpy as np

import audio_tags
import mp3_tagger
import events
import fingerprint
import gaps
import listener_watch
import logging_setup
import music_folders
import music_scan
import logbook
import christmas
import news_break
import news_folders
import protection
import settings_store
import stations_store
import song_fingerprint
import station_info
import stats
import stt_filter
import webui
from ad_skip_prebuffer import AdSkipPrebuffer
import rotation
import sample_recorder
import trailer
import zap_recorder
from speech_detector import SpeechDetector
from stream_source import StreamSource, STREAM_READ_TIMEOUT

log = logging.getLogger("radiosabbelnich")

# ----------------------------------------------------------------------
# KONFIGURATION
# ----------------------------------------------------------------------
# Sender-Verwaltung (Laden/Speichern/CRUD) lebt in stations_store.py,
# gemeinsam genutzt mit webui.py (Config-Seite unter /config). Die
# Rotationslogik hier unten referenziert Sender über ihre stabile "id",
# nicht über eine Listen-Position -> Hinzufügen/Löschen/Deaktivieren über
# die Config-Seite kann die laufende Wiedergabe nicht durcheinanderbringen.

SAMPLE_RATE = 44100          # Hz, für Analyse & Wiedergabe
WINDOW_SECONDS = 1.0         # Länge eines Analysefensters
CONSECUTIVE_SPEECH_TO_SWITCH = 3   # so viele Sprache-Fenster in Folge -> umschalten (VAD ist zuverlässiger als die Heuristik, daher kürzer als vorher; von 5 auf 3 gesenkt, um die Reaktionszeit auf Moderation zu verkürzen -- siehe SESSION.md)
COOLDOWN_AFTER_SWITCH = 8.0  # Sekunden Ruhe nach einem Switch, bevor wieder geschaltet wird
# STREAM_READ_TIMEOUT lebt seit 2026-08-21 in stream_source.py (siehe Import
# oben) -- gehört zu StreamSource.read_window(), nicht zur Hauptloop-Konfiguration.

# Player gestartet, Ordner noch nicht eingelesen: so lange auf alle warten, dann
# mit dem anfangen, was da ist.
MUSIC_SCAN_WAIT_SECONDS = 30.0

# Watchdog gegen tote Sender: liefert die aktuelle Quelle STREAM_FAILURE_LIMIT
# Analysefenster in Folge gar nichts (leerer Read, s.o.), gilt der Sender als
# tot -> er fliegt für STATION_DEAD_COOLDOWN Sekunden aus der Rotation und der
# Player schaltet automatisch weiter.
#
# Warum das nicht optional ist: ohne Watchdog lief der Hauptloop bei einem
# toten Sender endlos "leeres Fenster -> neu verbinden -> 1s warten" im Kreis,
# ohne jemals output.write() aufzurufen. Real beobachtet mit einer aus der
# Kodinerds-Liste importierten DASH-URL (BBC Radio Scotland): 3569 Reconnect-
# Versuche über 8,5 Stunden, in denen der Icecast-Mount komplett weg war
# (Icecast wirft eine Source ohne Daten nach source-timeout=10s raus) — nur
# ein manueller Eingriff im Web-Interface holte den Player da wieder raus.
STREAM_FAILURE_LIMIT = 3
STATION_DEAD_COOLDOWN = 300.0

# Watchdog gegen "tote Luft": anders als beim harten Verbindungsausfall oben
# (pcm.size == 0) liefert ein Sender manchmal technisch einwandfreie Daten,
# die aber senderseitig nur noch Stille/Rauschen enthalten -- der
# Leere-Reads-Watchdog greift hier nicht, weil weiterhin Bytes ankommen.
# Deshalb zusätzlich der RMS-Pegel jedes Analysefensters (siehe
# window_dbfs()): bleibt er SILENCE_DURATION_LIMIT Sekunden am Stück unter
# SILENCE_DBFS_THRESHOLD, wird der Sender genauso behandelt wie ein hart
# toter Stream (dead_until + automatisches Weiterschalten). Schwelle und
# Dauer bewusst grosszügig, damit eine kurze Sprechpause oder ein leiser
# Songausklang keinen Fehlalarm auslöst -- real gemessen: ein normal
# spielender Sender liegt im Mittel um die -18dBFS, ein Sender mit toter
# Luft durchgehend um die -75dBFS (siehe SESSION.md-Eintrag vom 2026-08-20).
SILENCE_DBFS_THRESHOLD = -50.0
SILENCE_DURATION_LIMIT = 30.0  # Sekunden
# Häppchen der Stille im angehaltenen Zustand; bestimmt auch, wie schnell
# "Fortsetzen" bemerkt wird.
SILENCE_CHUNK_SECONDS = 0.25
# Probehören: kurze Lesefenster, damit STOP sofort wirkt. Nach so vielen leeren
# Versuchen in Folge geht es zurück; zusammen unter den 10 s, nach denen Icecast
# eine stumme Quelle samt Hörern hinauswirft.
PROBE_WINDOW_SECONDS = 0.5
PROBE_READ_TIMEOUT = 2.0
PROBE_FAILURE_LIMIT = 4

# VU-Meter im Web-Interface: pro 1s-Analysefenster werden VU_SLICES_PER_WINDOW
# Pegelwerte statt nur einem geliefert (siehe sub_window_dbfs()) -- das
# Frontend animiert dann durch diese Werte, statt den Balken nur 1x/Sekunde
# springen zu lassen. Rein kosmetisch, hat mit dem Totluft-Watchdog oben
# nichts zu tun (der bleibt bei einem einzelnen window_dbfs()-Wert pro
# Fenster).
VU_SLICES_PER_WINDOW = 10

# Die nächsten PREBUFFER_COUNT Sender in Rotationsreihenfolge (ab dem
# aktuellen) laufen im Hintergrund bereits mit und halten die letzten
# PREBUFFER_SECONDS Sekunden vor -> ein Wechsel dorthin muss nicht erst
# neu verbinden, sondern kann sofort mit bereits vorhandenem Audio
# weitermachen. Kostet zusätzliche Bandbreite/CPU (bis zu PREBUFFER_COUNT
# zusätzliche ffmpeg-Prozesse parallel zum aktuellen), ist aber bei
# haushaltsüblichen Sendermengen unkritisch.
PREBUFFER_SECONDS = 10.0
PREBUFFER_COUNT = 5

# Heuristik-Schwellwerte (ggf. anpassen/tunen)
ZCR_SPEECH_MIN = 0.11
FLATNESS_SPEECH_MIN = 0.30
ENERGY_VAR_SPEECH_MIN = 0.40
VOTES_NEEDED = 2  # von 3 möglichen — je höher, desto vorsichtiger (Bass-Veto fängt Gesang separat ab)

# Bass-Veto: Musik (auch mit Gesang) hat fast immer nennenswerte
# Tiefton-Energie (Bass/Drums), reine Moderation so gut wie nie.
# Liegt der Anteil der Energie unter BASS_CUTOFF_HZ über diesem Wert,
# wird NIE auf "speech" klassifiziert, egal was die anderen Features sagen.
BASS_CUTOFF_HZ = 300
BASS_RATIO_MUSIC_VETO = 0.22

# Fingerprinting: nach so vielen Sekunden Sprache am Stück wird der Clip
# gefingerprintet und gegen die DB bekannter Jingles/Ads geprüft. Muss
# kleiner als CONSECUTIVE_SPEECH_TO_SWITCH sein, sonst hat's keinen Vorteil.
FINGERPRINT_TRIGGER_SECONDS = 2
FINGERPRINT_DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fingerprints.db")

# Song-Erkennung Phase 1 (siehe ARCHITECTURE.md, Abschnitt "Song-Erkennung",
# und song_fingerprint.py) -- eigene DB-Datei, komplett getrennt von
# FINGERPRINT_DB_FILE oben (andere Domäne: Songs statt Sprache-Clips/Jingles).
SONG_FINGERPRINT_DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "song_fingerprints.db")
TITLE_LOG_DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "titel", "title_log.db")

# Jeder Fingerprint-Check (Treffer oder neu gelernter Clip) wird zusätzlich
# als WAV mitgeschnitten -> falls ein Treffer einen unerwünschten Switch
# auslöst, kann man sich den Clip hinterher tatsächlich anhören statt zu
# raten, ob es wirklich Werbung/Jingle war oder ein Fehlalarm (z.B. ein
# kurzer senderübergreifender Sting, der über ein Musikbett läuft).
FINGERPRINT_CLIPS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fingerprint_clips")
FINGERPRINT_CLIPS_KEEP = 100  # älteste Mitschnitte löschen, wenn mehr als das rumliegen

# ----------------------------------------------------------------------
# FEATURE-BERECHNUNG
# ----------------------------------------------------------------------

def zero_crossing_rate(samples: np.ndarray) -> float:
    signs = np.sign(samples)
    signs[signs == 0] = 1
    crossings = np.sum(signs[1:] != signs[:-1])
    return crossings / len(samples)


def spectral_flatness(samples: np.ndarray) -> float:
    windowed = samples * np.hanning(len(samples))
    spectrum = np.abs(np.fft.rfft(windowed)) + 1e-10
    geo_mean = np.exp(np.mean(np.log(spectrum)))
    arith_mean = np.mean(spectrum)
    return float(geo_mean / arith_mean)


def energy_modulation(samples: np.ndarray, sr: int) -> float:
    """Grobe Kennzahl für die Silben-Rhythmik: Varianz der Kurzzeit-Energie
    in ~50ms-Teilfenstern, normalisiert."""
    sub_len = max(1, int(sr * 0.05))
    n_subs = len(samples) // sub_len
    if n_subs < 2:
        return 0.0
    energies = np.array([
        np.mean(samples[i * sub_len:(i + 1) * sub_len].astype(np.float64) ** 2)
        for i in range(n_subs)
    ])
    if np.mean(energies) < 1e-6:
        return 0.0
    return float(np.std(energies) / (np.mean(energies) + 1e-6))


def bass_energy_ratio(samples: np.ndarray, sr: int, cutoff_hz: float) -> float:
    """Anteil der Signalenergie unterhalb von cutoff_hz an der Gesamtenergie."""
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples)))) ** 2
    freqs = np.fft.rfftfreq(len(samples), d=1.0 / sr)
    total = np.sum(spectrum) + 1e-10
    bass = np.sum(spectrum[freqs <= cutoff_hz])
    return float(bass / total)


def window_dbfs(pcm_int16: np.ndarray) -> float:
    """RMS-Pegel eines Analysefensters in dBFS (0 dBFS = Vollausschlag,
    negativer = leiser). Digitale Stille wäre rechnerisch -inf; auf einen
    sehr niedrigen, aber endlichen Wert gekappt, damit Vergleiche gegen
    SILENCE_DBFS_THRESHOLD nicht an -inf/NaN scheitern."""
    if pcm_int16.size == 0:
        return -120.0
    rms = float(np.sqrt(np.mean(pcm_int16.astype(np.float64) ** 2)))
    if rms < 1e-9:
        return -120.0
    return 20.0 * np.log10(rms / 32768.0)


def sub_window_dbfs(pcm_int16: np.ndarray, n: int = VU_SLICES_PER_WINDOW) -> list:
    """Zerlegt ein Analysefenster in `n` gleich große Teilstücke und liefert
    pro Teilstück `window_dbfs()` -- fürs VU-Meter im Web-Interface, das
    dadurch pro 1s-Fenster mehrere Werte zum Animieren bekommt, statt nur
    einen (siehe ARCHITECTURE.md, Abschnitt "Audio-Pfad"). `np.array_split`
    verträgt auch nicht exakt durch `n` teilbare oder sehr kurze Arrays
    (z.B. Probe-Reads in quick_forward()) ohne Fehler."""
    return [window_dbfs(chunk) for chunk in np.array_split(pcm_int16, n)]


def classify_window(pcm_int16: np.ndarray, sr: int) -> tuple:
    """Liefert ('speech'|'music', score) für ein Analysefenster. `score`
    (0..1) ist grob votes/3 -- KEINE kalibrierte Wahrscheinlichkeit wie
    beim VAD, nur zur groben Anzeige gedacht (Web-Interface-
    "Bullshitometer", siehe webui.py). Bei Bass-Veto auf 0 gesetzt, damit
    die Anzeige mit der tatsächlichen Entscheidung übereinstimmt, statt
    trotz "music"-Label einen hohen Wert zu zeigen."""
    samples = pcm_int16.astype(np.float64) / 32768.0

    zcr = zero_crossing_rate(samples)
    flat = spectral_flatness(samples)
    energy_var = energy_modulation(samples, sr)
    bass_ratio = bass_energy_ratio(samples, sr, BASS_CUTOFF_HZ)

    votes = 0
    if zcr > ZCR_SPEECH_MIN:
        votes += 1
    if flat > FLATNESS_SPEECH_MIN:
        votes += 1
    if energy_var > ENERGY_VAR_SPEECH_MIN:
        votes += 1

    veto = votes >= VOTES_NEEDED and bass_ratio >= BASS_RATIO_MUSIC_VETO
    is_speech = votes >= VOTES_NEEDED and not veto
    score = 0.0 if veto else votes / 3.0

    if log.isEnabledFor(logging.DEBUG):
        veto_marker = " [BASS-VETO]" if veto else ""
        log.debug("[feat] zcr=%.3f flat=%.3f evar=%.3f bass=%.3f votes=%d/3%s -> %s",
                  zcr, flat, energy_var, bass_ratio, votes, veto_marker,
                  "SPEECH" if is_speech else "music")

    return ("speech" if is_speech else "music"), score


def save_fingerprint_debug_clip(pcm_int16: np.ndarray, sr: int, filename: str):
    """Schreibt einen Fingerprint-Kandidaten-Clip (Mono, s16le) als WAV nach
    FINGERPRINT_CLIPS_DIR, damit man ihn sich im Nachhinein anhören kann.
    Räumt dabei die ältesten Mitschnitte weg, falls mehr als
    FINGERPRINT_CLIPS_KEEP rumliegen (unbeaufsichtigter Dauerbetrieb soll
    nicht unbegrenzt Disk-Speicher fressen)."""
    try:
        os.makedirs(FINGERPRINT_CLIPS_DIR, exist_ok=True)
        path = os.path.join(FINGERPRINT_CLIPS_DIR, filename)
        with wave.open(path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm_int16.tobytes())

        existing = sorted(
            glob.glob(os.path.join(FINGERPRINT_CLIPS_DIR, "*.wav")),
            key=os.path.getmtime,
        )
        for old_path in existing[:-FINGERPRINT_CLIPS_KEEP]:
            os.remove(old_path)
        log.debug("Fingerprint-Debug-Clip geschrieben: %s", filename)
    except OSError as e:
        log.warning("⚠ Fingerprint-Debug-Clip konnte nicht geschrieben werden: %s", e)


# ----------------------------------------------------------------------
# STREAM-HANDLING
# ----------------------------------------------------------------------

# StreamSource lebt seit 2026-08-21 in stream_source.py (siehe Import oben)
# -- ad_skip_prebuffer.py braucht dieselbe Klasse, ohne radiosabbelnich.py
# importieren zu müssen (Zirkelimport-Vermeidung, siehe dortiger Docstring).

class PrebufferedSource:
    """Hält im Hintergrund eine eigene StreamSource am Laufen und sammelt
    fortlaufend die letzten PREBUFFER_SECONDS Sekunden (Mono+Stereo) in
    einem Ringpuffer. Wird eine solche Quelle tatsächlich zur aktuellen
    befördert (promote()), bekommt der Hauptloop sofort einen fertigen
    Audio-Batch zum Weiterschreiben UND die weiterlaufende StreamSource
    zur Übernahme — kein Neuverbinden nötig, der Übergang ist dadurch
    praktisch nahtlos.

    Der Hintergrund-Thread liest in denselben WINDOW_SECONDS-Schnipseln
    wie der Hauptloop; promote()/stop() stoppen ihn per Event und warten
    (join), bis das gerade laufende read_window() fertig ist — die Pipes
    dürfen nie von zwei Seiten gleichzeitig gelesen werden. Im
    schlimmsten Fall wartet man so ~WINDOW_SECONDS auf die Übergabe,
    deutlich weniger als eine frische Neuverbindung gekostet hätte."""

    def __init__(self, sample_rate: int, url: str, buffer_seconds: float = PREBUFFER_SECONDS,
                 name: str = "prebuf"):
        self.url = url
        self.name = name
        self.source = StreamSource(sample_rate)
        self._buffer_windows = max(1, int(round(buffer_seconds / WINDOW_SECONDS)))
        self._mono_windows = collections.deque(maxlen=self._buffer_windows)
        self._stereo_windows = collections.deque(maxlen=self._buffer_windows)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        self.dead = False  # True, falls die Quelle unterwegs gestorben ist (EOF/Timeout)

    def start(self):
        self.source.start(self.url)
        self._start_reader()

    def take_over(self, source: StreamSource, windows: list):
        """Führt eine laufende Quelle als Puffer weiter (der gerade verlassene
        Sender nach einem manuellen Wechsel). `windows` ist seine Playout-Deque,
        also genau das noch nicht gehörte Audio."""
        self.source = source
        for mono, stereo in windows:
            self._mono_windows.append(mono)
            self._stereo_windows.append(stereo)
        self._start_reader()

    def _start_reader(self):
        self.dead = False
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name=f"pb-{self.name}"[:14])
        self._thread.start()
        log.debug("Puffer gestartet: %s (%d Fenster à %.1fs)",
                  self.name, self._buffer_windows, WINDOW_SECONDS)

    def _run(self):
        while not self._stop_event.is_set():
            mono, stereo = self.source.read_window(WINDOW_SECONDS)
            if mono.size == 0 and stereo.size == 0:
                self.dead = True
                log.debug("Puffer-Quelle liefert nichts mehr, markiere als tot: %s", self.url)
                return
            with self._lock:
                self._mono_windows.append(mono)
                self._stereo_windows.append(stereo)

    def _join(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=STREAM_READ_TIMEOUT + 1)
            if self._thread.is_alive():
                # Der Reader hängt noch in read_window(). Die Quelle darf
                # jetzt NICHT übernommen werden — sonst läsen Hauptloop und
                # Reader-Thread gleichzeitig aus derselben Pipe und teilen
                # sich die Bytes auf (zerhacktes Audio). Als tot markieren:
                # der Aufrufer verwirft die Quelle dann, ihr .stop() beendet
                # ffmpeg, und der hängende Read läuft dadurch leer aus.
                self.dead = True
                log.warning("⚠ Puffer-Thread für %s reagiert nicht — Quelle wird verworfen.",
                            self.url)
            self._thread = None

    def halt(self):
        """Reader anhalten; erst danach ist `dead` verlässlich."""
        self._join()

    def promote(self):
        """Stoppt den Hintergrund-Thread und gibt (windows, source) zurück:
        `windows` ist die gepufferte Fenster-Liste als [(mono, stereo), ...]
        in chronologischer Reihenfolge (älteste zuerst -- so, wie die
        Playout-Deque im Hauptloop sie beim Wechsel direkt übernehmen kann,
        siehe adopt_windows()/push_and_drain() in main()), plus die
        weiterlaufende StreamSource zur Übernahme durch den Aufrufer.

        Bewusst keine konkatenierten Arrays mehr (anders als früher): die
        Fenster-Granularität bleibt erhalten, damit ein Wechsel die Deque
        ohne erneutes Zerschneiden (und ohne die stereo_tail()-Frame-
        Grenzen-Problematik erneut einzuführen) übernehmen kann."""
        self._join()
        with self._lock:
            windows = list(zip(self._mono_windows, self._stereo_windows))
        return windows, self.source

    def stop(self):
        """Verwirft die Quelle komplett (z.B. weil sie nicht mehr zu den
        nächsten PREBUFFER_COUNT Sendern gehört)."""
        self._join()
        self.source.stop()


class LocalOutput:
    """Gibt PCM-Chunks über die lokale Soundkarte aus (PortAudio/sounddevice)."""

    def __init__(self, sample_rate: int):
        import sounddevice as sd  # nur hier nötig, nicht headless-tauglich
        self.stream = sd.RawOutputStream(samplerate=sample_rate, channels=2, dtype="int16")
        self.stream.start()

    def write(self, pcm: np.ndarray):
        self.stream.write(pcm.tobytes())

    def close(self):
        self.stream.stop()
        self.stream.close()


class IcecastOutput:
    """Encodiert PCM-Chunks per ffmpeg und pusht sie dauerhaft auf einen
    Icecast-Mountpoint. Bleibt über Sender-Wechsel hinweg bestehen — nur die
    StreamSource wird gewechselt, der Icecast-Client hört nahtlos weiter.

    Baut die Verbindung selbst neu auf, wenn Icecast sie kappt (z.B. Icecast-
    Container-Neustart) — ohne das würde ffmpeg beim ersten Schreibfehler
    dauerhaft tot bleiben und der Broadcast für immer stumm, obwohl der
    Hauptloop munter weiterläuft und Sender wechselt."""

    RECONNECT_COOLDOWN = 5.0  # Sekunden zwischen Reconnect-Versuchen, kein Popen-Spam bei Dauerausfall

    def __init__(self, sample_rate: int, icecast_url: str, bitrate: str = "128k"):
        self.sample_rate = sample_rate
        self.icecast_url = icecast_url
        self.bitrate = bitrate
        self.proc = None
        self._last_reconnect_attempt = 0.0
        self.on_disconnect = None  # (neu gestartet?: bool), siehe events.py
        self.last_write = None     # monotonic der letzten angenommenen Ausgabe
        self._start_proc()

    def _start_proc(self):
        self.proc = subprocess.Popen(
            [
                "ffmpeg", "-loglevel", "error",
                "-f", "s16le", "-ar", str(self.sample_rate), "-ac", "2",
                "-i", "pipe:0",
                "-acodec", "libmp3lame", "-b:a", self.bitrate,
                "-content_type", "audio/mpeg",
                "-f", "mp3",
                self.icecast_url,
            ],
            stdin=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def write(self, pcm: np.ndarray):
        try:
            self.proc.stdin.write(pcm.tobytes())
            self.last_write = time.monotonic()
        except (BrokenPipeError, OSError):
            now = time.time()
            if now - self._last_reconnect_attempt < self.RECONNECT_COOLDOWN:
                return
            self._last_reconnect_attempt = now
            log.warning("⚠ Icecast-Verbindung unterbrochen, versuche neu zu verbinden ...")
            try:
                self.proc.kill()
                self.proc.wait(timeout=3)
            except Exception:
                pass
            try:
                self._start_proc()
                restarted = True
                log.info("📡 Icecast-Verbindung wiederhergestellt.")
            except Exception as e:
                restarted = False
                log.error("⚠ Icecast-Reconnect fehlgeschlagen: %s", e)
            if self.on_disconnect:
                self.on_disconnect(restarted)

    def close(self):
        if self.proc:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            self.proc.wait(timeout=5)




def alive_stations(active: list, dead_until: dict) -> list:
    """Filtert Sender raus, die der Watchdog gerade als tot markiert hat
    (siehe STREAM_FAILURE_LIMIT/STATION_DEAD_COOLDOWN)."""
    now = time.time()
    return [s for s in active if dead_until.get(s["id"], 0.0) <= now]


def sync_prebuffer(prebuffer: dict, wanted: list, sample_rate: int,
                    buffer_seconds: float = PREBUFFER_SECONDS, errors: dict = None) -> list:
    """Startet/stoppt Hintergrund-Puffer, damit `prebuffer` genau die Sender
    in `wanted` enthält (siehe prebuffer_targets()) — nicht mehr, nicht
    weniger.

    Gibt die IDs der Sender zurück, deren Puffer-Quelle unterwegs gestorben
    ist. Der Aufrufer entscheidet, was damit passiert: einfach hier neu
    starten wäre falsch, denn bei einer dauerhaft toten URL bekäme man einen
    frischen ffmpeg-Prozess pro Schleifendurchlauf, also im Sekundentakt
    (live beobachtet). Der Hauptloop setzt sie stattdessen für
    STATION_DEAD_COOLDOWN auf die Sperrliste — danach kriegen sie
    automatisch wieder eine Chance.

    `errors` (optional) nimmt die ffmpeg-Fehlertexte der gestorbenen auf."""
    wanted_set = {s["id"] for s in wanted}

    died = []
    for sid in list(prebuffer.keys()):
        if sid not in wanted_set:
            prebuffer.pop(sid).stop()
        elif prebuffer[sid].dead:
            pb = prebuffer.pop(sid)
            pb.stop()
            died.append(sid)
            if errors is not None:
                errors[sid] = events.error_of(pb.source)

    for station in wanted:
        sid = station["id"]
        if sid not in prebuffer and sid not in died:
            pb = PrebufferedSource(sample_rate, station["url"], buffer_seconds, name=sid)
            pb.start()
            prebuffer[sid] = pb

    return died


def prebuffer_targets(state, current_id: str, dead_until: dict, keep_id=None) -> list:
    """Die nächsten `prebuffer_count` Sender des Fahrplans, ohne gesperrte —
    in der Reihenfolge, in der do_switch() sie durchprobiert."""
    by_id = {s["id"]: s for s in state.active_stations}
    now = time.time()
    dead = {sid for sid, until in dead_until.items() if until > now}
    state.rotation.sync(current_id)
    ids = state.rotation.upcoming(current_id, state.prebuffer_count, dead)
    # Der zuletzt von Hand verlassene Sender belegt den ersten der Plätze;
    # die Zapp-Reihenfolge (do_switch) ändert das nicht.
    if keep_id in by_id and keep_id != current_id and keep_id not in dead and state.prebuffer_count > 0:
        ids = ([keep_id] + [i for i in ids if i != keep_id])[:state.prebuffer_count]
    return [by_id[sid] for sid in ids if sid in by_id]


BUFFERED_ROWS = 5  # Zeilen im Kasten "Parallel gepuffert"


def buffered_rows(targets: list, prebuffer: dict, keep_id, now: float) -> list:
    """Anzeigezeilen der gepufferten Sender, nur lesend. Geplante, noch nicht
    gestartete Puffer stehen ohne Titel da, tote gar nicht."""
    rows = []
    for station in targets:
        pb = prebuffer.get(station["id"])
        if pb is not None and pb.dead:
            continue
        song = pb.source.song if pb is not None else None
        rows.append({
            "id": station["id"],
            "name": station["name"],
            "title": song.text if song and song.is_running(now) else None,
            "weight": rotation.weight_of(station),
            "back": station["id"] == keep_id,
        })
    return rows[:BUFFERED_ROWS]


# ----------------------------------------------------------------------
# HAUPTLOGIK
# ----------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description="RadioSabbelNich: schaltet bei Moderation um.")
    parser.add_argument("--verbose", action="store_true",
                         help="Feature-Werte (zcr/flat/evar/bass), VAD-Wahrscheinlichkeiten und "
                              "Fingerprint-Infos auch auf der Konsole ausgeben (in der Logdatei "
                              "stehen sie ohnehin immer)")
    parser.add_argument("--log-file", default=logging_setup.DEFAULT_LOG_FILE,
                         help=f"Pfad der rotierenden Logdatei (leer = keine Datei, "
                              f"default: {logging_setup.DEFAULT_LOG_FILE})")
    parser.add_argument("--icecast-url", default=None,
                         help="Statt lokaler Wiedergabe auf einen Icecast-Mountpoint pushen, "
                              "z.B. icecast://source:PASSWORT@dockfish.netbird.selfhosted:8000/mix.mp3")
    parser.add_argument("--bitrate", default="192k",
                         help="MP3-Bitrate für den Icecast-Restream (default: 128k)")
    parser.add_argument("--no-fingerprint", action="store_true",
                         help="Jingle/Ad-Wiedererkennung per Audio-Fingerprinting deaktivieren")
    parser.add_argument("--fingerprint-db", default=FINGERPRINT_DB_FILE,
                         help=f"Pfad zur Fingerprint-SQLite-DB (default: {FINGERPRINT_DB_FILE})")
    parser.add_argument("--no-song-recognition", action="store_true",
                         help="Song-Erkennung (Chromaprint-Fingerprint-Cache) deaktivieren, "
                              "unabhängig vom song_recognition.enabled-Schalter in settings.json")
    parser.add_argument("--song-recognition-db", default=SONG_FINGERPRINT_DB_FILE,
                         help=f"Pfad zur Song-Fingerprint-SQLite-DB "
                              f"(default: {SONG_FINGERPRINT_DB_FILE})")
    parser.add_argument("--title-log-db", default=TITLE_LOG_DB_FILE,
                         help=f"Pfad zur Titel-Logbuch-SQLite-DB (default: {TITLE_LOG_DB_FILE})")
    parser.add_argument("--webui-port", type=int, default=0,
                         help="Port für das Web-Interface (0 = deaktiviert)")
    parser.add_argument("--icecast-admin-url", default=None,
                         help="Basis-URL des Icecast-Servers für die Hörer-Abfrage im "
                              "Web-Interface, z.B. http://icecast-radioswitch:8000")
    parser.add_argument("--icecast-admin-user", default=None)
    parser.add_argument("--icecast-admin-password", default=None)
    parser.add_argument("--icecast-mount", default=None,
                         help="Icecast-Mountpoint für die Hörer-Abfrage, z.B. /radiosabbelnich.mp3")
    parser.add_argument("--icecast-public-port", default=None,
                         help="Port, unter dem der Browser den Icecast-Stream selbst erreicht "
                              "(für den eingebetteten Player im Web-Interface), z.B. 8000")
    parser.add_argument("--icecast-public-ssl-port", default=None,
                         help="Port, unter dem der Icecast-Stream per HTTPS erreichbar ist "
                              "(nur relevant, wenn Icecast per TLS_CERT_FILE/TLS_KEY_FILE in "
                              ".env TLS anbietet), z.B. 8443. Webui nutzt das nur, wenn die "
                              "Player-Seite selbst per HTTPS aufgerufen wird -- siehe dortiger "
                              "Kommentar zu autoUrl, sonst Mismatch mit Icecasts Klartext-Port.")
    parser.add_argument("--tls-cert-file", default=None,
                         help="Pfad zum TLS-Zertifikat fürs Web-Interface (PEM). Nur wirksam, "
                              "wenn settings.json 'tls_enabled' gesetzt ist und die Datei "
                              "lesbar ist -- siehe settings_store.py/webui.start_server().")
    parser.add_argument("--tls-key-file", default=None,
                         help="Pfad zum privaten TLS-Schlüssel fürs Web-Interface (PEM).")
    parser.add_argument("--news-mp3-folder-host", default=None,
                         help="Host-Pfad von NEWS_MP3_FOLDER (.env), rein informativ -- der "
                              "Container kennt sonst nur seinen eigenen Mount-Pfad "
                              "(/app/news_mp3), nicht wovon der stammt. Nur fürs Anzeigen auf "
                              "der Config-Seite, siehe webui.py/make_handler().")
    parser.add_argument("--vosk-model-folder-host", default=None,
                         help="Host-Pfad von VOSK_MODEL_FOLDER (.env), analog zu "
                              "--news-mp3-folder-host.")
    parser.add_argument("--vosk-models-folder-host", default=None,
                         help="Host-Pfad von VOSK_MODELS_FOLDER (.env) -- der beschreibbare "
                              "Sammel-Ordner für per WebUI heruntergeladene Vosk-Modelle "
                              "(vosk_download.py), analog zu --news-mp3-folder-host. Nicht zu "
                              "verwechseln mit --vosk-model-folder-host (Singular, alter "
                              "read-only Einzelsprachen-Mount).")
    parser.add_argument("--music-library-folder-host", default=None,
                         help="Host-Pfad von MUSIC_LIBRARY_FOLDER (.env), analog zu "
                              "--news-mp3-folder-host.")
    parser.add_argument("--music-library-db", default=music_scan.MUSIC_LIBRARY_DB_FILE,
                         help=f"Pfad zur Musik-Library-SQLite-DB für den ID3-Scan "
                              f"(default: {music_scan.MUSIC_LIBRARY_DB_FILE})")
    parser.add_argument("--music-library-covers-dir", default=music_scan.MUSIC_LIBRARY_COVERS_DIR,
                         help=f"Ordner für gecachte Cover-Bilder aus dem Musik-Library-Scan "
                              f"(default: {music_scan.MUSIC_LIBRARY_COVERS_DIR})")
    args = parser.parse_args()

    log_path = logging_setup.setup(args.log_file, verbose=args.verbose)
    log.info("🎬 RadioSabbelNich startet.")
    if log_path:
        log.info("📝 Logdatei: %s (immer DEBUG, rotierend: %d × %d MB)",
                 log_path, logging_setup.BACKUP_COUNT, logging_setup.MAX_BYTES // (1024 * 1024))

    if args.icecast_url:
        output = IcecastOutput(SAMPLE_RATE, args.icecast_url, args.bitrate)
        log.info("📡 Restream läuft auf: %s (%s)", args.icecast_url.split("@")[-1], args.bitrate)
    else:
        output = LocalOutput(SAMPLE_RATE)

    fp_db = None
    if not args.no_fingerprint:
        fp_db = fingerprint.FingerprintDB(args.fingerprint_db)
        log.info("🔎 Fingerprint-DB: %s", args.fingerprint_db)

    detector = SpeechDetector(SAMPLE_RATE)
    if detector.available:
        log.info("🗣  Sprache-Erkennung: Silero VAD")
    else:
        log.info("🗣  Sprache-Erkennung: Signal-Heuristik (Fallback)")

    last_vad_label = None  # Urteil ohne STT-Verknüpfung, für die Statistik

    def classify(pcm: np.ndarray, stt_lang: str) -> str:
        nonlocal last_vad_label
        label, prob = detector.classify(pcm)
        if label is None:
            label, prob = classify_window(pcm, SAMPLE_RATE)  # Heuristik-Fallback
        last_vad_label = label
        # Rohwert VOR der STT-Verknüpfung fürs Web-Interface-
        # "Bullshitometer" -- bewusst der reine VAD/Heuristik-Wert, nicht
        # das kombinierte Ergebnis: STT sampelt viel seltener (Sekunden
        # statt ~1x/Fenster), ein kombinierter Wert würde sprunghaft
        # wirken statt sich flüssig zu bewegen.
        state.set_speech_probability(prob)
        # Einmal abrufen, für combine_label() (Switch-Logik) UND
        # live_confidence()/live_language() (STT-Balken im Web-Interface) --
        # alle drei sollen exakt denselben Befund sehen, nicht mehrere
        # zeitlich leicht versetzte last_verdict()-Aufrufe. stt_lang kommt
        # vom Aufrufer (siehe unten) -- dieselbe Sprache, mit der auch
        # gerade gesampelt wird (settings_store.resolve_stt_language() des
        # AKTUELLEN Senders).
        verdict = stt.last_verdict()
        state.set_stt_probability(stt_filter.live_confidence(verdict, state.stt_filter_cfg, stt_lang))
        state.set_stt_language(stt_filter.live_language(verdict, state.stt_filter_cfg, stt_lang))
        # Sprachen werden lazy geladen (siehe stt_filter.py), nicht nur bei
        # einem expliziten reload() -- deshalb hier bei jedem Tick mit
        # aktualisieren, günstig (max. MAX_LOADED_VOSK_LANGUAGES Einträge).
        state.set_stt_language_status(stt.language_status())
        # Kalibrierungs-Wizard (Teil 1b): No-Op, solange keine Session
        # läuft (siehe add_calibration_sample()). Nur Befunde IN der
        # gerade erzwungenen Kalibrierungssprache zählen -- verdict kann
        # trotz stt_lang == calibration_language noch einen ALTEN Befund
        # einer anderen Sprache enthalten (kurz nach dem Start), der
        # Sprachabgleich hier verhindert, dass der in die falsche
        # Kalibrierungsstufe einsortiert wird.
        if verdict is not None and verdict[3] == stt_lang:
            state.add_calibration_sample(verdict[0], verdict[1], verdict[2])
        # Einzige Kopplungsstelle mit stt_filter.py -- ohne (frischen,
        # sprachlich passenden) STT-Befund ist das ein No-Op, siehe
        # combine_label()-Docstring.
        return stt_filter.combine_label(label, verdict, state.stt_filter_cfg, stt_lang)

    state = webui.SwitcherState()
    # Ereignisprotokoll (events.py) für die Lese-API, vor allem, was etwas meldet.
    event_log = events.EventLog(args.title_log_db)
    state.events = event_log
    state.output = output
    output.on_disconnect = lambda restarted: event_log.add(
        "icecast_disconnect", time.time(), restarted=restarted)
    log_folder = os.environ.get("ICECAST_LOG_FOLDER", "")
    if os.path.isdir(log_folder) and args.icecast_mount:
        listener_watch.IcecastLog(log_folder, args.icecast_mount, event_log.listener_left).start()
        log.info("🎧 Hörer-Abbrüche: aktiv (Icecast-Protokolle in %s).", log_folder)
    else:
        log.info("🎧 Hörer-Abbrüche: inaktiv (Icecast-Protokolle nicht eingebunden).")
    active = state.active_stations
    if not active:
        log.error("Keine aktivierten Sender in stations.json — bitte über die "
                  "Config-Seite (/config) mindestens einen aktivieren.")
        sys.exit(1)

    stt = stt_filter.SttFilter(state.stt_filter_cfg)
    state.set_stt_status(*stt.status())
    state.set_stt_language_status(stt.language_status())
    # STT sammelt in diesem Ringpuffer die letzten CLIP_SECONDS Sekunden
    # Mono-PCM (unabhängig vom aktuellen VAD-Label, siehe CLAUDE.md) und
    # sampelt daraus alle sample_interval_seconds -- siehe Hauptloop unten.
    stt_ring = collections.deque(maxlen=max(1, round(stt_filter.CLIP_SECONDS / WINDOW_SECONDS)))
    last_stt_sample_at = 0.0

    song_db = None
    song_recognizer = None
    listener_gate = None
    if not args.no_song_recognition:
        song_db = song_fingerprint.SongFingerprintDB(args.song_recognition_db)
        song_recognizer = song_fingerprint.SongRecognizer(
            song_db, SAMPLE_RATE, WINDOW_SECONDS,
            state.song_recognition_cfg["snippet_seconds"],
        )
        # Song-Erkennung kostet CPU bzw. unnötige AcoustID-Anfragen, ist
        # aber wertlos, wenn niemand den Restream hört -- siehe
        # song_fingerprint.ListenerGate.
        # Dieselben ICECAST_ADMIN_*-Werte, die webui.py schon für die
        # Hörer-Anzeige nutzt (args statt icecast_cfg, weil das hier VOR
        # dem "if args.webui_port"-Block unten läuft und unabhängig davon
        # gebraucht wird). on_change: "Stop" statt "Pause" (Nutzer-Wunsch)
        # -- sobald keine Hörer mehr da sind, wird der Ringpuffer per
        # reset() geleert, statt ihn mit veraltetem Vor-Pause-Audio
        # einzufrieren (siehe ListenerGate-Docstring für die Begründung).
        listener_gate = song_fingerprint.ListenerGate(
            args.icecast_admin_url, args.icecast_admin_user,
            args.icecast_admin_password, args.icecast_mount,
            on_change=lambda has_listeners: (None if has_listeners else song_recognizer.reset()),
            on_count=event_log.listeners,
        )
        # webui.py liest get_current_song()/has_listeners() für
        # now_playing_tags im Radio-Zweig (siehe /api/status) -- gleiches
        # "Objekt an state durchreichen"-Prinzip wie news_break_tags/
        # music_tags.
        state.song_recognizer = song_recognizer
        state.song_listener_gate = listener_gate
        log.info("🎵 Song-Fingerprint-DB: %s", args.song_recognition_db)
        # Getrennt von der DB-Pfad-Zeile oben, weil "DB initialisiert"
        # NICHTS über song_recognition.enabled aussagt (Gate sitzt im
        # Hauptloop, siehe dortiger Kommentar) -- ohne diese Zeile ist von
        # außen nicht unterscheidbar, ob das Feature nur mangels echter
        # Songs still ist oder weil enabled=false in settings.json steht
        # (siehe SESSION.md-Eintrag zu diesem Debugging-Fall).
        log.info("🎵 Song-Erkennung: %s",
                 "aktiv" if state.song_recognition_cfg["enabled"]
                 else "inaktiv (settings.json: song_recognition.enabled=false)")
        # Eigene Zeile für den Cloud-Fallback (Phase 2, siehe
        # song_fingerprint.py) -- "Song-Erkennung: aktiv" oben sagt nichts
        # darüber aus, ob Cache-Misses zusätzlich per AcoustID identifiziert
        # werden, das hängt an ZWEI unabhängigen Voraussetzungen
        # (acoustid_lookup_enabled UND ACOUSTID_API_KEY, siehe
        # on_unknown_fingerprint()).
        acoustid_active = (state.song_recognition_cfg["acoustid_lookup_enabled"]
                           and song_fingerprint.ACOUSTID_API_KEY is not None)
        log.info("🎵 AcoustID-Cloud-Fallback: %s",
                 "aktiv" if acoustid_active
                 else "inaktiv (settings.json: song_recognition.acoustid_lookup_enabled=false)"
                 if not state.song_recognition_cfg["acoustid_lookup_enabled"]
                 else "inaktiv (kein ACOUSTID_API_KEY gesetzt, siehe .env)")
        # Eigene Zeile für den Deutsch-Skip-Schalter (siehe README.md/
        # ARCHITECTURE.md, "Deutschsprachige Musik ausblenden") --
        # UNABHÄNGIG von "enabled"/"acoustid_lookup_enabled" oben, siehe
        # dortige Kommentare: wer nur Wiedererkennung/Anzeige nutzt, soll
        # nicht erst im Log nach dem Grund suchen müssen, warum plötzlich
        # Sender übersprungen werden (oder eben nicht).
        log.info("🇩🇪 Deutsch-Skip: %s",
                 "aktiv" if state.song_recognition_cfg.get("skip_german_enabled")
                 else "inaktiv (settings.json: song_recognition.skip_german_enabled=false)")
        # Eigene Zeile für die automatische Gesangs-Spracherkennung -- gleiche
        # Begründung wie bei der Deutsch-Skip-Zeile direkt darüber.
        log.info("🇩🇪 Automatische Gesangs-Spracherkennung: %s",
                 "aktiv (Whisper '%s', Schwelle %.2f)" % (
                     state.song_recognition_cfg.get("auto_language_whisper_model_size", "small"),
                     state.song_recognition_cfg.get("auto_language_min_confidence", 0.8))
                 if state.song_recognition_cfg.get("auto_language_detect_enabled")
                 else "inaktiv (settings.json: song_recognition.auto_language_detect_enabled=false)")

    httpd = None
    if args.webui_port:
        icecast_cfg = {
            "admin_url": args.icecast_admin_url,
            "user": args.icecast_admin_user,
            "password": args.icecast_admin_password,
            "mount": args.icecast_mount,
            "public_port": args.icecast_public_port,
            "public_ssl_port": args.icecast_public_ssl_port,
        }
        # tls_enabled ist der explizite Nutzer-Schalter (settings.json,
        # per /config setzbar); die Zertifikatspfade selbst kommen aus
        # .env/docker-compose.yml (TLS_CERT_FILE/TLS_KEY_FILE) -- ohne
        # gesetzten Schalter bleiben sie ungenutzt, auch wenn die Dateien
        # gemountet sind. start_server() fällt bei fehlenden/ungültigen
        # Dateien selbst auf HTTP zurück statt abzustürzen.
        tls_cert = args.tls_cert_file if state.tls_enabled else None
        tls_key = args.tls_key_file if state.tls_enabled else None
        host_paths = {
            "news_mp3_folder": args.news_mp3_folder_host,
            "vosk_model_folder": args.vosk_model_folder_host,
            "vosk_models_folder": args.vosk_models_folder_host,
            "music_library_folder": args.music_library_folder_host,
        }
        httpd = webui.start_server(args.webui_port, state, icecast_cfg, args.fingerprint_db,
                                    tls_cert_file=tls_cert, tls_key_file=tls_key,
                                    host_paths=host_paths, log_file_path=log_path,
                                    music_library_db_path=args.music_library_db,
                                    music_library_covers_dir=args.music_library_covers_dir)

    # Testaufnahmen für die KI-Prüfung der Samples (sample_recorder.py): hört
    # nur mit, ohne SAMPLE_RECORDINGS_MAX_MB in .env ganz aus.
    recorder = None
    if fp_db and sample_recorder.limit_mb():
        recorder = sample_recorder.SampleRecorder(
            sample_recorder.FOLDER, sample_recorder.limit_mb(), SAMPLE_RATE)
        log.info("🎙  Testaufnahmen zu Samples: aktiv (höchstens %.0f MB).", sample_recorder.limit_mb())

    # Ton zu jedem Druck auf ZAPPEN (zap_recorder.py), ohne
    # ZAPP_RECORDINGS_MAX_MB in .env aus.
    zap_rec = None
    if zap_recorder.limit_mb():
        zap_rec = zap_recorder.ZapRecorder(zap_recorder.FOLDER, zap_recorder.limit_mb(), SAMPLE_RATE)
        log.info("🎙  ZAPPEN-Aufnahmen: aktiv (höchstens %.0f MB).", zap_recorder.limit_mb())

    # Bestätigte Trailer wiedererkennen (trailer.py). Nur Probebetrieb: Treffer
    # werden notiert, umgeschaltet wird nicht.
    trailer_watch = state.trailer_watch = trailer.TrailerWatch(SAMPLE_RATE)

    # MP3-Ordner der Nachrichten-Pause, liest im Hintergrund ein.
    pause_music = news_folders.NewsFolders(state.news_break_cfg).start()
    state.news_folders = pause_music

    # Ordner des Players, ebenso. Läuft auch im Radio-Modus mit, damit der
    # Dialog auf der Config-Seite Titelzahlen hat.
    player_music = music_folders.MusicFolders(state.music_library_paths).start()
    state.music_folders = player_music
    music_scan.migrate_paths(args.music_library_db, state.music_library_paths)

    source = StreamSource(SAMPLE_RATE)
    current = active[0]  # aktuell gespielter Sender (dict: id/name/url/category/enabled)
    source.start(current["url"])
    state.set_current(current["id"])
    log.info("▶ Spiele: %s", current["name"])
    event_log.start(current, webui.version_number(), time.time())

    # Sender, die der Watchdog gerade als tot markiert hat: id -> Zeitpunkt,
    # ab dem sie wieder mitspielen dürfen (siehe alive_stations()).
    dead_until = {}

    # Nächste Sender in Rotationsreihenfolge laufen im Hintergrund bereits
    # mit (siehe PrebufferedSource/sync_prebuffer weiter oben) -> Wechsel
    # dorthin fühlen sich praktisch nahtlos an, statt neu verbinden zu
    # müssen. Sekunden/Anzahl sind über die Config-Seite einstellbar
    # (settings.json via settings_store.py) und live in state gecacht.
    prebuffer = {}
    sync_prebuffer(prebuffer, prebuffer_targets(state, current["id"], {}), SAMPLE_RATE,
                   state.prebuffer_seconds)
    log.info("⏱  Puffere die nächsten %d Sender %.0fs im Voraus.",
             len(prebuffer), state.prebuffer_seconds)

    def write_audio(pcm: np.ndarray):
        """Einziger Weg, Audio an den Output zu geben."""
        if pcm.size:
            output.write(pcm)

    # Playout-Verzögerung für den AKTUELL laufenden Sender (Timeshift, damit
    # Erkennung vor der Hörer-Ausgabe passieren kann, nicht danach -- siehe
    # SESSION.md-Eintrag zur Einführung dieses Mechanismus). `playout` ist
    # eine Deque von (mono, stereo)-Fenstern, `playout_primed` sagt, ob sie
    # gerade auf Zieltiefe gehalten wird (True) oder im Passthrough-Modus
    # läuft (False, kein Delay -- siehe push_and_drain()).
    playout = collections.deque()
    playout_primed = False
    playout_depth = 0  # gehaltene Fenster, solange primed (<= Zieltiefe)

    def playout_target_windows() -> int:
        return max(1, round(state.prebuffer_seconds / WINDOW_SECONDS))

    def push_and_drain(mono: np.ndarray, stereo: np.ndarray):
        """Einziger Weg, ein frisch gelesenes Analysefenster des aktuellen
        Senders Richtung Hörer zu bringen.

        Unprimed (Passthrough, z.B. nach einem frischen/nicht vorgepufferten
        Wechsel, siehe switch_to_station()/do_switch()): sofort schreiben,
        exakt wie vor Einführung des Delays -- kein Vorlauf, aber auch keine
        Lücke oder doppeltes Audio, siehe CLAUDE.md-Abschnitt zum Playout-
        Delay ("bewusst NICHT gemacht": kein lückenloser Übergang von 0 auf
        volle Verzögerung, das ist ohne Zeitdehnung nicht möglich).

        Primed: `mono`/`stereo` werden nur ans Ende der Deque gehängt (die
        Klassifikation im Hauptloop passiert auf genau diesem frisch
        gepushten Fenster, also VOR der Ausgabe). Erst wenn die Deque über
        die Zieltiefe hinauswächst, wird das jeweils älteste Fenster
        abgezogen und ausgegeben -- ein Push, höchstens ein Pop pro
        Durchlauf, damit die Ausgabe im selben Realzeit-Takt bleibt wie
        heute (kein Schub wie vor dem 2026-08-03-Fix)."""
        nonlocal playout
        if not playout_primed:
            write_audio(stereo)
            return
        playout.append((mono, stereo))
        if len(playout) > playout_depth:
            _, old_stereo = playout.popleft()
            write_audio(old_stereo)

    def adopt_windows(windows: list):
        """Übernimmt die Fenster-Liste eines PrebufferedSource.promote()
        komplett als neue Playout-Deque und aktiviert den Delay (primed).
        Der Kandidat hat höchstens `state.prebuffer_seconds` gesammelt, oft
        aber weniger (gerade erst gestartet, z.B. nach schnellem Umschalten).
        Die Tiefe richtet sich deshalb nach dem, was da ist: würde bis zur
        Zieltiefe aufgefüllt, bliebe die Ausgabe so lange stumm -- bei einem
        einzigen Fenster fast die volle Verzögerung. Preis: bis zum nächsten
        Wechsel weniger Vorlauf für die Erkennung."""
        nonlocal playout, playout_primed, playout_depth
        if zap_rec:
            zap_rec.adopt([mono for mono, _ in windows], time.time())
        playout = collections.deque(windows)
        # Das älteste Fenster sofort ausgeben: erst beim nächsten Push käme es
        # ein ganzes Lesefenster (plus Puffer-Aufräumen) später, obwohl es
        # schon daliegt. Die Deque bleibt dafür ein Fenster kürzer, deshalb
        # entsteht kein Vorsprung vor der Echtzeit.
        _, stereo = playout.popleft()
        write_audio(stereo)
        playout_depth = min(len(playout), playout_target_windows())
        playout_primed = True

    def reset_playout():
        """Verwirft die Playout-Deque und schaltet auf Passthrough (kein
        Delay) -- für frische Wechsel ohne vorgewärmten Puffer, siehe
        push_and_drain()."""
        nonlocal playout, playout_primed
        playout = collections.deque()
        playout_primed = False

    def quick_forward(seconds: float = 0.3):
        """Nach einem direkten Sender-Wechsel OHNE vorgewärmten Puffer
        (manuell oder erzwungen durch einen Config-Reload) sofort einen
        kurzen Schnipsel lesen und direkt an den Output weiterreichen,
        statt bis zum nächsten vollen WINDOW_SECONDS-Analysefenster zu
        warten. Ohne das vergehen nach einem Wechsel spürbar mehrere
        Sekunden, bis überhaupt neue Audio bei Icecast/Hörern ankommt —
        nicht weil die Verbindung zur neuen Quelle lange dauert (die steht
        meist in <1s), sondern weil read_window() sonst erst ein volles
        1-Sekunden-Fenster sammelt, bevor etwas geschrieben wird.

        Geht bewusst direkt über write_audio(), nicht über
        push_and_drain(): reset_playout() hat den Passthrough-Modus schon
        aktiviert, dieser Schnipsel wäre ohnehin sofort wieder raus."""
        _, stereo = source.read_window(seconds)
        write_audio(stereo)

    kept = None  # (verlassener Sender, laufender Sender) nach manuellem Wechsel

    def publish_buffered(targets: list):
        now = time.time()
        state.set_buffered(buffered_rows(targets, prebuffer, kept and kept[0], now),
                           {sid for sid, until in dead_until.items() if until > now})

    def switch_to_station(station: dict, keep: dict | None = None) -> str:
        """Wechselt auf `station` — nutzt einen laufenden Hintergrund-
        Puffer falls vorhanden (sofortiger, nahtloser Übergang MIT vollem
        Playout-Delay: die Fenster-Liste des Kandidaten wird komplett als
        neue Playout-Deque übernommen, siehe adopt_windows()), sonst
        frischer Connect + quick_forward() im Passthrough-Modus (siehe
        reset_playout()/push_and_drain() -- kein Delay für diesen Fall,
        bewusste Grenze, siehe CLAUDE.md). Aktualisiert `source`, gibt aber
        KEIN state.set_current()/Logmeldung aus — das bleibt Sache der
        Aufrufer, die je nach Situation unterschiedliche Meldungen
        ausgeben. Gibt zurück, ob der Puffer genutzt werden konnte.

        Eine Puffer-Quelle, die unterwegs gestorben ist (`pb.dead`), wird
        NICHT übernommen — sonst schaltet man sehenden Auges auf eine
        Quelle, die schon nichts mehr liefert, und der Watchdog im
        Hauptloop müsste den Sender gleich wieder abräumen. Stattdessen
        ganz normal frisch verbinden: vielleicht war es nur ein Hänger."""
        nonlocal source, stream_failures, silence_streak
        stream_failures = 0
        silence_streak = 0
        # Neuer Sender = neuer Audiostrom -- SpeechDetector.reset() verhindert,
        # dass VAD-Zustand/Resample-Rest des vorigen Senders die erste
        # Klassifikation des neuen verfälscht (siehe deren Docstring).
        detector.reset()
        if song_recognizer:
            song_recognizer.reset()  # gleicher Grund, siehe song_fingerprint.SongRecognizer.reset()
        if keep is not None:
            # Alte Quelle nicht beenden, sondern als Puffer weiterlesen.
            old = PrebufferedSource(SAMPLE_RATE, keep["url"], state.prebuffer_seconds, name=keep["id"])
            old.take_over(source, list(playout))
            prebuffer[keep["id"]] = old
            source = StreamSource(SAMPLE_RATE)
        pb = prebuffer.pop(station["id"], None)
        if pb is not None:
            windows, adopted_source = pb.promote()
            if pb.dead:
                adopted_source.stop()
                log.warning("⚠ Puffer von '%s' war tot — verbinde stattdessen frisch.",
                            station["name"])
            else:
                source.stop()
                source = adopted_source
                if windows:
                    adopt_windows(windows)
                    return "prebuffered"
                # Kandidat existierte, hat aber noch kein einziges Fenster
                # gesammelt (Puffer gerade erst gestartet) -- Passthrough
                # statt primed-mit-leerer-Deque: sonst entstünde eine
                # künstliche Lücke, bis sich die Deque erst wieder auf
                # Zieltiefe gefüllt hat. Kein quick_forward() nötig, die
                # Verbindung steht schon -- der nächste reguläre
                # read_window() im Hauptloop liefert von selbst.
                reset_playout()
                return "prebuffered-empty"
        reset_playout()
        source.start(station["url"])
        quick_forward()
        return "fresh"

    # Interpreten-Schutzliste ("hier wird nicht gezappt", protection.py).
    # Der Titel kommt mit der Quelle (source.song); liest ffmpeg direkt, fragt
    # der Watcher im Hintergrund ab -- hier wird nur gelesen.
    icy_watcher = protection.IcyWatcher()
    protect_logged = set()  # eine Logzeile pro verhindertem Zap, nicht pro Fenster

    def log_protection_state():
        cfg = state.artist_protection_cfg
        if cfg["enabled"] and cfg["artists"]:
            log.info("🛡 Schutzliste: aktiv (%s; ohne bekannte Songdauer höchstens %d min)",
                     ", ".join(cfg["artists"]), cfg["max_minutes"])
        else:
            log.info("🛡 Schutzliste: inaktiv%s", "" if not cfg["enabled"] else " (Liste leer)")

    def christmas_song():
        """(erkannter Song, (Interpret, Titel) aus dem Stream) für jetzt."""
        recognized = None
        if song_recognizer and (not listener_gate or listener_gate.has_listeners()):
            recognized = song_recognizer.get_current_song()
        song = source.song if source.reads_titles else icy_watcher.song(current["id"])
        stream = ((song.artist, song.title) if song and song.artist and song.title
                  and song.is_running(time.time()) else None)
        return recognized, stream

    def log_christmas(action, recognized, stream):
        """Fürs Statistikblatt. Ein laufendes Lied zählt je Sender einmal."""
        artist, title = stream or ((recognized or {}).get("artist"),
                                   (recognized or {}).get("title"))
        key, now_ts = (current["id"], artist, title), time.time()
        if action == "heard" and now_ts - christmas_seen.get(key, -600.0) < 600:
            return
        christmas_seen[key] = now_ts
        station_stats.christmas(current, artist, title, action, has_listener(), now_ts)

    def protected_artist():
        """(Eintrag, Song), falls jetzt nicht automatisch gezappt werden darf.
        Während der Nachrichten-Pause nie -- die ist kein Zappen."""
        if news_break_active:
            return None
        song = source.song if source.reads_titles else icy_watcher.song(current["id"])
        name = protection.check(song, state.artist_protection_cfg, time.time())
        return (name, song) if name else None

    def log_prevented(reason: str, hit):
        key = (reason, current["id"], hit[1].text)
        if key not in protect_logged:
            protect_logged.add(key)
            log.info("🛡 Nicht gezappt (%s): geschützter Interpret '%s' auf '%s' (%s).",
                     reason, hit[0], current["name"], hit[1].text)

    log_protection_state()

    # Titel-Logbuch: nur der gehörte Sender (siehe logbook.py).
    title_log = logbook.TitleLog(args.title_log_db, args.song_recognition_db)
    state.title_log = title_log

    def log_title_log_state():
        cfg = state.title_log_cfg
        log.info("📒 Titel-Logbuch: %s", f"aktiv (Aufbewahrung {cfg['retention_days']} Tage)"
                 if cfg["enabled"] else "inaktiv")

    def feed_title_log():
        now = time.time()
        cfg = state.title_log_cfg
        # Bei ausgeschaltetem Logbuch wird auch nichts gelöscht: fehlt der
        # Block in settings.json, gelten die Defaults, und die dürfen keine
        # gesammelten Einträge kosten.
        if cfg["enabled"]:
            title_log.prune_if_due(cfg["retention_days"], now)
        if news_break_active:
            title_log.pause(now)
            return
        # Ohne Hörer (laut Icecast; im Zweifel "ja") wird nichts notiert.
        if (not cfg["enabled"]
                or (listener_gate and not listener_gate.has_listeners())):
            title_log.reset()
            return
        song = source.song if source.reads_titles else icy_watcher.song(current["id"])
        title_log.observe(current, song, "Stream" if source.reads_titles else "Kurzabfrage", now)

    log_title_log_state()

    # Zahlen für die Statistik-Seite (stats.py). Erfasst wird immer, der
    # Schalter statistics.enabled blendet nur die Anzeige ein.
    station_stats = stats.StationStats(args.title_log_db)

    def record_gap(*gap):
        station_stats.gap(*gap)
        event_log.gap(*gap)

    gap_detector = gaps.GapDetector(record_gap)

    def night_origin_stations():
        """Standortprüfung: im Fenster des Nacht-Scans alle Sender."""
        cfg = settings_store.load()["night_scan"]
        if not (cfg.get("enabled")
                and webui.NightScanScheduler._in_window(cfg.get("enabled_hours"))):
            return []
        return stations_store.load_all()

    # "Weihnachtslieder überspringen" (christmas.py). Die Markierungen liegen
    # neben den Song-Fingerprints und brauchen die Erkennung nicht.
    christmas_marks = christmas_online = None
    christmas_brake = christmas.Brake()
    christmas_seen = {}  # (station_id, Interpret, Titel) -> zuletzt gezählt
    try:
        christmas_marks = christmas.Marks(args.song_recognition_db)
        christmas_online = christmas.OnlineCheck(christmas_marks)
        state.christmas_marks = christmas_marks
    except Exception:  # Zusatzfunktion: darf den Start nie verhindern
        log.warning("🎄 Weihnachts-Markierungen nicht verfügbar.", exc_info=True)

    # Sender-Infos für die Senderliste (station_info.py): eigener Thread,
    # Netzabrufe nur bei eingeschaltetem Schalter.
    try:
        infos = station_info.StationInfo(
            args.title_log_db, "RadioSabbelNich/" + webui.version_number(),
            lambda: state.station_info_cfg, lambda: state.active_stations,
            get_night_stations=night_origin_stations)
        infos.start()
        state.station_info = infos
    except Exception:  # Zusatzfunktion: darf den Start nie verhindern
        log.warning("🏷 Sender-Infos nicht verfügbar.", exc_info=True)

    def log_station_info_state():
        log.info("🏷 Sender-Infos: %s", "aktiv (radio-browser.info)"
                 if state.station_info_cfg["enabled"] else "inaktiv")

    log_station_info_state()

    def log_statistics_state():
        log.info("📊 Statistik-Seite: %s (Erfassung läuft immer)",
                 "aktiv" if state.statistics_cfg["enabled"] else "inaktiv")

    def stats_counting() -> bool:
        """Darf gerade gezählt werden? Nicht in der Nachrichtenpause und nicht
        im Sprache-Gate davor (dort laufen die Nachrichten und es wird mit
        Absicht nicht gezappt), nicht bei abgeschaltetem Sabbelfilter (kein
        Zappen, der Sender sähe zu gut aus), nicht bei Kalibrierung."""
        return (not news_break_active and not speech_gate_active
                and state.filter_enabled and state.calibration_language is None)

    def has_listener() -> bool:
        return listener_gate is None or listener_gate.has_listeners()

    log_statistics_state()
    speech_gate_active = False  # wird unten pro Durchlauf neu bestimmt

    speech_streak = 0
    last_switch_time = 0.0
    speech_buffer = []       # sammelt PCM-Chunks des aktuellen Sprache-Laufs
    fp_checked_this_run = False
    stream_failures = 0      # leere Reads in Folge vom aktuellen Sender (Watchdog)
    silence_streak = 0       # Analysefenster in Folge unter SILENCE_DBFS_THRESHOLD (Totluft-Watchdog)

    # Nachrichten-Pause (siehe news_break.py): `current` bleibt während der
    # Pause bewusst UNVERÄNDERT der pausierte Sender -> Watchdog/do_switch/
    # sync_prebuffer laufen (falls sie überhaupt aufgerufen werden) mit
    # korrekten Daten weiter, nur `source` zeigt vorübergehend auf die MP3.
    news_break_active = False
    news_break_resume_id = None   # id des Senders, zu dem danach zurückgeschaltet wird
    news_break_file = None        # laufende MP3, relativ zum MP3-Basisordner
    news_break_served_slot = None  # welcher Slot (siehe news_break.active_slot) schon dran war

    # Werbeblock-Vorbuffering (siehe ad_skip_prebuffer.py, SESSION.md
    # 2026-08-21 Phase 2): ad_skip_bg ist nur gesetzt, während innerhalb
    # einer laufenden Nachrichten-Pause bereits ein Hintergrund-Reader auf
    # news_break_resume_id läuft. Dauer/Startzeit der AKTUELLEN Pause-MP3
    # (gesetzt in start_news_break_mp3()) sind die Grundlage für den
    # Restzeit-Trigger unten -- mutagen liefert die Dauer, echtes
    # Abspielen misst radiosabbelnich.py sonst nirgends.
    ad_skip_bg = None
    news_break_mp3_duration = None
    news_break_mp3_started_at = None

    def stop_ad_skip_bg():
        """Verwirft einen laufenden Hintergrund-Reader, falls einer läuft --
        eigene Funktion, weil das an mehreren Ausstiegspunkten der
        Nachrichtenpause gebraucht wird (manueller Interrupt, Moduswechsel,
        Programmende). Das reguläre Pause-Ende läuft NICHT hierüber --
        resume_from_news_break() muss dort selbst zwischen Übernehmen und
        Verwerfen entscheiden, siehe dort."""
        nonlocal ad_skip_bg
        if ad_skip_bg is not None:
            ad_skip_bg.stop()
            ad_skip_bg = None

    def note_news_break_interrupted():
        """Eine explizite Nutzer-Aktion (manueller Switch, 'ZAPPEN!')
        während einer laufenden Nachrichten-Pause beendet die Pause sofort
        — eigene Entscheidung schlägt Automatik, wie überall sonst auch in
        diesem Programm. Markiert den Slot als bedient, damit die Pause
        nicht im selben Zeitfenster gleich wieder anspringt und den
        gerade erst gewählten Sender sofort wieder verdrängt."""
        nonlocal news_break_active, news_break_served_slot
        if news_break_active:
            state.set_news_break(False)
            news_break_active = False
            news_break_served_slot = news_break.active_slot(state.news_break_cfg)
            stop_ad_skip_bg()

    def resume_from_news_break(reason: str):
        """Beendet die Nachrichten-Pause und schaltet zurück zum Sender,
        der vorher lief — oder, falls der inzwischen deaktiviert/gelöscht
        wurde, zum ersten aktivierten Sender (wie beim Reload-erzwungenen
        Wechsel). Aufgerufen sowohl bei abgelaufenem Zeitfenster als auch
        bei einer MP3, die kürzer ist als das Fenster.

        Werbeblock-Vorbuffering (siehe ad_skip_prebuffer.py): war ein
        Hintergrund-Reader für GENAU das tatsächliche Resume-Ziel aktiv
        und dort schon `is_ready()` (Musik erkannt), wird dessen
        weiterlaufende StreamSource direkt übernommen -- kein
        adopt_windows(), die im Hintergrund klassifizierten Fenster wurden
        absichtlich verworfen (siehe dortiger Moduldocstring), Passthrough
        ist hier also inhaltlich richtig, nicht nur technisch nötig. In
        jedem anderen Fall (kein Hintergrund-Reader, falscher Sender weil
        sich das Resume-Ziel während der Pause geändert hat, Quelle
        gestorben, oder Werbeblock lief länger als die Restzeit) läuft der
        heutige Pfad über switch_to_station() unverändert weiter."""
        nonlocal current, news_break_active, last_switch_time, source
        nonlocal stream_failures, silence_streak, ad_skip_bg
        nonlocal speech_streak, speech_buffer, fp_checked_this_run
        state.set_news_break(False)
        news_break_active = False
        bg = ad_skip_bg
        ad_skip_bg = None
        active_now = state.active_stations
        resume = next((s for s in active_now if s["id"] == news_break_resume_id), None)
        if resume is None and active_now:
            resume = active_now[0]
            log.warning("📰 Nachrichten-Pause-Ende: ursprünglicher Sender nicht mehr "
                        "aktiv, schalte auf: %s", resume["name"])
        if resume is None:
            log.error("📰 Nachrichten-Pause-Ende: keine aktivierten Sender mehr "
                      "konfiguriert — Wiedergabe pausiert, bis wieder einer aktiv ist.")
            if bg is not None:
                bg.stop()
            return
        paused, current = current, resume
        event_log.switch(paused, current, "station_disabled", None, False, has_listener(), time.time())

        # bg.dead erst NACH promote()/_join() verlässlich -- ein Hintergrund-
        # Thread, der gerade in read_window() hängt, wird erst BEIM Join als
        # tot markiert (siehe PrebufferedSource._join()/promote() für
        # dasselbe Muster). Ein "if bg.dead" VOR promote() wäre deshalb ein
        # Race: der Thread könnte exakt zwischen Check und Aufruf hängen
        # bleiben.
        adskip_candidate = bg is not None and bg.url == current["url"] and bg.is_ready()
        if adskip_candidate:
            promoted_source = bg.promote()
            if bg.dead:
                promoted_source.stop()
                log.debug("📰 Vorbuffering-Hintergrundquelle war beim Übernehmen tot "
                          "— verworfen.")
                used_buffer = switch_to_station(current)
            else:
                source.stop()
                source = promoted_source
                detector.reset()  # neue Quelle im Hauptloop -- siehe SpeechDetector.reset()
                if song_recognizer:
                    song_recognizer.reset()
                reset_playout()
                stream_failures = 0
                silence_streak = 0
                used_buffer = "adskip"
        else:
            if bg is not None:
                if bg.url != current["url"]:
                    log.debug("📰 Vorbuffering zeigte auf einen anderen Sender als das "
                              "tatsächliche Resume-Ziel — verworfen.")
                else:
                    log.debug("📰 Vorbuffering war noch nicht bereit (Werbeblock lief "
                              "vermutlich länger als die Restzeit) — normaler Wechsel.")
                bg.stop()
            used_buffer = switch_to_station(current)

        state.set_current(current["id"])
        log.info("📰 %s — zurück zu: %s%s", reason, current["name"],
                 " (Werbeblock im Hintergrund übersprungen)" if used_buffer == "adskip"
                 else " (aus Puffer)" if used_buffer.startswith("prebuffered") else "")
        last_switch_time = time.time()
        speech_streak = 0
        speech_buffer = []
        fp_checked_this_run = False

    def start_news_break_mp3(cfg: dict) -> bool:
        """Startet die nächste MP3 der laufenden Nachrichten-Pause — sowohl
        beim Erstbetreten des Fensters als auch wenn die vorige MP3 zu Ende
        ist, das Fenster (window_minutes) selbst aber noch läuft. Ohne das
        endete die Pause ursprünglich nach genau einer Datei, auch wenn vom
        Zeitfenster noch viel übrig war (siehe SESSION.md). Gibt False
        zurück, wenn keine MP3 bereitliegt (Ordner fehlen, sind leer oder
        antworten nicht) — der Aufrufer entscheidet dann, was stattdessen
        passiert. Hier auf nichts warten: der Stream hängt daran."""
        nonlocal news_break_mp3_duration, news_break_mp3_started_at, news_break_file
        track = pause_music.take()
        if track is None:
            log.warning("⚠ Nachrichten-Pause: keine MP3 bereit.")
            return False
        path, news_break_file = track.path, track.name
        # Playout-Deque leeren/unprimed: eine evtl. noch gefüllte Deque vom
        # PAUSIERTEN Sender darf nicht mit MP3-Fenstern vermischt werden
        # (siehe push_and_drain()). Während der Pause wird ohnehin nicht
        # klassifiziert (s.u.), ein Delay hätte hier keinen Nutzen --
        # Passthrough ist also auch inhaltlich richtig, nicht nur technisch
        # nötig.
        reset_playout()
        # realtime=True ist hier PFLICHT, nicht optional -- siehe
        # StreamSource.start()-Docstring. StreamSource.start() räumt die
        # alte Verbindung (den pausierten Sender bzw. die vorige MP3)
        # selbst auf.
        source.start(path, realtime=True)
        tags, file_name = track.tags, track.name
        state.set_news_break(True, file_name, tags=tags, duration=track.duration)
        if cfg.get("tag_missing"):
            mp3_tagger.start(path, tags, lambda: state.news_break_active
                             and state.news_break_file == file_name)
        # Grundlage für den Werbeblock-Vorbuffering-Trigger unten im Loop
        # (Restzeit = Dauer minus verstrichene Zeit). None, falls mutagen
        # die Datei nicht lesen kann -- der Trigger prüft das und bleibt in
        # dem Fall einfach inaktiv (kein Fehler, siehe audio_tags.py).
        news_break_mp3_duration = track.duration
        news_break_mp3_started_at = time.time()
        quick_forward()
        return True

    # Radio/Musiksammlung-Modus (siehe CLAUDE.md, "Modus als Fork ganz oben
    # im Hauptloop"): KEINE Erweiterung der News-Break-Mechanik oben -- die
    # pausiert nur einen einzelnen Sender für eine MP3 und kehrt danach
    # automatisch zurück. Der Musik-Modus ist stattdessen ein persistenter
    # Top-Level-Zustand, in dem sync_prebuffer()/classify()/News-Break-
    # Slot-Prüfung/Watchdog unten schlicht nicht laufen -- deutlich
    # einfacher, als sie durchzuflechten, und die Nutzervorgabe war
    # "STT/VAD im Musik-Modus komplett deaktiviert", nicht nur pausiert.
    current_mode = state.mode
    # Liste von {"filepath": <relativ zu music_folders.ROOT>, "label": <"Artist –
    # Titel" oder None>} -- Ordner-Modus (Grundgerüst) füllt "label" nie,
    # Query-Ergebnisse (Phase 2, siehe music_query.py) immer. Einheitliche
    # Form, damit start_music_track() unten beide Fälle identisch behandelt.
    music_tracks = []
    music_index = -1          # -1 = idle, nichts läuft
    music_wait_until = 0.0    # Play gedrückt, aber die Ordner werden noch eingelesen

    # needs_music_autostart: current_mode kann direkt beim Start schon
    # "music" sein (aus settings.json persistiert, siehe settings_store.py)
    # -- der eigentliche Autostart-Aufruf (start_folder_playback() unten)
    # braucht aber erst dessen def, deshalb hier nur gemerkt, nicht
    # sofort ausgeführt (siehe Aufruf direkt nach den drei def-Blöcken
    # unten).
    needs_music_autostart = current_mode == "music"
    if needs_music_autostart:
        # Der Hauptloop ist oben (source.start()/sync_prebuffer()) aber
        # IMMER erst als Radio hochgefahren, unabhängig vom Modus. Das
        # hier macht das einmalig rückgängig, statt die Transition-Logik
        # im Loop unten zu duplizieren oder den Radio-Start oben bedingt
        # zu machen (der bleibt bewusst unverändert/unbedingt, siehe
        # CLAUDE.md "Ein Prozess, zwei Akteure" -- ein einzelner Startpfad
        # ist weniger fehleranfällig als zwei).
        source.stop()
        for pb in prebuffer.values():
            pb.stop()
        prebuffer.clear()
        log.info("🎵 Start im Musiksammlung-Modus (persistiert) — Radio-Verbindung wieder getrennt.")

    def start_music_track(idx: int):
        nonlocal music_index
        track = music_tracks[idx]
        path = os.path.join(music_folders.ROOT, track["filepath"])
        source.start(path, realtime=True)  # realtime=True PFLICHT, siehe oben
        music_index = idx
        file_name = os.path.basename(track["filepath"])
        state.set_music_status(True, file_name, idx, len(music_tracks), label=track.get("label"),
                                tags=audio_tags.read_display_tags(path),
                                duration=audio_tags.read_duration_seconds(path))
        log.info("🎵 Spiele: %s (%d/%d)", track.get("label") or file_name, idx + 1, len(music_tracks))

    def start_folder_playback() -> bool:
        """Löst den konfigurierten Musiksammlung-Ordner auf, listet dessen
        Tracks und startet den ersten -- gemeinsamer Baustein für den
        manuellen Play-Klick UND das automatische (Fort-)Starten der
        Wiedergabe beim (Wieder-)Eintritt in den Player-Modus (Prozess-
        start mit persistiertem current_mode="music" bzw. manueller
        Wechsel Radio→Musik, siehe die beiden Aufrufstellen unten/im
        Moduswechsel-Zweig). Kein Persistieren von Track/Position -- jeder
        (Wieder-)Eintritt beginnt alphabetisch beim ersten Track, die
        Playlist läuft danach wie gewohnt zyklisch weiter (Nutzervorgabe:
        "ersten Track bzw. weiterlaufend", nicht die exakte letzte
        Position). Gibt False zurück (mit Log-Warnung, kein Fehler), falls
        der Ordner leer/nicht konfiguriert/nicht lesbar ist -- gleiches
        Toleranz-Muster wie bei der Nachrichten-Pause. Werden die Ordner
        gerade zum ersten Mal eingelesen, versucht es der Musik-Tick weiter."""
        nonlocal music_tracks, music_wait_until
        now = time.monotonic()
        if not music_wait_until:
            player_music.refresh()  # neue Dateien, gilt ab dem nächsten Start
        tracks, pending = player_music.tracks()
        # Höchstens so lange auf alle Ordner warten, danach reicht, was da ist.
        if pending and (not tracks or not music_wait_until or now < music_wait_until):
            music_wait_until = music_wait_until or now + MUSIC_SCAN_WAIT_SECONDS
            return False
        music_wait_until = 0.0
        if not tracks:
            log.warning("🎵 Musiksammlung: keine Wiedergabe gestartet (kein Ordner mit Titeln).")
            return False
        music_tracks = [{"filepath": f, "label": None} for f in tracks]
        start_music_track(0)
        return True

    if needs_music_autostart:
        start_folder_playback()

    def stop_music_track():
        nonlocal music_index, music_wait_until
        music_wait_until = 0.0
        if music_index >= 0:
            source.stop()
            music_index = -1
            state.set_music_status(False)
            log.info("🎵 Musiksammlung: Wiedergabe gestoppt.")

    def block_event(station: dict, why: str, detail: str = None):
        event_log.add("station_blocked", time.time(), station, why, listener=has_listener(),
                      blocked_seconds=STATION_DEAD_COOLDOWN, detail=detail)

    def do_switch(reason: str, zap: str = None, count: bool = None, why: str = None):
        """find_station() samt Eintrag im Ereignisprotokoll. `why` ist der Grund
        aus events.REASONS, wenn er sich nicht aus `zap` ergibt."""
        old, began = current, time.monotonic()
        aborted = find_station(reason, zap, count)
        why = why or {"manual": "zap_button"}.get(zap, zap)
        seconds = time.monotonic() - began
        if current["id"] != old["id"]:
            event_log.switch(old, current, why, seconds, playout_primed, has_listener(), time.time())
        elif not aborted:  # abgebrochen heißt: der nächste Durchlauf erledigt den Nutzerwunsch
            event_log.add("switch_failed", time.time(), current, why, seconds, has_listener())

    def find_station(reason: str, zap: str = None, count: bool = None):
        """Springt im Fahrplan (rotation.py) weiter, bis Musik läuft
        (oder alle durch sind). Wird sowohl von der Heuristik als auch bei
        einem Fingerprint-Treffer aufgerufen.

        Bricht sofort ab, sobald ein manueller Switch-Request reinkommt —
        sonst könnte ein Nutzerklick im Web-Interface bis zu
        len(aktive Sender) * (1.5s + STREAM_READ_TIMEOUT) warten müssen,
        falls das automatische Durchprobieren gerade läuft.

        Gepufferte Kandidaten (siehe PrebufferedSource) werden direkt
        anhand ihres bereits vorhandenen Puffers beurteilt (kein
        1.5s-Warten + frisches Fenster nötig) — bei "music" sofort
        übernommen, bei "speech" verworfen und der nächste Kandidat
        probiert.

        Kandidaten, die der Watchdog gerade als tot markiert hat, werden
        übersprungen, ohne sie überhaupt anzufassen.

        `zap` ist die Art für die Statistik (stats.ZAP_KINDS), None bei
        Watchdog-Wechseln. `count` überstimmt stats_counting(), wenn der
        Aufrufer den Zustand von VOR seiner Aktion kennt.

        Gibt True zurück, wenn ein Nutzerwunsch die Suche abgebrochen hat."""
        nonlocal current, last_switch_time, source, stream_failures, silence_streak
        if count is None:
            count = stats_counting()
        if count and zap:
            station_stats.zap(current, zap, has_listener(), time.time())
        log.info("🎙  %s auf '%s' — schalte um ...", reason, current["name"])
        active = state.active_stations
        if not active:
            log.warning("   ... keine aktivierten Sender konfiguriert, bleibe hier.")
            return
        by_id = {s["id"]: s for s in active}
        state.rotation.sync(current["id"])
        # Jeder Sender höchstens einmal, auch wenn er mehrfach im Fahrplan steht.
        for station_id in state.rotation.candidates(current["id"]):
            candidate = by_id.get(station_id)
            if candidate is None:
                continue
            if state.stop_requested():
                log.info("   ... Anhalten angefordert, breche Auto-Suche ab.")
                return True
            pending = state.pop_manual_request()
            if pending is not None:
                # nicht einfach verwerfen: Request zurücklegen, der
                # Hauptloop erledigt den eigentlichen Wechsel (inkl.
                # current/state/Streak-Reset) beim nächsten Durchlauf
                state.request_switch(pending)
                log.info("   ... manueller Switch angefordert, breche Auto-Suche ab.")
                return True
            if dead_until.get(candidate["id"], 0.0) > time.time():
                log.debug("   ... '%s' ist als tot markiert, überspringe.", candidate["name"])
                continue

            pb = prebuffer.pop(candidate["id"], None)
            if pb is not None:
                windows, candidate_source = pb.promote()
                if pb.dead:
                    # Quelle ist im Hintergrund gestorben. Früher wurde ein
                    # leerer Puffer mangels Audio als "music" durchgewunken
                    # und der tote Sender übernommen — genau so landete der
                    # Player auf einer Quelle, die nie wieder etwas lieferte.
                    candidate_source.stop()
                    dead_until[candidate["id"]] = time.time() + STATION_DEAD_COOLDOWN
                    log.warning("   ... '%s' liefert im Puffer nichts mehr — für %.0f Min. "
                                "aus der Rotation.", candidate["name"], STATION_DEAD_COOLDOWN / 60)
                    block_event(candidate, "buffer_dead", events.error_of(candidate_source))
                    continue
                tail = windows[-1][0] if windows else np.array([], dtype=np.int16)
                if not tail.size:
                    # Puffer noch leer (gerade erst gestartet) — kein Grund,
                    # den Sender zu verdächtigen, aber auch keine Grundlage
                    # für ein Urteil: normal frisch verbinden statt blind
                    # übernehmen.
                    candidate_source.stop()
                    log.debug("   ... Puffer von '%s' noch leer, probiere frisch.",
                              candidate["name"])
                else:
                    candidate_stt_lang = settings_store.resolve_stt_language(
                        candidate, state.stt_filter_cfg)
                    # tail gehört zu candidate, nicht zu current -- ohne Reset
                    # würde der VAD-Zustand/Resample-Rest des aktuellen
                    # Senders (oder eines zuvor abgelehnten Kandidaten) in
                    # dieses Urteil hineinlaufen (siehe SpeechDetector.reset()).
                    detector.reset()
                    if song_recognizer:
                        song_recognizer.reset()
                    verdict_label = classify(tail, candidate_stt_lang)
                    if count:
                        station_stats.probe(candidate, last_vad_label == "speech",
                                            has_listener(), time.time())
                    if verdict_label == "music":
                        current = candidate
                        source.stop()
                        source = candidate_source
                        state.set_current(current["id"])
                        stream_failures = 0
                        silence_streak = 0
                        adopt_windows(windows)
                        log.info("▶ Spiele: %s (aus Puffer, nahtlos, %.0fs Playout-Delay)",
                                 current["name"], state.prebuffer_seconds)
                        last_switch_time = time.time()
                        break
                    candidate_source.stop()
                    log.info("   ... auch Sprache (gepuffert), probiere nächsten Sender.")
                    continue

            reset_playout()
            current = candidate
            source.start(current["url"])
            # Neue Quelle -- siehe Reset-Stelle im gepufferten Zweig oben,
            # gleicher Grund (verhindert Kontamination durch den vorigen
            # Kandidaten/Sender VOR dem gleich folgenden classify()).
            detector.reset()
            if song_recognizer:
                song_recognizer.reset()
            state.set_current(current["id"])
            stream_failures = 0
            silence_streak = 0
            log.info("▶ Spiele: %s (frisch, ohne Playout-Delay)", current["name"])
            last_switch_time = time.time()
            time.sleep(1.5)
            probe_mono, probe_stereo = source.read_window(WINDOW_SECONDS)
            if probe_mono.size:
                write_audio(probe_stereo)
                candidate_stt_lang = settings_store.resolve_stt_language(
                    current, state.stt_filter_cfg)
                verdict_label = classify(probe_mono, candidate_stt_lang)
                if count:
                    station_stats.probe(current, last_vad_label == "speech",
                                        has_listener(), time.time())
                if verdict_label == "music":
                    break
            else:
                # Gar nichts gekommen: der Sender ist nicht bloß gerade am
                # Reden, er antwortet nicht. Direkt aus der Rotation nehmen,
                # statt ihn beim nächsten Durchlauf gleich wieder anzufassen.
                dead_until[current["id"]] = time.time() + STATION_DEAD_COOLDOWN
                log.warning("   ... '%s' liefert kein Audio — für %.0f Min. aus der Rotation.",
                            current["name"], STATION_DEAD_COOLDOWN / 60)
                block_event(current, "no_audio", events.error_of(source))
                continue
            log.info("   ... auch Sprache, probiere nächsten Sender.")

    def mark_dead_and_switch(reason: str, why: str):
        """Sperrt den aktuellen Sender für STATION_DEAD_COOLDOWN und
        schaltet weiter -- gemeinsame Klammer für den Leere-Reads- und den
        Totluft-Watchdog (siehe Hauptloop unten), damit das "alle Sender
        tot -> Sperren aufheben"-Verhalten nur an einer Stelle gepflegt
        werden muss."""
        dead_until[current["id"]] = time.time() + STATION_DEAD_COOLDOWN
        block_event(current, why, events.error_of(source) if why == "no_audio" else None)
        if not alive_stations(state.active_stations, dead_until):
            # Alle aktivierten Sender sind als tot markiert (z.B. weil das
            # Netz komplett weg war). Sperren aufheben und allen nochmal
            # eine Chance geben, statt in einer Runde aus lauter
            # übersprungenen Kandidaten hängenzubleiben.
            log.error("⛔ Alle aktivierten Sender sind als tot markiert — "
                      "hebe die Sperren auf und probiere von vorn.")
            dead_until.clear()
        do_switch(reason, why=why)

    def release_playback():
        """Alle Verbindungen weg, für Anhalten und Probehören. Die Icecast-Quelle bleibt absichtlich verbunden, sonst endete der
        Stream für alle Hörer."""
        nonlocal kept
        note_news_break_interrupted()
        source.stop()
        # Im Hintergrund: pb.stop() kann Sekunden dauern, und nach 10 s ohne
        # Daten würfe Icecast die Quelle samt Hörern hinaus.
        old = list(prebuffer.values())
        prebuffer.clear()
        threading.Thread(target=lambda: [pb.stop() for pb in old], daemon=True,
                         name="pb-cleanup").start()
        kept = None
        reset_playout()
        icy_watcher.watch(None)
        title_log.pause(time.time())
        gap_detector.finish()
        state.set_buffered([], set())
        state.set_current(current["id"])  # statt der Pausen-Anzeige
        if music_index >= 0:
            state.set_music_status(False)

    def pause_playback():
        """Anhalten: ab jetzt sendet der Loop Stille."""
        release_playback()
        state.set_stopped(True)
        log.info("⏸  Wiedergabe angehalten (sende Stille).")

    def resume_playback():
        """Fortsetzen: aktuelle Quelle frisch verbinden. Steht zugleich ein
        Sender-, Titel- oder Moduswechsel an, erledigt den danach der normale
        Weg im Loop -- er setzt nur voraus, dass eine Quelle da ist."""
        nonlocal stream_failures, silence_streak, last_switch_time
        nonlocal speech_streak, speech_buffer, fp_checked_this_run
        log.info("▶ Wiedergabe wird fortgesetzt.")
        if current_mode == "music":
            if music_index >= 0:
                start_music_track(music_index)
            else:
                start_folder_playback()
        else:
            source.start(current["url"])
            detector.reset()
            if song_recognizer:
                song_recognizer.reset()
            stream_failures = 0
            silence_streak = 0
            last_switch_time = time.time()
            speech_streak = 0
            speech_buffer = []
            fp_checked_this_run = False
        state.set_stopped(False)

    def start_probe(station: dict):
        """Probehören: `station` direkt an die Hörer, ohne Filter, Statistik und
        Watchdog. `current` bleibt der Sender, zu dem es zurückgeht."""
        nonlocal probe, probe_failures
        if probe is None and not stopped:
            release_playback()
        probe, probe_failures = station, 0
        if song_recognizer:
            song_recognizer.reset()  # sonst stünde der alte Titel am Probesender
        source.start(station["url"])
        state.set_probe(station)
        log.info("🎧 Probehören: %s", station["name"])

    def end_probe(resume: bool = True):
        """Zurück zu dem, was vorher war (Sender, Musik, Stille)."""
        nonlocal probe
        log.info("🎧 Probehören beendet: %s", probe["name"])
        probe = None
        source.stop()
        state.set_probe(None)
        if stopped:
            state.set_stopped(True)
        elif resume and (current_mode != "music" or probe_music):
            resume_playback()

    probe = None  # Sender, der gerade probegehört wird
    probe_failures = 0
    probe_music = False  # lief vor der Probe ein Titel der Musiksammlung?
    stopped = False
    silence = np.zeros(int(SAMPLE_RATE * SILENCE_CHUNK_SECONDS) * 2, dtype=np.int16)
    silence_due = 0.0

    try:
        while True:
            state.set_real_station(probe or current)
            state.loop_tick()
            event_log.tick(current, current_mode, has_listener(), time.time(), time.monotonic())
            station_stats.flush_if_due(time.time())
            playback = state.pop_playback_request()
            wanted_probe = state.pop_probe_request()
            if wanted_probe:
                if probe is None:
                    probe_music = music_index >= 0
                start_probe(wanted_probe)
            elif probe is not None:
                # Was sonst nur der übersprungene Rest des Loops abholt, darf
                # nach der Probe nicht verspätet auf den alten Sender wirken.
                state.pop_music_stop_request()
                state.pop_news_break_skip_request()
                state.pop_christmas_mark_request()
                if state.pop_filter_toggle_request():
                    state.set_filter_enabled(not state.filter_enabled)
                skip = state.pop_skip_request()  # "ZAPPEN!" gilt dem Probesender
                if playback == "stop":
                    end_probe(resume=False)
                elif wanted_probe is False or skip or state.resume_wanted():
                    end_probe()
            if probe is not None:
                pcm, pcm_stereo = source.read_window(PROBE_WINDOW_SECONDS, PROBE_READ_TIMEOUT)
                if pcm.size:
                    probe_failures = 0
                    write_audio(pcm_stereo)
                    state.set_audio_levels(sub_window_dbfs(pcm))
                    state.set_stream_song(probe["id"], source.reads_titles, source.song, source.radio_text)
                    continue
                probe_failures += 1
                if probe_failures < PROBE_FAILURE_LIMIT:
                    write_audio(silence)
                    time.sleep(SILENCE_CHUNK_SECONDS)  # beendetes ffmpeg antwortet sofort
                    continue
                log.warning("⚠ Probehören: '%s' liefert kein Audio (%s).",
                            probe["name"], events.error_of(source))
                state.set_switch_error(probe)
                end_probe()
            if playback == "stop" and not stopped:
                pause_playback()
                stopped = True
                silence_due = time.monotonic()
            elif playback == "play" and not stopped and current_mode == "music" and music_index < 0:
                start_folder_playback()
            if stopped:
                # Kein Watchdog, keine Erkennung, keine Nachrichten-Pause --
                # wie im Musik-Modus läuft der Rest des Loops schlicht nicht.
                state.pop_music_stop_request()
                state.pop_news_break_skip_request()
                state.pop_christmas_mark_request()
                if state.pop_filter_toggle_request():
                    state.set_filter_enabled(not state.filter_enabled)
                if playback == "play" or state.resume_wanted():
                    stopped = False
                    resume_playback()
                else:
                    # Selbst takten: ffmpeg nimmt aus der Pipe, so schnell es kann.
                    write_audio(silence)
                    silence_due += SILENCE_CHUNK_SECONDS
                    delay = silence_due - time.monotonic()
                    if delay > 0:
                        time.sleep(delay)
                    else:
                        silence_due = time.monotonic()
                    continue
            # Modus-Fork (siehe CLAUDE.md): request/pop wie beim manuellen
            # Senderwechsel, weil der eigentliche Übergang `source` anfasst
            # -- das darf nur der Hauptloop. Erst NACH dem echten Übergang
            # (unten) wird current_mode/state.mode aktualisiert, nicht
            # schon beim bloßen Request.
            requested_mode = state.pop_mode_change_request()
            if requested_mode and requested_mode != current_mode:
                if requested_mode == "music":
                    if news_break_active:
                        # Sauber beenden, kein Resume nötig -- die ganze
                        # Radio-Quelle wird gleich sowieso gestoppt.
                        state.set_news_break(False)
                        news_break_active = False
                        news_break_served_slot = news_break.active_slot(state.news_break_cfg)
                        stop_ad_skip_bg()
                    source.stop()
                    for pb in prebuffer.values():
                        pb.stop()
                    prebuffer.clear()
                    reset_playout()
                    music_tracks = []
                    music_index = -1
                    settings_store.update(current_mode="music")
                    state.set_mode("music")
                    current_mode = "music"
                    log.info("🎵 Wechsel in Musiksammlung-Modus (Radio pausiert).")
                    # Autoresume (Nutzervorgabe): Wiedergabe startet sofort,
                    # nicht erst nach einem manuellen Play-Klick -- siehe
                    # start_folder_playback()-Docstring oben.
                    start_folder_playback()
                else:
                    stop_music_track()
                    active_now = state.active_stations
                    resume = current if current["id"] in {s["id"] for s in active_now} else (
                        active_now[0] if active_now else None)
                    # Schon ein Sender gewählt? Dann gleich dorthin.
                    wanted_id = state.pop_manual_request()
                    resume = next((s for s in active_now if s["id"] == wanted_id), resume)
                    if resume is not None:
                        event_log.switch(current, resume, "manual" if resume["id"] == wanted_id
                                         else "station_disabled", None, False, has_listener(), time.time())
                        current = resume
                        reset_playout()
                        source.start(current["url"])
                        detector.reset()  # neue Quelle, siehe switch_to_station()
                        if song_recognizer:
                            song_recognizer.reset()
                        quick_forward()
                        state.set_current(current["id"])
                        last_switch_time = time.time()
                        speech_streak = 0
                        speech_buffer = []
                        fp_checked_this_run = False
                        log.info("📻 Wechsel in Radio-Modus: spiele %s.", current["name"])
                    else:
                        log.error("📻 Wechsel in Radio-Modus: keine aktivierten Sender "
                                  "konfiguriert -- Wiedergabe pausiert, bis wieder einer aktiv ist.")
                    settings_store.update(current_mode="radio")
                    state.set_mode("radio")
                    current_mode = "radio"
                continue

            if current_mode == "music":
                # Kein sync_prebuffer()/classify()/News-Break/Watchdog hier
                # -- siehe Docstring am Kopf des Musik-Modus-Blocks oben
                # (Definition von start_music_track()/stop_music_track()).
                if state.pop_music_stop_request():
                    stop_music_track()
                    continue
                requested, play_tracks = state.pop_music_play_request()
                if requested:
                    # play_tracks is not None => bereits aufgelöste Query-
                    # Ergebnisliste (Phase 2, siehe music_query.py) -- die
                    # SQLite-Abfrage selbst lief schon vorher im Webserver-
                    # Thread (webui.py/_handle_music_play()), hier kommt nur
                    # noch das fertige Ergebnis an. Ein Query-Play ERSETZT
                    # eine laufende Wiedergabe sofort (Klick auf einen
                    # Kategorie-/Favoriten-Button = "ab jetzt DIESE
                    # Playlist"), deshalb ANDERS als beim Ordner-Play kein
                    # `music_index < 0`-Guard -- source.start() stoppt die
                    # alte Quelle intern bereits selbst.
                    if play_tracks is not None:
                        if play_tracks:
                            music_wait_until = 0.0
                            music_tracks = play_tracks
                            start_music_track(0)
                        # Leere Liste kommt hier praktisch nie an -- der
                        # Webserver-Handler beantwortet 0 Treffer bereits
                        # selbst mit einer Fehlermeldung und schickt in dem
                        # Fall gar keinen Request (siehe dort).
                    elif music_index < 0:
                        start_folder_playback()
                    continue
                skip_dir = state.pop_music_skip_request()
                if skip_dir and music_index >= 0 and music_tracks:
                    start_music_track((music_index + skip_dir) % len(music_tracks))
                    continue
                if music_index < 0:
                    # Idle -- niemand hat Play gedrückt, kurz schlafen statt
                    # Busy-Loop.
                    time.sleep(0.3)
                    if music_wait_until:
                        start_folder_playback()
                    continue
                pcm, pcm_stereo = source.read_window(WINDOW_SECONDS)
                if pcm.size == 0:
                    # Track zu Ende -> nächster, zyklisch (Playlist läuft
                    # endlos weiter, bis Stop kommt).
                    start_music_track((music_index + 1) % len(music_tracks))
                    continue
                # Direkt schreiben, keine Playout-Deque/Klassifikation --
                # im Musik-Modus gibt es nichts zu erkennen/verzögern. Fürs
                # VU-Meter im Web-Interface läuft die Pegelmessung trotzdem
                # mit -- rein kosmetisch, keine Watchdog-/Switch-Logik.
                gap_detector.finish()  # billig, wenn nichts offen ist
                state.set_audio_levels(sub_window_dbfs(pcm))
                write_audio(pcm_stereo)
                continue

            # ab hier: radio-Zweig, unverändert.
            #
            # Puffer für die nächsten Sender ab der aktuellen Position
            # aktuell halten -- billig genug, um einmal pro Schleifen-
            # durchlauf zu prüfen (kein Rebuild, falls schon passend).
            # Als tot markierte Sender werden gar nicht erst gepuffert.
            active_now = state.active_stations
            state.note_listened(current["id"])
            if kept and kept[1] != current["id"]:
                kept = None  # nach dem nächsten Wechsel verfällt der Platz
            targets = prebuffer_targets(state, current["id"], dead_until, kept and kept[0])
            errors = {}
            died = sync_prebuffer(prebuffer, targets, SAMPLE_RATE, state.prebuffer_seconds, errors)
            for sid in died:
                # Schon im Hintergrund gestorben, bevor überhaupt jemand
                # dorthin schalten wollte -> gar nicht erst als Kandidat
                # anbieten (und vor allem nicht im Sekundentakt neu starten).
                dead_until[sid] = time.time() + STATION_DEAD_COOLDOWN
                name = next((s["name"] for s in active_now if s["id"] == sid), sid)
                log.warning("⚠ Hintergrund-Puffer von '%s' liefert nichts — für %.0f Min. "
                            "aus der Rotation.", name, STATION_DEAD_COOLDOWN / 60)
                block_event({"id": sid, "name": name}, "buffer_dead", errors.get(sid))
            publish_buffered([s for s in targets if s["id"] not in died])

            if state.pop_reload_request():
                # Sender oder Puffer-Einstellungen wurden über die
                # Config-Seite geändert -> beides neu laden
                prev_prebuffer_settings = (state.prebuffer_seconds, state.prebuffer_count)
                prev_stt_cfg = state.stt_filter_cfg
                prev_protection = state.artist_protection_cfg
                prev_title_log = state.title_log_cfg
                prev_statistics = state.statistics_cfg
                prev_station_info = state.station_info_cfg
                state.reload()
                pause_music.configure(state.news_break_cfg)
                if state.station_info_cfg != prev_station_info:
                    log_station_info_state()
                if state.station_info:
                    state.station_info.wake()
                if state.statistics_cfg != prev_statistics:
                    log_statistics_state()
                if state.title_log_cfg != prev_title_log:
                    log_title_log_state()
                    title_log.prune_soon()  # kürzere Aufbewahrung wirkt sofort
                if state.artist_protection_cfg != prev_protection:
                    log_protection_state()
                new_stt_cfg = state.stt_filter_cfg
                # Nur bei Änderung an Engine-relevanten Feldern tatsächlich
                # neu laden -- Schwellwert/Intervall/Verknüpfung/
                # category_languages liest combine_label() bzw.
                # resolve_stt_language() ohnehin bei jedem Aufruf frisch aus
                # state.stt_filter_cfg, dafür ist kein Reload nötig.
                # "languages" (Modellpfade PRO Sprache, siehe SESSION.md)
                # ersetzt hier das frühere einzelne "vosk_model_path" -- bei
                # Vosk ist reload() dank Lazy-Load ohnehin billig (räumt nur
                # den Cache, siehe stt_filter.py), lädt also nicht bei jeder
                # Sprachänderung gleich alle Modelle neu.
                if any(prev_stt_cfg.get(f) != new_stt_cfg.get(f)
                       for f in ("enabled", "engine", "languages", "whisper_model_size")):
                    stt.reload(new_stt_cfg)
                    state.set_stt_status(*stt.status())
                    state.set_stt_language_status(stt.language_status())
                if (state.prebuffer_seconds, state.prebuffer_count) != prev_prebuffer_settings:
                    # PrebufferedSource-Instanzen haben ihre Puffergröße
                    # fest einkompiliert (deque(maxlen=...) bei der
                    # Konstruktion) -> bestehende Puffer taugen nicht mehr,
                    # alle verwerfen und beim nächsten sync_prebuffer()
                    # (nächster Schleifendurchlauf) mit den neuen Werten
                    # frisch aufbauen lassen.
                    for pb in prebuffer.values():
                        pb.stop()
                    prebuffer.clear()
                    # Die aktuell laufende Playout-Deque hält auf die ALTE
                    # Zieltiefe ausgelegten Inhalt -- ein gapless Umstellen
                    # auf die neue Tiefe ist ohne Zeitdehnung nicht möglich
                    # (siehe CLAUDE.md, Abschnitt Playout-Delay). Reset auf
                    # Passthrough statt Drift/Fehlverhalten: kurzer,
                    # seltener Vorgang (nur bei tatsächlicher Änderung der
                    # Einstellung über /config), Delay baut sich beim
                    # nächsten warmen Wechsel wieder neu auf.
                    if playout_primed:
                        reset_playout()
                    log.info("⏱  Puffer-/Delay-Einstellungen geändert: %d Sender × %.0fs.",
                             state.prebuffer_count, state.prebuffer_seconds)
                active = state.active_stations
                active_ids = {s["id"] for s in active}
                if not active:
                    log.warning("⚠ Keine aktivierten Sender mehr konfiguriert — "
                                "spiele den aktuellen weiter, bis wieder einer aktiv ist.")
                elif news_break_active:
                    # `current["id"]` zeigt während der Pause weiter auf den
                    # pausierten (also nicht aktiv gespielten) Sender -> er
                    # kann fälschlich als "nicht mehr aktiv" erscheinen, wenn
                    # sich die Senderliste ändert. NICHT deswegen die MP3
                    # kappen und live umschalten -- resume_from_news_break()
                    # prüft ohnehin frisch, ob news_break_resume_id noch
                    # aktiv ist, sobald die Pause tatsächlich endet.
                    log.info("⚙ Senderliste neu geladen (Nachrichten-Pause läuft weiter).")
                elif current["id"] not in active_ids:
                    old, current, began = current, active[0], time.monotonic()
                    used_buffer = switch_to_station(current)
                    state.set_current(current["id"])
                    event_log.switch(old, current, "station_disabled", time.monotonic() - began,
                                     used_buffer == "prebuffered", has_listener(), time.time())
                    log.info("⚙ Senderliste geändert, aktueller Sender nicht mehr aktiv "
                             "— schalte auf: %s%s", current["name"],
                             " (aus Puffer)" if used_buffer.startswith("prebuffered") else "")
                    last_switch_time = time.time()
                    speech_streak = 0
                    speech_buffer = []
                    fp_checked_this_run = False
                else:
                    log.info("⚙ Senderliste neu geladen (%d aktiv).", len(active))
                continue

            manual_id = state.pop_manual_request()
            # "or news_break_active": während der Pause ist `current["id"]`
            # weiter der PAUSIERTE Sender (siehe oben) -- klickt der Nutzer
            # genau DEN in der Senderliste an, wäre manual_id == current["id"]
            # und der Klick würde ohne diesen Zusatz stillschweigend
            # verschluckt, statt die Pause zu beenden und dorthin zu wechseln.
            if manual_id is not None and (news_break_active or manual_id != current["id"]):
                station = next((s for s in state.active_stations if s["id"] == manual_id), None)
                if station is None:
                    log.warning("⚠ Manueller Switch auf unbekannten/inaktiven Sender "
                                "ignoriert: %s", manual_id)
                    continue
                if state.pop_buffer_click() == manual_id:
                    # Klick auf eine Pufferzeile: ist die Quelle inzwischen
                    # tot, bleibt der laufende Sender (kein Neuverbinden).
                    pb = prebuffer.get(manual_id)
                    if pb is not None:
                        pb.halt()
                        if pb.dead:
                            prebuffer.pop(manual_id).stop()
                            dead_until[manual_id] = time.time() + STATION_DEAD_COOLDOWN
                            block_event(station, "buffer_dead", events.error_of(pb.source))
                    # auch der Fall, dass sync_prebuffer() ihn eben erst aussortiert hat
                    if dead_until.get(manual_id, 0.0) > time.time():
                        log.warning("⚠ '%s' liefert im Puffer nichts mehr — bleibe bei %s.",
                                    station["name"], current["name"])
                        state.set_switch_error(station)
                        continue
                # Den verlassenen Sender weiterpuffern -- nur, wenn er wirklich
                # lief (nicht die Pausen-MP3, nicht hängend, noch aktiv).
                keep = None
                if (not news_break_active and not stream_failures and state.prebuffer_count > 0
                        and any(s["id"] == current["id"] for s in state.active_stations)):
                    keep = current
                note_news_break_interrupted()
                old, current, began = current, station, time.monotonic()
                # Ausdrücklicher Nutzerwunsch: eine alte Tot-Markierung darf
                # dem nicht im Weg stehen (der Sender kann längst wieder da sein).
                dead_until.pop(current["id"], None)
                used_buffer = switch_to_station(current, keep)
                kept = (keep["id"], current["id"]) if keep else None
                # Kasten sofort umstellen, nicht erst nach dem Umbau der Puffer.
                publish_buffered(prebuffer_targets(state, current["id"], dead_until,
                                                   kept and kept[0]))
                state.set_current(current["id"])
                event_log.switch(old, current, "manual", time.monotonic() - began,
                                 used_buffer == "prebuffered", has_listener(), time.time())
                log.info("🎛  Manuell umgeschaltet auf: %s%s", current["name"],
                         " (aus Puffer)" if used_buffer.startswith("prebuffered") else "")
                last_switch_time = time.time()
                speech_streak = 0
                speech_buffer = []
                fp_checked_this_run = False
                continue

            if state.pop_skip_request():
                # "ZAPPEN!"-Knopf: Nutzer hat selbst Sprache erkannt,
                # auch wenn VAD/Heuristik (noch) nicht angeschlagen haben
                count = stats_counting()  # VOR dem Beenden der Pause fragen
                zapped = None
                if zap_rec and not news_break_active:
                    pressed_at, player_delay = state.last_skip
                    unsent = sum(mono.size for mono, _ in playout) / SAMPLE_RATE
                    zapped = zap_rec.snapshot(current, pressed_at, player_delay, unsent, time.time())
                note_news_break_interrupted()
                speech_streak = 0
                speech_buffer = []
                fp_checked_this_run = False
                do_switch("Nutzer meldete Gesabbel (ZAPPEN!-Knopf)", "manual", count)
                if zapped:
                    zap_rec.save(zapped)  # erst jetzt, das Umschalten geht vor
                continue

            if state.pop_christmas_mark_request() and christmas_marks:
                recognized, stream = christmas_song()
                song_id = christmas.usable_id(recognized, stream)
                names = stream
                if song_id is not None:
                    row = song_recognizer.db.set_christmas(song_id, True)
                    names = names or row
                if names:
                    christmas_marks.set(names[0], names[1], True)
                if names or song_id is not None:
                    log.info("🎄 Als Weihnachtslied gemerkt: %s",
                             " - ".join(p or "?" for p in names) if names else f"Song #{song_id}")
                    log_christmas("marked", recognized, stream)
                    count = stats_counting()
                    note_news_break_interrupted()
                    speech_streak = 0
                    speech_buffer = []
                    fp_checked_this_run = False
                    do_switch("Weihnachtslied gemeldet", None, count, why="christmas_button")
                    continue

            if state.pop_news_break_skip_request():
                # Eigener Skip-Knopf NUR für eine laufende Nachrichten-
                # Pause (Nutzer-Wunsch, siehe SESSION.md): ANDERS als
                # "ZAPPEN!" oben (das die Pause komplett beendet) wählt
                # dieser nur eine ANDERE MP3 aus demselben Ordner, die
                # Pause selbst läuft weiter. Ignoriert außerhalb einer
                # aktiven Pause (Button ist dann im Web-Interface ohnehin
                # deaktiviert, dieser Guard ist nur Verteidigung gegen
                # einen Race zwischen Klick und Pausen-Ende).
                if news_break_active:
                    if start_news_break_mp3(state.news_break_cfg):
                        log.info("📰 Nachrichten-Pause: andere MP3 gewählt (Skip-Knopf): '%s'",
                                 news_break_file)
                    else:
                        log.warning("⚠ Nachrichten-Pause-Skip: keine (weitere) MP3 verfügbar, "
                                    "aktuelle läuft weiter.")
                continue

            if state.pop_filter_toggle_request():
                # "Sabbelfilter (de)aktivieren"-Knopf: automatische
                # Erkennung komplett pausieren/wieder anschalten. Streak-
                # Buchhaltung zurücksetzen, sonst könnte ein alter,
                # längst irrelevanter Sprache-Streak beim Wieder-
                # Aktivieren sofort einen Switch auslösen.
                new_enabled = not state.filter_enabled
                state.set_filter_enabled(new_enabled)
                speech_streak = 0
                speech_buffer = []
                fp_checked_this_run = False
                log.info("🔇 Sabbelfilter %s (automatisches Umschalten %s).",
                         "wieder aktiviert" if new_enabled else "deaktiviert",
                         "läuft weiter" if new_enabled else "pausiert")
                continue

            # Nachrichten-Pause: Zeitfenster prüfen. Bewusst NACH den
            # Nutzer-Aktionen oben -- ein manueller Wechsel in DIESEM
            # Durchlauf (der news_break_active/news_break_served_slot schon
            # aktualisiert hat) hat Vorrang vor einem Neueintritt hier.
            news_break_cfg = state.news_break_cfg
            slot = news_break.active_slot(news_break_cfg)
            # Sprache-Gate (siehe ARCHITECTURE.md/SESSION.md 2026-08-21):
            # verhindert ein rein zeitbasiertes Starten, während der
            # Live-Sender noch erkennbar Musik spielt -- zusätzlich zum
            # normalen Zeitfenster muss ein eigenes, meist engeres
            # Toleranzfenster (speech_gate_window_minutes) UND
            # speech_gate_streak Sprache-Analysefenster am Stück erfüllt
            # sein. Bewusst news_break.active_slot() WIEDERVERWENDET statt
            # einer eigenen Funktion -- dieselbe Datumsmathematik, nur mit
            # temporär überschriebenem window_minutes, kein Duplikat der
            # Slot-/Stunden-Logik. Bypass (= altes rein zeitbasiertes
            # Verhalten), wenn der Sabbelfilter deaktiviert ist: ohne ihn
            # wird speech_streak nirgends mehr fortgeschrieben (siehe
            # dessen Reset im Filter-Toggle-Handler oben), das Gate könnte
            # sonst nie mehr durchlassen, obwohl der Nutzer nur die
            # automatische ERKENNUNG abschalten wollte, nicht News-Break.
            # speech_gate_active ("befinden wir uns gerade im engen
            # Erkennungsfenster") wird weiter unten im Tick AUCH benutzt,
            # um die bestehende Skip-Logik (Fingerprint-Match/
            # CONSECUTIVE_SPEECH_TO_SWITCH) für die Dauer des Fensters
            # auszusetzen -- ohne das würde die ältere Skip-Logik
            # speech_streak regelmäßig VOR diesem Gate zurücksetzen
            # (sie feuert noch im selben Tick, in dem die Schwelle
            # erreicht wird; dieses Gate hier sieht den Wert erst einen
            # Tick später und damit oft schon auf 0 zurückgesetzt -- live
            # beim Testen beobachtet, siehe SESSION.md).
            speech_gate_active = False
            if news_break_cfg.get("require_speech_in_window") and state.filter_enabled:
                gate_window_cfg = {**news_break_cfg, "window_minutes":
                                    news_break_cfg.get("speech_gate_window_minutes", 2.0)}
                speech_gate_active = news_break.active_slot(gate_window_cfg) is not None
            speech_gate_ok = (not news_break_cfg.get("require_speech_in_window")
                               or not state.filter_enabled
                               or (speech_gate_active
                                   and speech_streak >= news_break_cfg.get("speech_gate_streak", 3)))
            if slot and not news_break_active and slot != news_break_served_slot and speech_gate_ok:
                news_break_served_slot = slot
                news_break_resume_id = current["id"]
                if start_news_break_mp3(news_break_cfg):
                    news_break_active = True
                    log.info("📰 Nachrichten-Pause: spiele '%s' (zurück zu '%s' danach)",
                             news_break_file, current["name"])
                    last_switch_time = time.time()
                    speech_streak = 0
                    speech_buffer = []
                    fp_checked_this_run = False
                continue
            # Bewusst KEIN "if news_break_active and not slot: resume_from_
            # news_break()" mehr hier -- eine laufende MP3 wurde dadurch
            # mitten in der Wiedergabe hart abgebrochen, sobald window_
            # minutes ablief (Bug, siehe SESSION.md). news_break_active
            # ist ausschließlich dann True, wenn start_news_break_mp3()
            # bereits erfolgreich eine MP3 gestartet hat -- es gibt keinen
            # Zwischenzustand "aktiv, aber keine MP3 geladen". Der Übergang
            # zurück zum pausierten Sender passiert deshalb ausschließlich
            # noch unten im pcm.size==0-Zweig (MP3 zu Ende), die laufende
            # MP3 wird dadurch immer bis zum natürlichen Ende gespielt,
            # auch wenn das die Pause über window_minutes hinaus verlängert.

            # Werbeblock-Vorbuffering (siehe ad_skip_prebuffer.py, SESSION.md
            # 2026-08-21 Phase 2): in den letzten ad_prebuffer_lead_seconds
            # der laufenden Pause-MP3 schon im Hintergrund auf das Resume-
            # Ziel verbinden und mitklassifizieren -- resume_from_news_break()
            # übernimmt den Reader später, falls er rechtzeitig "ready" wird.
            # Läuft genau EINMAL pro Pause an (ad_skip_bg is None-Gate) --
            # eine Fortsetzungs-MP3 innerhalb desselben Fensters lässt einen
            # schon laufenden Reader unangetastet weiterlaufen.
            if (news_break_active and news_break_cfg.get("ad_prebuffer_enabled")
                    and ad_skip_bg is None and news_break_mp3_duration is not None):
                remaining = news_break_mp3_duration - (time.time() - news_break_mp3_started_at)
                lead = news_break_cfg.get("ad_prebuffer_lead_seconds", 20.0)
                if remaining <= lead:
                    resume_station = next((s for s in state.active_stations
                                            if s["id"] == news_break_resume_id), None)
                    if resume_station is not None:
                        ad_skip_bg = AdSkipPrebuffer(SAMPLE_RATE, resume_station["url"],
                                                     WINDOW_SECONDS, name=resume_station["id"])
                        ad_skip_bg.start()
                        log.info("🎧 Werbeblock-Vorbuffering: höre '%s' im Hintergrund mit "
                                 "(noch %.0fs Pause-MP3 übrig).", resume_station["name"], remaining)

            pcm, pcm_stereo = source.read_window(WINDOW_SECONDS)
            if pcm.size == 0:
                if news_break_active:
                    # Die MP3 ist zu Ende -- das ist ein planmäßiges
                    # Ereignis, kein toter Sender. VOR dem Watchdog
                    # abgefangen, damit der davon nichts mitbekommt (siehe
                    # Modul-weite Konstanten oben/CLAUDE.md).
                    #
                    # Läuft das Zeitfenster noch UND handelt es sich noch
                    # um DASSELBE Fenster, das gerade bedient wird (Vergleich
                    # gegen news_break_served_slot, nicht nur "irgendein
                    # Fenster aktiv")? Dann nächste zufällige MP3 nachladen
                    # statt zurückzuschalten -- ursprünglicher Bug: pro
                    # Fenster wurde nur genau eine Datei gespielt (siehe
                    # SESSION.md). Der Slot-Vergleich (statt eines bloßen
                    # Wahrheitswert-Checks) verhindert außerdem, dass eine
                    # ungewöhnlich lange gelaufene MP3-Kette, die zufällig
                    # bis ins NÄCHSTE Halbe-Stunde-Fenster hineinreicht,
                    # fälschlich als "noch dasselbe Fenster" behandelt wird.
                    if (news_break.active_slot(state.news_break_cfg) == news_break_served_slot
                            and start_news_break_mp3(state.news_break_cfg)):
                        log.info("📰 Nachrichten-Pause: nächste MP3 '%s'", news_break_file)
                        last_switch_time = time.time()
                        speech_streak = 0
                        speech_buffer = []
                        fp_checked_this_run = False
                        continue
                    resume_from_news_break("Nachrichten-Pause-MP3 zu Ende")
                    continue
                # WATCHDOG: erst ein paar Reconnects (ein kurzer Hänger soll
                # keinen Senderwechsel auslösen), dann ist der Sender raus.
                stream_failures += 1
                if recorder:
                    recorder.reset()
                if zap_rec:
                    zap_rec.reset()
                if state.gap_check_cfg["enabled"]:
                    gap_detector.missing(current, has_listener(), time.time())
                if stream_failures < STREAM_FAILURE_LIMIT:
                    log.warning("⚠ Stream '%s' liefert nichts mehr (%d/%d), "
                                "versuche neu zu verbinden ...",
                                current["name"], stream_failures, STREAM_FAILURE_LIMIT)
                    event_log.add("reconnect", time.time(), current, "no_audio", listener=has_listener(),
                                  attempt=stream_failures, detail=events.error_of(source))
                    source.start(current["url"])
                    # Physisch neue Verbindung (ffmpeg neu gestartet) nach der
                    # Lücke -- derselbe Grund wie bei einem echten Senderwechsel,
                    # siehe SpeechDetector.reset().
                    detector.reset()
                    if song_recognizer:
                        song_recognizer.reset()
                    time.sleep(1)
                    continue

                log.error("⛔ Stream '%s' liefert nach %d Versuchen immer noch nichts — "
                          "nehme ihn für %.0f Min. aus der Rotation und schalte weiter.",
                          current["name"], stream_failures, STATION_DEAD_COOLDOWN / 60)
                stream_failures = 0
                silence_streak = 0
                speech_streak = 0
                speech_buffer = []
                fp_checked_this_run = False
                mark_dead_and_switch("Sender liefert kein Audio", "no_audio")
                continue

            stream_failures = 0

            if not news_break_active:
                event_log.heard(current, time.time())
                state.set_stream_song(current["id"], source.reads_titles, source.song, source.radio_text,
                                      delay=len(playout) * WINDOW_SECONDS)

            icy_watcher.watch(current if (state.artist_protection_cfg["enabled"]
                                          or state.title_log_cfg["enabled"])
                              and not news_break_active and not source.reads_titles else None)
            feed_title_log()

            # push_and_drain() statt write_audio(): normalerweise (primed)
            # geht pcm/pcm_stereo NUR in die Playout-Deque, ausgegeben wird
            # das ältere Fenster vom Deque-Kopf -- die Klassifikation
            # weiter unten läuft dadurch auf Audio, das der Hörer erst in
            # bis zu state.prebuffer_seconds bekommt (siehe adopt_windows()/
            # push_and_drain() oben). Während der Nachrichten-Pause ist
            # playout_primed False (siehe start_news_break_mp3()) -- dann
            # ist das hier ein reines Passthrough wie vor Einführung des
            # Delays, kein Sonderfall nötig.
            push_and_drain(pcm, pcm_stereo)

            if recorder:
                if news_break_active:
                    recorder.reset()
                else:
                    # last_switch_time gehört in den Schlüssel: ein Wechsel kann
                    # beim selben Sender und derselben Quelle enden.
                    recorder.window((current["id"], id(source), last_switch_time),
                                    current, pcm, time.time())

            if zap_rec:
                if news_break_active:
                    zap_rec.reset()
                else:
                    zap_rec.window((current["id"], id(source), last_switch_time), pcm, time.time())
            if not news_break_active:
                trailer_watch.window((current["id"], id(source), last_switch_time),
                                     current["name"], pcm, time.time())

            # VU-Meter im Web-Interface: bewusst VOR dem news_break_active-
            # Gate unten und unabhängig vom Sabbelfilter -- der Pegel soll
            # auch während einer News-Break-MP3 aktualisiert werden (das ist
            # echtes, gerade hörbares Audio), rein kosmetisch, rührt nicht
            # an silence_streak/dem Totluft-Watchdog.
            levels = sub_window_dbfs(pcm)
            state.set_audio_levels(levels)

            # Lückenprüfung auf denselben Pegeln, keine eigene Analyse. Auch bei
            # abgeschaltetem Sabbelfilter: Sendestille hat mit Zappen nichts zu
            # tun. Nicht in der Nachrichten-Pause, da läuft die MP3.
            gap_cfg = state.gap_check_cfg
            if news_break_active or not gap_cfg["enabled"]:
                gap_detector.finish()
            elif pcm.size < int(SAMPLE_RATE * WINDOW_SECONDS):
                # read_window() kam in den Timeout: das ist das Netz, nicht der Sender.
                gap_detector.missing(current, has_listener(), time.time())
            else:
                gap_detector.window(current, levels, WINDOW_SECONDS, has_listener(),
                                    time.time(), gap_cfg)
                station_stats.gap_time(current, time.time(), WINDOW_SECONDS)

            if not news_break_active:
                # Totluft-Watchdog: unabhängig vom Sabbelfilter-Zustand
                # (genau wie der Leere-Reads-Watchdog oben) -- ein technisch
                # verbundener, aber stummer Sender ist keine abschaltbare
                # Komfortfunktion, sondern derselbe Fall wie ein toter
                # Stream, nur dass hier weiterhin Bytes ankommen (siehe
                # SILENCE_DBFS_THRESHOLD/SILENCE_DURATION_LIMIT oben und
                # SESSION.md-Eintrag vom 2026-08-20). Während der
                # Nachrichten-Pause ausgesetzt: `current` bleibt dabei der
                # PAUSIERTE echte Sender, eine leise MP3-Passage darf den
                # nicht fälschlich als tot markieren.
                if window_dbfs(pcm) < SILENCE_DBFS_THRESHOLD:
                    silence_streak += 1
                else:
                    silence_streak = 0

                if silence_streak * WINDOW_SECONDS >= SILENCE_DURATION_LIMIT:
                    log.error("⛔ Stream '%s' liefert seit %.0fs nur noch Stille "
                              "(< %.0f dBFS) — nehme ihn für %.0f Min. aus der "
                              "Rotation und schalte weiter.",
                              current["name"], SILENCE_DURATION_LIMIT,
                              SILENCE_DBFS_THRESHOLD, STATION_DEAD_COOLDOWN / 60)
                    silence_streak = 0
                    stream_failures = 0
                    speech_streak = 0
                    speech_buffer = []
                    fp_checked_this_run = False
                    if gap_cfg["enabled"]:
                        gap_detector.dead_air(SILENCE_DURATION_LIMIT)
                    mark_dead_and_switch("Sender sendet Stille", "silence")
                    continue

            if news_break_active:
                # Keine automatische Erkennung während der Nachrichten-
                # Pause -- die MP3 enthält u.U. selbst Sprache/Jingles, das
                # soll VAD/Heuristik/Fingerprint nicht als "Moderation auf
                # dem echten Sender" fehldeuten. Unabhängig vom Sabbelfilter-
                # Zustand des Nutzers (der bleibt unangetastet).
                continue

            if not state.filter_enabled:
                # Sabbelfilter aus: einfach weiterspielen, keine
                # automatische Erkennung/Umschaltung
                continue

            # STT sampelt kontinuierlich (unabhängig vom VAD-Label, siehe
            # CLAUDE.md), aber nur alle sample_interval_seconds und nur
            # solange oben weder Nachrichten-Pause noch Sabbelfilter-Aus
            # gegriffen haben -- sonst wäre es verschwendete Rechenzeit.
            stt_ring.append(pcm)
            now_stt = time.monotonic()
            # Sprache des AKTUELLEN Senders (eigener Override oder
            # Kategorie-Fallback, siehe resolve_stt_language()) -- einmal
            # pro Durchlauf aufgelöst, gilt sowohl fürs Sampling-Ziel unten
            # als auch für classify() (Verdict-Interpretation), siehe
            # deren Docstrings. Läuft gerade eine Kalibrierungs-Session
            # (Teil 1b, siehe webui.py/SwitcherState), erzwingt sie ihre
            # Zielsprache statt der Auflösung -- der Nutzer schaltet dafür
            # manuell auf einen Test-Sender dieser Sprache.
            calibration_lang = state.calibration_language
            stt_lang = (calibration_lang if calibration_lang is not None
                        else settings_store.resolve_stt_language(current, state.stt_filter_cfg))
            if now_stt - last_stt_sample_at >= state.stt_filter_cfg["sample_interval_seconds"]:
                last_stt_sample_at = now_stt
                stt.sample_async(np.concatenate(stt_ring), SAMPLE_RATE, stt_lang, state.stt_filter_cfg)

            label = classify(pcm, stt_lang)

            # Totluft-Fenster zählen nicht als Hörzeit (Sender fällt aus).
            if stats_counting() and silence_streak == 0:
                station_stats.window(current, label == "speech", has_listener(),
                                     time.time(), WINDOW_SECONDS)

            if calibration_lang is not None:
                # Kalibrierung läuft: STT sampelt oben normal weiter (dafür
                # ist classify() gerade gelaufen), aber die automatische
                # Switch-Logik bleibt komplett unangetastet -- sonst könnte
                # ein durch die erzwungene Kalibrierungs-Sprache verfälschtes
                # combine_label()-Ergebnis mitten in der Kalibrierung einen
                # Wechsel auslösen (der Test-Sender ist ja evtl. gar nicht in
                # der Kategorie, die normalerweise zu dieser Sprache gehört).
                continue

            now = time.time()

            if now - last_switch_time < COOLDOWN_AFTER_SWITCH:
                # gerade erst geschaltet -> keine hektischen weiteren Switches
                continue

            if label == "speech":
                speech_streak += 1
                speech_buffer.append(pcm)

                # Sobald genug Sprache am Stück da ist: einmal pro Lauf
                # gegen die Fingerprint-DB prüfen. Treffer -> sofort
                # switchen, ohne auf CONSECUTIVE_SPEECH_TO_SWITCH zu warten.
                # "and not speech_gate_active": während des engen
                # Sprache-Gate-Fensters (siehe oben) soll sustained speech
                # gerade NICHT zum Wegschalten führen, sondern
                # speech_streak für das News-Break-Gate unangetastet
                # weiterlaufen -- sonst würde dieser Check (Trigger-
                # Schwelle FINGERPRINT_TRIGGER_SECONDS=2, oft niedriger als
                # speech_gate_streak) den Streak fast immer zuerst
                # zurücksetzen, bevor das Gate ihn je sieht.
                # Bei geschütztem Interpreten auch NICHT in die Jingle-DB
                # schauen: match_or_learn() würde einen als Sprache verkannten
                # Songausschnitt sonst als Werbung lernen.
                if (fp_db and not fp_checked_this_run
                        and speech_streak >= FINGERPRINT_TRIGGER_SECONDS
                        and not speech_gate_active
                        and not protected_artist()):
                    fp_checked_this_run = True
                    combined = np.concatenate(speech_buffer)
                    clip_before = sample_recorder.last_clip_id(fp_db) if recorder else 0
                    match = fp_db.match_or_learn(combined, SAMPLE_RATE, current["name"])
                    if recorder:
                        clip_id = match["clip_id"] if match else sample_recorder.last_clip_id(fp_db)
                        if match or clip_id != clip_before:
                            recorder.sample(current, bool(match), clip_id, len(speech_buffer), time.time())
                    ts = time.strftime("%Y%m%d-%H%M%S")
                    if match:
                        save_fingerprint_debug_clip(
                            combined, SAMPLE_RATE,
                            f"match_clip{match['clip_id']}_{current['id']}_{ts}.wav",
                        )
                        state.set_last_fingerprint_clip(match["clip_id"], match["label"], current["id"])
                        state.set_fingerprint_activity("match", match["label"])
                        log.info("🔁 Bekannter Jingle/Werbespot wiedererkannt: Clip #%d '%s' "
                                 "(schon %dx gehört, Match-Stärke %d)",
                                 match["clip_id"], match["label"], match["times_seen"],
                                 match["match_strength"])
                        speech_streak = 0
                        speech_buffer = []
                        fp_checked_this_run = False
                        if recorder:
                            recorder.switched()
                        do_switch("Bekannte Werbung/Jingle erkannt", "jingle")
                        continue
                    else:
                        save_fingerprint_debug_clip(
                            combined, SAMPLE_RATE, f"newclip_{current['id']}_{ts}.wav",
                        )
                        state.set_fingerprint_activity("learned")
            else:
                speech_streak = 0
                speech_buffer = []
                fp_checked_this_run = False
                if recorder:
                    recorder.speech_ended()
                protect_logged.clear()

                # Song-Erkennung Phase 1 (siehe ARCHITECTURE.md): läuft nur
                # bei label == "music" (dieser else-Zweig) UND nur im
                # Radio-Modus (dieser Codepfad wird im Library-Modus wegen
                # des classify()-Skips oben nie erreicht, siehe song_
                # fingerprint.py-Moduldocstring). Zusätzliches Gate: ohne
                # Hörer (listener_gate.has_listeners(), zwischengespeichert
                # -- kein Netzwerk-Call im Hauptloop-Thread) wird weder
                # gefüttert noch analysiert, spart CPU bzw. unnötige
                # AcoustID-Anfragen für ein Publikum, das gerade nicht
                # existiert.
                song_cfg = state.song_recognition_cfg
                if (song_recognizer and song_cfg["enabled"]
                        and (not listener_gate or listener_gate.has_listeners())):
                    song_recognizer.feed(pcm)
                    song_recognizer.maybe_recognize_async(
                        now, current["id"],
                        song_cfg["interval_seconds"], song_cfg["similarity_threshold"],
                        song_cfg["acoustid_lookup_enabled"],
                        {"enabled": song_cfg.get("auto_language_detect_enabled", False),
                         "model_size": song_cfg.get("auto_language_whisper_model_size", "small"),
                         "min_confidence": song_cfg.get("auto_language_min_confidence", 0.8)},
                    )
                    # "Deutsch!"-Skip-Filter (siehe README.md/ARCHITECTURE.md,
                    # "Deutschsprachige Musik ausblenden"): manuell per Button
                    # oder per kuratierter Namensliste (song_fingerprint.
                    # guess_is_german()) als deutsch markierte Songs werden
                    # hier übersprungen, sobald die ASYNCHRONE Erkennung oben
                    # (läuft in SongRecognizers Hintergrund-Thread) ein
                    # Ergebnis geliefert hat -- get_current_song() liest nur
                    # den aktuellen In-Memory-Zustand, rein additiv zu
                    # maybe_recognize_async() selbst. do_switch() unten ruft
                    # für jeden geprüften Kandidaten song_recognizer.reset()
                    # auf (siehe dort) und verhindert dadurch von selbst ein
                    # wiederholtes Auslösen für denselben Song.
                    if song_cfg.get("skip_german_enabled"):
                        recognized = song_recognizer.get_current_song()
                        if recognized and recognized.get("is_german"):
                            hit = protected_artist()
                            if not hit:
                                do_switch("Deutschsprachiger Song übersprungen", "german")
                                continue
                            # protect_logged wird in jedem Musikfenster geleert,
                            # deshalb hier nur auf DEBUG.
                            log.debug("🛡 Nicht gezappt (Deutsch-Skip): '%s' (%s).", hit[0], hit[1].text)

                # "Weihnachtslieder überspringen": der Titel aus dem Stream
                # greift sofort, auch ohne Liederkennung. Schutzliste zuerst.
                if christmas_marks:
                    recognized, stream = christmas_song()
                    state.christmas_markable = bool(
                        stream or christmas.usable_id(recognized, stream) is not None)
                    xmas_cfg = state.christmas_cfg
                    in_season = christmas.active(xmas_cfg)
                    # Erkannt wird auch ohne Skip (für die Statistik); online
                    # nachgefragt nur, solange der Skip gilt.
                    if christmas.is_christmas(
                            recognized, stream, christmas_marks,
                            christmas_online if in_season and xmas_cfg["online_check"] else None):
                        skip = (in_season and not protected_artist()
                                and christmas_brake.allow(time.time()))
                        if skip:
                            log_christmas("skipped", recognized, stream)
                            do_switch("Weihnachtslied übersprungen", None, why="christmas")
                            continue
                        log_christmas("heard", recognized, stream)

            # "and not speech_gate_active": gleicher Grund wie beim
            # Fingerprint-Check oben -- während des engen Sprache-Gate-
            # Fensters darf die bestehende Skip-Logik speech_streak nicht
            # wegen "Moderation erkannt" zurücksetzen, das würde dem
            # News-Break-Gate (das denselben Zähler braucht) fast immer
            # zuvorkommen (live beim Testen beobachtet, siehe SESSION.md).
            if speech_streak >= CONSECUTIVE_SPEECH_TO_SWITCH and not speech_gate_active:
                speech_streak = 0
                speech_buffer = []
                fp_checked_this_run = False
                hit = protected_artist()
                if hit:
                    log_prevented("Moderation erkannt", hit)
                else:
                    if recorder:
                        recorder.switched()
                    do_switch("Moderation erkannt", "speech")

    except KeyboardInterrupt:
        log.info("Beende.")
    except Exception:
        # Ohne das stirbt der Prozess mit einem Traceback auf stderr, der in
        # der Logdatei fehlt — genau dann, wenn man ihn braucht.
        log.exception("💥 Unerwarteter Fehler im Hauptloop — beende.")
        # Nur die Art: der Fehlertext kann Adressen enthalten und steht im Log.
        event_log.add("crash", time.time(), current, error=sys.exc_info()[0].__name__)
        raise
    finally:
        source.stop()
        for pb in prebuffer.values():
            pb.stop()
        stop_ad_skip_bg()
        gap_detector.finish()
        if recorder:
            recorder.close()
        if zap_rec:
            zap_rec.close()
        trailer_watch.close()
        pause_music.close()
        player_music.close()
        station_stats.close()
        event_log.close()
        output.close()
        if fp_db:
            fp_db.close()
        # song_db hat KEINE dauerhafte Connection (siehe SongFingerprintDB-
        # Docstring) -- nichts zu schließen.
        stt.close()
        if httpd:
            httpd.shutdown()


if __name__ == "__main__":
    main()
    
