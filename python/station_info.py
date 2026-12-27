# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
station_info.py — Zusatzangaben zur Senderliste: Land, Bundesland, Codec,
Bitrate, Logo und die Sabbel-Ampel.

Land, Bundesland und Logo kommen von radio-browser.info, Codec und Bitrate aus
den Kopfzeilen des Streams selbst (radio-browser meldet oft Bitrate 0). Alles
wird je Sender einmal geholt und in title_log.db gehalten; von Hand
eingetragene Werte liegen getrennt davon und werden nie überschrieben.

Regel für die Zuordnung: lieber nichts anzeigen als raten. Ein Eintrag zählt
nur, wenn er auf dieselbe Stream-Adresse zeigt; widersprechen sich mehrere
Treffer, bleibt das betroffene Feld leer.

Netzabrufe laufen ausschließlich in einem eigenen Thread und nur bei
eingeschaltetem Schalter station_info.enabled. Der Webserver liest nur den
fertigen Stand (snapshot()).
"""

import hashlib
import http.client
import ipaddress
import json
import logging
import os
import random
import re
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import stats

log = logging.getLogger("radiozapper")

API_DNS_NAME = "all.api.radio-browser.info"
REFRESH_SECONDS = 30 * 86400
CHECK_SECONDS = 60.0
# Nach einem Ausfall von radio-browser erst später wieder fragen.
RETRY_SECONDS = 3600.0
HTTP_TIMEOUT = 10.0
MAX_API_BYTES = 4 * 1024 * 1024
MAX_LOGO_BYTES = 1024 * 1024
LOGO_PIXELS = 64
CHATTER_DAYS = 30
CHATTER_CACHE_SECONDS = 300.0

# Nachträglich ergänzt (Standortprüfung); ältere Datenbanken bekommen sie beim Start.
_ORIGIN_COLUMNS = (("uuid", "TEXT NOT NULL DEFAULT ''"), ("lat", "REAL"), ("lon", "REAL"),
                   ("checkok", "INTEGER"),
                   ("proposal", "TEXT NOT NULL DEFAULT ''"),  # "Land/Bundesland"
                   ("rejected", "TEXT NOT NULL DEFAULT ''"))
# Pause zwischen zwei Sendern, solange nachts noch welche offen sind.
NIGHT_PAUSE_SECONDS = 10.0
STATES = ("bw", "by", "be", "bb", "hb", "hh", "he", "mv", "ni", "nw", "rp", "sl", "sn",
          "st", "sh", "th")
# radio-browser lässt "state" frei eintragen: deutsch, englisch, Hauptstadt ...
_STATE_ALIASES = {
    "bw": ("baden württemberg", "baden wuerttemberg", "baden wurttemberg", "stuttgart"),
    "by": ("bayern", "bavaria", "münchen", "muenchen", "munich"),
    "be": ("berlin",),
    "bb": ("brandenburg", "potsdam"),
    "hb": ("bremen",),
    "hh": ("hamburg",),
    "he": ("hessen", "hesse"),
    "mv": ("mecklenburg vorpommern", "mecklenburg western pomerania"),
    "ni": ("niedersachsen", "lower saxony", "hannover", "hanover"),
    "nw": ("nordrhein westfalen", "north rhine westphalia", "nrw"),
    "rp": ("rheinland pfalz", "rhineland palatinate"),
    "sl": ("saarland",),
    "sn": ("sachsen", "saxony", "dresden", "leipzig"),
    "st": ("sachsen anhalt", "saxony anhalt"),
    "sh": ("schleswig holstein", "kiel"),
    "th": ("thüringen", "thueringen", "thuringia", "erfurt"),
}
_STATE_BY_NAME = {alias: code for code, aliases in _STATE_ALIASES.items() for alias in aliases}

_CODECS = {"audio/mpeg": "MP3", "audio/mp3": "MP3", "audio/aac": "AAC", "audio/aacp": "AAC+",
           "audio/ogg": "OGG", "application/ogg": "OGG", "audio/opus": "Opus",
           "audio/flac": "FLAC"}
# Hinter diesem Pfadteil folgt bei vielen Anbietern nur noch eine Kennung des
# Abspielers ("/mp3-192/mediaplayer", "/mp3-192/linkhamburgzweide/").
_FORMAT_SEGMENT = re.compile(r"^(?:mp3|aac|aacp)-\d+$", re.IGNORECASE)

_LOGO_MAGIC = ((b"\x89PNG\r\n\x1a\n", "png_pipe"), (b"\xff\xd8\xff", "jpeg_pipe"),
               (b"GIF87a", "gif"), (b"GIF89a", "gif"), (b"\x00\x00\x01\x00", "ico"))


def url_key(url: str):
    """(Host, Pfad) zum Vergleichen zweier Stream-Adressen, None wenn untauglich."""
    try:
        parts = urllib.parse.urlsplit((url or "").strip())
        host = parts.hostname
    except ValueError:
        return None
    if not host:
        return None
    path = []
    for segment in parts.path.split("/"):
        if not segment:
            continue
        path.append(segment.casefold())
        if _FORMAT_SEGMENT.match(segment):
            break
    # Ohne Pfad unterscheidet nur der Port die Sender eines Hosts.
    if not path:
        try:
            return (host, f":{parts.port or ''}")
        except ValueError:
            return None
    return (host, "/".join(path))


def is_format_segment(segment: str) -> bool:
    return bool(_FORMAT_SEGMENT.match(segment))


def normalize_state(text: str) -> str:
    key = " ".join((text or "").casefold().replace("-", " ").split())
    return _STATE_BY_NAME.get(key, "")


def _state_of(hit: dict) -> str:
    """Bundesland: erst der ISO-3166-2-Code, dann das frei ausgefüllte Feld."""
    iso = str(hit.get("iso_3166_2") or "").lower()
    if iso.startswith("de-") and iso[3:] in STATES:
        return iso[3:]
    return normalize_state(hit.get("state"))


def _origin(manual: dict, row: dict) -> tuple:
    """(Land, Bundesland), wie die Oberfläche sie zeigt: Handwerte vor Fund."""
    country = manual.get("country") or row.get("country", "")
    # Ein von Hand gesetztes Land verdrängt auch das gefundene Bundesland.
    state = manual.get("state") or ("" if manual.get("country") else row.get("state", ""))
    return country, state if country == "DE" else ""


def _deviation(old: tuple, found: tuple) -> str:
    """"Land/Bundesland" als Vorschlag, "" wenn der Fund nichts Gespeichertem
    widerspricht. Ein leerer Fund ist kein Widerspruch."""
    (country, state), (new_country, new_state) = old, found
    if country and new_country and country != new_country:
        return f"{new_country}/{new_state}"
    if state and new_state and state != new_state:
        return f"{new_country or country}/{new_state}"
    return ""


def _agreed(values) -> str:
    """Der eine Wert, den alle nicht leeren Einträge nennen, sonst ""."""
    found = {v for v in values if v}
    return found.pop() if len(found) == 1 else ""


def match(url: str, candidates: list) -> dict | None:
    """Land, Bundesland und Logo-Adresse aus den Einträgen, die auf dieselbe
    Stream-Adresse zeigen. None: kein sicherer Treffer."""
    key = url_key(url)
    if key is None:
        return None
    hits, seen = [], set()
    for entry in candidates:
        if not isinstance(entry, dict) or entry.get("stationuuid") in seen:
            continue
        if key in (url_key(entry.get("url")), url_key(entry.get("url_resolved"))):
            seen.add(entry.get("stationuuid"))
            hits.append(entry)
    if not hits:
        return None
    countries = [str(h.get("countrycode") or "").upper() for h in hits]
    country = _agreed(c if re.fullmatch(r"[A-Z]{2}", c) else "" for c in countries)
    state = _agreed(_state_of(h) for h in hits) if country == "DE" else ""

    def preference(hit):
        exact = url in (hit.get("url"), hit.get("url_resolved"))
        return (exact, int(hit.get("votes") or 0))

    ranked = sorted(hits, key=preference, reverse=True)
    logos = [h["favicon"] for h in ranked if h.get("favicon")]
    spot = next((h for h in ranked
                 if h.get("geo_lat") is not None and h.get("geo_long") is not None), {})
    return {"country": country, "state": state, "logo_urls": logos[:3],
            "uuid": str(ranked[0].get("stationuuid") or ""),
            "lat": spot.get("geo_lat"), "lon": spot.get("geo_long"),
            "checkok": int(any(h.get("lastcheckok") for h in hits))}


def search_terms(name: str) -> list:
    """Suchbegriffe für die Namenssuche, vom genauesten zum gröbsten. Beginnt
    der Name mit einer Frequenz ("105'5 Spreeradio Rock"), zählt zusätzlich
    das erste Wort danach."""
    words = (name or "").split()
    terms = [" ".join(words), " ".join(words[:2]), " ".join(words[:1])]
    letters = [w for w in words if any(c.isalpha() for c in w)]
    if words and words[0] not in letters:
        terms.append(" ".join(letters[:1]))
    return [t for i, t in enumerate(terms) if len(t) >= 3 and t not in terms[:i]]


def codec_from_headers(headers) -> tuple:
    """(Codec, Bitrate in kbit/s oder 0) aus den Kopfzeilen eines Streams."""
    content_type = (headers.get("content-type") or "").split(";")[0].strip().lower()
    first = (headers.get("icy-br") or "").split(",")[0].strip()
    bitrate = int(first) if first.isdigit() and 0 < int(first) <= 9999 else 0
    return _CODECS.get(content_type, ""), bitrate


def traffic_light(zaps_per_hour, green_max: float, red_min: float) -> str:
    if zaps_per_hour is None:
        return "grey"
    if zaps_per_hour >= red_min:
        return "red"
    return "green" if zaps_per_hour <= green_max else "yellow"


# ---------------------------------------------------------------- Netz

def is_public_url(url: str) -> bool:
    """Nur http(s) auf öffentliche Adressen: die Logo-Adresse stammt von
    Fremden und darf nicht ins eigene Netz zeigen."""
    try:
        parts = urllib.parse.urlsplit(url or "")
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return False
        infos = socket.getaddrinfo(parts.hostname, parts.port or 80, type=socket.SOCK_STREAM)
        return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)
    except (OSError, ValueError):
        return False


class _PublicRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_public_url(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Net:
    """Alle Netzzugriffe an einer Stelle (in den Tests ersetzbar)."""

    def __init__(self, user_agent: str):
        self.user_agent = user_agent
        self._server = None

    def _request(self, url: str, headers=None):
        return urllib.request.Request(url, headers={"User-Agent": self.user_agent, **(headers or {})})

    def _servers(self) -> list:
        """Aktuelle API-Server per DNS, wie radio-browser es vorgibt."""
        names = []
        try:
            for info in socket.getaddrinfo(API_DNS_NAME, 443, type=socket.SOCK_STREAM):
                try:
                    name = socket.gethostbyaddr(info[4][0])[0]
                except OSError:
                    continue
                if name.endswith(".api.radio-browser.info") and name not in names:
                    names.append(name)
        except OSError:
            pass
        random.shuffle(names)
        return names or [API_DNS_NAME]

    def api(self, path: str, params: dict) -> list:
        """Liste von Sendereinträgen. Wirft OSError, wenn kein Server antwortet."""
        servers = [self._server] if self._server else self._servers()
        error = None
        for server in servers:
            url = f"https://{server}{path}?{urllib.parse.urlencode(params)}"
            try:
                with urllib.request.urlopen(self._request(url), timeout=HTTP_TIMEOUT) as resp:
                    data = json.loads(resp.read(MAX_API_BYTES))
                if not isinstance(data, list):
                    raise ValueError("keine Liste")
                self._server = server
                return data
            except (OSError, ValueError, http.client.HTTPException) as e:
                error = e
        self._server = None
        raise OSError(f"radio-browser nicht erreichbar: {error}")

    def stream_format(self, url: str) -> tuple:
        """Liest nur die Kopfzeilen des Streams."""
        try:
            req = self._request(url, {"Icy-MetaData": "1"})
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
                return codec_from_headers(resp.headers)
        except (OSError, ValueError, http.client.HTTPException):
            return "", 0

    def image(self, url: str) -> bytes | None:
        if not is_public_url(url):
            return None
        try:
            opener = urllib.request.build_opener(_PublicRedirects)
            with opener.open(self._request(url), timeout=HTTP_TIMEOUT) as resp:
                data = resp.read(MAX_LOGO_BYTES + 1)
        except (OSError, ValueError, http.client.HTTPException):
            return None
        return data if len(data) <= MAX_LOGO_BYTES else None


def image_format(data: bytes) -> str:
    """ffmpeg-Eingabeformat nach den ersten Bytes, "" für alles andere (auch SVG)."""
    for magic, name in _LOGO_MAGIC:
        if data.startswith(magic):
            return name
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp_pipe"
    return ""


def shrink_logo(data: bytes, target: str) -> bool:
    """Verkleinert auf höchstens LOGO_PIXELS und speichert als PNG. Das Format
    wird fest vorgegeben, damit ffmpeg nichts anderes darin erkennt."""
    input_format = image_format(data)
    if not input_format:
        return False
    scale = (f"scale=w='min({LOGO_PIXELS},iw)':h='min({LOGO_PIXELS},ih)'"
             ":force_original_aspect_ratio=decrease")
    with tempfile.TemporaryDirectory() as tmp:
        source, result = os.path.join(tmp, "in"), os.path.join(tmp, "out.png")
        with open(source, "wb") as f:
            f.write(data)
        try:
            subprocess.run(
                ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
                 "-max_pixels", "16000000", "-f", input_format, "-i", source,
                 "-vf", scale, "-frames:v", "1", "-f", "image2", "-c:v", "png", result],
                check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with open(result, "rb") as f:
                small = f.read()
        except (OSError, subprocess.SubprocessError):
            return False
    with open(target, "wb") as f:
        f.write(small)
    return True


# ---------------------------------------------------------------- Speicher

class StationInfo:
    def __init__(self, db_path: str, user_agent: str, get_cfg, get_stations, net=None,
                 get_night_stations=None):
        self.db_path = db_path
        self.logo_dir = os.path.join(os.path.dirname(os.path.abspath(db_path)), "logos")
        self._get_cfg = get_cfg
        self._get_stations = get_stations
        # Alle Sender, aber nur während des Nachtfensters, sonst [].
        self._get_night_stations = get_night_stations or (lambda: [])
        self.net = net or Net(user_agent)
        self._lock = threading.Lock()
        self._forced = {}       # station_id -> Sender (Knopf "Infos neu holen")
        self._wake = threading.Event()
        self._retry_after = 0.0
        self._chatter = (0.0, 0.0, {})  # (berechnet um, Mindestzeit, Werte)
        os.makedirs(self.logo_dir, exist_ok=True)
        with self._connect() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS station_info ("
                         "station_id TEXT PRIMARY KEY, url TEXT NOT NULL, fetched_at REAL NOT NULL,"
                         " country TEXT NOT NULL, state TEXT NOT NULL, codec TEXT NOT NULL,"
                         " bitrate INTEGER NOT NULL, logo TEXT NOT NULL)")
            conn.execute("CREATE TABLE IF NOT EXISTS station_override ("
                         "station_id TEXT PRIMARY KEY, country TEXT NOT NULL, state TEXT NOT NULL,"
                         " logo_url TEXT NOT NULL, logo TEXT NOT NULL)")
            # Alle Spalten eines CSV-Imports im Original (csv_import.py), als JSON.
            conn.execute("CREATE TABLE IF NOT EXISTS station_csv ("
                         "station_id TEXT PRIMARY KEY, imported_at REAL NOT NULL,"
                         " data TEXT NOT NULL)")
            have = {r[1] for r in conn.execute("PRAGMA table_info(station_info)")}
            for column, kind in _ORIGIN_COLUMNS:
                if column not in have:
                    conn.execute(f"ALTER TABLE station_info ADD COLUMN {column} {kind}")
        conn.close()
        self._load()

    def start(self):
        threading.Thread(target=self._run, daemon=True, name="station-info").start()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _query(self, sql: str, args=()) -> list:
        conn = self._connect()
        try:
            with conn:
                return [dict(r) for r in conn.execute(sql, args).fetchall()]
        finally:
            conn.close()

    def _load(self):
        info = {r["station_id"]: r for r in self._query("SELECT * FROM station_info")}
        override = {r["station_id"]: r for r in self._query("SELECT * FROM station_override")}
        with self._lock:
            self._info, self._override = info, override

    # ------------------------------------------------------------ Lesen

    def _chatter_values(self, now: float) -> dict:
        """Zapps pro Stunde aus derselben Berechnung wie die Statistik-Seite."""
        at, used, values = self._chatter
        min_seconds = self._get_cfg()["min_hours"] * 3600
        if now - at < CHATTER_CACHE_SECONDS and used == min_seconds:
            return values
        try:
            values = stats.chatter(self.db_path, now, CHATTER_DAYS, min_seconds)
        except sqlite3.Error as e:
            log.debug("🏷 Sender-Infos: Statistik nicht lesbar: %s", e)
        self._chatter = (now, min_seconds, values)
        return values

    def snapshot(self, stations: list, now: float | None = None) -> dict:
        """station_id -> Angaben für die Oberfläche. Ohne Netzzugriff."""
        now = time.time() if now is None else now
        cfg = self._get_cfg()
        chatter = self._chatter_values(now)
        with self._lock:
            info, override = self._info, self._override
        result = {}
        for station in stations:
            sid = station["id"]
            row = info.get(sid)
            if row and row["url"] != station["url"]:
                row = None  # Adresse geändert: alte Angaben gelten nicht mehr
            row = row or {}
            manual = override.get(sid, {})
            country, state = _origin(manual, row)
            logo = manual.get("logo") if manual.get("logo_url") else row.get("logo", "")
            zaps = chatter.get(sid)
            if logo == "-":  # Abruf war erfolglos
                logo = ""
            result[sid] = {
                "country": country,
                "state": state,
                "codec": row.get("codec", ""),
                "bitrate": row.get("bitrate", 0),
                "logo": f"/logos/{logo}" if logo else "",
                "chatter": traffic_light(zaps, cfg["green_max"], cfg["red_min"]),
                "zaps_per_hour": zaps,
            }
        return result

    def override(self, station_id: str) -> dict:
        with self._lock:
            row = self._override.get(station_id, {})
        return {k: row.get(k, "") for k in ("country", "state", "logo_url")}

    def origins(self, stations: list) -> dict:
        """station_id -> {"country", "state", "manual"} für den CSV-Import."""
        with self._lock:
            info, override = self._info, self._override
        result = {}
        for station in stations:
            row = info.get(station["id"]) or {}
            if row and row["url"] != station["url"]:
                row = {}
            manual = override.get(station["id"], {})
            country, state = _origin(manual, row)
            result[station["id"]] = {"country": country, "state": state,
                                     "manual": bool(manual.get("country") or manual.get("state"))}
        return result

    def csv_data(self, station_id: str) -> dict:
        rows = self._query("SELECT data FROM station_csv WHERE station_id = ?", (station_id,))
        return json.loads(rows[0]["data"]) if rows else {}

    def proposals(self, stations: list) -> list:
        """Offene Abweichungen zwischen gespeicherter und gefundener Herkunft."""
        with self._lock:
            info, override = self._info, self._override
        result = []
        for station in stations:
            row = info.get(station["id"])
            if not row or row["url"] != station["url"] or not row["proposal"]:
                continue
            old = _origin(override.get(station["id"], {}), row)
            new_country, new_state = row["proposal"].split("/")
            result.append({"id": station["id"], "name": station["name"],
                           "old_country": old[0], "old_state": old[1],
                           "new_country": new_country, "new_state": new_state})
        return result

    def directory_status(self) -> dict:
        """station_id -> True/False laut radio-browser ("lastcheckok")."""
        with self._lock:
            return {sid: bool(row["checkok"]) for sid, row in self._info.items()
                    if row["checkok"] is not None}

    # ------------------------------------------------------------ Schreiben

    def resolve_proposal(self, station_id: str, accept: bool):
        """Übernehmen oder dauerhaft ablehnen. Wirft KeyError ohne Vorschlag."""
        with self._lock:
            row = dict(self._info.get(station_id) or {})
        if not row.get("proposal"):
            raise KeyError(station_id)
        if accept:
            country, state = row["proposal"].split("/")
            self._query("UPDATE station_info SET country = ?, state = ?, proposal = '',"
                        " rejected = '' WHERE station_id = ?", (country, state, station_id))
            # Ein Handwert würde den bestätigten sonst weiter verdecken.
            self._query("UPDATE station_override SET country = '', state = ''"
                        " WHERE station_id = ?", (station_id,))
        else:
            self._query("UPDATE station_info SET proposal = '', rejected = ?"
                        " WHERE station_id = ?", (row["proposal"], station_id))
        self._load()

    def set_override(self, station_id: str, country: str, state: str, logo_url: str):
        """Von Hand eingetragene Werte; alles leer löscht den Eintrag. Wirft
        ValueError bei ungültigen Werten."""
        country = (country or "").strip().upper()
        state = (state or "").strip().lower()
        logo_url = (logo_url or "").strip()
        if country and not re.fullmatch(r"[A-Z]{2}", country):
            raise ValueError("Land bitte als zwei Buchstaben angeben (z.B. DE, GB).")
        if state and state not in STATES:
            raise ValueError("Unbekanntes Bundesland.")
        if state and not country:
            country = "DE"  # leer heißt "automatisch"; das Bundesland legt es fest
        if state and country != "DE":
            raise ValueError("Ein Bundesland gibt es nur mit Land DE.")
        if logo_url and urllib.parse.urlsplit(logo_url).scheme not in ("http", "https"):
            raise ValueError("Die Logo-Adresse muss mit http:// oder https:// beginnen.")
        if not (country or state or logo_url):
            self._query("DELETE FROM station_override WHERE station_id = ?", (station_id,))
        else:
            old = self.override(station_id)
            with self._lock:
                logo = self._override.get(station_id, {}).get("logo", "")
            self._query("INSERT OR REPLACE INTO station_override VALUES (?, ?, ?, ?, ?)",
                        (station_id, country, state, logo_url,
                         logo if old["logo_url"] == logo_url else ""))
        self._load()
        self._wake.set()

    def store_csv(self, items: list, now: float | None = None):
        """items: [(Sender, CSV-Zeile, (Land, Bundesland) oder None)], alles in
        einer Transaktion. Leere Zellen lassen früher Importiertes stehen."""
        now = time.time() if now is None else now
        with self._lock:
            info = self._info
        conn = self._connect()
        try:
            with conn:
                for station, data, origin in items:
                    sid, url = station["id"], station["url"]
                    old = conn.execute("SELECT data FROM station_csv WHERE station_id = ?",
                                       (sid,)).fetchone()
                    merged = {**(json.loads(old["data"]) if old else {}),
                              **{k: v for k, v in data.items() if v}}
                    conn.execute("INSERT OR REPLACE INTO station_csv VALUES (?, ?, ?)",
                                 (sid, now, json.dumps(merged, ensure_ascii=False)))
                    if not origin or not origin[0]:
                        continue
                    row = info.get(sid)
                    if row and row["url"] == url:
                        # Der ersetzte Fund gilt als abgelehnt, sonst schlüge ihn
                        # der nächste Abruf gleich wieder vor.
                        replaced = _deviation(origin, (row["country"], row["state"]))
                        conn.execute("UPDATE station_info SET country = ?, state = ?, proposal = '',"
                                     " rejected = ? WHERE station_id = ?",
                                     (*origin, replaced or row["rejected"], sid))
                    else:
                        # fetched_at 0: Codec und Logo holt der nächste Abruf, die
                        # Herkunft bleibt dabei stehen (_fetch füllt nur Lücken).
                        conn.execute("INSERT OR REPLACE INTO station_info (station_id, url,"
                                     " fetched_at, country, state, codec, bitrate, logo)"
                                     " VALUES (?, ?, 0, ?, ?, '', 0, '')", (sid, url, *origin))
        finally:
            conn.close()
        self._load()
        self._wake.set()

    def forget(self, station_id: str):
        """Beim Löschen eines Senders: ein neuer mit gleicher ID erbt nichts."""
        for table in ("station_info", "station_override", "station_csv"):
            self._query(f"DELETE FROM {table} WHERE station_id = ?", (station_id,))
        self._load()

    def refresh(self, station: dict):
        """Knopf "Infos neu holen" (auch für deaktivierte Sender)."""
        with self._lock:
            self._forced[station["id"]] = station
        self._retry_after = 0.0
        self._wake.set()

    def wake(self):
        """Schalter oder Senderliste haben sich geändert."""
        self._wake.set()

    # ------------------------------------------------------------ Holen

    def _run(self):
        pause = CHECK_SECONDS
        while True:
            self._wake.wait(pause)
            self._wake.clear()
            pause = CHECK_SECONDS
            try:
                if self.update_once():
                    pause = NIGHT_PAUSE_SECONDS
            except Exception:  # darf nie den Thread beenden
                log.warning("🏷 Sender-Infos: Abruf fehlgeschlagen.", exc_info=True)

    def update_once(self, now: float | None = None):
        """Holt alles, was bei den aktiven Sendern fehlt oder veraltet ist, und
        nachts je Aufruf einen weiteren Sender. True: nachts ist noch mehr
        offen. Tut ohne Schalter nichts."""
        if not self._get_cfg()["enabled"]:
            return False
        now = time.time() if now is None else now
        with self._lock:
            forced, self._forced = self._forced, {}
        todo = dict(forced)
        backlog = []
        if now >= self._retry_after:
            for station in self._get_stations():
                if self._is_stale(station, now):
                    todo.setdefault(station["id"], station)
            backlog = [s for s in self._get_night_stations()
                       if s["id"] not in todo and self._is_stale(s, now)]
            if backlog:
                todo[backlog[0]["id"]] = backlog[0]
        for station in todo.values():
            if not self._get_cfg()["enabled"]:
                return False
            try:
                self._fetch(station, now)
            except OSError as e:
                # Nichts speichern: sonst stünde der Ausfall 30 Tage als
                # "kein Treffer" im Cache.
                self._retry_after = now + RETRY_SECONDS
                log.warning("🏷 Sender-Infos: %s — nächster Versuch in %.0f Min.",
                            e, RETRY_SECONDS / 60)
                break
        self._fetch_manual_logos(todo)
        return len(backlog) > 1 and now >= self._retry_after

    def _is_stale(self, station: dict, now: float) -> bool:
        row = self._info.get(station["id"])
        return (not row or row["url"] != station["url"]
                or now - row["fetched_at"] >= REFRESH_SECONDS)

    def _candidates(self, station: dict) -> list:
        url = station["url"]
        found = self.net.api("/json/stations/byurl", {"url": url})
        if match(url, found):
            return found
        for term in search_terms(station["name"]):
            found += self.net.api("/json/stations/search", {"name": term, "limit": 500})
        return found

    def _fetch(self, station: dict, now: float):
        url = station["url"]
        hit = match(url, self._candidates(station)) or {}
        codec, bitrate = self.net.stream_format(url)
        logo = ""
        for logo_url in hit.get("logo_urls", []):
            logo = self._store_logo(logo_url)
            if logo:
                break
        with self._lock:
            old = self._info.get(station["id"])
            manual = dict(self._override.get(station["id"], {}))
        if old and old["url"] != url:
            old = None  # neue Adresse: nichts Altes zu schützen
        old = old or {}
        found = (hit.get("country", ""), hit.get("state", ""))
        proposal = _deviation(_origin(manual, old), found)
        rejected = old.get("rejected", "")
        if proposal == rejected:
            proposal = ""
        # Gespeichertes bleibt stehen, der Fund füllt nur Lücken.
        country = old.get("country") or found[0]
        state = old.get("state") or (found[1] if country == found[0] else "")
        row = {"station_id": station["id"], "url": url, "fetched_at": now,
               "country": country, "state": state, "codec": codec, "bitrate": bitrate,
               "logo": logo or old.get("logo", ""), "uuid": hit.get("uuid") or old.get("uuid", ""),
               "lat": hit.get("lat", old.get("lat")), "lon": hit.get("lon", old.get("lon")),
               "checkok": hit.get("checkok"), "proposal": proposal, "rejected": rejected}
        self._query(f"INSERT OR REPLACE INTO station_info ({', '.join(row)})"
                    f" VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
        self._load()
        log.debug("🏷 Sender-Infos: %s — %s", station["name"],
                  f"{hit.get('country') or '?'} {hit.get('state', '')}" if hit else "kein Treffer")

    def _fetch_manual_logos(self, requested: dict):
        """Logos zu von Hand eingetragenen Adressen. Ein Fehlschlag wird als
        "-" vermerkt und erst per Knopf wiederholt."""
        with self._lock:
            override = dict(self._override)
        for sid, row in override.items():
            if not row["logo_url"] or (row["logo"] and sid not in requested):
                continue
            logo = self._store_logo(row["logo_url"])
            if not logo:
                log.warning("🏷 Sender-Infos: Logo nicht nutzbar: %s", row["logo_url"])
            self._query("UPDATE station_override SET logo = ? WHERE station_id = ? AND logo_url = ?",
                        (logo or "-", sid, row["logo_url"]))
        self._load()

    def _store_logo(self, url: str) -> str:
        data = self.net.image(url)
        if not data:
            return ""
        name = hashlib.sha1(data).hexdigest() + ".png"
        path = os.path.join(self.logo_dir, name)
        return name if os.path.isfile(path) or shrink_logo(data, path) else ""
