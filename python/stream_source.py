#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
stream_source.py — ffmpeg-Wrapper, der aus einer Stream-URL oder lokalen
Datei zwei parallele PCM-Ströme aus demselben Prozess liefert: Mono
(s16le, pipe:1) für die Analyse-Pipeline (VAD/Heuristik/Fingerprint/STT)
und Stereo (s16le, zusätzliche Pipe) fürs tatsächliche Playback/Icecast-
Encoding. Ein Prozess statt zwei, damit der Stream nicht doppelt geholt
werden muss.

Eigenständiges Modul (seit 2026-08-21, vorher Teil von
radiosabbelnich.py): sowohl der Hauptloop als auch der Hintergrund-
Detector für das Werbeblock-Vorbuffering (siehe ad_skip_prebuffer.py)
brauchen dieselbe Klasse, ohne dass ad_skip_prebuffer.py radiosabbelnich.py
importieren müsste (das gäbe einen Zirkelimport, sobald der Hauptloop
seinerseits ad_skip_prebuffer.py einbindet). Reine Stream-Mechanik hier
drin — kein Zugriff auf SwitcherState/Hauptloop-Zustand, kein
Ausgabe-/Wiedergabe-Handling (das macht der Output, siehe
radiosabbelnich.py)."""

import collections
import logging
import os
import select
import subprocess
import threading
import time

import numpy as np

import now_playing

log = logging.getLogger("radiozapper")

STREAM_READ_TIMEOUT = 8.0    # max. Wartezeit pro Analysefenster, bevor eine Quelle als tot gilt
                              # (verhindert, dass ein hängender Sender den Loop für immer blockiert)


class StreamSource:
    """Startet ffmpeg für eine Stream-URL und liefert zwei parallele PCM-Ströme
    aus demselben Prozess: Mono (s16le, pipe:1) für die Analyse-Pipeline
    (VAD/Heuristik/Fingerprint) und Stereo (s16le, zusätzliche Pipe) fürs
    tatsächliche Playback/Icecast-Encoding. Ein Prozess statt zwei, damit der
    Stream nicht doppelt geholt werden muss. Kümmert sich NICHT um
    Ausgabe/Wiedergabe — das macht der Output."""

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        self.proc = None
        self._stereo_read_fd = None
        # Nur wenn Python den Stream selbst liest (reads_titles, siehe
        # now_playing.py): der zur laufenden Verbindung gehörende Song. Wandert beim Befördern eines
        # Vorpuffers mit der Quelle mit.
        self.song = None
        self.radio_text = None  # roher StreamTitle, reine Anzeige
        self._feed_stop = None
        self.reads_titles = False
        self._url = None
        self._needs_direct = False
        self._errors = collections.deque(maxlen=3)
        self._error_thread = None

    def start(self, url: str, realtime: bool = False, direct: bool = False):
        """`realtime=True` fügt ffmpegs `-re` ein (Input in "nativer"
        Wall-Clock-Geschwindigkeit lesen, statt so schnell wie CPU/Disk
        erlauben). Für echte Radio-URLs unnötig und deshalb NICHT der
        Default: die sind durch die Netzwerk-Auslieferung beim Sender
        selbst schon in Echtzeit getaktet (das ist der Mechanismus, der
        den ganzen Hauptloop auf ~1 Analysefenster/Sekunde hält, ohne dass
        radiosabbelnich.py selbst irgendwo bremst).

        PFLICHT dagegen für lokale Dateien (siehe news_break.py/
        Nachrichten-Pause): ohne -re dekodiert ffmpeg eine lokale Datei so
        schnell wie möglich — ein 35s-Clip landet dann in
        Sekundenbruchteilen komplett in den Ausgabe-Pipes, statt über
        seine echte Spieldauer verteilt zu werden (gemessen: 35s Audio in
        0,1s statt 35s Wall-Clock ohne -re; mit -re exakt 35s)."""
        self.stop()
        self._url = url
        self._needs_direct = False
        in_stream_titles = not realtime and not direct and now_playing.can_feed(url)
        self.reads_titles = in_stream_titles
        stereo_read_fd, stereo_write_fd = os.pipe()
        os.set_inheritable(stereo_write_fd, True)
        cmd = ["ffmpeg", "-loglevel", "error"]
        if realtime:
            cmd += ["-re"]
        cmd += [
            "-i", "pipe:0" if in_stream_titles else url,
            "-map", "0:a", "-f", "s16le", "-acodec", "pcm_s16le",
            "-ar", str(self.sample_rate), "-ac", "1",
            "pipe:1",
            "-map", "0:a", "-f", "s16le", "-acodec", "pcm_s16le",
            "-ar", str(self.sample_rate), "-ac", "2",
            f"pipe:{stereo_write_fd}",
        ]
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE if in_stream_titles else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            pass_fds=(stereo_write_fd,),
        )
        os.close(stereo_write_fd)
        self._stereo_read_fd = stereo_read_fd
        self._errors = collections.deque(maxlen=3)
        self._error_thread = threading.Thread(target=self._read_errors, daemon=True,
                                              args=(self.proc.stderr, self._errors), name="ffmpeg-err")
        self._error_thread.start()
        if in_stream_titles:
            self._start_feed(url, self.proc.stdin)

    @staticmethod
    def _read_errors(pipe, errors):
        """Leert ffmpegs stderr laufend (eine volle Pipe würde ffmpeg und damit
        den Ton anhalten) und behält nur die letzten Zeilen."""
        with pipe:
            for line in iter(lambda: pipe.readline(1000), b""):
                errors.append(line.decode("utf-8", "replace").strip())

    def error_text(self) -> str | None:
        """Letzte ffmpeg-Meldungen der aktuellen oder eben beendeten Verbindung."""
        if self._error_thread and (self.proc is None or self.proc.poll() is not None):
            self._error_thread.join(timeout=0.2)  # letzte Zeilen noch einlesen
        return " | ".join(filter(None, list(self._errors))) or None

    def _start_feed(self, url: str, pipe):
        stop = self._feed_stop = threading.Event()

        def publish(song):
            # Nach stop()/start() darf der alte Thread nichts mehr überschreiben.
            if not stop.is_set():
                self.song = song

        def refine(song):
            refined = now_playing.with_duration(url, song)
            if self.song is song:
                publish(refined)

        order = now_playing.stream_order(url)

        def on_fallback():
            if not stop.is_set():
                self._needs_direct = True

        def on_title(raw, icy_name):
            song = now_playing.song_from_stream_title(raw, icy_name, time.time(), order)
            if not stop.is_set():
                self.radio_text = raw
            publish(song)
            if song:  # eigener Thread: die Abfrage darf das Audio nicht anhalten
                threading.Thread(target=refine, args=(song,), daemon=True).start()

        threading.Thread(target=now_playing.feed,
                         args=(url, pipe, on_title, stop.is_set, on_fallback),
                         daemon=True, name="icy-feed").start()

    def read_window(self, seconds: float, timeout: float = STREAM_READ_TIMEOUT):
        """Wie _read_window(); schaltet unbemerkt auf "ffmpeg liest selbst" um,
        wenn Python den Stream nicht lesen konnte."""
        mono, stereo = self._read_window(seconds, timeout)
        if not mono.size and self._needs_direct:
            log.info("🔌 Stream wird von ffmpeg direkt gelesen (ohne Titel aus dem Stream): %s", self._url)
            self.start(self._url, direct=True)
            mono, stereo = self._read_window(seconds, timeout)
        return mono, stereo

    def _read_window(self, seconds: float, timeout: float):
        """Liest ein Analysefenster aus beiden Pipes parallel (via select),
        damit keine Pipe volllaufen und ffmpeg blockieren kann, während wir
        auf die andere warten. Gibt (mono, stereo) als int16-Arrays zurück;
        stereo ist interleaved (L,R,L,R,...).

        Gibt spätestens nach `timeout` Sekunden zurück, auch wenn das
        Fenster noch nicht voll ist (z.B. weil die Quelle nicht antwortet
        oder eine Station nie eine Verbindung zustande bringt) — sonst
        blockiert eine tote Quelle den kompletten Hauptloop für immer,
        inklusive manuellem Umschalten auf einen anderen Sender."""
        n_samples = int(self.sample_rate * seconds)
        mono_fd = self.proc.stdout.fileno()
        stereo_fd = self._stereo_read_fd
        targets = {mono_fd: n_samples * 2, stereo_fd: n_samples * 2 * 2}
        buffers = {mono_fd: b"", stereo_fd: b""}
        remaining = {mono_fd, stereo_fd}

        deadline = time.monotonic() + timeout
        while remaining:
            time_left = deadline - time.monotonic()
            if time_left <= 0:
                break
            ready, _, _ = select.select(list(remaining), [], [], time_left)
            if not ready:
                break  # Timeout, keine Daten mehr angekommen
            for fd in ready:
                need = targets[fd] - len(buffers[fd])
                chunk = os.read(fd, need)
                if not chunk:
                    remaining.discard(fd)
                    continue
                buffers[fd] += chunk
                if len(buffers[fd]) >= targets[fd]:
                    remaining.discard(fd)

        mono = np.frombuffer(buffers[mono_fd], dtype=np.int16)
        stereo = np.frombuffer(buffers[stereo_fd], dtype=np.int16)
        return mono, stereo

    def stop(self):
        if self._feed_stop:
            self._feed_stop.set()
            self._feed_stop = None
        self.song = None
        self.radio_text = None
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None
        if self._stereo_read_fd is not None:
            try:
                os.close(self._stereo_read_fd)
            except OSError:
                pass
            self._stereo_read_fd = None
