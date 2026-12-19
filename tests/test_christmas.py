"""Tests für python/christmas.py:
python3 -m unittest discover -s tests"""
import datetime
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import christmas  # noqa: E402


class DetectionTests(unittest.TestCase):
    def test_keywords_and_known_titles(self):
        for text in ("Wham! - Last Christmas", "Rolf Zuckowski - In der Weihnachtsbäckerei",
                     "Melanie Thornton - Wonderful Dream (Holidays Are Coming)",
                     "Bing Crosby - Jingle Bells", "Winterweihnacht", "Eartha Kitt - Santa Baby",
                     "The Pogues - Fairytale Of New York", "José Feliciano - Feliz Navidad"):
            self.assertTrue(christmas.looks_christmas(text), text)

    def test_lookalikes_are_not_christmas(self):
        for text in ("Santana - Smooth", "Roland Kaiser - Santa Maria", "Everclear - Santa Monica",
                     "Noel Gallagher - In The Heat Of The Moment", "SWR3 Jingle", "", None):
            self.assertFalse(christmas.looks_christmas(text), text)


class SeasonTests(unittest.TestCase):
    def on(self, month, day, **cfg):
        cfg = {"mode": "period", "start": "11-01", "end": "01-31", **cfg}
        return christmas.active(cfg, datetime.date(2026, month, day))

    def test_period_over_new_year(self):
        self.assertEqual([self.on(*d) for d in ((10, 31), (11, 1), (12, 24), (1, 31), (2, 1))],
                         [False, True, True, True, False])

    def test_period_within_a_year(self):
        self.assertTrue(self.on(12, 6, start="12-01", end="12-26"))
        self.assertFalse(self.on(1, 6, start="12-01", end="12-26"))

    def test_off_and_always(self):
        self.assertFalse(self.on(12, 24, mode="off"))
        self.assertTrue(self.on(6, 1, mode="always"))

    def test_day_month_input(self):
        self.assertEqual(christmas.parse_day("1.11."), "11-01")
        self.assertEqual(christmas.parse_day("06.01"), "01-06")
        for bad in ("32.1.", "1.13.", "abc", ""):
            with self.assertRaises(ValueError):
                christmas.parse_day(bad)


class BrakeTests(unittest.TestCase):
    def test_pauses_after_five_skips_in_ten_minutes(self):
        brake = christmas.Brake()
        for i in range(5):
            self.assertTrue(brake.allow(i * 30))
        self.assertFalse(brake.allow(200))
        self.assertFalse(brake.allow(200 + 599))
        self.assertTrue(brake.allow(200 + 601))

    def test_spread_out_skips_never_pause(self):
        brake = christmas.Brake()
        self.assertTrue(all(brake.allow(i * 200) for i in range(20)))


def found(*genres, title="Stay Another Day"):
    return {"results": [{"trackName": title, "primaryGenreName": g} for g in genres]}


class OnlineTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marks = christmas.Marks(os.path.join(tmp.name, "f.db"))
        self.calls = []

    def check(self, answer):
        def fetch(artist, title):
            self.calls.append(title)
            if isinstance(answer, Exception):
                raise answer
            return answer
        return christmas.OnlineCheck(self.marks, fetch, background=False)

    def test_enough_holiday_genres_with_the_same_title(self):
        share = christmas.holiday_share
        self.assertTrue(share(found("Pop", "Holiday", "Christmas: Pop", "Pop"), "Stay Another Day"))
        self.assertFalse(share(found("Holiday", "Pop", "Pop"), "Stay Another Day"))
        self.assertFalse(share(found("Holiday", "Holiday", title="Other"), "Stay Another Day"))

    def test_asked_once_and_remembered(self):
        online = self.check(found("Holiday", "Holiday"))
        self.assertIsNone(online.get("East 17", "Stay Another Day", now=100))
        self.assertTrue(online.get("East 17", "Stay Another Day", now=200))
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(christmas.is_christmas(None, ("East 17", "Stay Another Day"),
                                               self.marks, online))

    def test_failure_is_retried_later_not_at_once(self):
        online = self.check(OSError("weg"))
        for now in (100, 200, 100 + christmas.RETRY_AFTER + 1):
            self.assertIsNone(online.get("East 17", "Stay Another Day", now=now))
        self.assertEqual(len(self.calls), 2)

    def test_manual_no_beats_online_and_needs_no_request(self):
        self.marks.set("East 17", "Stay Another Day", False)
        online = self.check(found("Holiday", "Holiday"))
        self.assertFalse(christmas.is_christmas(None, ("East 17", "Stay Another Day"),
                                                self.marks, online))
        self.assertEqual(self.calls, [])


class UsableIdTests(unittest.TestCase):
    def test_recognition_of_another_title_is_not_marked(self):
        song = {"song_id": 7, "title": "Last Christmas"}
        self.assertEqual(christmas.usable_id(song, None), 7)
        self.assertEqual(christmas.usable_id(song, ("Wham!", "Last Christmas (Single)")), 7)
        self.assertIsNone(christmas.usable_id(song, ("Queen", "Radio Ga Ga")))
        self.assertEqual(christmas.usable_id({"song_id": 8, "title": None}, ("A", "B")), 8)


class MarkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.marks = christmas.Marks(os.path.join(tmp.name, "f.db"))

    def test_mark_by_artist_and_title_ignores_case_and_punctuation(self):
        self.marks.set("Chris Rea", "Driving Home", True)
        self.assertIs(self.marks.get("CHRIS REA ", "Driving  home!"), True)
        self.assertIsNone(self.marks.get("Chris Rea", "Josephine"))

    def test_nothing_to_mark_without_title(self):
        self.marks.set("", "", True)
        self.assertIsNone(self.marks.get("", ""))

    def test_explicit_no_beats_keywords(self):
        self.marks.set("Queen", "Thank God It's Christmas", False)
        song = {"artist": "Queen", "title": "Thank God It's Christmas"}
        self.assertFalse(christmas.is_christmas(song, None, self.marks))
        self.assertTrue(christmas.is_christmas(None, ("Wham!", "Last Christmas"), self.marks))

    def test_flag_of_the_recognized_song(self):
        song = {"artist": None, "title": None, "is_christmas": True}
        self.assertTrue(christmas.is_christmas(song, None, self.marks))
        song = {"artist": "Wham!", "title": "Last Christmas", "is_christmas": False}
        self.assertFalse(christmas.is_christmas(song, None, self.marks))

    def test_stream_title_wins_over_older_recognition(self):
        old = {"artist": "Wham!", "title": "Last Christmas", "is_christmas": True}
        self.assertFalse(christmas.is_christmas(old, ("Queen", "Radio Ga Ga"), self.marks))


if __name__ == "__main__":
    unittest.main()
