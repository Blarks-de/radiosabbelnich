#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
update_check.py — prüft alle 24h gegen raw.githubusercontent.com, ob die dortige
VERSION-Datei (main-Branch) weiter ist als die im Container gebackene lokale
VERSION (siehe webui._VERSION_STRING), und reicht den Knopf "Jetzt
aktualisieren" an den Helfer auf dem Host weiter.

Installiert wird nie von hier aus und nie von selbst: ohne Knopfdruck passiert
nichts, und ohne eingerichteten Helfer (scripts/update_helper.sh) bleibt es beim
Hinweis auf ./radiosabbelnich.sh update.

Reine Domänenlogik ohne Zugriff auf StreamSource/SwitcherState, analog
zu resource_monitor.py/news_break.py -- der Radiobetrieb bekommt von
diesem Modul nichts mit, ein Fehler hier (kein Internet, GitHub down,
Rate-Limit, kaputtes VERSION-Format) bleibt lokal und wird nur leise
geloggt (siehe UpdateChecker._run()).
"""

import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("updatecheck")

REMOTE_VERSION_URL = "https://raw.githubusercontent.com/Blarks-de/radiosabbelnich/main/VERSION"
# Fest verlinkt statt aus einer Remote-JSON gelesen -- es gibt bewusst
# keine zweite Versionsdatei neben VERSION (siehe ARCHITECTURE.md), ein
# "was ist neu"-Link auf den CHANGELOG reicht für den Zweck hier völlig.
CHANGELOG_URL = "https://github.com/Blarks-de/radiosabbelnich/blob/main/CHANGELOG.md"

CHECK_INTERVAL_SECONDS = 24 * 3600
# Wie oft der Hintergrund-Thread aufwacht, um enabled/last_checked_at neu
# zu bewerten -- deutlich kürzer als CHECK_INTERVAL_SECONDS, damit ein
# Deaktivieren über die Config-Seite zeitnah wirkt (siehe UpdateChecker),
# statt bis zu 24h nachzuwirken.
_POLL_INTERVAL_SECONDS = 300
_HTTP_TIMEOUT_SECONDS = 10

_VERSION_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)")


def parse_version(text: str):
    """Extrahiert (major, minor, patch) aus dem SemVer-Präfix einer
    VERSION-Datei (Format "vMAJOR.MINOR.PATCH build ..."). None bei
    Nichttreffer statt Exception -- ein kaputtes/leeres Remote-Ergebnis
    ist ein Fehlerfall für den Aufrufer, kein Programmierfehler hier."""
    if not text:
        return None
    m = _VERSION_RE.match(text.strip())
    if not m:
        return None
    return tuple(int(g) for g in m.groups())


def check_now(local_version_string: str) -> dict:
    """Ein einzelner synchroner Check. Wirft bei Netzwerk-/Parse-Fehlern
    eine Exception -- der Aufrufer (UpdateChecker._run()) entscheidet,
    wie fehlertolerant damit umgegangen wird, diese Funktion selbst
    bleibt darüber bewusst unwissend (leichter isoliert testbar, siehe
    SESSION.md-Verifikation)."""
    req = urllib.request.Request(
        REMOTE_VERSION_URL, headers={"User-Agent": "RadioSabbelNich-UpdateCheck/1.0"}
    )
    with urllib.request.urlopen(req, timeout=_HTTP_TIMEOUT_SECONDS) as resp:
        remote_text = resp.read().decode("utf-8", errors="replace")

    remote_version = parse_version(remote_text)
    if remote_version is None:
        raise ValueError(f"VERSION-Antwort nicht im erwarteten Format: {remote_text[:80]!r}")

    local_version = parse_version(local_version_string) or (0, 0, 0)
    update_available = remote_version > local_version

    return {
        "remote_version": remote_text.strip().splitlines()[0] if remote_text.strip() else "",
        "update_available": update_available,
        "checked_at": time.time(),
    }


# Austausch mit dem Helfer auf dem Host (scripts/update_helper.sh). Der
# Container kann sich nicht selbst ersetzen; er legt nur "request" ab.
HELPER_DIR = "/app/update"
PICKUP_SECONDS = 30         # so schnell muss der Helfer die Anforderung abholen
STALLED_SECONDS = 45 * 60   # ohne Lebenszeichen: Host wohl mitten im Update neu gestartet
RETRY_SECONDS = 300         # nach einem Fehlschlag, damit niemand das Radio dauernd neu startet
RESULT_SECONDS = 3600       # so lange zeigt die Seite einen Fehlschlag


def is_newer(remote_version: str, local_version: str) -> bool:
    remote = parse_version(remote_version or "")
    return remote is not None and remote > (parse_version(local_version) or (0, 0, 0))


def helper_status(folder: str = HELPER_DIR, now: float | None = None) -> dict:
    """{"helper", "can_install", "state", "step", "reason", "to"} fürs Web-Interface.
    state: idle | requested | running | ok | failed | rolled_back."""
    now = time.time() if now is None else now
    helper = os.path.exists(os.path.join(folder, "helper.json"))
    request = os.path.join(folder, "request")
    try:
        waiting = now - os.stat(request).st_mtime
    except OSError:
        waiting = None
    if waiting is not None and waiting > PICKUP_SECONDS:
        # Nicht liegen lassen: sonst startete das Update irgendwann unerwartet,
        # sobald der Helfer wieder da ist.
        cancel_request(folder)
        waiting = None
    if waiting is not None:
        return {"helper": helper, "can_install": False, "state": "requested",
                "step": "fetch", "reason": "", "to": ""}
    try:
        with open(os.path.join(folder, "status.json"), encoding="utf-8") as f:
            last = json.load(f)
        state, age = str(last["state"]), now - float(last["updated_at"])
        info = {k: str(last.get(k) or "") for k in ("step", "reason", "to")}
    except (OSError, ValueError, KeyError, TypeError):
        state, age, info = "idle", 0.0, {"step": "", "reason": "", "to": ""}
    if state == "running" and age > STALLED_SECONDS:
        state, info["reason"] = "failed", "other"
    failed = state in ("failed", "rolled_back")
    blocked = state == "running" or (failed and age < RETRY_SECONDS)
    if state not in ("running", "ok") and not (failed and age < RESULT_SECONDS):
        state = "idle"
    return {"helper": helper, "can_install": helper and not blocked, "state": state, **info}


def request_install(folder: str = HELPER_DIR) -> None:
    with open(os.path.join(folder, "request"), "w", encoding="utf-8"):
        pass


def cancel_request(folder: str = HELPER_DIR) -> None:
    try:
        os.unlink(os.path.join(folder, "request"))
    except OSError:
        pass


class UpdateChecker:
    """Hintergrund-Thread, der check_now() alle CHECK_INTERVAL_SECONDS
    aufruft. get_settings/on_result sind Callbacks statt eines direkten
    settings_store-Imports, damit dieses Modul (wie news_break.py/
    resource_monitor.py) reine Domänenlogik ohne Kenntnis des konkreten
    Persistenz-Formats bleibt."""

    def __init__(self, get_settings, get_local_version, on_result):
        """get_settings() -> dict (der 'update_check'-Block aus
        settings.json, für 'enabled' + 'last_checked_at'),
        get_local_version() -> str, on_result(remote_version,
        update_available, checked_at) persistiert das Ergebnis."""
        self._get_settings = get_settings
        self._get_local_version = get_local_version
        self._on_result = on_result
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True, name="UpdateChecker")
        self._thread.start()

    def _run(self):
        while True:
            cfg = self._get_settings()
            if cfg.get("enabled", True):
                if self._due(cfg):
                    self._check_once()
            time.sleep(_POLL_INTERVAL_SECONDS)

    def _due(self, cfg: dict) -> bool:
        """Fällig entweder nach den üblichen 24h ODER sofort, wenn das
        gecachte 'update_available' nicht mehr zur AKTUELL laufenden
        lokalen Version passt -- last_checked_at wird von einem
        Rebuild/Neustart NICHT zurückgesetzt (settings.json ist
        bind-gemountet, überlebt einen Container-Rebuild), während
        get_local_version() danach sofort den neuen Stand liefert. Ohne
        diesen zweiten Trigger würde ein bereits installiertes Update
        bis zu 24h lang fälschlich weiter als 'verfügbar' angezeigt
        (live beobachtet: Check lief auf einer älteren Instanz, kurz
        danach Rebuild auf genau die gefundene Version, siehe
        SESSION.md)."""
        last_checked_at = cfg.get("last_checked_at")
        if last_checked_at is None or time.time() - last_checked_at >= CHECK_INTERVAL_SECONDS:
            return True
        if not cfg.get("update_available"):
            return False
        remote = parse_version(cfg.get("last_known_remote_version") or "")
        local = parse_version(self._get_local_version()) or (0, 0, 0)
        return remote is not None and remote <= local

    def _check_once(self):
        try:
            result = check_now(self._get_local_version())
        except (OSError, urllib.error.URLError, ValueError) as e:
            # Kein Internet, GitHub down, Rate-Limit, kaputtes Format --
            # bewusst leise (debug statt warning/error, siehe
            # Moduldocstring): das ist ein reiner Komfort-Hinweis, kein
            # Fehler, der den Betrieb betrifft. Kein Retry-Spam: der
            # nächste Versuch kommt erst wieder beim nächsten fälligen
            # Poll-Tick, last_checked_at bleibt dabei bewusst
            # UNVERÄNDERT, damit ein dauerhafter Ausfall nicht alle 5 Min.
            # neu versucht wird, sondern regulär alle 24h.
            log.debug("🔄 Update-Prüfung fehlgeschlagen (bleibt folgenlos): %s", e)
            return
        log.info(
            "🔄 Update-Prüfung: Remote-Version %s, Update verfügbar: %s",
            result["remote_version"], result["update_available"],
        )
        self._on_result(result["remote_version"], result["update_available"], result["checked_at"])
