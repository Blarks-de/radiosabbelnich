"""Tests für python/dlna_server.py:
python3 -m unittest discover -s tests"""
import http.client
import os
import re
import sys
import threading
import unittest
import xml.etree.ElementTree as ET
from html import unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import dlna_server as dlna  # noqa: E402

CFG = dlna.Config("192.168.1.10", net="192.168.1.0/24", name="Radio & Co")
SOAP = ('<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
        '<u:{0} xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">{1}</u:{0}>'
        "</s:Body></s:Envelope>")


def search(target="ssdp:all", mx="2", man='"ssdp:discover"'):
    return (f"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: {man}\r\n"
            f"MX: {mx}\r\nST: {target}\r\n\r\n").encode()


def browse(object_id="0", flag="BrowseDirectChildren", start="0"):
    return SOAP.format("Browse", f"<ObjectID>{object_id}</ObjectID><BrowseFlag>{flag}"
                                 f"</BrowseFlag><StartingIndex>{start}</StartingIndex>").encode()


class SearchTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(dlna.parse_search(search()), ("ssdp:all", 2))
        self.assertEqual(dlna.parse_search(search(mx="99")), ("ssdp:all", 3))
        self.assertEqual(dlna.parse_search(search(mx="x")), ("ssdp:all", 0))
        self.assertIsNone(dlna.parse_search(search(man='"etwas"')))
        self.assertIsNone(dlna.parse_search(b"NOTIFY * HTTP/1.1\r\n\r\n"))
        self.assertIsNone(dlna.parse_search(b"\xff\x00"))

    def test_replies(self):
        self.assertEqual(len(dlna.search_replies(CFG, "ssdp:all")), 5)
        reply, = dlna.search_replies(CFG, dlna.DEVICE_TYPE)
        self.assertIn(b"LOCATION: http://192.168.1.10:8201/desc.xml\r\n", reply)
        self.assertEqual(dlna.search_replies(CFG, "urn:anderes:geraet:1"), [])

    def test_only_home_interface_and_net(self):
        ssdp = dlna.Ssdp.__new__(dlna.Ssdp)
        ssdp.cfg, ssdp.ifindex = CFG, 2
        self.assertTrue(ssdp.accepts(2, "192.168.1.50"))
        self.assertFalse(ssdp.accepts(493, "192.168.1.50"))
        self.assertFalse(ssdp.accepts(2, "100.64.0.5"))
        self.assertFalse(ssdp.accepts(None, "192.168.1.50"))

    def test_config(self):
        self.assertEqual(CFG.udn, dlna.Config("192.168.1.10").udn)
        self.assertEqual(str(dlna.Config("192.168.1.10").net), "192.168.1.0/24")
        with self.assertRaises(ValueError):
            dlna.Config("")


class SoapTests(unittest.TestCase):
    def result(self, body):
        status, xml = dlna.handle_soap(CFG, "ContentDirectory", body)
        self.assertEqual(status, 200)
        return ET.fromstring(ET.fromstring(xml).find(".//Result").text), xml

    def test_browse(self):
        didl, xml = self.result(browse())
        self.assertEqual(len(didl), 1)
        self.assertEqual(didl[0][0].text, "Radio & Co")
        self.assertIn("http://192.168.1.10:8201/stream.mp3", unescape(xml))
        art = didl[0].find("{urn:schemas-upnp-org:metadata-1-0/upnp/}albumArtURI")
        self.assertEqual(art.text, "http://192.168.1.10:8201/cover.jpg")
        self.assertEqual(self.result(browse(flag="BrowseMetadata"))[0][0].get("id"), "0")
        self.assertEqual(self.result(browse("1", "BrowseMetadata"))[0][0].get("id"), "1")

    def test_paging_ends(self):
        didl, xml = self.result(browse(start="1"))
        self.assertEqual(len(didl), 0)
        self.assertIn("<TotalMatches>1</TotalMatches>", xml)

    def test_errors(self):
        for body, code in ((browse("99"), 701), (browse(flag="x"), 402), (browse(start="x"), 402),
                           (SOAP.format("Loeschen", "").encode(), 401), (b"kein xml", 402),
                           (b"<!DOCTYPE a><a/>", 402), (b"", 402)):
            status, xml = dlna.handle_soap(CFG, "ContentDirectory", body)
            self.assertEqual(status, 500)
            self.assertIn(f"<errorCode>{code}</errorCode>", xml)

    def test_descriptions_match_actions(self):
        ET.fromstring(dlna.device_description(CFG))
        for short, actions in dlna.ACTIONS.items():
            ET.fromstring(dlna.service_description(short))
            for name, arguments in actions.items():
                outputs = [a for a, direction, _ in arguments if direction == "out"]
                values = {"ObjectID": "0", "BrowseFlag": "BrowseMetadata"}
                self.assertEqual(list(dlna.run_action(CFG, short, name, values)), outputs)


class FakeIcecast(BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        self.seen.append(dict(self.headers))
        self.send_response(200)
        self.send_header("icy-name", "Test")
        self.end_headers()
        self.wfile.write(b"ID3" + b"x" * 50000)

    def log_message(self, *args):
        pass


class HttpTests(unittest.TestCase):
    def setUp(self):
        FakeIcecast.seen.clear()
        self.icecast = self.serve(ThreadingHTTPServer(("127.0.0.1", 0), FakeIcecast))
        cfg = dlna.Config("127.0.0.1", port=0, net="127.0.0.0/8",
                          stream_url=f"http://127.0.0.1:{self.icecast.server_port}/x.mp3")
        self.server = self.serve(dlna.Server(cfg, b"PNG", b"JPEG"))

    def serve(self, server):
        threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def ask(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(connection.close)
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        return response, response.read()

    def test_stream(self):
        response, body = self.ask("GET", "/stream.mp3", headers={
            "User-Agent": "Fernseher", "Icy-MetaData": "1", "Range": "bytes=0-"})
        self.assertEqual((response.status, len(body)), (200, 50003))
        self.assertEqual(response.getheader("icy-name"), "Test")
        self.assertEqual(FakeIcecast.seen[0]["User-Agent"], "Fernseher")
        self.assertEqual(FakeIcecast.seen[0]["Icy-MetaData"], "1")

    def test_head_does_not_touch_icecast(self):
        response, body = self.ask("HEAD", "/stream.mp3")
        self.assertEqual((response.status, body), (200, b""))
        self.assertIn("DLNA.ORG_PN=MP3", response.getheader("contentFeatures.dlna.org"))
        self.assertEqual(FakeIcecast.seen, [])

    def test_icecast_down_and_back(self):
        url = self.server.cfg.stream_url
        self.server.cfg.stream_url = "http://127.0.0.1:1/x.mp3"
        for _ in range(dlna.MAX_STREAMS + 1):  # Plätze müssen wieder frei werden
            self.assertEqual(self.ask("GET", "/stream.mp3")[0].status, 502)
        self.server.cfg.stream_url = url
        self.assertEqual(self.ask("GET", "/stream.mp3")[0].status, 200)

    def test_other_paths(self):
        self.assertEqual(self.ask("GET", "/icon.png")[1], b"PNG")
        response, body = self.ask("GET", "/cover.jpg")
        self.assertEqual((response.getheader("Content-Type"), body), ("image/jpeg", b"JPEG"))
        self.assertEqual(self.ask("GET", "/../etc/passwd")[0].status, 404)
        response, body = self.ask("POST", "/control/ContentDirectory", browse())
        self.assertEqual(response.status, 200)
        self.assertTrue(re.search(rb"<NumberReturned>1<", body))
        self.assertEqual(self.ask("POST", "/control/Anderes", b"x")[0].status, 404)
        self.assertEqual(self.ask("SUBSCRIBE", "/event/ContentDirectory")[0].status, 200)

    def test_foreign_net_is_rejected(self):
        with mock.patch.object(self.server.cfg, "allows", return_value=False):
            with self.assertRaises((http.client.HTTPException, OSError)):
                self.ask("GET", "/desc.xml")


if __name__ == "__main__":
    unittest.main()
