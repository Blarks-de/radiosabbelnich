# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
rotation.py — in welcher Reihenfolge die Sender drankommen.

Fahrplan statt Zufall: eine feste Runde, in der jeder Sender (Gewicht + 1)-mal
steht, gleichmäßig verteilt und nie zweimal direkt hintereinander. Haben alle
Gewicht 0, ist die Runde genau die alphabetische Senderliste.

Gewichteter Zufall mit einer Sperre der zuletzt gespielten Sender wurde
verworfen: die Sperre deckelt gerade die hoch gewichteten Sender (simuliert mit
21 Sendern: Gewicht 9 kam nur 4,2- statt 10-mal so oft).

Außerdem hier: die Wiedergabe-Historie für "Zurück".
"""

import threading

MAX_WEIGHT = 9
HISTORY_LENGTH = 50


def weight_of(station: dict) -> int:
    """Gewicht eines Senders; alles Ungültige zählt als 0."""
    value = station.get("weight", 0)
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value if 0 <= value <= MAX_WEIGHT else 0


def build_cycle(stations: list) -> list:
    """Eine Runde als Liste von Sender-IDs. `stations` kommt alphabetisch."""
    if len(stations) < 2:
        return [s["id"] for s in stations]
    tickets = [weight_of(s) + 1 for s in stations]
    total = sum(tickets)
    # Mehr als jeder zweite Platz geht nicht, ohne sich zu wiederholen --
    # "nie zweimal hintereinander" gewinnt dann gegen das Gewicht.
    tickets = [min(k, total - k) for k in tickets]

    # Jeder Sender verteilt seine Plätze gleichmäßig über die Runde, versetzt
    # um seinen alphabetischen Rang. Bei lauter 1 ergibt das die Liste selbst.
    slots = sorted(
        ((turn + (rank + 0.5) / len(stations)) / k, rank, station["id"])
        for rank, (station, k) in enumerate(zip(stations, tickets))
        for turn in range(k)
    )
    cycle = [station_id for _, _, station_id in slots]

    # Restliche Doppelungen (auch über das Rundenende hinweg) auseinanderziehen.
    # Solange kein Sender mehr als die Hälfte hält, gibt es immer eine Lücke.
    while True:
        double = next((i for i in range(len(cycle)) if cycle[i] == cycle[i - 1]), None)
        if double is None:
            return cycle
        station_id = cycle.pop(double)
        length = len(cycle)
        same = [i for i, other in enumerate(cycle) if other == station_id]
        gaps = [i for i in range(length) if station_id not in (cycle[i], cycle[i - 1])]
        best = max(gaps, key=lambda g: min(min((i - g) % length, (g - 1 - i) % length)
                                           for i in same))
        cycle.insert(best, station_id)


class Rotation:
    """Fahrplan plus Position darin. Nur der Hauptloop bewegt die Position
    (sync()), der Webserver liest bloß."""

    def __init__(self):
        self._lock = threading.Lock()
        self._signature = None
        self._cycle = []
        self._pos = 0

    def update(self, stations: list, current_id) -> bool:
        """Neue Senderliste; True, wenn die Runde neu gebaut wurde."""
        signature = tuple((s["id"], weight_of(s)) for s in stations)
        with self._lock:
            if signature == self._signature:
                return False
            self._signature = signature
            self._cycle = build_cycle(stations)
            self._pos = self._cycle.index(current_id) if current_id in self._cycle else 0
            return True

    def _slot(self, current_id):
        """Platz des laufenden Senders: der gemerkte, sonst sein nächster."""
        length = len(self._cycle)
        for step in range(length):
            i = (self._pos + step) % length
            if self._cycle[i] == current_id:
                return i
        return None

    def sync(self, current_id):
        with self._lock:
            slot = self._slot(current_id)
            if slot is not None:
                self._pos = slot

    def candidates(self, current_id) -> list:
        """Alle Sender je einmal, in der Reihenfolge, in der sie ab jetzt
        drankommen; der laufende steht am Ende."""
        with self._lock:
            slot = self._slot(current_id)
            start = 0 if slot is None else slot + 1
            ordered = self._cycle[start:] + self._cycle[:start]
        result = list(dict.fromkeys(i for i in ordered if i != current_id))
        if slot is not None:
            result.append(current_id)
        return result

    def upcoming(self, current_id, count: int, skip=()) -> list:
        """Die nächsten `count` Sender zum Vorpuffern."""
        candidates = self.candidates(current_id)
        if count <= 0 or not candidates or candidates[-1] != current_id:
            return []
        return [i for i in candidates[:-1] if i not in skip][:count]


class History:
    """Tatsächlich gehörte Sender, jüngster hinten."""

    def __init__(self):
        self._lock = threading.Lock()
        self._entries = []
        self._back_target = None

    def note(self, station_id) -> bool:
        """Vom Hauptloop: dieser Sender läuft jetzt. True bei Änderung."""
        with self._lock:
            entries = self._entries
            if entries and entries[-1] == station_id:
                return False
            if station_id == self._back_target and station_id in entries:
                # Zurückgegangen: abschneiden statt anhängen, sonst pendelt
                # ein zweites "Zurück" wieder nach vorn.
                del entries[len(entries) - entries[::-1].index(station_id):]
            else:
                entries.append(station_id)
                del entries[:-HISTORY_LENGTH]
            self._back_target = None
            return True

    def previous(self, current_id, active_ids):
        with self._lock:
            return next((i for i in reversed(self._entries)
                         if i != current_id and i in active_ids), None)

    def back(self, current_id, active_ids):
        """Wie previous(), merkt sich den Schritt als Rückwärtsgang."""
        target = self.previous(current_id, active_ids)
        with self._lock:
            self._back_target = target
        return target
