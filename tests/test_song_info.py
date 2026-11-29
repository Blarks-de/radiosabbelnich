"""Tests für python/song_info.py: python3 -m unittest discover -s tests"""
import os
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import song_info  # noqa: E402


def release(date, album, secondary=(), status="Official", primary="Album"):
    return {"status": status, "date": date,
            "release-group": {"title": album, "primary-type": primary, "secondary-types": list(secondary)}}


def answer(title, first, *releases):
    return {"recordings": [{"title": title, "first-release-date": first, "releases": list(releases)}]}


class ParseTests(unittest.TestCase):
    def test_earliest_studio_album_wins_over_compilations(self):
        data = answer("Don’t Look Back in Anger", "1995-10-02",
                      release("1995-01-01", "Stop the Clocks", ["Compilation"]),
                      release("1995-10-02", "Morning Glory?"), release("2014", "Morning Glory?"))
        self.assertEqual(song_info.parse(data, "Don't Look Back In Anger (Remastered)"),
                         {"album": "Morning Glory?", "year": 1995})

    def test_album_long_after_first_release_gives_year_only(self):
        data = answer("Burning Heart", "1985", release("2011", "When Seconds Count"))
        self.assertEqual(song_info.parse(data, "Burning Heart"), {"album": None, "year": 1985})

    def test_announced_album_is_ignored(self):
        data = answer("Flying Blind", "2026-10-02", release("2027-02-26", "Flying Blind"))
        self.assertEqual(song_info.parse(data, "Flying Blind", today="2026-11-29"),
                         {"album": None, "year": 2026})

    def test_other_titles_and_empty_answers(self):
        self.assertIsNone(song_info.parse(answer("Other Song", "1990", release("1990", "X")), "Alive"))
        self.assertIsNone(song_info.parse({}, "Alive"))

    def test_clean(self):
        self.assertEqual(song_info._clean("Flying Blind (feat. Myles Kennedy & The Conspirators)"), "Flying Blind")
        self.assertEqual(song_info._clean("Slash feat. Someone"), "Slash")
        self.assertEqual(song_info._clean("(Sittin' On) The Dock of the Bay"), "The Dock of the Bay")


class LookupTests(unittest.TestCase):
    def setUp(self):
        song_info._cache.clear()
        song_info._failed.clear()
        song_info._busy = False

    def run_worker(self, key, search):
        song_info._wanted, song_info._busy = key, True
        with mock.patch.object(song_info, "_search", search), mock.patch.object(song_info.time, "sleep"):
            song_info._worker(key)

    def test_retries_then_caches_and_swaps_order(self):
        calls = []

        def search(artist, title):
            calls.append((artist, title))
            if len(calls) == 1:
                raise urllib.error.URLError("503")
            return answer("Snowman", "2017", release("2017", "Christmas")) if title == "Snowman" else {}

        self.run_worker(("Snowman", "Sia", True), search)  # "Titel - Interpret"
        self.assertEqual(calls, [("Snowman", "Sia"), ("Snowman", "Sia"), ("Sia", "Snowman")])
        self.assertEqual(song_info.get("Snowman", "Sia", True), {"album": "Christmas", "year": 2017})

    def test_gives_up_without_caching(self):
        def search(artist, title):
            raise urllib.error.URLError("503")

        self.run_worker(("A", "B", False), search)
        self.assertNotIn(("A", "B", False), song_info._cache)
        with mock.patch.object(song_info.threading, "Thread", side_effect=AssertionError("Sperre")):
            self.assertIsNone(song_info.get("A", "B"))


if __name__ == "__main__":
    unittest.main()
