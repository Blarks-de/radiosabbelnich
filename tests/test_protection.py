"""Tests für python/protection.py: python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import now_playing  # noqa: E402
import protection  # noqa: E402
import settings_store  # noqa: E402

CFG = {"enabled": True, "artists": ["Queen", "Freddie Mercury", "AC/DC"], "max_minutes": 5}


def song(artist, title="Song", source="stream", **kw):
    return now_playing.Song(f"{artist} - {title}", source, artist, title, **{"starts_at": 1000.0, **kw})


class MatchTests(unittest.TestCase):
    def match(self, *args, **kw):
        return protection.matched_artist(song(*args, **kw), CFG["artists"])

    def test_hits(self):
        for artist in ("Queen", "QUEEN", "Queen & David Bowie", "David Bowie & Queen", "Queen feat. X",
                       "X feat. Queen", "X ft. Freddie Mercury", "Queen + Adam Lambert",
                       "X, Queen", "X / Queen", "X; Queen", "AC/DC", "X (feat. Queen)"):
            self.assertIsNotNone(self.match(artist), artist)
        self.assertEqual(self.match("X", "Song (feat. Freddie Mercury)"), "Freddie Mercury")
        self.assertEqual(self.match("X", "Song feat. Queen"), "Queen")

    def test_no_hits(self):
        for artist in ("Queens of the Stone Age", "Queensrÿche", "The Queen Extravaganza", "Dancing Queen"):
            self.assertIsNone(self.match(artist), artist)
        self.assertIsNone(self.match("ABBA", "Dancing Queen"))
        self.assertIsNone(self.match("X", "Queen"))  # Titel zählt bei verlässlicher Reihenfolge nicht

    def test_uncertain_order_checks_both_parts(self):
        self.assertEqual(self.match("Innuendo", "Queen", source="icy"), "Queen")
        self.assertIsNone(self.match("Dancing Queen", "ABBA", source="icy"))


class CheckTests(unittest.TestCase):
    def test_off_missing_and_stale(self):
        self.assertIsNone(protection.check(song("Queen"), {**CFG, "enabled": False}, 1001.0))
        self.assertIsNone(protection.check(None, CFG, 1001.0))
        self.assertIsNone(protection.check(song("Queen", starts_at=None), CFG, 1001.0))
        self.assertEqual(protection.check(song("Queen"), CFG, 1000.0 + 299), "Queen")
        self.assertIsNone(protection.check(song("Queen"), CFG, 1000.0 + 301))

    def test_known_duration_wins_over_max(self):
        long = song("Queen", ends_at=1000.0 + 360, duration_known=True)
        self.assertEqual(protection.check(long, CFG, 1000.0 + 330), "Queen")
        self.assertIsNone(protection.check(long, CFG, 1000.0 + 361))


class WatcherTests(unittest.TestCase):
    def test_first_seen_survives_same_title_and_dropouts(self):
        watcher, station = protection.IcyWatcher(), {"id": "ndr", "url": "https://x.invalid/ndr"}
        now = [0.0]

        def poll(raw, at):
            now[0] = at
            result = (raw, now_playing.Song(raw, "icy", *raw.split(" - ")) if raw else None)
            with mock.patch.object(now_playing, "current_icy", return_value=result), \
                    mock.patch.object(protection.time, "time", lambda: now[0]):
                watcher.poll(station)
            song = watcher.song("ndr")
            return song.starts_at if song else None

        self.assertEqual(poll("A - Queen", 100.0), 100.0)
        self.assertIsNone(poll(None, 200.0))  # Aussetzer: keine Daten -> normal zappen
        self.assertEqual(poll("A - Queen", 300.0), 100.0)
        self.assertEqual(poll("B - C", 400.0), 400.0)
        self.assertIsNone(watcher.song("anderer"))


class SettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = mock.patch.object(settings_store, "SETTINGS_FILE", os.path.join(tmp.name, "settings.json"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_default_off_and_update(self):
        self.assertEqual(settings_store.load()["artist_protection"],
                         {"enabled": False, "artists": ["Queen", "Freddie Mercury"], "max_minutes": 5})
        cfg = settings_store.update(artist_protection_enabled=True,
                                    artist_protection_artists="Queen\n\n queen \nAC/DC",
                                    artist_protection_max_minutes=7)["artist_protection"]
        self.assertEqual(cfg, {"enabled": True, "artists": ["Queen", "AC/DC"], "max_minutes": 7})
        for bad in (0, 31, "x"):
            with self.assertRaises(ValueError):
                settings_store.update(artist_protection_max_minutes=bad)


if __name__ == "__main__":
    unittest.main()
