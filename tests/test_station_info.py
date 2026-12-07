"""Tests für python/station_info.py:
python3 -m unittest discover -s tests"""
import os
import shutil
import struct
import sys
import tempfile
import unittest
import zlib
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import station_info  # noqa: E402
import stats  # noqa: E402

NOW = 1_800_000_000.0
BOB = {"id": "bob", "name": "RADIO BOB! Blues",
       "url": "https://streams.radiobob.de/blues/mp3-192/mediaplayer/"}


def entry(url=BOB["url"], country="DE", state="Hessen", uuid="1", favicon="", votes=1):
    return {"stationuuid": uuid, "url": url, "url_resolved": url, "countrycode": country,
            "state": state, "favicon": favicon, "votes": votes}


def png(size=200):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + b"\x80" * size * 3 for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class FakeNet:
    def __init__(self, entries=(), down=False, image=None):
        self.entries, self.down, self.picture = list(entries), down, image
        self.calls = []

    def api(self, path, params):
        self.calls.append(path)
        if self.down:
            raise OSError("radio-browser nicht erreichbar")
        return list(self.entries)

    def stream_format(self, url):
        self.calls.append("stream")
        return "MP3", 192

    def image(self, url):
        self.calls.append(url)
        return self.picture


class MatchTests(unittest.TestCase):
    def test_player_suffix_after_format_is_ignored(self):
        found = station_info.match(BOB["url"], [entry("http://streams.radiobob.de/blues/mp3-192/web")])
        self.assertEqual((found["country"], found["state"]), ("DE", "he"))

    def test_other_stream_on_same_host_is_no_match(self):
        self.assertIsNone(station_info.match(BOB["url"], [entry(
            "https://streams.radiobob.de/bob-live/mp3-192/mediaplayer/")]))

    def test_same_host_without_path_needs_same_port(self):
        self.assertIsNone(station_info.match("http://s.example:8000", [entry("http://s.example:9000")]))

    def test_contradicting_fields_stay_empty(self):
        found = station_info.match(BOB["url"], [entry(), entry(state="Bavaria", uuid="2")])
        self.assertEqual((found["country"], found["state"]), ("DE", ""))
        found = station_info.match(BOB["url"], [entry(), entry(country="AT", uuid="2")])
        self.assertEqual((found["country"], found["state"]), ("", ""))

    def test_states_are_normalized(self):
        self.assertEqual(station_info.normalize_state("North Rhine-Westphalia"), "nw")
        self.assertEqual(station_info.normalize_state("Sachsen-Anhalt"), "st")
        self.assertEqual(station_info.normalize_state("Germany"), "")

    def test_search_terms_skip_leading_frequency(self):
        self.assertIn("Spreeradio", station_info.search_terms("105'5 Spreeradio Rock"))

    def test_headers(self):
        self.assertEqual(station_info.codec_from_headers(
            {"content-type": "audio/mpeg", "icy-br": "128,128"}), ("MP3", 128))
        self.assertEqual(station_info.codec_from_headers({"content-type": "text/html"}), ("", 0))

    def test_traffic_light(self):
        light = station_info.traffic_light
        self.assertEqual([light(v, 4, 8) for v in (None, 0, 4, 4.1, 7.9, 8)],
                         ["grey", "green", "green", "yellow", "yellow", "red"])


class SafetyTests(unittest.TestCase):
    def test_only_public_addresses(self):
        for url in ("http://127.0.0.1/a.png", "http://192.168.1.2/a.png", "http://[::1]/a.png",
                    "file:///etc/passwd", "ftp://example.org/a.png"):
            self.assertFalse(station_info.is_public_url(url), url)

    def test_svg_and_playlists_are_rejected(self):
        for data in (b"<svg xmlns='x'/>", b"#EXTM3U\n", b"<html>"):
            self.assertEqual(station_info.image_format(data), "")


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "title_log.db")
        stats.StationStats(self.path)
        self.cfg = {"enabled": True, "green_max": 4, "red_min": 8, "min_hours": 2}
        self.stations = [dict(BOB)]

    def make(self, net):
        self.net = net
        return station_info.StationInfo(self.path, "test", lambda: self.cfg,
                                        lambda: self.stations, net)

    def info(self, infos):
        return infos.snapshot(self.stations, NOW)["bob"]

    def test_switched_off_makes_no_requests(self):
        self.cfg["enabled"] = False
        infos = self.make(FakeNet([entry()]))
        infos.refresh(BOB)
        infos.update_once(NOW)
        self.assertEqual(self.net.calls, [])

    def test_fetched_once_and_again_after_30_days(self):
        infos = self.make(FakeNet([entry()]))
        infos.update_once(NOW)
        first = len(self.net.calls)
        infos.update_once(NOW + 86400)
        self.assertEqual(len(self.net.calls), first)
        infos.update_once(NOW + 31 * 86400)
        self.assertGreater(len(self.net.calls), first)
        got = self.info(infos)
        self.assertEqual((got["country"], got["state"], got["codec"], got["bitrate"]),
                         ("DE", "he", "MP3", 192))

    def test_no_match_is_cached_and_empty(self):
        infos = self.make(FakeNet([]))
        infos.update_once(NOW)
        calls = len(self.net.calls)
        infos.update_once(NOW + 60)
        self.assertEqual(len(self.net.calls), calls)
        got = self.info(infos)
        self.assertEqual((got["country"], got["state"], got["logo"]), ("", "", ""))

    def test_api_down_stores_nothing_and_waits(self):
        infos = self.make(FakeNet(down=True))
        with self.assertLogs("radiozapper", "WARNING"):
            infos.update_once(NOW)
        calls = len(self.net.calls)
        infos.update_once(NOW + 60)
        self.assertEqual(len(self.net.calls), calls)
        self.assertEqual(self.info(infos)["codec"], "")
        self.net.down, self.net.entries = False, [entry()]
        infos.update_once(NOW + station_info.RETRY_SECONDS + 1)
        self.assertEqual(self.info(infos)["country"], "DE")

    def test_manual_values_win_and_survive_refresh(self):
        infos = self.make(FakeNet([entry()]))
        infos.set_override("bob", "de", "by", "")
        infos.update_once(NOW)
        infos.refresh(BOB)
        infos.update_once(NOW + 60)
        self.assertEqual(self.info(infos)["state"], "by")
        infos.set_override("bob", "gb", "", "")
        self.assertEqual((self.info(infos)["country"], self.info(infos)["state"]), ("GB", ""))
        infos.set_override("bob", "", "", "")
        self.assertEqual(self.info(infos)["state"], "he")

    def test_invalid_manual_values(self):
        infos = self.make(FakeNet())
        for args in (("DEU", "", ""), ("GB", "by", ""), ("DE", "xx", ""), ("", "", "file:///x")):
            with self.assertRaises(ValueError):
                infos.set_override("bob", *args)

    def test_changed_url_drops_cached_values(self):
        infos = self.make(FakeNet([entry()]))
        infos.update_once(NOW)
        self.stations[0]["url"] = "http://example.org/neu"
        self.assertEqual(self.info(infos)["country"], "")

    def test_unusable_manual_logo_is_not_shown(self):
        infos = self.make(FakeNet(image=b"<svg/>"))
        infos.set_override("bob", "", "", "https://example.org/logo.svg")
        with self.assertLogs("radiozapper", "WARNING"):
            infos.update_once(NOW)
        self.assertEqual(self.info(infos)["logo"], "")

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg fehlt")
    def test_logo_is_shrunk_to_64_pixels(self):
        infos = self.make(FakeNet([entry(favicon="https://example.org/l.png")], image=png()))
        infos.update_once(NOW)
        logo = self.info(infos)["logo"]
        with open(os.path.join(infos.logo_dir, logo.rsplit("/", 1)[1]), "rb") as f:
            header = f.read(24)
        self.assertEqual(struct.unpack(">II", header[16:24]), (64, 64))

    def test_traffic_light_uses_statistics(self):
        counter = stats.StationStats(self.path)
        counter.window(BOB, False, True, NOW, 3 * 3600)
        for _ in range(30):
            counter.zap(BOB, "speech", True, NOW)
        counter.close()
        infos = self.make(FakeNet())
        got = self.info(infos)
        self.assertEqual((got["chatter"], got["zaps_per_hour"]), ("red", 10.0))
        self.cfg["min_hours"] = 4
        self.assertEqual(self.info(infos)["chatter"], "grey")

    def test_forget(self):
        infos = self.make(FakeNet([entry()]))
        infos.set_override("bob", "AT", "", "")
        infos.update_once(NOW)
        infos.forget("bob")
        self.assertEqual(self.info(infos)["country"], "")
        self.assertEqual(infos.override("bob")["country"], "")


if __name__ == "__main__":
    unittest.main()
