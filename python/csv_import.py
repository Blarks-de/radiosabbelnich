# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
csv_import.py — Senderliste aus einer hochgeladenen CSV-Datei übernehmen.

Zwei Schritte: preview() rechnet nur, apply() rechnet mit derselben Datei neu
und schreibt. Der Server merkt sich dazwischen nichts; stattdessen trägt die
Vorschau eine Prüfsumme, und apply() bricht ab, wenn inzwischen etwas anderes
herauskäme (Senderliste geändert, andere Datei).

Vorhandene Sender bleiben in stations.json unangetastet. Ihre Herkunft und die
übrigen CSV-Spalten landen in title_log.db (station_info.py).

Anders als beim M3U-Import gibt es keinen Hörtest: neue Sender sind ohnehin
deaktiviert, und die Datei bringt einen eigenen Status mit.
"""

import csv
import hashlib
import io
import json
import logging
import re
import threading
import urllib.parse

import station_info
import stations_store

log = logging.getLogger("import")

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
MAX_CELL = 2000
COLUMNS = ("name", "url", "homepage", "country", "state", "city", "language", "jahrzehnt",
           "genre", "programm", "wortanteil", "werbung", "quelle", "sicherheit",
           "geprueft_am", "status", "bemerkung")
REQUIRED = ("name", "url")
DEAD = ("verdacht_tot", "eingestellt")
GROUPS = ("new", "existing", "skipped", "invalid")

_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_apply_lock = threading.Lock()


class PreviewOutdated(ValueError):
    """Seit der Vorschau hat sich das Ergebnis geändert."""


def read_rows(data: bytes) -> list:
    """[(Zeilennummer, {Spalte: Text} oder None)]; None heißt: Zeile passt
    nicht zum Kopf oder eine Zelle ist zu lang. Wirft ValueError, wenn die
    Datei als Ganzes unbrauchbar ist."""
    if len(data) > MAX_BYTES:
        raise ValueError(f"Die Datei ist größer als {MAX_BYTES // 1024 // 1024} MB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("Die Datei ist kein gültiges UTF-8.") from None
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header = [h.strip().lower() for h in next(reader, [])]
        missing = [c for c in REQUIRED if c not in header]
        if missing:
            raise ValueError("Spalten fehlen in der ersten Zeile: " + ", ".join(missing))
        unknown = [h for h in header if h not in COLUMNS]
        if unknown or len(set(header)) != len(header):
            # Sonst ginge der Inhalt solcher Spalten still verloren.
            raise ValueError("Unbekannte oder doppelte Spalten in der ersten Zeile: "
                             + ", ".join(h[:40] for h in (unknown or header)[:20]))
        rows, line = [], reader.line_num + 1
        for cells in reader:
            if any(c.strip() for c in cells):
                if len(rows) >= MAX_ROWS:
                    raise ValueError(f"Die Datei hat mehr als {MAX_ROWS} Zeilen.")
                good = len(cells) == len(header) and all(len(c) <= MAX_CELL for c in cells)
                rows.append((line, {h: c.strip() for h, c in zip(header, cells)} if good else None))
            line = reader.line_num + 1
    except csv.Error as e:
        raise ValueError(f"Die CSV-Datei ist beschädigt (Zeile {reader.line_num}): {e}") from None
    if not rows:
        raise ValueError("Die Datei enthält keine Sender.")
    return rows


def valid_url(url: str) -> bool:
    if not url or _CONTROL.search(url) or " " in url:
        return False
    try:
        parts = urllib.parse.urlsplit(url)
        parts.port  # wirft bei unsinnigem Port
        return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def address_key(url: str):
    """Wie station_info.url_key(), aber strenger: dort zählen Port und Query
    nicht, hier trennen sie oft zwei Sender desselben Anbieters."""
    key = station_info.url_key(url)
    if key is None:
        return None
    try:
        parts = urllib.parse.urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    last = key[1].rsplit("/", 1)[-1]
    # Hinter "mp3-192" steht nur die Kennung des Abspielers, auch als Query.
    query = "" if station_info.is_format_segment(last) else parts.query
    return key + ("" if port in (None, 80, 443) else str(port), query)


def name_key(name: str) -> str:
    # "+" bleibt stehen, "Kiss FM+" ist ein anderer Sender als "Kiss FM".
    # Namen ganz ohne Buchstaben und Ziffern vergleichen sich wörtlich.
    folded = name.casefold()
    return re.sub(r"[^\w+]|_", "", folded) or folded.strip()


def single_language(text: str) -> str:
    text = text.strip().lower()
    return text if re.fullmatch(r"[a-z]{2,3}", text) else ""


def csv_origin(row: dict) -> tuple:
    """((Land, Bundesland), verstanden?). Unbekanntes wird nicht geraten."""
    raw_country, raw_state = row.get("country", ""), row.get("state", "")
    country = raw_country.upper()
    if not re.fullmatch(r"[A-Z]{2}|", country):
        return ("", ""), False
    if country not in ("", "DE"):
        return (country, ""), True  # Regionen gibt es nur für DE, Original bleibt gespeichert
    code = raw_state.lower().removeprefix("de-")
    state = code if code in station_info.STATES else station_info.normalize_state(raw_state)
    return ("DE" if state else country, state), bool(state or not raw_state)


def _new_origin(current: dict, found: tuple) -> tuple | None:
    """Neue Herkunft eines vorhandenen Senders, None wenn alles bleibt."""
    old = (current["country"], current["state"])
    if current["manual"] or not found[0]:
        return None
    if found[0] == old[0] and not found[1]:
        return None  # leere Zelle löscht kein bekanntes Bundesland
    return None if found == old else found


def _build(data: bytes, stations: list, origins: dict) -> dict:
    """{Gruppe: [Einträge]}. Einträge mit "store" werden von apply() geschrieben."""
    groups = {g: [] for g in GROUPS}
    by_url, by_name = {}, {}
    for s in stations:
        by_url.setdefault(address_key(s["url"]), []).append(s)
        by_name.setdefault(name_key(s["name"]), []).append(s)
    by_url.pop(None, None)

    rows = []
    for line, row in read_rows(data):
        name = (row or {}).get("name", "")
        entry = {"line": line, "name": name}
        if row is None:
            groups["invalid"].append({**entry, "reason": "row"})
        elif not name or _CONTROL.search(name):
            groups["invalid"].append({**entry, "reason": "name"})
        elif not valid_url(row["url"]):
            groups["invalid"].append({**entry, "reason": "url"})
        else:
            rows.append((entry, row, by_url.get(address_key(row["url"]), [])))

    # Erst alle Adresstreffer: sonst nähme eine Zeile mit nur gleichem Namen der
    # eigentlich gemeinten Zeile weiter unten den Sender weg.
    claimed = {hits[0]["id"] for _, _, hits in rows if len(hits) == 1}
    done, new_urls, new_names = set(), set(), set()
    for entry, row, hits in rows:
        via_url = bool(hits)
        same_name = by_name.get(name_key(row["name"]), [])
        if len(hits) > 1:
            hits = [s for s in hits if s in same_name] or hits
        elif not hits:
            hits = same_name
        dead = row.get("status", "").lower() in DEAD
        if not hits:
            keys = address_key(row["url"]), name_key(row["name"])
            if dead:
                groups["skipped"].append({**entry, "reason": "status", "status": row["status"]})
            elif keys[0] in new_urls or keys[1] in new_names:
                groups["skipped"].append({**entry, "reason": "duplicate"})
            else:
                new_urls.add(keys[0])
                new_names.add(keys[1])
                origin, understood = csv_origin(row)
                groups["new"].append({**entry, "url": row["url"], "origin": origin,
                                      "language": single_language(row.get("language", "")),
                                      "notes": [] if understood else ["origin"], "store": row})
            continue

        if len(hits) > 1:
            groups["existing"].append({**entry, "notes": ["ambiguous"]})
            continue
        station = hits[0]
        if station["id"] in done or (not via_url and station["id"] in claimed):
            groups["skipped"].append({**entry, "reason": "duplicate"})
            continue
        done.add(station["id"])
        entry.update(id=station["id"], station=station["name"], notes=[])
        groups["existing"].append(entry)
        if dead:
            entry["notes"].append("status")
            entry["status"] = row["status"]
            continue
        current = origins[station["id"]]
        found, understood = csv_origin(row)
        if not via_url and found[0] and current["country"] and found[0] != current["country"]:
            # Gleicher Name, andere Adresse, anderes Land: vermutlich ein anderer Sender.
            entry["notes"].append("other_country")
            continue
        if not understood:
            entry["notes"].append("origin")
        origin = _new_origin(current, found)
        if origin:
            entry["old_origin"] = (current["country"], current["state"])
            entry["origin"] = origin
        elif current["manual"] and found[0] and found != (current["country"], current["state"]):
            entry["notes"].append("manual")
        entry["store"] = row
    return groups


def _digest(groups: dict) -> str:
    return hashlib.sha256(json.dumps(groups, sort_keys=True).encode()).hexdigest()


def preview(data: bytes, infos) -> dict:
    """Was ein Import täte. Schreibt nichts."""
    stations = stations_store.load_all()
    groups = _build(data, stations, infos.origins(stations))
    shown = {g: [{k: v for k, v in e.items() if k != "store"} for e in entries]
             for g, entries in groups.items()}
    return {**shown, "digest": _digest(groups),
            "writes": sum("store" in e for g in ("new", "existing") for e in groups[g])}


def apply(data: bytes, digest: str, infos) -> dict:
    """Übernimmt, was die Vorschau gezeigt hat."""
    with _apply_lock:
        stations = stations_store.load_all()
        groups = _build(data, stations, infos.origins(stations))
        if _digest(groups) != digest:
            raise PreviewOutdated("Seit der Vorschau hat sich etwas geändert. "
                                  "Bitte die Vorschau neu erstellen.")
        added = stations_store.bulk_add(groups["new"], category=stations_store.IMPORT_CATEGORY,
                                        enabled=False) if groups["new"] else []
        by_id = {s["id"]: s for s in stations}
        existing = [e for e in groups["existing"] if "store" in e]
        # Scheitert das Folgende, sind die Sender trotzdem angelegt; ein zweiter
        # Import derselben Datei erkennt sie und trägt die Angaben nach.
        infos.store_csv([(s, e["store"], e["origin"]) for s, e in zip(added, groups["new"])]
                        + [(by_id[e["id"]], e["store"], e.get("origin")) for e in existing])
    log.info("📄 CSV-Import: %d neu (deaktiviert), %d vorhandene ergänzt, %d übersprungen, "
             "%d fehlerhaft.", len(added), len(existing), len(groups["skipped"]),
             len(groups["invalid"]))
    return {"added": len(added), "updated": len(existing)}
