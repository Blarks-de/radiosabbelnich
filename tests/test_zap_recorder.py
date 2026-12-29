import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

try:
    import numpy as np

    import zap_recorder as zr
except ImportError:
    np = zr = None
try:
    import test_stats
except ImportError:
    test_stats = None

RATE = 1000
A = {"id": "a", "name": "A"}


@unittest.skipUnless(zr, "braucht numpy")
class RecorderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.join(tmp.name, "zapp")
        self.now = 1_800_000_000.0

    def recorder(self, mb=500, rate=RATE):
        recorder = zr.ZapRecorder(self.folder, mb, rate)
        self.addCleanup(recorder.close)
        return recorder

    def feed(self, recorder, values, key="k"):
        for value in values:
            self.now += 1
            recorder.window(key, np.full(RATE, value, dtype=np.int16), self.now)

    def snap(self, recorder, delay=None, unsent=0.0, ago=0.0):
        return recorder.snapshot(A, self.now - ago, delay, unsent, self.now)

    def test_keeps_the_last_90_seconds_and_both_positions(self):
        recorder = self.recorder()
        self.feed(recorder, range(140))
        job = self.snap(recorder, delay=7.5, unsent=10, ago=0.5)
        self.assertEqual((job["sent_at"], job["heard_at"], job["duration"]), (90.5, 83.0, 101.0))
        # Fenster 129 (Wert) ging gerade raus: 140 gelesen, 10 noch nicht gesendet.
        self.assertEqual(job["windows"][int(job["sent_at"])][0], 129)
        self.assertEqual(job["ts"], self.now - 0.5)

    def test_unknown_or_impossible_delay_is_stored_as_unknown(self):
        recorder = self.recorder()
        self.feed(recorder, range(20))
        for delay in (None, -1, "5", True, float("nan"), float("inf"), 9999, [1]):
            job = self.snap(recorder, delay)
            self.assertEqual((job["player_delay"], job["heard_at"]), (None, None), delay)
        job = self.snap(recorder, 25)  # hörte noch den Sender davor
        self.assertEqual((job["player_delay"], job["heard_at"]), (25.0, None))

    def test_only_the_running_station_counts(self):
        recorder = self.recorder()
        self.feed(recorder, [1] * 30)
        self.feed(recorder, [2] * 5, key="neu")
        self.assertEqual({w[0] for w in self.snap(recorder)["windows"]}, {2})
        recorder.adopt([np.full(RATE, 3, dtype=np.int16)] * 10, self.now)  # aus dem Vorpuffer
        self.feed(recorder, [4] * 2, key="dritter")
        self.assertEqual([w[0] for w in self.snap(recorder)["windows"]], [3] * 10 + [4] * 2)
        self.now += 60  # angehalten
        self.assertIsNone(self.snap(recorder))
        self.feed(recorder, [5] * 2, key="dritter")
        self.assertIsNone(self.snap(recorder))  # zu kurz
        self.feed(recorder, [5] * 4, key="dritter")
        self.assertEqual({w[0] for w in self.snap(recorder)["windows"]}, {5})
        recorder.reset()
        self.assertIsNone(self.snap(recorder))

    def test_file_is_lossless_and_described_in_the_table(self):
        recorder = self.recorder(rate=44100)
        noise = np.random.default_rng(1).integers(-20000, 20000, 44100 * 4, dtype=np.int16)
        for i in range(4):
            recorder.window("k", noise[i * 44100:(i + 1) * 44100], self.now)
        recorder.save(self.snap(recorder, delay=0.5))
        recorder.save(None)
        recorder.close()
        conn = sqlite3.connect(os.path.join(self.folder, zr.DB_NAME))
        rows = conn.execute("SELECT * FROM recordings").fetchall()
        conn.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1:], (self.now, "a", "A", 4.0, 4.0, 3.5, 0.5))
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(self.folder, rows[0][0]),
                              "-f", "s16le", "-"], capture_output=True, check=True).stdout
        self.assertEqual(pcm, noise.tobytes())

    def test_limit_removes_the_oldest(self):
        recorder = self.recorder(mb=0.02)
        noise = np.random.default_rng(1).integers(-20000, 20000, RATE, dtype=np.int16)
        for _ in range(6):
            for _ in range(4):
                self.now += 1
                recorder.window("k", noise, self.now)
            job = self.snap(recorder)
            job["windows"] = job["windows"][-4:]
            recorder._write(job)
        names = sorted(n for n in os.listdir(self.folder) if n.endswith(".flac"))
        conn = sqlite3.connect(os.path.join(self.folder, zr.DB_NAME))
        self.assertEqual([r[0] for r in conn.execute("SELECT name FROM recordings ORDER BY name")], names)
        conn.close()
        self.assertTrue(0 < len(names) < 6)

    def test_an_error_switches_it_off_quietly(self):
        recorder = self.recorder()
        with self.assertLogs(zr.log, "ERROR"):
            recorder.window("k", None, self.now)
            recorder._ring.append("kaputt")
            self.snap(recorder)
        self.assertIsNone(self.snap(recorder))

    def test_limit_from_env(self):
        for value, expected in (("500", 500), ("", 0), ("0", 0), ("x", 0), ("-3", 0), ("inf", 0), ("nan", 0)):
            self.assertEqual(zr.limit_mb({"ZAPP_RECORDINGS_MAX_MB": value}), expected, value)
        self.assertEqual(zr.limit_mb({}), 0)


@unittest.skipUnless(zr and test_stats and test_stats.radiosabbelnich, "nur im Container")
class InMainLoopTests(unittest.TestCase):
    def run_loop(self, speaking=lambda url, sec: False, max_mb="5", **kwargs):
        """Gibt (gemeldete Aufnahmen, beim Speichern schon geöffnete Quellen, Ablauf) zurück."""
        loop = test_stats.MainLoopTests()
        self.addCleanup(loop.doCleanups)
        jobs, opened = [], []

        def save(recorder, job):
            jobs.append(job)
            opened.append(list(loop.opened))

        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"ZAPP_RECORDINGS_MAX_MB": max_mb}), \
                mock.patch.object(zr, "FOLDER", folder), mock.patch.object(zr.ZapRecorder, "save", save):
            loop.run_loop(80, speaking, **kwargs)
        return jobs, opened, (loop.recorded("switch"), loop.opened, loop.written)

    def test_button_records_after_switching_and_changes_nothing(self):
        def press(state):
            state.request_skip(4.0)
            state.last_skip = (test_stats.MainLoopTests.START + 50, 4.0)  # webui hat hier die echte Uhr

        script = {50: press}
        jobs, opened, flow = self.run_loop(script=dict(script))
        self.assertEqual([(j["station_id"], j["player_delay"]) for j in jobs], [("a", 4.0)])
        self.assertAlmostEqual(jobs[0]["sent_at"], 50, delta=2)
        self.assertEqual(jobs[0]["heard_at"], jobs[0]["sent_at"] - 4)
        self.assertIn("http://b", opened[0])  # da war der nächste Sender schon offen
        no_jobs, _, without = self.run_loop(script=dict(script), max_mb="")
        self.assertEqual((no_jobs, without), ([], flow))

    def test_automatic_switch_records_nothing(self):
        jobs, _, flow = self.run_loop(lambda url, sec: url.endswith("a") and sec > 30)
        self.assertEqual(jobs, [])
        self.assertTrue(flow[0])

    def test_station_click_records_nothing(self):
        jobs, _, flow = self.run_loop(script={30: lambda state: state.request_switch("b")})
        self.assertEqual(jobs, [])
        self.assertTrue(flow[0])


if __name__ == "__main__":
    unittest.main()
