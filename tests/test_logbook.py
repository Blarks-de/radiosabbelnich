"""Tests für python/logbook.py: python3 -m unittest discover -s tests"""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import logbook  # noqa: E402
import now_playing  # noqa: E402
import settings_store  # noqa: E402

STATION = {"id": "s1", "name": "Sender Eins"}


def song(artist="Queen", title="Innuendo"):
    return now_playing.Song(f"{artist} - {title}", "stream", artist, title, 0.0)


class LogbookTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = logbook.TitleLog(os.path.join(tmp.name, "songs.db"))

    def play(self, start, seconds, what=None, station=STATION):
        for t in range(start, start + seconds + 1):
            self.log.observe(station, what or song(), "stream", float(t))
        self.log.drain()

    def titles(self):
        return [(e["station_name"], e["title"], e["started_at"]) for e in self.log.entries()]

    def test_short_visits_are_ignored(self):
        self.play(0, 10)
        self.assertEqual(self.titles(), [])

    def test_once_per_airing(self):
        self.play(1000, 200)
        self.log.reset()              # weggezappt ...
        self.play(1400, 60)           # ... und zurück, Song läuft noch
        self.assertEqual(self.titles(), [("Sender Eins", "Innuendo", 1000.0)])
        self.log.reset()
        self.play(1460 + logbook.AIRING_GAP_SECONDS + 60, 30)
        self.assertEqual(len(self.titles()), 2)

    def test_other_station_and_other_song_are_new(self):
        self.play(0, 30)
        self.play(40, 30, song(title="Breakthru"))
        self.play(80, 30, station={"id": "s2", "name": "Zwei"})
        self.assertEqual(len(self.titles()), 3)

    def test_prune_by_retention(self):
        self.play(0, 30)
        self.play(10 * 86400, 30, song(title="Neu"))
        self.log.prune(5, 11 * 86400)
        self.assertEqual([t[1] for t in self.titles()], ["Neu"])


class KeepDataTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = os.path.join(tmp.name, "titel", "title_log.db")
        self.old = os.path.join(tmp.name, "songs.db")
        self.log = logbook.TitleLog(self.db)

    def play(self, start, seconds, what=None, log=None):
        log = log or self.log
        for t in range(start, start + seconds + 1):
            log.observe(STATION, what or song(), "Stream", float(t))
        log.drain()

    def rows(self, columns="started_at"):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute(f"SELECT {columns} FROM title_log ORDER BY id").fetchall()
        finally:
            conn.close()

    def test_raw_text_is_stored_unchanged(self):
        what = now_playing.song_from_stream_title("Snowman - Sia", "NDR 2", 0.0, "reversed")
        self.play(0, 30, what)
        self.assertEqual(self.rows("artist, title, raw, origin, order_sure"),
                         [("Sia", "Snowman", "Snowman - Sia", "sender", 1)])

    def test_restart_does_not_count_twice(self):
        self.play(1000, 100)
        self.play(1200, 60, log=logbook.TitleLog(self.db))
        self.assertEqual(len(self.rows()), 1)

    def test_same_song_after_long_news_break_counts_once(self):
        self.play(1000, 100)
        end = 1100 + 2 * logbook.AIRING_GAP_SECONDS
        for t in range(1101, end):
            self.log.pause(float(t))
        self.play(end + 25, 200)
        self.assertEqual(len(self.rows()), 1)

    def test_interruption_without_pause_starts_over(self):
        self.play(1000, 100)
        later = 1100 + 2 * logbook.AIRING_GAP_SECONDS   # z.B. Musiksammlung
        self.play(later, 10)
        self.assertEqual(len(self.rows()), 1)           # noch keine 20 s gehört
        self.play(later + 11, 20)
        self.assertEqual(self.rows(), [(1000.0,), (float(later),)])

    def test_expired_title_is_ignored(self):
        self.play(1000, 60, now_playing.Song("A - B", "stream", "A", "B", 0.0, 500.0))
        self.assertEqual(self.rows(), [])

    def test_old_entries_are_copied_once_and_kept(self):
        conn = sqlite3.connect(self.old)
        with conn:
            conn.execute("CREATE TABLE title_log (id INTEGER PRIMARY KEY, started_at REAL,"
                         " last_seen REAL, station_id TEXT, station_name TEXT, artist TEXT,"
                         " title TEXT, source TEXT)")
            conn.execute("INSERT INTO title_log VALUES (7, 1.0, 2.0, 's1', 'Eins', 'A', 'B', 'Stream')")
        conn.close()
        self.db = os.path.join(os.path.dirname(self.old), "neu", "title_log.db")
        logbook.TitleLog(self.db, self.old)
        logbook.TitleLog(self.db, self.old)
        self.assertEqual(self.rows("artist, raw, origin, order_sure"), [("A", None, "sender", None)])
        conn = sqlite3.connect(self.old)
        self.assertEqual(conn.execute("SELECT count(*) FROM title_log").fetchone(), (1,))
        conn.close()

    def test_missing_old_database_is_not_created(self):
        logbook.TitleLog(self.db, self.old)
        self.assertFalse(os.path.exists(self.old))


class OrderTests(unittest.TestCase):
    def test_ndr_sends_title_first(self):
        url = "https://icecast.ndr.de/ndr/ndr2/hamburg/mp3/128/stream.mp3"
        order = now_playing.stream_order(url)
        result = now_playing.song_from_stream_title("Snowman - Sia", "NDR 2", 10.0, order)
        self.assertEqual((result.artist, result.title, result.source, result.ends_at),
                         ("Sia", "Snowman", "stream", None))


class SettingsTests(unittest.TestCase):
    def test_default_off_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(settings_store, "SETTINGS_FILE", os.path.join(tmp, "s.json")):
            self.assertEqual(settings_store.load()["title_log"], {"enabled": False, "retention_days": 3650})
            self.assertEqual(settings_store.update(title_log_enabled=True, title_log_retention_days=7)["title_log"],
                             {"enabled": True, "retention_days": 7})
            for bad in (0, 4000, "x"):
                with self.assertRaises(ValueError):
                    settings_store.update(title_log_retention_days=bad)


if __name__ == "__main__":
    unittest.main()
