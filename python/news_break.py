#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
news_break.py — "Nachrichten-Pause": zur vollen und halben Stunde
verlesen praktisch alle Radiosender Nachrichten. Statt dessen spielt
RadioSabbelNich für ein kurzes, konfigurierbares Zeitfenster eine zufällige
MP3 aus lokalen Ordnern (z.B. ein SMB-Mount mit eigenen Jingles/
Musikstücken, siehe news_folders.py) statt eines Radiosenders.

Reine Domänenlogik hier drin — KEIN Zugriff auf StreamSource/SwitcherState/
den Hauptloop-Zustand. Der Hauptloop (radiosabbelnich.py) entscheidet anhand
von active_slot(), ob gerade ein Fenster läuft, und holt sich bei Bedarf
einen Titel aus news_folders.py; alles Audio-Routing (Sender pausieren, MP3
abspielen, zurückschalten) bleibt bewusst dort, weil dort schon die
gesamte Switch-Infrastruktur (switch_to_station() etc.) existiert, die
hier nicht dupliziert werden soll.
"""

from datetime import datetime, timedelta


def _nearest_half_hour(now: datetime) -> datetime:
    """Die näher gelegene der drei Kandidaten-Grenzen: die volle Stunde
    davor, :30 dieser Stunde, oder die volle Stunde danach."""
    base = now.replace(minute=0, second=0, microsecond=0)
    candidates = (base, base + timedelta(minutes=30), base + timedelta(hours=1))
    return min(candidates, key=lambda c: abs((c - now).total_seconds()))


def active_slot(cfg: dict, now: datetime = None) -> str | None:
    """Liefert eine stabile Kennung ("Slot-ID") für das aktuell laufende
    Nachrichten-Pause-Fenster, oder None, falls gerade keins aktiv ist.

    Die Slot-ID ist dieselbe über die gesamte Fensterdauer (die
    nächstgelegene :00/:30 als ISO-Zeitstempel) — der Hauptloop merkt
    sich pro Slot, ob er schon bedient wurde (MP3 zu Ende, Fenster
    abgelaufen, Nutzer hat manuell weggeschaltet: in jedem Fall wird
    derselbe Slot nicht ein zweites Mal bedient, siehe
    news_break_served_slot in radiosabbelnich.py)."""
    if not cfg.get("enabled"):
        return None
    now = now or datetime.now()

    hours = cfg.get("enabled_hours")
    if hours and not (hours[0] <= now.hour < hours[1]):
        return None

    window = float(cfg.get("window_minutes") or 0)
    if window <= 0:
        return None

    slot = _nearest_half_hour(now)
    if abs((slot - now).total_seconds()) <= window * 60:
        return slot.isoformat()
    return None
