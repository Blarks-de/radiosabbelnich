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


def song(date, album_id=1, **extra):
    return {"releaseDate": date + "T00:00:00Z", "collectionId": album_id, **extra}


def album(date, name):
    return {"releaseDate": date + "T00:00:00Z", "collectionName": name}


class ItunesTests(unittest.TestCase):
    def test_original_album_not_sampler_or_deluxe(self):
        albums = [album("1991-11-04", "Discography: The Complete Singles Collection"),
                  album("1986-03-24", "Please: Further Listening (Deluxe Edition)"),
                  album("1986-03-24", "Please (2018 Remaster)"), album("1986-01-01", "Suburbia - Single")]
        self.assertEqual(song_info.parse_itunes([song("1986-03-24")], albums),
                         {"album": "Please", "year": 1986})

    def test_year_only_and_nothing(self):
        self.assertEqual(song_info.parse_itunes([song("1984-01-01")], [album("2011-01-01", "Later")]),
                         {"album": None, "year": 1984})
        self.assertIsNone(song_info.parse_itunes([], []))
        self.assertIsNone(song_info.parse_itunes([song("2027-01-01")], [], today="2026-12-27"))

    def test_artist_with_backing_band(self):
        for found, wanted, same in [("Bob Marley & The Wailers", "Bob Marley", True),
                                    ("Earth, Wind & Fire", "Earth, Wind & Fire", True),
                                    ("Queen, David Bowie", "Queen", True),
                                    ("Simon & Garfunkel", "Simon and Garfunkel", True),
                                    ("The Wailers", "Bob Marley", False),
                                    ("Queens of the Stone Age", "Queen", False),
                                    ("Anderson", "", False)]:
            self.assertEqual(song_info._artist_matches(found, wanted), same, (found, wanted))

    def test_finds_swapped_order_and_skips_various_artists(self):
        hits = [song("1986-03-24", 7, artistName="Pet Shop Boys", trackName="Suburbia"),
                song("1986-03-24", 8, artistName="Pet Shop Boys", trackName="Suburbia",
                     collectionArtistName="Various")]
        answers = [{"results": hits}, {"results": [album("1986-03-24", "Please")]}]
        with mock.patch.object(song_info, "_get_json", side_effect=answers) as get_json:
            self.assertEqual(song_info._itunes("Suburbia", "Pet Shop Boys", True),
                             ({"album": "Please", "year": 1986}, True))
        self.assertIn("id=7&", get_json.call_args.args[0])
        with mock.patch.object(song_info, "_get_json", return_value={"results": hits}):
            self.assertEqual(song_info._itunes("Suburbia", "Pet Shop Boys", False), (None, False))


class DurationTests(unittest.TestCase):
    def hit(self, name, millis, album="X"):
        return {"trackName": name, "trackTimeMillis": millis, "collectionName": album}

    def test_album_then_most_common_without_remixes(self):
        hits = [self.hit("Enola Gay", 213693, "Organisation (Remastered)"), self.hit("Enola Gay", 212400),
                self.hit("Enola Gay", 212300), self.hit("Enola Gay (Extended Mix)", 288813)]
        self.assertEqual(song_info._itunes_duration(hits, "Organisation"), 214.0)
        self.assertEqual(song_info._itunes_duration(hits, None), 212.0)
        self.assertEqual(song_info._itunes_duration(hits[3:], None), 289.0)
        self.assertIsNone(song_info._itunes_duration([{"trackName": "A"}], None))


class LookupTests(unittest.TestCase):
    def setUp(self):
        song_info._cache.clear()
        song_info._failed.clear()
        song_info._quick.clear()
        song_info._busy = False
        song_info._quick_key = None

    def run_worker(self, key, search, itunes=(None, False)):
        song_info._wanted, song_info._busy = key, True
        with mock.patch.object(song_info, "_itunes", side_effect=[itunes]), \
                mock.patch.object(song_info, "_search", search), mock.patch.object(song_info.time, "sleep"):
            song_info._ask_itunes(key)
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

    def test_itunes_stays_visible_while_musicbrainz_is_down(self):
        def search(artist, title):
            calls.append((artist, title))
            raise urllib.error.URLError("503")

        calls, key = [], ("Suburbia", "Pet Shop Boys", True)
        self.run_worker(key, search, ({"album": "Please", "year": 1986}, True))
        self.assertEqual(set(calls), {("Pet Shop Boys", "Suburbia")})  # nur die richtige Reihenfolge
        self.assertNotIn(key, song_info._cache)
        self.assertEqual(song_info.get(*key), {"album": "Please", "year": 1986})

    def test_itunes_does_not_wait_for_musicbrainz(self):
        song_info._busy = True  # alter Song hängt noch in den Wiederholungen
        with mock.patch.object(song_info.threading, "Thread") as thread:
            self.assertIsNone(song_info.get("A", "B"))
            self.assertIsNone(song_info.get("A", "B"))
        thread.assert_called_once()
        self.assertIs(thread.call_args.kwargs["target"], song_info._ask_itunes)
        with mock.patch.object(song_info, "_itunes", side_effect=OSError("weg")):
            song_info._ask_itunes(("A", "B", False))
        self.assertIsNone(song_info._quick_key)
        self.assertEqual(song_info._quick[("A", "B", False)], (None, False))

    def test_musicbrainz_album_wins_but_year_only_does_not(self):
        quick = ({"album": "Leuchtturm", "year": 1983}, False)
        self.run_worker(("N", "L", False), lambda a, t: answer("L", "1983", release("1983", "Nena")), quick)
        self.assertEqual(song_info.get("N", "L"), {"album": "Nena", "year": 1983})
        timed = ({**quick[0], "duration": 200.0}, False)
        self.run_worker(("N", "O", False), lambda a, t: answer("O", "1983", release("1983", "Nena")), timed)
        self.assertEqual(song_info.get("N", "O"), {"album": "Nena", "year": 1983, "duration": 200.0})
        self.run_worker(("N", "M", False), lambda a, t: answer("M", "1983"), quick)
        self.assertEqual(song_info.get("N", "M"), quick[0])


class CompleteTagsTests(unittest.TestCase):
    def complete(self, found=None, **tags):
        tags = {"title": None, "artist": None, "album": None, "year": None, **tags}
        with mock.patch.object(song_info, "get", return_value=found) as self.get:
            result = song_info.complete_tags(tags)
        return result["album"], result["year"]

    def test_fills_gaps(self):
        found = {"album": "Another Level", "year": 1996}
        self.assertEqual(self.complete(found, artist="Blackstreet", title="No Diggity"),
                         ("Another Level", 1996))
        self.assertEqual(self.complete(found, artist="Blackstreet", title="No Diggity", year=2004),
                         ("Another Level", 1996))
        self.assertEqual(self.complete({"album": None, "year": 1996}, artist="B", title="N", year=2004),
                         (None, 2004))
        self.assertEqual(self.complete(None, artist="B", title="N"), (None, None))

    def test_album_of_the_file_stays(self):
        self.assertEqual(self.complete({"album": "Innuendo", "year": 1991}, artist="Queen",
                                       title="The Show Must Go On", album="Greatest Hits II"),
                         ("Greatest Hits II", None))
        self.assertEqual(self.complete({"album": "Innuendo", "year": 1991}, artist="Queen",
                                       title="The Show Must Go On", album="innuendo"), ("innuendo", 1991))

    def test_no_request_without_need_or_chance(self):
        for tags in ({"artist": "Q", "title": "T", "album": "A", "year": 1986}, {"title": "Jingle"},
                     {"title": "Eric Clapton - Layla (unplugged)"},
                     {"artist": "Lenny Kravitz", "title": "Sister (Accoustic)"}):
            self.complete({"album": "X", "year": 1}, **tags)
            self.get.assert_not_called()
        self.assertIsNone(song_info.complete_tags(None))

    def test_artist_from_file_name(self):
        self.complete(None, title="10-Billy Idol - Catch My Fall")
        self.get.assert_called_once_with("Billy Idol", "Catch My Fall", order_uncertain=True)


if __name__ == "__main__":
    unittest.main()
