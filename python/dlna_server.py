#!/usr/bin/env python3
# Copyright (C) 2026 RadioSabbelNich
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License version 3 (or
# later), as published by the Free Software Foundation. See LICENSE.

"""
dlna_server.py — macht den Stream im Heimnetz automatisch auffindbar.

Eigenständiger Mini-Dienst (eigener Container, siehe Dockerfile.discovery),
teilt keinen Code mit dem Hauptprogramm. Er meldet sich per SSDP als
DLNA-Medienserver mit genau einem Eintrag und reicht den Icecast-Stream
unverändert durch.

Warum DLNA und nicht Bonjour: VLC sucht per mDNS nur nach Dateifreigaben,
RTSP und Chromecast, ein dort angemeldeter MP3-Stream bliebe unsichtbar.

Warum durchreichen statt auf Icecast zu verweisen: Icecast 2.4 beantwortet
HEAD mit "400 Bad Request" und kennt keine DLNA-Header. Viele Fernseher
fragen beides ab, bevor sie abspielen.

Nur Heimnetz: Gesucht und gefunden wird ausschließlich über die
Schnittstelle, die DISCOVERY_IP trägt (nie über VPN oder Docker-Bridges),
und HTTP beantwortet nur Absender aus DISCOVERY_NET.
"""

import fcntl
import http.client
import ipaddress
import logging
import os
import random
import re
import signal
import socket
import struct
import sys
import threading
import time
import uuid
import xml.etree.ElementTree as ET
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

log = logging.getLogger("dlna")

SSDP_GROUP, SSDP_PORT = "239.255.255.250", 1900
# Fehlen im socket-Modul von Python 3.12, Werte aus linux/in.h.
IP_PKTINFO, IP_MULTICAST_ALL = 8, 49
SIOCGIFADDR = 0x8915

MAX_AGE = 1800
ANNOUNCE_SECONDS = 600
MAX_STREAMS = 10          # Icecast selbst erlaubt 50 Hörer insgesamt
MAX_PENDING_REPLIES = 50  # Schutz gegen eine Flut von Suchanfragen
MAX_BODY = 64 * 1024
# Ein pausierender Player nimmt nichts mehr ab. Danach Verbindung schließen,
# sonst bliebe er für immer als Hörer bei Icecast stehen.
CLIENT_TIMEOUT = 60
ICECAST_TIMEOUT = 20

DEVICE_TYPE = "urn:schemas-upnp-org:device:MediaServer:1"
CONTENT_DIRECTORY = "urn:schemas-upnp-org:service:ContentDirectory:1"
CONNECTION_MANAGER = "urn:schemas-upnp-org:service:ConnectionManager:1"
SERVER_HEADER = "Linux/6 UPnP/1.0 RadioSabbelNich/1.0"

# OP=00: nicht spulbar. FLAGS: Streaming-Übertragung, DLNA 1.5.
DLNA_FEATURES = ("DLNA.ORG_PN=MP3;DLNA.ORG_OP=00;DLNA.ORG_CI=0;"
                 "DLNA.ORG_FLAGS=01700000000000000000000000000000")
PROTOCOL_INFO = "http-get:*:audio/mpeg:" + DLNA_FEATURES


class Config:
    def __init__(self, ip, port=8201, net="", name="Radio SabbelNich",
                 stream_url="http://127.0.0.1:8000/radiosabbelnich.mp3"):
        self.ip = str(ipaddress.IPv4Address(ip))
        self.port = int(port)
        self.net = ipaddress.IPv4Network(net or f"{ip}/24", strict=False)
        self.name = name
        self.stream_url = stream_url
        # Fest aus der Adresse abgeleitet: Geräte merken sich Server anhand
        # dieser Kennung, eine zufällige ergäbe nach jedem Start einen neuen.
        self.udn = "uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL,
                                            f"radiosabbelnich-dlna:{self.ip}:{self.port}"))

    @property
    def base(self):
        return f"http://{self.ip}:{self.port}"

    def allows(self, address):
        try:
            return ipaddress.IPv4Address(address) in self.net
        except ValueError:
            return False


def interface_index(ip):
    """Index der Schnittstelle, die `ip` trägt, sonst OSError."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        for index, name in socket.if_nameindex():
            try:
                raw = fcntl.ioctl(sock, SIOCGIFADDR,
                                  struct.pack("256s", name.encode()[:15]))
            except OSError:
                continue  # Schnittstelle ohne IPv4-Adresse
            if socket.inet_ntoa(raw[20:24]) == ip:
                return index
    raise OSError(f"Keine Schnittstelle mit der Adresse {ip}")


# --- SSDP (Suche) ----------------------------------------------------------

def search_targets(cfg):
    """Paare (ST/NT, USN), unter denen sich der Dienst meldet."""
    types = ["upnp:rootdevice", DEVICE_TYPE, CONTENT_DIRECTORY, CONNECTION_MANAGER]
    return [(cfg.udn, cfg.udn)] + [(t, f"{cfg.udn}::{t}") for t in types]


def parse_search(data):
    """(ST, MX) einer gültigen M-SEARCH-Anfrage, sonst None."""
    lines = data.decode("utf-8", "replace").split("\r\n")
    if not lines[0].upper().startswith("M-SEARCH "):
        return None
    headers = {}
    for line in lines[1:]:
        key, sep, value = line.partition(":")
        if sep:
            headers[key.strip().upper()] = value.strip()
    if headers.get("MAN", "").strip('"').lower() != "ssdp:discover" or not headers.get("ST"):
        return None
    try:
        mx = max(0, min(int(headers.get("MX", "0")), 3))
    except ValueError:
        mx = 0
    return headers["ST"], mx


def search_replies(cfg, target):
    return [
        ("HTTP/1.1 200 OK\r\n"
         f"CACHE-CONTROL: max-age={MAX_AGE}\r\n"
         f"DATE: {formatdate(usegmt=True)}\r\n"
         "EXT:\r\n"
         f"LOCATION: {cfg.base}/desc.xml\r\n"
         f"SERVER: {SERVER_HEADER}\r\n"
         f"ST: {st}\r\n"
         f"USN: {usn}\r\n\r\n").encode()
        for st, usn in search_targets(cfg) if target in ("ssdp:all", st)]


def notify_messages(cfg, kind):
    extra = ""
    if kind == "ssdp:alive":
        extra = (f"CACHE-CONTROL: max-age={MAX_AGE}\r\n"
                 f"LOCATION: {cfg.base}/desc.xml\r\n"
                 f"SERVER: {SERVER_HEADER}\r\n")
    return [
        ("NOTIFY * HTTP/1.1\r\n"
         f"HOST: {SSDP_GROUP}:{SSDP_PORT}\r\n"
         f"{extra}NT: {nt}\r\nNTS: {kind}\r\nUSN: {usn}\r\n\r\n").encode()
        for nt, usn in search_targets(cfg)]


class Ssdp:
    def __init__(self, cfg):
        self.cfg = cfg
        self.ifindex = interface_index(cfg.ip)
        self.pending = threading.BoundedSemaphore(MAX_PENDING_REPLIES)

        self.receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.receiver.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Linux stellt einem Socket sonst auch Gruppen zu, denen ANDERE
        # Prozesse auf anderen Schnittstellen beigetreten sind.
        self.receiver.setsockopt(socket.IPPROTO_IP, IP_MULTICAST_ALL, 0)
        self.receiver.setsockopt(socket.IPPROTO_IP, IP_PKTINFO, 1)
        self.receiver.bind((SSDP_GROUP, SSDP_PORT))
        self.receiver.setsockopt(
            socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
            struct.pack("4s4si", socket.inet_aton(SSDP_GROUP),
                        socket.inet_aton(cfg.ip), self.ifindex))

        self.sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sender.bind((cfg.ip, 0))
        self.sender.setsockopt(
            socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
            struct.pack("4s4si", socket.inet_aton("0.0.0.0"),
                        socket.inet_aton(cfg.ip), self.ifindex))
        # TTL 1: kein Router reicht die Meldungen weiter.
        self.sender.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)

    def announce(self, kind):
        for message in notify_messages(self.cfg, kind):
            self.sender.sendto(message, (SSDP_GROUP, SSDP_PORT))

    def accepts(self, ifindex, address):
        return ifindex == self.ifindex and self.cfg.allows(address)

    def listen(self):
        while True:
            data, ancillary, _, addr = self.receiver.recvmsg(2048, 64)
            ifindex = next((struct.unpack_from("i", value)[0]
                            for level, kind, value in ancillary
                            if level == socket.IPPROTO_IP and kind == IP_PKTINFO), None)
            if not self.accepts(ifindex, addr[0]):
                continue
            search = parse_search(data)
            if search is None:
                continue
            replies = search_replies(self.cfg, search[0])
            if not replies or not self.pending.acquire(blocking=False):
                continue
            log.debug("Suche von %s nach %s", addr[0], search[0])
            # Zufällig verzögert, wie UPnP es verlangt, damit nicht alle
            # Geräte im selben Moment antworten.
            timer = threading.Timer(random.uniform(0, search[1]), self._reply,
                                    (replies, addr))
            timer.daemon = True
            timer.start()

    def _reply(self, replies, addr):
        try:
            for reply in replies:
                self.sender.sendto(reply, addr)
        except OSError as exc:
            log.warning("Antwort an %s fehlgeschlagen: %s", addr[0], exc)
        finally:
            self.pending.release()


# --- UPnP-Beschreibungen ---------------------------------------------------

XML_HEAD = '<?xml version="1.0" encoding="utf-8"?>\n'


def device_description(cfg):
    services = "".join(
        f"<service><serviceType>{kind}</serviceType>"
        f"<serviceId>urn:upnp-org:serviceId:{short}</serviceId>"
        f"<SCPDURL>/{short}.xml</SCPDURL>"
        f"<controlURL>/control/{short}</controlURL>"
        f"<eventSubURL>/event/{short}</eventSubURL></service>"
        for kind, short in ((CONTENT_DIRECTORY, "ContentDirectory"),
                            (CONNECTION_MANAGER, "ConnectionManager")))
    return (
        f'{XML_HEAD}<root xmlns="urn:schemas-upnp-org:device-1-0" '
        'xmlns:dlna="urn:schemas-dlna-org:device-1-0">'
        "<specVersion><major>1</major><minor>0</minor></specVersion><device>"
        "<dlna:X_DLNADOC>DMS-1.50</dlna:X_DLNADOC>"
        f"<deviceType>{DEVICE_TYPE}</deviceType>"
        f"<friendlyName>{escape(cfg.name)}</friendlyName>"
        "<manufacturer>RadioSabbelNich</manufacturer>"
        "<modelName>RadioSabbelNich</modelName><modelNumber>1</modelNumber>"
        f"<UDN>{cfg.udn}</UDN>"
        "<iconList><icon><mimetype>image/png</mimetype><width>192</width>"
        "<height>192</height><depth>24</depth><url>/icon.png</url></icon></iconList>"
        f"<serviceList>{services}</serviceList></device></root>")


# Aktion -> [(Argument, Richtung, Typ)]; Grundlage für Beschreibung UND
# Prüfung, welche Aktionen es gibt.
ACTIONS = {
    "ContentDirectory": {
        "Browse": [("ObjectID", "in", "string"), ("BrowseFlag", "in", "string"),
                   ("Filter", "in", "string"), ("StartingIndex", "in", "ui4"),
                   ("RequestedCount", "in", "ui4"), ("SortCriteria", "in", "string"),
                   ("Result", "out", "string"), ("NumberReturned", "out", "ui4"),
                   ("TotalMatches", "out", "ui4"), ("UpdateID", "out", "ui4")],
        "GetSearchCapabilities": [("SearchCaps", "out", "string")],
        "GetSortCapabilities": [("SortCaps", "out", "string")],
        "GetSystemUpdateID": [("Id", "out", "ui4")],
    },
    "ConnectionManager": {
        "GetProtocolInfo": [("Source", "out", "string"), ("Sink", "out", "string")],
        "GetCurrentConnectionIDs": [("ConnectionIDs", "out", "string")],
        "GetCurrentConnectionInfo": [
            ("ConnectionID", "in", "i4"), ("RcsID", "out", "i4"),
            ("AVTransportID", "out", "i4"), ("ProtocolInfo", "out", "string"),
            ("PeerConnectionManager", "out", "string"),
            ("PeerConnectionID", "out", "i4"), ("Direction", "out", "string"),
            ("Status", "out", "string")],
    },
}


def service_description(short):
    actions, variables = "", {}
    for name, arguments in ACTIONS[short].items():
        actions += f"<action><name>{name}</name><argumentList>"
        for argument, direction, kind in arguments:
            variable = f"A_ARG_TYPE_{argument}"
            variables[variable] = kind
            actions += (f"<argument><name>{argument}</name><direction>{direction}</direction>"
                        f"<relatedStateVariable>{variable}</relatedStateVariable></argument>")
        actions += "</argumentList></action>"
    table = "".join(
        f'<stateVariable sendEvents="no"><name>{name}</name>'
        f"<dataType>{kind}</dataType></stateVariable>" for name, kind in variables.items())
    return (f'{XML_HEAD}<scpd xmlns="urn:schemas-upnp-org:service-1-0">'
            "<specVersion><major>1</major><minor>0</minor></specVersion>"
            f"<actionList>{actions}</actionList>"
            f"<serviceStateTable>{table}</serviceStateTable></scpd>")


# --- SOAP ------------------------------------------------------------------

class UpnpError(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code, self.text = code, text


def _didl(content):
    return ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" '
            'xmlns:dlna="urn:schemas-dlna-org:metadata-1-0/">'
            f"{content}</DIDL-Lite>")


def browse(cfg, arguments):
    root = ('<container id="0" parentID="-1" restricted="1" childCount="1">'
            f"<dc:title>{escape(cfg.name)}</dc:title>"
            "<upnp:class>object.container.storageFolder</upnp:class></container>")
    # musicTrack statt audioBroadcast: ältere Fernseher blenden unbekannte
    # Unterklassen aus, musicTrack kennen alle.
    item = ('<item id="1" parentID="0" restricted="1">'
            f"<dc:title>{escape(cfg.name)}</dc:title>"
            "<upnp:class>object.item.audioItem.musicTrack</upnp:class>"
            # JPEG_SM: bis 640x480. JPEG, weil DLNA-Geräte PNG nicht können müssen.
            f'<upnp:albumArtURI dlna:profileID="JPEG_SM">{cfg.base}/cover.jpg</upnp:albumArtURI>'
            f'<res protocolInfo="{PROTOCOL_INFO}" bitrate="24000" '
            f'sampleFrequency="44100" nrAudioChannels="2">{cfg.base}/stream.mp3</res></item>')
    object_id, flag = arguments.get("ObjectID", ""), arguments.get("BrowseFlag", "")
    if object_id not in ("0", "1"):
        raise UpnpError(701, "No such object")
    if flag == "BrowseMetadata":
        entries = [root if object_id == "0" else item]
        total = 1
    elif flag == "BrowseDirectChildren":
        entries = [item] if object_id == "0" else []
        total = len(entries)
        try:
            entries = entries[max(0, int(arguments.get("StartingIndex") or 0)):]
        except ValueError:
            raise UpnpError(402, "Invalid Args") from None
    else:
        raise UpnpError(402, "Invalid Args")
    return {"Result": _didl("".join(entries)), "NumberReturned": len(entries),
            "TotalMatches": total, "UpdateID": 1}


def run_action(cfg, short, action, arguments):
    if action not in ACTIONS[short]:
        raise UpnpError(401, "Invalid Action")
    if action == "Browse":
        return browse(cfg, arguments)
    return {
        "GetSearchCapabilities": {"SearchCaps": ""},
        "GetSortCapabilities": {"SortCaps": ""},
        "GetSystemUpdateID": {"Id": 1},
        "GetProtocolInfo": {"Source": PROTOCOL_INFO, "Sink": ""},
        "GetCurrentConnectionIDs": {"ConnectionIDs": "0"},
        "GetCurrentConnectionInfo": {
            "RcsID": -1, "AVTransportID": -1, "ProtocolInfo": PROTOCOL_INFO,
            "PeerConnectionManager": "", "PeerConnectionID": -1,
            "Direction": "Output", "Status": "OK"},
    }[action]


def soap_envelope(content):
    return (f'{XML_HEAD}<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            f"<s:Body>{content}</s:Body></s:Envelope>")


def handle_soap(cfg, short, body):
    """(HTTP-Status, Antwort-XML) zu einer SOAP-Anfrage."""
    kind = CONTENT_DIRECTORY if short == "ContentDirectory" else CONNECTION_MANAGER
    try:
        # Entity-Deklarationen braucht SOAP nie, sie dienen nur "XML-Bomben".
        if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
            raise UpnpError(402, "Invalid Args")
        try:
            call = ET.fromstring(body).find(
                "{http://schemas.xmlsoap.org/soap/envelope/}Body")[0]
        except (ET.ParseError, TypeError, IndexError, ValueError, LookupError):
            raise UpnpError(402, "Invalid Args") from None
        action = call.tag.rpartition("}")[2]
        arguments = {child.tag.rpartition("}")[2]: (child.text or "").strip()
                     for child in call}
        result = run_action(cfg, short, action, arguments)
    except UpnpError as exc:
        return 500, soap_envelope(
            "<s:Fault><faultcode>s:Client</faultcode><faultstring>UPnPError</faultstring>"
            '<detail><UPnPError xmlns="urn:schemas-upnp-org:control-1-0">'
            f"<errorCode>{exc.code}</errorCode><errorDescription>{exc.text}</errorDescription>"
            "</UPnPError></detail></s:Fault>")
    fields = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in result.items())
    return 200, soap_envelope(
        f'<u:{action}Response xmlns:u="{kind}">{fields}</u:{action}Response>')


# --- HTTP ------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = CLIENT_TIMEOUT

    def version_string(self):
        return SERVER_HEADER

    def log_message(self, fmt, *args):
        log.debug("%s %s", self.client_address[0], fmt % args)

    def _send(self, status, body=b"", content_type='text/xml; charset="utf-8"', headers=()):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        cfg, path = self.server.cfg, urlsplit(self.path).path
        if path == "/stream.mp3":
            self._stream()
        elif path == "/desc.xml":
            self._send(200, device_description(cfg))
        elif path in ("/ContentDirectory.xml", "/ConnectionManager.xml"):
            self._send(200, service_description(path[1:-4]))
        elif path == "/icon.png" and self.server.icon:
            self._send(200, self.server.icon, "image/png")
        elif path == "/cover.jpg" and self.server.cover:
            self._send(200, self.server.cover, "image/jpeg")
        else:
            self._send(404)

    do_HEAD = do_GET

    def do_POST(self):
        match = re.fullmatch(r"/control/(ContentDirectory|ConnectionManager)",
                             urlsplit(self.path).path)
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            length = -1
        if not match or not 0 <= length <= MAX_BODY:
            self.close_connection = True  # ungelesener Rest im Socket
            self._send(400 if match else 404)
            return
        status, body = handle_soap(self.server.cfg, match[1], self.rfile.read(length))
        self._send(status, body, headers=[("EXT", "")])

    # Der eine Eintrag ändert sich nie, es gibt also nichts zu melden. Manche
    # Geräte brechen aber ab, wenn das Abonnieren abgelehnt wird.
    def do_SUBSCRIBE(self):
        self._send(200, headers=[("SID", self.headers.get("SID") or f"uuid:{uuid.uuid4()}"),
                                 ("TIMEOUT", f"Second-{MAX_AGE}")])

    def do_UNSUBSCRIBE(self):
        self._send(200)

    def _stream_headers(self, extra=()):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Accept-Ranges", "none")
        self.send_header("transferMode.dlna.org", "Streaming")
        self.send_header("contentFeatures.dlna.org", DLNA_FEATURES)
        for name, value in extra:
            self.send_header(name, value)
        self.send_header("Connection", "close")
        self.end_headers()

    def _stream(self):
        if self.command == "HEAD":
            self._stream_headers()
            return
        if not self.server.streams.acquire(blocking=False):
            self._send(503)
            return
        upstream = None
        begin, client = None, self.client_address[0]
        try:
            url = urlsplit(self.server.cfg.stream_url)
            # User-Agent weiterreichen, damit die Hörerliste das echte Gerät zeigt.
            headers = {"User-Agent": self.headers.get("User-Agent", "RadioSabbelNich-DLNA")}
            if self.headers.get("Icy-MetaData") == "1":
                headers["Icy-MetaData"] = "1"
            upstream = http.client.HTTPConnection(url.hostname, url.port or 80,
                                                  timeout=ICECAST_TIMEOUT)
            try:
                upstream.request("GET", url.path, headers=headers)
                response = upstream.getresponse()
            except (OSError, http.client.HTTPException) as exc:
                log.warning("Icecast nicht erreichbar: %s", exc)
                self._send(502)
                return
            if response.status != 200:
                log.warning("Icecast antwortet mit %s", response.status)
                self._send(502)
                return
            begin = time.monotonic()
            log.info("Wiedergabe gestartet: %s (%s)", client, headers["User-Agent"])
            self._stream_headers((k, v) for k, v in response.getheaders()
                                 if k.lower().startswith("icy-"))
            # read1: sofort weitergeben, was da ist, statt Blöcke zu füllen.
            while chunk := response.read1(16384):
                self.wfile.write(chunk)
        except OSError as exc:
            log.debug("Verbindung zu %s beendet: %s", client, exc)
        finally:
            if upstream:
                upstream.close()
            self.server.streams.release()
            if begin is not None:
                log.info("Wiedergabe beendet: %s nach %.0f s", client,
                         time.monotonic() - begin)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, cfg, icon=b"", cover=b""):
        self.cfg, self.icon, self.cover = cfg, icon, cover
        self.streams = threading.BoundedSemaphore(MAX_STREAMS)
        # Nur diese eine Adresse, nicht 0.0.0.0: der Container teilt das Netz
        # des Hosts und wäre sonst auch auf dem VPN erreichbar.
        super().__init__((cfg.ip, cfg.port), Handler)

    def verify_request(self, request, client_address):
        # Auch auf der LAN-Adresse kann Verkehr aus einem VPN ankommen, wenn
        # der Host das Heimnetz dorthin weiterleitet.
        if self.cfg.allows(client_address[0]):
            return True
        log.info("Abgewiesen (nicht aus dem Heimnetz): %s", client_address[0])
        return False

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            log.exception("Fehler bei Anfrage von %s", client_address[0])


def load_image(name):
    """Bild neben dieser Datei; fehlt es, läuft der Dienst ohne."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), "rb") as handle:
            return handle.read()
    except OSError as exc:
        log.warning("Bild %s nicht lesbar: %s", name, exc)
        return b""


def main():
    logging.basicConfig(level=os.environ.get("DISCOVERY_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname).1s %(message)s", datefmt="%H:%M:%S")
    try:
        cfg = Config(os.environ.get("DISCOVERY_IP", ""),
                     os.environ.get("DISCOVERY_PORT") or 8201,
                     os.environ.get("DISCOVERY_NET", ""),
                     os.environ.get("DISCOVERY_NAME") or "Radio SabbelNich",
                     os.environ["STREAM_URL"])
    except (KeyError, ValueError) as exc:
        sys.exit(f"Konfiguration unvollständig (DISCOVERY_IP/STREAM_URL in .env?): {exc}")

    server = Server(cfg, load_image("icon.png"), load_image("cover.jpg"))
    ssdp = Ssdp(cfg)
    stop = threading.Event()
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())
    threading.Thread(target=server.serve_forever, name="http", daemon=True).start()
    listener = threading.Thread(target=ssdp.listen, name="ssdp", daemon=True)
    listener.start()
    log.info("%s: auffindbar in %s über %s (Schnittstelle %s)", cfg.name, cfg.net,
             cfg.base, socket.if_indextoname(ssdp.ifindex))

    # Anfangs mehrfach, weil UDP-Meldungen verloren gehen können.
    waits = [1, 3]
    try:
        while True:
            ssdp.announce("ssdp:alive")
            if stop.wait(waits.pop(0) if waits else ANNOUNCE_SECONDS):
                break
            # Adresse umgezogen oder Empfang tot: beenden, Docker startet neu
            # und tritt der Multicast-Gruppe dabei frisch bei.
            if interface_index(cfg.ip) != ssdp.ifindex or not listener.is_alive():
                sys.exit("Schnittstelle geändert oder Empfang beendet, Neustart nötig")
        ssdp.announce("ssdp:byebye")
    except OSError as exc:
        sys.exit(f"Netzwerkfehler: {exc}")


if __name__ == "__main__":
    main()
