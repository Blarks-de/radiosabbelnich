# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
trailer.py — Trailer aus ZAPPEN-Aufnahmen lernen und wiedererkennen.

Ablauf: zap_recorder.py nimmt auf, scripts/trailer_pruefung.py (Host) lässt eine
KI Kategorie, Anfang und Ende bestimmen, der Nutzer bestätigt auf /trailer. Erst
das Ja legt einen Fingerprint an, und zwar in einer eigenen Datenbank: die
gelernten Samples in fingerprints.db bleiben unberührt.

PROBEBETRIEB: TrailerWatch vergleicht den laufenden Sender und notiert Treffer.
Umgeschaltet wird nicht. Erst anhand dieser Treffer lässt sich THRESHOLD festlegen.

Zwei Datenbanken, damit jede nur einen Schreiber hat: trailer.db gehört dem
Container, gemini.db dem Skript auf dem Host (der Container liest nur).
"""

import json
import logging
import os
import queue
import re
import sqlite3
import subprocess
import threading
import time
import zlib
from collections import Counter, defaultdict, deque

import numpy as np

import fingerprint
import zap_recorder

log = logging.getLogger("trailer")

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trailer")
DB_NAME, ANSWERS_NAME = "trailer.db", "gemini.db"
RATE = 44100

# VORLÄUFIG, noch nicht an echten Trailern kalibriert. Gemessen am 2026-12-29:
# 255 fremde Songs kamen höchstens auf 26 Punkte.
THRESHOLD = 40
# Ab hier wird notiert, damit sich THRESHOLD beurteilen lässt.
NOTE_FROM = 25
FINGERPRINT_SECONDS = 5.0    # Anfang des Trailers, der gelernt wird
CLIP_SECONDS = 8.0           # zum Nachhören
MIN_HASHES = 60              # sonst zu leise oder zu eintönig
QUERY_WINDOWS = 3            # verglichen werden die letzten 3 s, jede Sekunde
RING_WINDOWS = 12
HIT_SECONDS = 8.0            # so lange nach dem ersten Treffer zählt alles zu ihm
MAX_HITS = 200               # Aufnahme je Treffer rund 0,6 MB
BLIND_MARKS = 20             # bis dahin bleibt die KI-Antwort verdeckt

CATEGORIES = ("trailer", "werbung", "jingle", "gesabbel", "musik", "unsicher")
LEARNABLE = ("trailer", "werbung", "jingle")  # nur das wird vorgeschlagen, nie Musik
_NAME = re.compile(r"[a-z0-9_-]{1,90}\.flac")


# -- Ton ------------------------------------------------------------------

def decode(path: str, start: float = 0.0, seconds: float = None) -> np.ndarray:
    # -ss hinter -i: genau statt schnell, die Aufnahmen sind kurz.
    length = ["-t", f"{seconds:.3f}"] if seconds else []
    data = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ss", f"{start:.3f}", *length, "-f", "s16le",
                           "-ar", str(RATE), "-ac", "1", "-"], stdin=subprocess.DEVNULL, capture_output=True,
                          check=True, timeout=60).stdout
    return np.frombuffer(data, dtype=np.int16)


def skip_silence(pcm: np.ndarray) -> int:
    """Erster Block (20 ms) über -50 dBFS, in Samples."""
    size = RATE // 50
    blocks = pcm[:pcm.size // size * size].reshape(-1, size).astype(np.float64)
    loud = np.nonzero(np.sqrt((blocks ** 2).mean(axis=1)) > 32768 * 10 ** (-50 / 20))[0] if blocks.size else []
    return int(loud[0]) * size if len(loud) else 0


def snap(pcm: np.ndarray, start: float, reach: float = 3.0) -> float:
    """Der deutlichste Wechsel von Pegel oder Klang höchstens `reach` s neben
    `start`: die Zeitangaben der KI sind nur ungefähr."""
    hop, context = RATE // 20, 10  # 50 ms, verglichen werden je 0,5 s davor und danach
    frames = pcm.size // hop
    if frames < 2 * context + 1:
        return start
    blocks = pcm[:frames * hop].reshape(frames, hop).astype(np.float64) / 32768
    spectrum = np.abs(np.fft.rfft(blocks * np.hanning(hop), axis=1))
    edges = np.unique(np.geomspace(3, spectrum.shape[1] - 1, 25).astype(int))
    bands = 20 * np.log10(np.add.reduceat(spectrum, edges[:-1], axis=1) + 1e-3)
    sums = np.vstack([np.zeros(bands.shape[1]), np.cumsum(bands, axis=0)])
    first = max(context, int((start - reach) * 20))
    last = min(frames - context, int((start + reach) * 20))
    if last <= first:
        return start
    at = np.arange(first, last + 1)
    change = np.abs(sums[at + context] - 2 * sums[at] + sums[at - context]).mean(axis=1)
    return float(at[int(change.argmax())]) / 20


# -- Wiedererkennen --------------------------------------------------------

class Index:
    def __init__(self, trailers: list):
        """trailers: [(id, [(Hash, Versatz)])]"""
        self._entries = defaultdict(list)
        for trailer_id, hashes in trailers:
            for value, offset in hashes:
                self._entries[value].append((trailer_id, offset))

    def __bool__(self):
        return bool(self._entries)

    def best(self, pcm: np.ndarray) -> tuple:
        """-> (Trailer-ID oder None, Punkte): wie viele Merkmale mit demselben
        Zeitversatz passen, dasselbe Maß wie in fingerprint.py."""
        votes = Counter()
        for value, offset in fingerprint.fingerprint_clip(pcm, RATE):
            for trailer_id, at in self._entries.get(value, ()):
                votes[(trailer_id, at - offset)] += 1
        if not votes:
            return None, 0
        (trailer_id, _), score = votes.most_common(1)[0]
        return trailer_id, score


class TrailerWatch:
    """Hört den laufenden Sender mit. Der Hauptloop reicht nur Fenster herein,
    gerechnet wird im eigenen Thread; kommt er nicht nach, fällt etwas weg."""

    def __init__(self, sample_rate: int, folder: str = None):
        self.folder = folder or FOLDER
        self.broken = sample_rate != RATE
        self._index = None
        self._queue = queue.Queue(maxsize=5)
        self._reload = threading.Event()
        self._reload.set()
        self._ring, self._key = deque(maxlen=RING_WINDOWS), None
        self._hit = None
        self._thread = threading.Thread(target=self._work, daemon=True, name="trailer")
        self._thread.start()

    def window(self, key, station_name: str, pcm: np.ndarray, now: float):
        if self.broken or (not self._index and not self._reload.is_set()):
            return  # noch kein Trailer bestätigt
        try:
            self._queue.put_nowait((key, station_name, pcm, now))
        except queue.Full:
            pass

    def reload(self):
        self._reload.set()

    def close(self):
        try:
            self._queue.put(None, timeout=1)
        except queue.Full:
            return
        self._thread.join(timeout=5)

    def _work(self):
        while (job := self._queue.get()) is not None:
            try:
                if self._reload.is_set():
                    self._reload.clear()
                    self._load()
                if self._index:
                    self._step(*job)
            except Exception:
                self.broken = True
                log.exception("⚠ Trailer-Vergleich nach einem Fehler abgeschaltet.")
                return

    def _load(self):
        if not os.path.exists(os.path.join(self.folder, DB_NAME)):
            self._index = Index([])
            return
        with TrailerDB(self.folder) as db:
            trailers = db.fingerprints()
        self._index = Index(trailers)
        if trailers:
            log.info("🎬 Trailer-Vergleich im Probebetrieb: %d Trailer, umgeschaltet wird nicht.", len(trailers))

    def _step(self, key, station_name: str, pcm: np.ndarray, now: float):
        if key != self._key:
            self._finish()
            self._ring.clear()
            self._key = key
        self._ring.append(pcm)
        if self._hit and now - self._hit["ts"] >= HIT_SECONDS:
            self._finish()
        if len(self._ring) < QUERY_WINDOWS:
            return
        trailer_id, score = self._index.best(np.concatenate(list(self._ring)[-QUERY_WINDOWS:]))
        if score < NOTE_FROM:
            return
        if self._hit is None:
            self._hit = {"ts": now, "station_name": station_name, "trailer_id": trailer_id, "score": score}
        elif score > self._hit["score"]:
            self._hit.update(trailer_id=trailer_id, score=score)

    def _finish(self):
        hit, self._hit = self._hit, None
        if hit is None:
            return
        log.info("🎬 Trailer #%d auf '%s' erkannt, %d Punkte (Schwelle %d) — Probebetrieb, kein Umschalten.",
                 hit["trailer_id"], hit["station_name"], hit["score"], THRESHOLD)
        with TrailerDB(self.folder) as db:
            db.add_hit(hit, list(self._ring))


# -- Datenbank -------------------------------------------------------------

def load_recordings(folder: str) -> list:
    """ZAPPEN-Aufnahmen, neueste zuerst, nur mit vorhandener Datei."""
    path = os.path.join(folder, zap_recorder.DB_NAME)
    if not os.path.isfile(path):
        return []
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM recordings ORDER BY ts DESC")]
    finally:
        conn.close()
    return [r for r in rows if os.path.isfile(os.path.join(folder, r["name"]))]


def load_answers(folder: str) -> dict:
    """Aufnahme -> erste Antwort der KI."""
    path = os.path.join(folder, ANSWERS_NAME)
    if not os.path.isfile(path):
        return {}
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    try:
        return {name: {"category": category, "start": start, "end": end, "reason": reason}
                for name, category, start, end, reason in conn.execute(
                    "SELECT name, category, COALESCE(snapped, start), end, reason FROM answers"
                    " WHERE run = 1 AND truth IS NULL ORDER BY ts")}
    finally:
        conn.close()


class TrailerDB:
    """Kurzlebig, je Anfrage oder Treffer eine Verbindung (mehrere Threads)."""

    def __init__(self, folder: str = None, recordings: str = None):
        self.folder = folder or FOLDER
        self.recordings = recordings or zap_recorder.FOLDER
        os.makedirs(self.folder, exist_ok=True)
        self.conn = sqlite3.connect(os.path.join(self.folder, DB_NAME), timeout=10)
        self.conn.row_factory = sqlite3.Row
        with self.conn:
            self.conn.execute("CREATE TABLE IF NOT EXISTS marks (name TEXT PRIMARY KEY, start REAL, ts REAL NOT NULL)")
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS trailers (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,"
                " station_name TEXT NOT NULL, start REAL NOT NULL, ts REAL NOT NULL, hashes BLOB NOT NULL)")
            self.conn.execute(
                "CREATE TABLE IF NOT EXISTS hits (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL,"
                " trailer_id INTEGER NOT NULL, station_name TEXT NOT NULL, score INTEGER NOT NULL, correct INTEGER)")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.conn.close()

    def _path(self, kind: str, number: int) -> str:
        folder = os.path.join(self.folder, kind)
        os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, f"{number}.flac")

    def _delete_file(self, kind: str, number: int):
        try:
            os.remove(self._path(kind, number))
        except FileNotFoundError:
            pass

    def fingerprints(self) -> list:
        return [(row["id"], json.loads(zlib.decompress(row["hashes"])))
                for row in self.conn.execute("SELECT id, hashes FROM trailers")]

    def mark(self, name, start):
        """Entscheidung zu einer Aufnahme: `start` in Sekunden oder None für
        "kein Trailer". Wirft ValueError mit dem Schlüssel des Fehlertextes."""
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            raise ValueError("invalid")
        recording = next((r for r in load_recordings(self.recordings) if r["name"] == name), None)
        if recording is None:
            raise ValueError("gone")
        if start is None:
            self._save_mark(name, None)
            return
        if isinstance(start, bool) or not isinstance(start, (int, float)) or not 0 <= start < recording["duration"]:
            raise ValueError("invalid")
        pcm = decode(os.path.join(self.recordings, name), start)
        pcm = pcm[skip_silence(pcm):]
        hashes = fingerprint.fingerprint_clip(pcm[:int(FINGERPRINT_SECONDS * RATE)], RATE)
        if len(hashes) < MIN_HASHES:
            raise ValueError("quiet")
        self._save_mark(name, float(start))
        # Derselbe Trailer aus einer zweiten Aufnahme: einmal gelernt reicht.
        if Index(self.fingerprints()).best(pcm[:int(FINGERPRINT_SECONDS * RATE)])[1] >= THRESHOLD:
            return
        with self.conn:
            number = self.conn.execute(
                "INSERT INTO trailers (name, station_name, start, ts, hashes) VALUES (?, ?, ?, ?, ?)",
                (name, recording["station_name"], float(start), time.time(),
                 zlib.compress(json.dumps(hashes).encode()))).lastrowid
            zap_recorder.write_flac(self._path("clips", number), [pcm[:int(CLIP_SECONDS * RATE)]], RATE)

    def _save_mark(self, name: str, start):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO marks VALUES (?, ?, ?)", (name, start, time.time()))

    def remove(self, number):
        if type(number) is not int:
            raise ValueError("invalid")
        with self.conn:
            hits = [row[0] for row in self.conn.execute("SELECT id FROM hits WHERE trailer_id = ?", (number,))]
            self.conn.execute("DELETE FROM hits WHERE trailer_id = ?", (number,))
            self.conn.execute("DELETE FROM trailers WHERE id = ?", (number,))
        self._delete_file("clips", number)
        for hit in hits:
            self._delete_file("hits", hit)

    def add_hit(self, hit: dict, windows: list):
        with self.conn:
            number = self.conn.execute(
                "INSERT INTO hits (ts, trailer_id, station_name, score) VALUES (?, ?, ?, ?)",
                (hit["ts"], hit["trailer_id"], hit["station_name"], hit["score"])).lastrowid
            old = [row[0] for row in self.conn.execute("SELECT id FROM hits WHERE id <= ?", (number - MAX_HITS,))]
            self.conn.execute("DELETE FROM hits WHERE id <= ?", (number - MAX_HITS,))
        for number_old in old:
            self._delete_file("hits", number_old)
        try:
            zap_recorder.write_flac(self._path("hits", number), windows, RATE)
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("⚠ Ton zum Trailer-Treffer nicht geschrieben: %s", e)

    def rate_hit(self, number, correct):
        if type(number) is not int or type(correct) is not bool:
            raise ValueError("invalid")
        with self.conn:
            self.conn.execute("UPDATE hits SET correct = ? WHERE id = ?", (correct, number))

    def build(self) -> dict:
        """Alles für die Seite. Solange die Genauigkeit der KI noch zu messen
        ist, bleibt ihre Antwort draußen: sonst setzt niemand unvoreingenommen
        seine eigene Marke."""
        marks = {row["name"]: row["start"] for row in self.conn.execute("SELECT name, start FROM marks")}
        marked = sum(start is not None for start in marks.values())
        blind = marked < BLIND_MARKS
        answers = load_answers(self.folder)
        recordings = []
        for row in load_recordings(self.recordings):
            if row["name"] in marks:
                continue
            answer = answers.get(row["name"])
            recordings.append({
                "name": row["name"][:-len(".flac")], "ts": row["ts"], "station_name": row["station_name"],
                "duration": row["duration"], "pressed_at": row["sent_at"] if row["heard_at"] is None else row["heard_at"],
                "answer": None if blind else answer, "suggested": blind or not answer or answer["category"] in LEARNABLE})
        trailers = [dict(row) for row in self.conn.execute(
            "SELECT id, station_name, ts, start FROM trailers ORDER BY id DESC")]
        hits = [dict(row) for row in self.conn.execute("SELECT * FROM hits ORDER BY id DESC")]
        for hit in hits:
            hit["correct"] = None if hit["correct"] is None else bool(hit["correct"])
        return {"recordings": recordings, "trailers": trailers, "hits": hits, "blind": blind, "marked": marked,
                "blind_marks": BLIND_MARKS, "threshold": THRESHOLD}
