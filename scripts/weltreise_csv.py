#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
weltreise_csv.py — sucht über radio-browser.info Sender aus fernen Ländern und
schreibt sie als CSV-Datei für den CSV-Import der Config-Seite.

Das Skript ändert selbst nichts am Dienst: Vorschau, Abgleich und Übernahme
bleiben beim Import. Läuft auf dem Host (braucht ffmpeg), z.B.

    python3 scripts/weltreise_csv.py --cache /tmp/weltreise weltreise.csv

Je Land fünf beliebte Sender (nach Klicks) und fünf möglichst landestypische.
Findet sich zu wenig, werden es weniger: aufgefüllt wird nicht. Religiöse
Sender bleiben draußen, soweit Name, Tags oder Homepage sie erkennen lassen.
"""

import argparse
import csv
import json
import os
import re
import sqlite3
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))
import csv_import  # noqa: E402
import station_import  # noqa: E402
import station_info  # noqa: E402

COUNTRIES = "KE TZ SN ET CN TW JP KR MN IN BR PE IS GE NZ PG".split()
PER_KIND = 5
MAX_TESTS = 30          # je Land und Hälfte
MAX_PER_GROUP = 2       # je Anbieter, seltener Sprache und Musikrichtung
RETEST_PAUSE = 20.0     # manche Streams bestehen nur den ersten Versuch
PARALLEL_CHECKS = 24
CACHE_SECONDS = 86400

# Landessprachen; seltene (kleine oder regionale) zählen mehr.
NATIONAL = {"KE": "sw", "TZ": "sw", "SN": "wo", "ET": "am", "CN": "zh", "TW": "zh", "JP": "ja",
            "KR": "ko", "MN": "mn", "IN": "hi", "PE": "", "BR": "", "IS": "is", "GE": "ka",
            "NZ": "", "PG": "tpi"}
RARE = {"KE": "ki luo kam guz mer so", "TZ": "", "SN": "wo ff srr", "ET": "om ti so aa",
        "CN": "bo ug kk mn ii yue", "TW": "hak nan ami", "JP": "ain ryu", "MN": "kk",
        "IN": "ta te ml kn mr or bn pa gu as sat mni kok", "BR": "gn", "PE": "qu ay",
        "GE": "ab os", "NZ": "mi sm to fj", "PG": "tpi ho", "KR": "", "IS": ""}
# radio-browser mischt zwei- und dreibuchstabige Codes. Was hier fehlt, bleibt,
# wie es ist; "ken" (Kenia?) ist kein erkennbarer Sprachcode dieser Länder.
_CODES = {"por": "pt", "eng": "en", "hin": "hi", "jpn": "ja", "kor": "ko", "cmn": "zh",
          "ori": "or", "ken": ""}

# Nur ganze Wörter: "native" steckt sonst in "alternative".
_TRADITIONAL = re.compile(
    r"\b(?:folk|folklore?|folclor\w*|folklor\w*|traditional|tradicional\w*|ethnic|indigenous|"
    r"native|nativista|andin[ao]s?|huayno|huaylas|criolla|quechua|aymara|chicha|taarab|ngoma|"
    r"benga|bongo flava|zanzibar|mbalax|pacific island music|pacific cultures|"
    r"world music|hindustani|carnatic|indian classical music|traditional opera|enka|"
    r"gugak|trot|ga[uú]cha|ga[uú]d[eé]ria|sertanejo raiz|forr[oó]|"
    r"samba|choro|māori|maori|iwi|kāi tahu|ngāi tahu|georgian folk|rajasthani)\b"
    r"|戏曲|京剧|民歌|民族|國樂|国乐|국악|演歌|民謡|沖縄", re.IGNORECASE)
# Bei diesen Hostern liegen viele fremde Sender, sie sind kein gemeinsamer Anbieter.
_PLATFORMS = ("zeno.fm", "zenolive.com", "asurahosting.com", "radio.garden", "facebook.com",
              "onlineradiobox.com", "ajmide.com", "inlive.co.kr", "streamguys1.com")
_LOCAL = re.compile(r"\b(?:community|comunit[aá]ri[ao]|local|regional|rural)\b|地方台|本地", re.IGNORECASE)
_RELIGIOUS = re.compile(
    r"\b(?:relig\w*|christ(?!mas)\w*|cristian\w*|crist[ãa]o?s?|catholi\w*|cat[oó]lic\w*|gospel|evang[eé]l\w*|"
    r"bibl\w*|b[ií]blia\w*|jes[uú]s\w*|yesu|god|deus|dios|lord|church|igreja|iglesia|ministr(?:y|ies)|"
    r"worship|praise|louvor\w*|ora[çc][ãa]o|adora[çc]i?[ãóo]n?|adventist\w*|pentecost\w*|apostol\w*|"
    r"salvation|baptist|bethel|zion|si[ãoó]n|emmanuel|immanuel|maranatha|shalom|hosanna|radio maria|"
    r"r[aá]dio maria|esp[ií]rita|islam\w*|muslim\w*|qur'?an|kuran|koran|allah|hindu(?:ism)?|bhakti|bendici[oó]n|b[eê]n[çc][ãa]o|divin[ao]|cristo|"
    r"bhajan\w*|devotional|mantra\w*|gurbani|kirtan|sikh|buddh\w*|dharma|vatican\w*|holy|prayer|"
    r"temple|mandir|akal|padre|santu[aá]rio|aparecida|faith|uhai|injili|krishna|durga|sai baba|shirdi|"
    r"isha|osho|imaa?n|ekklesia|rhema|worldpeace)\b"
    r"|基督|天主|佛教|佛陀|福音|기독|불교|가톨릭|찬양|復音|宗教|キリスト|仏教", re.IGNORECASE)
_PLAYLIST = re.compile(r"\.(?:m3u|pls|asx|xspf)(?:\?|$)", re.IGNORECASE)
# Solche Adressen laufen nach Minuten ab, der Eintrag im Verzeichnis ist tot.
_SESSION = re.compile(r"[?&](?:zt|token|expires?|sig|signature|hdnts|jwt|wmsAuthSign)=", re.IGNORECASE)


def stream_url(entry: dict) -> str:
    """Playlisten kann der Player nicht abspielen, dann zählt die aufgelöste Adresse."""
    url = str(entry.get("url") or "").strip()
    return str(entry.get("url_resolved") or "").strip() if _PLAYLIST.search(url) else url


def languages(entry: dict) -> list:
    codes = [c.strip().lower() for c in str(entry.get("languagecodes") or "").split(",")]
    codes = [_CODES.get(c, c) for c in codes]
    return [c for c in dict.fromkeys(codes) if re.fullmatch(r"[a-z]{2,3}", c)]


def _base_key(name: str) -> str:
    """Name ohne Format und Frequenz: "531pi - MP3" und "531pi - AAC" sind ein
    Sender, "Sheger FM" und "Sheger FM 102.1" auch."""
    short = re.sub(r"\b(?:mp3|aac\+?|hls|fm|\d+ ?k(?:bps|bit/s)|\d{2,3}[.,]\d+)(?!\w)", "", name,
                   flags=re.IGNORECASE)
    return csv_import.name_key(short) or csv_import.name_key(name)


def is_religious(entry: dict) -> bool:
    text = " ".join(str(entry.get(k) or "") for k in ("name", "tags", "homepage", "url"))
    return bool(_RELIGIOUS.search(re.sub(r"[_/.\-]+", " ", text)))


def exotic_score(entry: dict, country: str) -> tuple:
    """(Punkte, Gründe). Zählt nur, was im Eintrag steht."""
    points, why = 0, []
    if _TRADITIONAL.search(str(entry.get("tags") or "")):
        points, why = points + 3, why + ["Tags"]
    if _TRADITIONAL.search(str(entry.get("name") or "")):
        points, why = points + 2, why + ["Name"]
    codes = set(languages(entry))
    if codes & set(RARE[country].split()):
        points, why = points + 5, why + ["Sprache " + ",".join(sorted(codes))]
    elif codes and codes == {NATIONAL[country]}:
        points, why = points + 2, why + ["nur Landessprache"]
    elif NATIONAL[country] in codes:
        points, why = points + 1, why + ["auch Landessprache"]
    if _LOCAL.search(str(entry.get("tags") or "")):
        points, why = points + 1, why + ["lokal"]
    return points, why


def usable(entries: list, stations: list) -> tuple:
    """(brauchbare Einträge in alter Reihenfolge, Zähler der aussortierten)."""
    urls = {csv_import.address_key(s["url"]) for s in stations}
    names = {csv_import.name_key(s["name"]) for s in stations}
    known_urls, known_names = set(urls), set()
    result = []
    dropped = dict.fromkeys(("ungültig", "Video", "Token", "vorhanden", "doppelt", "religiös"), 0)
    for entry in entries:
        url, name = stream_url(entry), str(entry.get("name") or "").strip()
        keys = (csv_import.address_key(url), csv_import.name_key(name)) if csv_import.valid_url(url) else None
        if keys is None or not name or re.search(r"[\x00-\x1f]", name):
            dropped["ungültig"] += 1
        elif re.search(r"H\.?26\d|VP\d", str(entry.get("codec") or ""), re.IGNORECASE):
            dropped["Video"] += 1  # Fernsehkanal: Megabits für ein Bild, das niemand sieht
        elif _SESSION.search(url):
            dropped["Token"] += 1
        elif keys[0] in urls or keys[1] in names:
            dropped["vorhanden"] += 1
        elif is_religious(entry):
            dropped["religiös"] += 1
        elif keys[0] in known_urls or _base_key(name) in known_names:
            dropped["doppelt"] += 1
        else:
            known_urls.add(keys[0])
            known_names.add(_base_key(name))
            result.append(entry)
    return result, dropped


def _groups(entry: dict, country: str, exotic: bool) -> list:
    host = urllib.parse.urlsplit(entry["homepage"]).hostname if csv_import.valid_url(entry.get("homepage") or "") else None
    groups = []
    if host and not any(host == p or host.endswith("." + p) for p in _PLATFORMS):
        groups.append(host.removeprefix("www."))
    if exotic:
        groups += sorted(set(languages(entry)) & set(RARE[country].split()))
        music = _TRADITIONAL.search(f"{entry.get('tags') or ''} {entry['name']}")
        groups += [music[0].casefold()] if music else []
    return groups


def pick(candidates: list, country: str, check, exotic: bool, used: dict) -> list:
    """Bis zu PER_KIND Einträge, die `check` zweimal bestehen. `used` zählt je
    Anbieter und seltener Sprache mit, damit nicht einer alles belegt."""
    chosen, tested, queue = [], 0, list(candidates)
    while queue and len(chosen) < PER_KIND and tested < MAX_TESTS:
        batch, rest, planned = [], [], dict(used)
        for entry in queue:
            groups = _groups(entry, country, exotic)
            if any(used.get(g, 0) >= MAX_PER_GROUP for g in groups):
                continue
            # Reserve von zwei, damit ein Ausfall keine neue Runde kostet.
            if (len(batch) >= PER_KIND - len(chosen) + 2
                    or any(planned.get(g, 0) >= MAX_PER_GROUP for g in groups)):
                rest.append(entry)
                continue
            for g in groups:
                planned[g] = planned.get(g, 0) + 1
            batch.append(entry)
        if not batch:
            break
        queue, tested = rest, tested + len(batch)
        for entry, good in zip(batch, check([stream_url(e) for e in batch])):
            entry["_tested"] = good
            if good and len(chosen) < PER_KIND:
                chosen.append(entry)
                for g in _groups(entry, country, exotic):
                    used[g] = used.get(g, 0) + 1
    return chosen


def choose(entries: list, stations: list, country: str, check) -> tuple:
    """([(Art, Gründe, Eintrag)], Zähler). `entries` nach Klicks sortiert."""
    good, dropped = usable(entries, stations)
    used = {}
    popular = pick(good, country, check, False, used)
    ranked = sorted(((exotic_score(e, country), e) for e in good
                     if e.get("_tested") is not False and not any(e is p for p in popular)),
                    key=lambda x: (-x[0][0], -int(x[1].get("clickcount") or 0)))
    exotic = pick([e for (points, _), e in ranked if points], country, check, True, used)
    dropped["Test nicht bestanden"] = sum(e.get("_tested") is False for e in good)
    return ([("beliebt", [], e) for e in popular]
            + [("exotisch", exotic_score(e, country)[1], e) for e in exotic]), dropped


def csv_row(entry: dict, codec: str, bitrate: int, today: str) -> dict:
    homepage = str(entry.get("homepage") or "").strip()
    codec = codec or str(entry.get("codec") or "")
    codec = "" if codec.upper() == "UNKNOWN" else codec
    bitrate = bitrate or int(entry.get("bitrate") or 0)
    bitrate = bitrate if bitrate >= 8 else 0  # im Verzeichnis stehen auch Werte wie 2
    return {"name": entry["name"].strip(), "url": stream_url(entry),
            "homepage": homepage if csv_import.valid_url(homepage) else "",
            "country": entry["countrycode"], "state": str(entry.get("state") or "").strip(),
            "language": ",".join(languages(entry)), "genre": str(entry.get("tags") or "").strip(),
            "quelle": "https://www.radio-browser.info/history/" + entry["stationuuid"],
            "geprueft_am": today, "status": "aktiv",
            "bemerkung": ", ".join(p for p in (codec, f"{bitrate} kbit/s" if bitrate else "") if p)}


def missing_fields(station: dict, known: dict, entry: dict) -> dict:
    """Was `entry` in leeren Feldern eines vorhandenen Senders ergänzen kann;
    {} auch dann, wenn der Eintrag nicht auf dieselbe Stream-Adresse zeigt."""
    if station_info.url_key(station["url"]) not in (station_info.url_key(entry.get("url")),
                                                    station_info.url_key(entry.get("url_resolved"))):
        return {}
    homepage = str(entry.get("homepage") or "").strip()
    found = {"homepage": homepage if csv_import.valid_url(homepage) else "",
             "country": str(entry.get("countrycode") or "").upper(),
             "language": ",".join(languages(entry)), "genre": str(entry.get("tags") or "").strip()}
    if (known.get("country") or found["country"]) == "DE":
        found["state"] = station_info._state_of(entry)
    return {k: v for k, v in found.items() if v and not known.get(k)}


# ---------------------------------------------------------------- Netz und Dateien

class Checker:
    def __init__(self):
        self._slots = threading.Semaphore(PARALLEL_CHECKS)

    def _one(self, url: str) -> bool:
        with self._slots:
            return station_info.is_public_url(url) and station_import.check_reachable(url)

    def __call__(self, urls: list) -> list:
        with ThreadPoolExecutor(len(urls)) as pool:
            first = list(pool.map(self._one, urls))
            time.sleep(RETEST_PAUSE)
            return list(pool.map(lambda x: x[0] and self._one(x[1]), zip(first, urls)))


def country_entries(net, country: str, cache: str | None) -> list:
    path = os.path.join(cache, country + ".json") if cache else None
    if path and os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_SECONDS:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    entries = net.api("/json/stations/search", {
        "countrycode": country, "hidebroken": "true", "order": "clickcount",
        "reverse": "true", "limit": 3000})
    time.sleep(1)
    if path:
        os.makedirs(cache, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(entries, f)
    return entries


def existing_rows(net, stations: list, db_path: str) -> list:
    """CSV-Zeilen für vorhandene Sender, nur mit den Feldern, die noch leer sind."""
    conn = sqlite3.connect("file:" + urllib.parse.quote(db_path) + "?mode=ro", uri=True)
    try:
        info = {r[0]: r[1:] for r in conn.execute(
            "SELECT station_id, uuid, country, state, fetched_at FROM station_info")}
        details = {r[0]: json.loads(r[1]) for r in conn.execute("SELECT station_id, data FROM station_csv")}
        manual = {r[0]: r[1:] for r in conn.execute("SELECT station_id, country, state FROM station_override")}
    finally:
        conn.close()
    uuids = [i[0] for i in info.values() if i[0]]
    found = {}
    for start in range(0, len(uuids), 100):
        for entry in net.api("/json/stations/byuuid", {"uuids": ",".join(uuids[start:start + 100])}):
            found[entry["stationuuid"]] = entry
        time.sleep(1)
    rows = []
    for station in stations:
        uuid, country, state, fetched = info.get(station["id"], ("", "", "", 0))
        entry = found.get(uuid)
        if not entry and not fetched:
            # Noch nie nachgeschlagen; alle anderen ohne UUID blieben schon ohne Treffer.
            entry = next(iter(net.api("/json/stations/byurl", {"url": station["url"]})), None)
            time.sleep(1)
        if not entry:
            continue
        own = manual.get(station["id"], ("", ""))
        known = {**details.get(station["id"], {})}
        known["country"] = own[0] or country or known.get("country")
        known["state"] = own[1] or state or known.get("state")
        extra = missing_fields(station, known, entry)
        if extra:
            rows.append({"name": station["name"], "url": station["url"], **extra})
    return rows


def main():
    parser = argparse.ArgumentParser(description="Sender aus fernen Ländern als CSV-Datei sammeln")
    parser.add_argument("output")
    parser.add_argument("--laender", default=",".join(COUNTRIES), help="z.B. KE,TZ")
    parser.add_argument("--ohne", action="append", default=[], metavar="NAME",
                        help="diesen Sender auslassen (mehrfach möglich)")
    parser.add_argument("--cache", help="Ordner für die Länderlisten, spart erneute Abfragen")
    parser.add_argument("--stations", default=os.path.join(ROOT, "data", "stations.json"))
    parser.add_argument("--db", default=os.path.join(ROOT, "data", "titel", "title_log.db"))
    args = parser.parse_args()
    countries = args.laender.upper().split(",")
    unknown = [c for c in countries if c not in RARE]
    if unknown:
        parser.error("Unbekannte Länder: " + ", ".join(unknown))

    with open(os.path.join(ROOT, "VERSION"), encoding="utf-8") as f:
        version = f.read().split()[0].removeprefix("v")
    station_info.MAX_API_BYTES = 32 * 1024 * 1024
    net = station_info.Net("RadioSabbelNich/" + version)
    with open(args.stations, encoding="utf-8") as f:
        stations = json.load(f)
    lists = {c: country_entries(net, c, args.cache) for c in countries}
    without = {csv_import.name_key(n) for n in args.ohne}
    lists = {c: [e for e in entries if csv_import.name_key(str(e.get("name") or "")) not in without]
             for c, entries in lists.items()}
    rows = existing_rows(net, stations, args.db)
    rows = [r for r in rows if csv_import.name_key(r["name"]) not in without]
    for row in rows:
        print("  ", row["name"], {k: v for k, v in row.items() if k not in ("name", "url")})

    print(f"Vorhandene Sender mit neuen Angaben: {len(rows)}")
    check, today = Checker(), time.strftime("%Y-%m-%d")
    new = list(stations)  # auch zwischen den Ländern keine Dopplungen
    with ThreadPoolExecutor(len(countries)) as pool:
        results = list(pool.map(lambda c: choose(lists[c], stations, c, check), countries))
    for country, (chosen, dropped) in zip(countries, results):
        print(f"\n{country}: {len(lists[country])} gelistet, aussortiert "
              + ", ".join(f"{k} {v}" for k, v in dropped.items() if v))
        for kind, why, entry in chosen:
            if not usable([entry], new)[0]:
                continue
            row = csv_row(entry, *net.stream_format(stream_url(entry)), today)
            new.append(row)
            rows.append(row)
            print(f"  {kind:8} {row['name']} | {row['language'] or '-'} | {row['genre'][:60] or '-'}"
                  f" | {row['homepage'][:50] or '-'} | {row['bemerkung']} | {', '.join(why)}")
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, csv_import.COLUMNS, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\n{len(rows)} Zeilen in {args.output}")


if __name__ == "__main__":
    main()
