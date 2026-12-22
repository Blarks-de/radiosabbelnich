"""Tests für python/gaps.py und seine Auswertung in stats.py:
python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import gaps  # noqa: E402
import settings_store  # noqa: E402
import stats  # noqa: E402

A = {"id": "a", "name": "A"}
B = {"id": "b", "name": "B"}
CFG = {"enabled": True, "threshold_dbfs": -50.0, "min_seconds": 2.0}
LOUD, QUIET = [-18.0] * 10, [-75.0] * 10
NOW = 1_800_000_000.0


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.found = []
        self.now = 100.0
        self.detector = gaps.GapDetector(
            lambda station, kind, begin, seconds, listener:
            self.found.append((station["id"], kind, round(begin, 3), round(seconds, 3))))

    def feed(self, *windows, station=A):
        for levels in windows:
            self.now += 1
            self.detector.window(station, levels, 1.0, True, self.now, CFG)

    def test_edges_are_measured_in_tenths(self):
        self.feed(LOUD, [-18.0] * 7 + [-75.0] * 3, QUIET, [-75.0] * 9 + [-18.0])
        self.assertEqual(self.found, [("a", "silence", 101.7, 2.2)])

    def test_minimum_length(self):
        self.feed(LOUD, QUIET, [-75.0] * 9 + [-18.0], LOUD)  # 1,9 s
        self.assertEqual(self.found, [])
        self.feed(QUIET, QUIET, LOUD)  # genau 2 s
        self.assertEqual(len(self.found), 1)

    def test_switching_ends_the_gap(self):
        self.feed(LOUD, QUIET, QUIET, QUIET)
        self.feed(QUIET, LOUD, station=B)
        self.assertEqual(self.found, [("a", "silence", 101.0, 3.0)])

    def test_missing_data_is_a_dropout_and_ends_the_silence(self):
        self.feed(LOUD, QUIET, QUIET)
        self.now += 5
        self.detector.missing(A, True, self.now)
        self.now += 5
        self.detector.missing(A, True, self.now)
        self.feed(LOUD)
        self.assertEqual(self.found, [("a", "silence", 101.0, 2.0), ("a", "dropout", 103.0, 10.0)])

    def test_dead_air_counts_once(self):
        self.feed(LOUD, *[QUIET] * 30)
        self.detector.dead_air(30.0)
        self.detector.finish()
        self.assertEqual(self.found, [("a", "dead_air", 101.0, 30.0)])

    def test_dead_air_above_the_own_threshold_is_still_recorded(self):
        self.feed(LOUD, *[[-49.0] * 10] * 30)
        self.detector.dead_air(30.0)
        self.assertEqual(self.found, [("a", "dead_air", 101.0, 30.0)])

    def test_finish_without_anything_open(self):
        self.detector.finish()
        self.assertEqual(self.found, [])


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "title_log.db")
        self.stats = stats.StationStats(self.path)

    def build(self, days=None):
        self.stats.close()
        return stats.build(self.path, days, NOW)["gaps"]

    def test_only_silence_counts_the_rest_stands_beside(self):
        self.stats.gap_time(A, NOW, 7200)
        for kind, seconds in (("silence", 2.5), ("silence", 6.0), ("dead_air", 30.0), ("dropout", 9.0)):
            self.stats.gap(A, kind, NOW - 100, seconds, True)
        data = self.build()
        row = data["stations"][0]
        self.assertEqual((row["count"], row["total"], row["longest"], row["per_hour"]), (2, 8.5, 6.0, 1.0))
        self.assertEqual((row["dead_air"], row["dropouts"]), (1, 1))
        self.assertEqual(len(data["recent"]), 4)

    def test_rate_beats_count_and_little_data_comes_last(self):
        c = {"id": "c", "name": "C"}
        for station, seconds, count in ((A, 36000, 3), (B, 3600, 2), (c, 60, 1)):
            self.stats.gap_time(station, NOW, seconds)
            for _ in range(count):
                self.stats.gap(station, "silence", NOW, 3, True)
        rows = self.build()["stations"]
        self.assertEqual([(r["id"], r["per_hour"]) for r in rows], [("b", 2.0), ("a", 0.3), ("c", None)])

    def test_range_and_clean_stations(self):
        self.stats.gap_time(A, NOW, 3600)
        self.stats.gap_time(A, NOW, 3600)
        self.stats.gap(A, "silence", NOW - 20 * 86400, 3, True)
        data = self.build(days=7)
        self.assertEqual((data["stations"], data["clean"]), ([], 1))
        self.assertEqual(stats.build(self.path, None, NOW)["ranking"], [])  # nicht im Sabbel-Ranking


class SettingsTests(unittest.TestCase):
    def test_limits(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(settings_store, "SETTINGS_FILE", os.path.join(tmp, "s.json")):
            settings_store.update(gap_check_threshold_dbfs="-60", gap_check_min_seconds=1.5)
            self.assertEqual(settings_store.load()["gap_check"],
                             {"enabled": True, "threshold_dbfs": -60.0, "min_seconds": 1.5})
            for bad in ({"gap_check_threshold_dbfs": 0}, {"gap_check_min_seconds": float("nan")},
                        {"gap_check_min_seconds": "x"}):
                with self.assertRaises(ValueError):
                    settings_store.update(**bad)


if __name__ == "__main__":
    unittest.main()
