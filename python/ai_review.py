# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
ai_review.py — Testlauf "KI prüft Samples": Auswahl, Ampel, Auswertung.

Gemeinsame Logik für scripts/ki_pruefung.py (Host, spricht mit der KI) und die
Testseite /ki-test (Container, sammelt die Urteile des Nutzers). Beide teilen
sich data/ki_test/ki_test.db; die Fingerprint-Datenbank fasst hier nichts an.

Blindtest: rows_for_page() gibt für noch nicht bewertete Samples weder
KI-Urteil noch Erkennungsart heraus. Das passiert hier und nicht im Browser,
sonst stünde die Lösung in der Antwort des Servers.
"""

import json
import os
import random
import sqlite3
import time
from collections import Counter

import sample_recorder

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ki_test")
DB_NAME = "ki_test.db"
AUDIO_FOLDER = "auswahl"

SPEECH_CATEGORIES = ("werbung", "gesabbel", "jingle")
CATEGORIES = SPEECH_CATEGORIES + ("musik", "unsicher")
RATINGS = ("speech", "music", "unknown")
GREEN, YELLOW, RED = "green", "yellow", "red"
COLORS = (RED, YELLOW, GREEN)  # Reihenfolge der Anzeige
# Vorgabe des Nutzers für den Test, nicht an echten Urteilen kalibriert.
DEFAULT_THRESHOLD = 85
MIN_PER_KIND = 10

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "kategorie": {"type": "string", "enum": list(CATEGORIES)},
        "sicherheit": {"type": "integer", "minimum": 0, "maximum": 100},
        "begruendung": {"type": "string"},
    },
    "required": ["kategorie", "sicherheit", "begruendung"],
    "additionalProperties": False,
}


def parse_answer(text: str) -> dict:
    """Antwort der KI streng prüfen. ValueError bei allem, was nicht passt:
    ein geratenes Urteil wäre schlimmer als ein fehlendes."""
    try:
        data = json.loads(text)
    except (TypeError, json.JSONDecodeError):
        raise ValueError("kein gültiges JSON") from None
    if not isinstance(data, dict) or set(data) != set(ANSWER_SCHEMA["required"]):
        raise ValueError("falsche Felder")
    category, confidence, reason = data["kategorie"], data["sicherheit"], data["begruendung"]
    if category not in CATEGORIES:
        raise ValueError("unbekannte Kategorie")
    # bool ist in Python ein int, 85.0 dagegen dasselbe wie 85.
    if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 100 or confidence != int(confidence)):  # erst der Bereich: inf, nan
        raise ValueError("Sicherheit ist keine ganze Zahl von 0 bis 100")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Begründung fehlt")
    return {"category": category, "confidence": int(confidence), "reason": reason.strip()[:500]}


def traffic_light(category: str, confidence: int, threshold: int = DEFAULT_THRESHOLD) -> str:
    if confidence >= threshold:
        if category in SPEECH_CATEGORIES:
            return GREEN
        if category == "musik":
            return RED
    return YELLOW


def is_hit(category: str, rating: str):
    """None, wenn der Nutzer sich nicht festgelegt hat. "unsicher" ist kein Treffer."""
    if rating == "unknown":
        return None
    return category in (SPEECH_CATEGORIES if rating == "speech" else ("musik",))


def select(recordings: list, count: int, rng=random) -> list:
    """Zufällig, aber gemischt: möglichst viele "nicht umgeschaltet", von den
    anderen Arten je mindestens MIN_PER_KIND; jeweils zuerst Sender, die noch
    selten dran waren. Jedes Sample höchstens einmal."""
    pool = list(recordings)
    rng.shuffle(pool)
    pool = list({r["clip_id"]: r for r in pool}.values())
    by_kind = {kind: [r for r in pool if r["kind"] == kind] for kind in sample_recorder.KINDS}
    others = [k for k in sample_recorder.KINDS if k != sample_recorder.NEW_KEPT]
    quota = {k: min(MIN_PER_KIND, len(by_kind[k])) for k in others}
    quota[sample_recorder.NEW_KEPT] = min(len(by_kind[sample_recorder.NEW_KEPT]),
                                          count - sum(quota.values()))
    while sum(quota.values()) < count:
        free = [k for k in others if quota[k] < len(by_kind[k])]
        if not free:
            break
        quota[min(free, key=quota.get)] += 1

    chosen, used = [], Counter()
    for kind in sample_recorder.KINDS:
        for _ in range(quota[kind]):
            pick = min(by_kind[kind], key=lambda r: used[r["station_id"]])
            by_kind[kind].remove(pick)
            used[pick["station_id"]] += 1
            chosen.append(pick)
    rng.shuffle(chosen)
    return chosen


class ReviewDB:
    """Kurzlebig öffnen und schließen: Skript und Webserver greifen beide zu."""

    def __init__(self, folder: str = FOLDER, create: bool = False):
        self.folder = folder
        path = os.path.join(folder, DB_NAME)
        if not create and not os.path.isfile(path):
            raise FileNotFoundError(path)
        self.conn = sqlite3.connect(path, timeout=10)
        self.conn.row_factory = sqlite3.Row
        if create:
            self.conn.executescript("""
                CREATE TABLE IF NOT EXISTS samples (
                    id INTEGER PRIMARY KEY, file TEXT NOT NULL, ts REAL NOT NULL,
                    station_id TEXT NOT NULL, station_name TEXT NOT NULL, clip_id INTEGER NOT NULL,
                    kind TEXT NOT NULL, duration REAL NOT NULL, sample_start REAL NOT NULL,
                    sample_end REAL NOT NULL, rating TEXT, rated_at REAL);
                CREATE TABLE IF NOT EXISTS ai_results (
                    id INTEGER PRIMARY KEY, sample_id INTEGER NOT NULL, model TEXT NOT NULL,
                    ts REAL NOT NULL, category TEXT, confidence INTEGER, reason TEXT, error TEXT,
                    input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, cost_usd REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.conn.close()

    def add_samples(self, rows: list):
        with self.conn:
            self.conn.executemany(
                "INSERT INTO samples (file, ts, station_id, station_name, clip_id, kind, duration,"
                " sample_start, sample_end) VALUES (:name, :ts, :station_id, :station_name, :clip_id,"
                " :kind, :duration, :sample_start, :sample_end)", rows)

    def samples(self) -> list:
        return [dict(r) for r in self.conn.execute("SELECT * FROM samples ORDER BY id")]

    def unchecked(self, model: str) -> list:
        """Was dieses Modell noch nicht erfolgreich beurteilt hat."""
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM samples WHERE id NOT IN"
            " (SELECT sample_id FROM ai_results WHERE model = ? AND error IS NULL) ORDER BY id", (model,))]

    def add_result(self, sample_id: int, model: str, usage: dict, answer: dict = None, error: str = None):
        answer = answer or {}
        with self.conn:
            self.conn.execute(
                "INSERT INTO ai_results (sample_id, model, ts, category, confidence, reason, error,"
                " input_tokens, output_tokens, cost_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sample_id, model, time.time(), answer.get("category"), answer.get("confidence"),
                 answer.get("reason"), error, usage["input_tokens"], usage["output_tokens"], usage["cost_usd"]))

    @property
    def threshold(self) -> int:
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'threshold'").fetchone()
        return int(row[0]) if row else DEFAULT_THRESHOLD

    @threshold.setter
    def threshold(self, value: int):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO meta VALUES ('threshold', ?)", (str(value),))

    def rate(self, sample_id: int, rating: str) -> bool:
        """Nur das erste Urteil zählt: danach ist das der KI bekannt."""
        if rating not in RATINGS:
            return False
        with self.conn:
            return self.conn.execute(
                "UPDATE samples SET rating = ?, rated_at = ? WHERE id = ? AND rating IS NULL",
                (rating, time.time(), sample_id)).rowcount == 1

    def audio_file(self, sample_id: int):
        row = self.conn.execute("SELECT file FROM samples WHERE id = ?", (sample_id,)).fetchone()
        return row and row[0]

    def rows_for_page(self) -> list:
        threshold = self.threshold
        latest = {r["sample_id"]: r for r in self.conn.execute(
            "SELECT * FROM ai_results WHERE error IS NULL ORDER BY id")}
        rows = []
        for s in self.samples():
            row = {k: s[k] for k in ("id", "ts", "station_name", "duration", "sample_start",
                                     "sample_end", "rating")}
            if s["rating"]:
                row["kind"] = s["kind"]
                ai = latest.get(s["id"])
                if ai:
                    row["ai"] = {k: ai[k] for k in ("category", "confidence", "reason", "model")}
                    row["ai"]["color"] = traffic_light(ai["category"], ai["confidence"], threshold)
            rows.append(row)
        return rows

    def build(self, stored_samples: int) -> dict:
        rows = self.rows_for_page()
        cost, checked = self.conn.execute(
            "SELECT COALESCE(SUM(cost_usd), 0), COUNT(DISTINCT CASE WHEN error IS NULL THEN sample_id END)"
            " FROM ai_results").fetchone()
        return {"samples": rows, "threshold": self.threshold, "summary": summarize(rows),
                "cost": {"usd": cost, "checked": checked, "stored": stored_samples,
                         "projected_usd": cost / checked * stored_samples if checked else None}}


def summarize(rows: list) -> dict:
    """Auswertung über alles, was Nutzer UND KI beurteilt haben."""
    hits = {key: {"hits": 0, "n": 0} for key in ("total",) + COLORS}
    false_green, false_red = [], []
    for row in rows:
        ai = row.get("ai")
        hit = is_hit(ai["category"], row["rating"]) if ai else None
        if hit is None:
            continue
        for key in ("total", ai["color"]):
            hits[key]["n"] += 1
            hits[key]["hits"] += hit
        if not hit and ai["color"] == GREEN:
            false_green.append(row["id"])
        elif not hit and ai["color"] == RED:
            false_red.append(row["id"])
    return {"hits": hits, "false_green": false_green, "false_red": false_red}
