#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
titel_check.py — Welche aktiven Sender liefern brauchbare Titelangaben?

Hört alle aktivierten Sender gleichzeitig mit (eine dauerhafte Verbindung je
Sender, bei 21 Sendern rund 4 Mbit/s) und macht zusätzlich nach 0, 5 und 10
Minuten die kurze Abfrage, die die App für die meisten Sender benutzt. Die
dauerhafte Verbindung ist nötig, weil manche Sender echte Titel erst im
laufenden Stream senden. Die Reihenfolge "Interpret - Titel" oder umgekehrt
wird gegen die iTunes-Suche geprüft (dorthin gehen nur die Titelzeilen).

    python3 -B scripts/titel_check.py [--minutes 16] [--json ergebnis.json]
"""

import argparse
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))
import now_playing  # noqa: E402

SHORT_QUERY_AT = (0, 300, 600)
ORDER_SAMPLES = 4


def listen(station: dict, end: float, result: dict):
    req = urllib.request.Request(station["url"], headers={"Icy-MetaData": "1",
                                                          "User-Agent": now_playing.USER_AGENT})
    while time.time() < end:
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                result["icy_name"] = resp.headers.get("icy-name")
                metaint = int(resp.headers.get("icy-metaint") or 0)
                if not metaint:
                    result["no_metaint"] = True
                    return
                result["connected"] = True

                def on_title(title):
                    if title:
                        result["titles"].setdefault(title, round(time.time() - result["start"]))

                now_playing.demux(resp, metaint, lambda data: None, on_title, lambda: time.time() >= end)
        except (OSError, ValueError) as e:
            result["error"] = type(e).__name__
        time.sleep(3)


def short_queries(station: dict, result: dict):
    for at in SHORT_QUERY_AT:
        time.sleep(max(0.0, result["start"] + at - time.time()))
        raw, icy_name = now_playing.fetch_icy_title(station["url"], 8)
        is_song = bool(now_playing.split_song_title(raw, (station["name"], icy_name)))
        result["short"].append((raw, is_song))


def _norm(text: str) -> str:
    return "".join(c for c in re.sub(r"[\(\[].*?[\)\]]|\bfeat\b.*", "", text.casefold()) if c.isalnum())


def lookup_order(first: str, second: str) -> str | None:
    """"normal" (Interpret - Titel), "umgekehrt" oder None (nicht gefunden)."""
    url = "https://itunes.apple.com/search?" + urllib.parse.urlencode(
        {"term": f"{first} {second}", "entity": "song", "limit": 25, "country": "DE"})
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "now-playing-lookup/1.0"})
        with urllib.request.urlopen(request, timeout=20) as resp:
            hits = json.loads(resp.read())["results"]
    except (OSError, ValueError, KeyError):
        return None
    for hit in hits:
        artist, title = _norm(hit.get("artistName", "")), _norm(hit.get("trackName", ""))
        for order, (a, t) in (("normal", (first, second)), ("umgekehrt", (second, first))):
            a, t = _norm(a), _norm(t)
            if a and t == title and (a in artist or artist in a):
                return order
    return None


def evaluate(station: dict, result: dict) -> dict:
    names = (station["name"], result.get("icy_name"))
    songs, others = [], []
    for raw in result["titles"]:
        parts = now_playing.split_song_title(raw, names)
        (songs if parts else others).append((raw, parts))
    orders = []
    for _, parts in songs[:ORDER_SAMPLES]:
        orders.append(lookup_order(*parts))
        time.sleep(3.2)  # iTunes erlaubt rund 20 Anfragen pro Minute
    confirmed = [o for o in orders if o]
    if len(songs) >= 2 and confirmed:
        verdict = "echte Titel"
    elif songs and confirmed:
        verdict = "einzelner Titel"
    elif songs:
        verdict = "Form passt, kein Song gefunden"
    elif others:
        verdict = "nur Sender-/Werbetexte"
    else:
        verdict = "nichts"
    kinds = set(confirmed)
    order = "–" if not kinds else "gemischt" if len(kinds) > 1 else \
        "Interpret - Titel" if "normal" in kinds else "Titel - Interpret"
    return {"id": station["id"], "name": station["name"], "verdict": verdict, "order": order,
            "songs": len(songs), "confirmed": f"{len(confirmed)}/{len(orders)}", "others": len(others),
            "short": f"{sum(ok for _, ok in result['short'])}/{len(result['short'])}",
            "example_song": songs[0][0] if songs else None,
            "example_other": others[0][0] if others else None,
            "stream_titles": result["titles"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--stations", default=os.path.join(ROOT, "data", "stations.json"))
    parser.add_argument("--minutes", type=float, default=16)
    parser.add_argument("--json", help="Ergebnis zusätzlich als JSON schreiben")
    args = parser.parse_args()
    with open(args.stations, encoding="utf-8") as f:
        data = json.load(f)
    stations = [s for s in (data if isinstance(data, list) else data["stations"]) if s.get("enabled", True)]
    end = time.time() + args.minutes * 60
    results, threads = {}, []
    for station in stations:
        result = results[station["id"]] = {"start": time.time(), "titles": {}, "short": []}
        for target, extra in ((listen, (end, result)), (short_queries, (result,))):
            thread = threading.Thread(target=target, args=(station, *extra), daemon=True)
            thread.start()
            threads.append(thread)
    print(f"{len(stations)} Sender, {args.minutes:g} Minuten ...", flush=True)
    for thread in threads:
        thread.join(max(0.0, end - time.time()) + 30)
    rows = [evaluate(s, results[s["id"]]) for s in stations]
    print("\n| Sender | Ergebnis | Reihenfolge | Titel (belegt) | andere Texte | Kurzabfrage mit Song | Beispiel |")
    print("|---|---|---|---|---|---|---|")
    for r in rows:
        print(f"| {r['name']} | {r['verdict']} | {r['order']} | {r['songs']} ({r['confirmed']}) | "
              f"{r['others']} | {r['short']} | {r['example_song'] or r['example_other'] or '–'} |")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
