# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
gaps.py — Lückenprüfung: Stille und Aussetzer des laufenden Senders messen.

Rechnet nur im Speicher und ohne eigene Audio-Analyse: der Hauptloop reicht
die 100-ms-Pegel herein, die er fürs VU-Meter ohnehin bestimmt. Fertige Lücken
gehen über `record` an stats.StationStats, das sie im eigenen Thread schreibt.

Drei Arten, damit ein Netzproblem nicht wie Sendestille aussieht:
  silence   Ton kommt an, liegt aber unter der Schwelle
  dead_air  dasselbe so lange, dass der Totluft-Watchdog weiterschaltet
  dropout   es kommt nichts (oder nur ein Teil des Fensters) an
"""

KINDS = ("silence", "dead_air", "dropout")


class GapDetector:
    def __init__(self, record):
        """record(station, kind, Beginn, Sekunden, listener)"""
        self._record = record
        self._station = None
        self._listener = False
        self._last_end = None  # Ende des letzten vollständigen Fensters
        self._quiet = 0.0      # Sekunden Stille am Stück
        self._quiet_since = None
        self._min_seconds = 0.0
        self._dropout_until = None

    def _enter(self, station: dict, listener: bool, now: float, seconds: float):
        # Der Hauptloop wechselt an vielen Stellen den Sender. Statt jede
        # einzelne zu melden, fällt der Wechsel hier an der id auf.
        if self._station is None or self._station["id"] != station["id"]:
            self.finish()
            self._last_end = now - seconds
        self._station, self._listener = station, listener

    def window(self, station: dict, levels: list, seconds: float, listener: bool,
               now: float, cfg: dict):
        """Ein vollständiges Fenster: `levels` sind gleich lange Teilstücke in
        dBFS, `now` ist das Ende des Fensters."""
        self._enter(station, listener, now, seconds)
        self._close_dropout(now - seconds)
        self._min_seconds = cfg["min_seconds"]
        step = seconds / len(levels)
        for i, level in enumerate(levels):
            if level < cfg["threshold_dbfs"]:
                if not self._quiet:
                    self._quiet_since = now - seconds + i * step
                self._quiet += step
            else:
                self._close_quiet()
        self._last_end = now

    def missing(self, station: dict, listener: bool, now: float):
        """Es kam nichts oder nur ein unvollständiges Fenster an."""
        self._enter(station, listener, now, 0.0)
        self._close_quiet()
        self._dropout_until = now

    def dead_air(self, seconds: float):
        """Der Totluft-Watchdog hat zugeschlagen. Er misst mit eigener
        Schwelle, deshalb zählt mindestens seine Dauer."""
        length = max(self._quiet, seconds)
        begin = self._quiet_since if self._quiet >= seconds else self._last_end - length
        self._quiet = 0.0
        self._record(self._station, "dead_air", begin, length, self._listener)
        self.finish()

    def finish(self):
        """Senderwechsel, Nachrichten-Pause, Musik-Modus, Programmende. Eine
        angefangene Lücke zählt mit dem, was bis hier gemessen wurde."""
        self._close_quiet()
        self._close_dropout(self._dropout_until)
        self._station = None

    def _close_quiet(self):
        # Kleiner Zuschlag: zehnmal 0,1 s ergibt als float knapp unter 1,0.
        if self._quiet and self._quiet + 1e-6 >= self._min_seconds:
            self._record(self._station, "silence", self._quiet_since, self._quiet, self._listener)
        self._quiet = 0.0

    def _close_dropout(self, end):
        if self._dropout_until is not None:
            # Der erste Lesevorgang nach einem Aussetzer kann aufgestaute Daten
            # schneller liefern, als sie dauern: nie kürzer als schon gemessen.
            end = max(end, self._dropout_until)
            if end > self._last_end:
                self._record(self._station, "dropout", self._last_end, end - self._last_end,
                             self._listener)
        self._dropout_until = None
