"""Tests für python/sample_recorder.py, einzeln und im echten Hauptloop:
python3 -m unittest discover -s tests"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import numpy as np
    import sample_recorder as sr
except ImportError:
    np = None
import test_stats  # noqa: E402

A = {"id": "a", "name": "A"}
RATE = 1000
NOW = 1_800_000_000.0


@unittest.skipUnless(np and shutil.which("ffmpeg"), "braucht numpy und ffmpeg")
class RecorderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.now = NOW
        self.start()

    def start(self, max_mb=10):
        self.rec = sr.SampleRecorder(self.folder, max_mb, RATE)

    def feed(self, count, key="k1", station=A):
        for _ in range(count):
            self.now += 1
            self.rec.window(key, station, np.random.randint(-9000, 9000, RATE, dtype=np.int16), self.now)

    def sample(self, clip_id=7, matched=False):
        self.rec.sample(A, matched, clip_id, 2, self.now)

    def rows(self):
        self.rec.close()
        self.assertFalse(self.rec.broken)
        path = os.path.join(self.folder, sr.DB_NAME)
        if not os.path.exists(path):
            return []
        conn = sqlite3.connect(path)
        try:
            return conn.execute("SELECT kind, sample_start, sample_end, duration, clip_id"
                                " FROM recordings ORDER BY ts").fetchall()
        finally:
            conn.close()

    def test_switch_after_speech(self):
        self.feed(20)
        self.sample()
        self.feed(1)
        self.rec.switched()
        self.assertEqual(self.rows(), [(sr.NEW_SWITCHED, 8.0, 10.0, 11.0, 7)])

    def test_known_sample_ends_at_once(self):
        self.feed(20)
        self.sample(matched=True)
        self.rec.switched()
        self.assertEqual(self.rows(), [(sr.MATCH, 8.0, 10.0, 10.0, 7)])

    def test_not_switched_gets_eight_seconds_more(self):
        self.feed(20)
        self.sample()
        self.rec.speech_ended()
        self.feed(12)
        self.assertEqual(self.rows(), [(sr.NEW_KEPT, 8.0, 10.0, 18.0, 7)])

    def test_later_switch_does_not_change_the_kind(self):
        self.feed(20)
        self.sample()
        self.feed(1)
        self.rec.speech_ended()
        self.feed(3)
        self.rec.switched()
        self.assertEqual(self.rows(), [(sr.NEW_KEPT, 8.0, 10.0, 14.0, 7)])

    def test_buffer_starts_empty_after_a_switch(self):
        self.feed(20)
        self.feed(5, key="k2")
        self.sample()
        self.rec.switched()
        self.assertEqual(self.rows(), [(sr.NEW_SWITCHED, 3.0, 5.0, 5.0, 7)])

    def test_buffer_starts_empty_after_a_pause(self):
        self.feed(20)
        self.now += 60
        self.feed(4)
        self.sample()
        self.rec.switched()
        self.assertEqual(self.rows()[0][1:3], (2.0, 4.0))

    def test_unclear_kind_is_not_recorded(self):
        self.feed(20)
        self.sample()
        self.feed(1, key="k2")  # von Hand umgeschaltet, während noch geredet wurde
        self.assertEqual(self.rows(), [])

    def test_limit_deletes_the_oldest(self):
        self.rec.close()
        self.start(max_mb=0.05)  # Rauschen: rund 20 KB je Aufnahme
        for clip_id in range(1, 7):
            self.feed(10)
            self.sample(clip_id)
            self.rec.switched()
        rows = self.rows()
        self.assertEqual([r[4] for r in rows], list(range(7 - len(rows), 7)))
        self.assertTrue(1 <= len(rows) <= 3)
        files = [f for f in os.listdir(self.folder) if f.endswith(".flac")]
        self.assertEqual(len(files), len(rows))
        self.assertLessEqual(sum(os.path.getsize(os.path.join(self.folder, f)) for f in files), 0.05 * 1024 * 1024)

    def test_an_error_switches_off_instead_of_raising(self):
        with self.assertLogs("sample_recorder", "ERROR"):
            self.rec.window("k", A, None, NOW)
            self.rec.window("k", A, None, NOW)
            self.sample()
            self.rec.switched()
        self.assertTrue(self.rec.broken)

    def test_limit_from_environment(self):
        for value, expected in (("500", 500), ("", 0), ("abc", 0), ("-3", 0)):
            self.assertEqual(sr.limit_mb({"SAMPLE_RECORDINGS_MAX_MB": value}), expected)
        self.assertEqual(sr.limit_mb({}), 0)


@unittest.skipUnless(np and test_stats.radiosabbelnich and shutil.which("ffmpeg"), "nur im Container")
class InMainLoopTests(unittest.TestCase):
    """Derselbe Ablauf mit und ohne Aufnahme: am Zappen und Lernen darf sich
    nichts ändern."""

    def run_loop(self, max_mb):
        r = test_stats.radiosabbelnich
        loop = test_stats.MainLoopTests()
        self.addCleanup(loop.doCleanups)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = os.path.join(tmp.name, "fp.db")
        # 20-22: kurz geredet, nicht umgeschaltet. Ab 40: bekannt, Treffer.
        # Auf b ab 60: neu gelernt und umgeschaltet.
        calls = []

        def hashes(pcm, rate):
            calls.append(len(pcm))
            group = "xxy"[min(len(calls), 3) - 1]
            return [(f"{group}{i}", i) for i in range(40)]

        def speaking(url, sec):
            return (20 < sec <= 22 or 40 < sec <= 45) if url.endswith("a") else 60 < sec <= 70

        with mock.patch.dict(os.environ, {"SAMPLE_RECORDINGS_MAX_MB": max_mb}), \
                mock.patch.object(sr, "FOLDER", os.path.join(tmp.name, "rec")), \
                mock.patch.object(r, "FINGERPRINT_CLIPS_DIR", os.path.join(tmp.name, "clips")), \
                mock.patch.object(r.fingerprint, "fingerprint_clip", hashes):
            loop.run_loop(80, speaking, fingerprint_db=db)
        conn = sqlite3.connect(db)
        clips = conn.execute("SELECT id, label, times_seen FROM clips").fetchall()
        conn.close()
        path = os.path.join(tmp.name, "rec", sr.DB_NAME)
        rows = []
        if os.path.exists(path):
            conn = sqlite3.connect(path)
            rows = conn.execute("SELECT clip_id, station_id, kind, sample_start, sample_end, duration"
                                " FROM recordings ORDER BY ts").fetchall()
            conn.close()
        return {"events": loop.recorded("switch"), "clips": clips, "calls": calls,
                "opened": loop.opened, "written": loop.written}, rows

    def test_records_all_kinds_and_changes_nothing(self):
        without, no_rows = self.run_loop("")
        with_rec, rows = self.run_loop("50")
        self.assertEqual(without, with_rec)
        self.assertEqual(no_rows, [])
        self.assertEqual([e[2] for e in with_rec["events"]], ["jingle", "speech"])
        self.assertEqual(rows, [(1, "a", sr.NEW_KEPT, 8.0, 10.0, 18.0),
                                (1, "a", sr.MATCH, 8.0, 10.0, 10.0),
                                (2, "b", sr.NEW_SWITCHED, 8.0, 10.0, 11.0)])


if __name__ == "__main__":
    unittest.main()
