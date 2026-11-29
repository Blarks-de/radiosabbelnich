"""Tests für python/now_playing.py: python3 -m unittest discover -s tests"""
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import now_playing  # noqa: E402

BOB_URL = "https://streams.radiobob.de/bob-live/mp3-192/mediaplayer"


def title_of(raw, icy_name="RADIO BOB - Best of Rock"):
    song = now_playing.song_from_stream_title(raw, icy_name, 1000.0)
    return (song.artist, song.title) if song else None


def flow(title="Innuendo", duration="223"):
    return {"result": {"entry": [{"duration": duration, "song": {"entry": [{"title": title}]}}]}}


def meta_block(text):
    data = f"StreamTitle='{text}';".encode()
    data += b"\0" * (-len(data) % 16)
    return bytes([len(data) // 16]) + data


class StreamTitleTests(unittest.TestCase):
    def test_songs_pass(self):
        self.assertEqual(title_of("Queen - Radio Ga Ga"), ("Queen", "Radio Ga Ga"))
        for raw in ("The Buggles - Video Killed the Radio Star", "Live - I Alone",
                    "The Hits - Nowhere", "Tommy Tutone - 867-5309/Jenny", "will.i.am - Scream & Shout",
                    "Oasis - Don't Look Back In Anger", "Heart - Barracuda",
                    "Bruce Springsteen - Merry Christmas Baby (Live)"):
            self.assertIsNotNone(now_playing.split_song_title(raw, ("Heart London",)), raw)

    def test_station_texts_and_ads_are_no_songs(self):
        # Echte Texte der aktiven Sender (2026-11-29) und eindeutige Werbung.
        cases = (("RADIO BOB - Best of Rock", ()), ("RADIO BOB - Blues", ()),
                 ("RADIO BOB - 80er Rock RWI Test B", ()), ("R.SH Live", ()),
                 ("ROCK ANTENNE - Hamburg", ("ROCK ANTENNE Hamburg",)),
                 ("Rockland Radio - Mainz", ("Rockland Radio",)),
                 ("Leading Britain's Conversation - James Hanson", ("LBC UK",)),
                 ("OLDIE ANTENNE Hamburg", ()), ("Spreeradio 80er", ()), ("80s80s Digital Web", ()),
                 ("Hören - www.sender.example", ()), ("Studio - 0800 1234567", ()),
                 ("Post - studio@sender.example", ()), ("ffn - Jetzt einschalten", ()),
                 ("Antenne - Die besten Hits", ()), ("", ()), (None, ()), (" - Titel", ()),
                 ("Interpret - ", ()),
                 # Titel-Check 2026-11-29 (NDR2, NDR 1 Welle Nord):
                 ("BuLi - Regiotrailer", ()), ("WOE Image TR05.1 REGIO (Purple Disco Machine - Hypnotized) OHNE", ()),
                 ("NDR 1 Welle Nord - Mein Radio. Mein Schleswig-Holstein.", ()))
        for raw, names in cases:
            self.assertIsNone(now_playing.split_song_title(raw, names), raw)

    def test_expires_after_max_duration(self):
        song = now_playing.song_from_stream_title("Queen - Innuendo", None, 1000.0)
        self.assertTrue(song.is_running(1000.0 + now_playing.MAX_TITLE_SECONDS - 1))
        self.assertFalse(song.is_running(1000.0 + now_playing.MAX_TITLE_SECONDS + 1))

    def test_duration_only_for_matching_title(self):
        song = now_playing.song_from_stream_title("Queen - Innuendo", None, 1000.0)
        with mock.patch.object(now_playing, "_get_json", lambda url, timeout: flow()):
            self.assertEqual(now_playing.with_duration(BOB_URL, song).ends_at,
                             1000.0 + 223 + now_playing.END_TOLERANCE_SECONDS)
        for answer in (flow(title="Breakthru"), flow(duration="0"), None, {}):
            with mock.patch.object(now_playing, "_get_json", lambda url, timeout: answer):
                self.assertEqual(now_playing.with_duration(BOB_URL, song).ends_at, song.ends_at)

    def test_hosts_and_station_id(self):
        self.assertEqual(now_playing.stream_order(BOB_URL), "normal")
        self.assertEqual(now_playing.stream_order("http://streams.rsh.de/rsh-live/mp3-192/x"), "normal")
        self.assertEqual(now_playing.stream_order("https://stream.ffn.de/ffn/mp3-192"), "unknown")
        self.assertTrue(now_playing.can_feed("https://stream.ffn.de/ffn/mp3-192"))
        for url in ("https://x.invalid/live.m3u8", "http://x.invalid/a.PLS?x=1", "rtsp://x.invalid/a",
                    "/app/news_mp3/a.mp3"):
            self.assertFalse(now_playing.can_feed(url), url)
        self.assertEqual(now_playing.bob_station_id(BOB_URL), 9)

    def test_uncertain_order_source_and_expiry(self):
        song = now_playing.song_from_stream_title("Snowman - Sia", None, 1000.0, "unknown")
        self.assertEqual((song.source, song.ends_at, song.starts_at), ("icy", None, 1000.0))

    def test_latin1_titles(self):
        self.assertEqual(now_playing._stream_title("StreamTitle='Bublé - Home';".encode("latin-1")), "Bublé - Home")


class FeedTests(unittest.TestCase):
    def run_feed(self, body=b"", headers=None, error=None):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.headers = headers or {}
        response.read.side_effect = io.BytesIO(body).read
        pipe, fallbacks, audio = mock.Mock(), [], []
        pipe.write.side_effect = audio.append
        with mock.patch.object(now_playing.urllib.request, "urlopen",
                               side_effect=error, return_value=response):
            now_playing.feed("http://x.invalid/s", pipe, lambda *a: None, lambda: False,
                             lambda: fallbacks.append(1))
        pipe.close.assert_called_once()
        return b"".join(audio), len(fallbacks)

    def test_plain_audio_is_passed_through(self):
        self.assertEqual(self.run_feed(b"abc", {"content-type": "audio/mpeg"}), (b"abc", 0))

    def test_playlist_error_and_odd_server_fall_back_to_ffmpeg(self):
        self.assertEqual(self.run_feed(b"#EXTM3U", {"content-type": "application/vnd.apple.mpegurl"}), (b"", 1))
        self.assertEqual(self.run_feed(error=OSError("nein")), (b"", 1))
        self.assertEqual(self.run_feed(error=now_playing.http.client.BadStatusLine("ICY 200 OK")), (b"", 1))

class DemuxTests(unittest.TestCase):
    def test_splits_audio_and_titles(self):
        stream = (b"AAAA" + meta_block("RADIO BOB") + b"BBBB" + b"\0" +
                  b"CCCC" + meta_block("Guns N' Roses - November Rain") + b"DD")
        audio, titles = [], []
        now_playing.demux(io.BytesIO(stream), 4, audio.append, titles.append, lambda: False)
        self.assertEqual(b"".join(audio), b"AAAABBBBCCCCDD")
        self.assertEqual(titles, ["RADIO BOB", "Guns N' Roses - November Rain"])


class CurrentSongTests(unittest.TestCase):
    def setUp(self):
        now_playing._cache.clear()

    def test_short_query_is_cached(self):
        with mock.patch.object(now_playing, "fetch_icy_title", return_value=("A - B", "ffn")) as fetch:
            station = {"id": "ffn", "name": "ffn", "url": "https://stream.ffn.de/ffn/mp3-192"}
            raw, song = now_playing.current_icy(station)
            self.assertEqual((raw, song.text, song.source), ("A - B", "A - B", "icy"))
            now_playing.current_icy(station)
            fetch.assert_called_once()

    def test_old_server_does_not_raise(self):
        with mock.patch.object(now_playing.urllib.request, "urlopen",
                               side_effect=now_playing.http.client.BadStatusLine("ICY 200 OK")):
            self.assertEqual(now_playing.fetch_icy_title("http://x.invalid/s"), (None, None))

    def test_rejected_text_is_still_radio_text(self):
        with mock.patch.object(now_playing, "fetch_icy_title", return_value=("Spreeradio 80er", None)):
            station = {"id": "s", "name": "Spreeradio", "url": "https://example.invalid/s"}
            self.assertEqual(now_playing.current_icy(station), ("Spreeradio 80er", None))


if __name__ == "__main__":
    unittest.main()
