"""Tests für scripts/weltreise_csv.py:
python3 -m unittest discover -s tests"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
try:
    import weltreise_csv as w
except ImportError:  # scripts/ gibt es nur im Repo, nicht im Container
    w = None


def entry(n, **values):
    return {"stationuuid": f"u{n}", "name": f"Sender {n}", "url": f"http://s{n}.example/a", "url_resolved": "",
            "homepage": "", "tags": "", "languagecodes": "", "countrycode": "PE", "state": "",
            "codec": "MP3", "bitrate": 128, "clickcount": 100 - n, **values}


def everything(urls):
    return [True] * len(urls)


@unittest.skipIf(w is None, "scripts/ fehlt")
class SelectionTests(unittest.TestCase):
    def names(self, chosen, kind):
        return [e["name"] for k, _, e in chosen if k == kind]

    def test_native_inside_alternative_does_not_count(self):
        self.assertEqual(w.exotic_score(entry(1, tags="alternative,pop,korean music"), "PE")[0], 0)
        for tags in ("native", "música andina", "folklore", "forró e sertanejo"):
            self.assertGreaterEqual(w.exotic_score(entry(1, tags=tags), "PE")[0], 3, tags)

    def test_religious_entries(self):
        for values in (dict(tags="gospel,pop"), dict(tags="música cristiana"), dict(name="RADIO MARIA TANZANIA"),
                       dict(homepage="https://x.example/public/bethel_fm"), dict(tags="天主"), dict(name="기독교방송"),
                       dict(tags="buddhism"), dict(name="Radio Bhakti")):
            self.assertTrue(w.is_religious(entry(1, **values)), values)
        for values in (dict(tags="christmas"), dict(name="Radio Cristal"), dict(name="Godzilla FM"), dict(tags="misa")):
            self.assertFalse(w.is_religious(entry(1, **values)), values)

    def test_known_expired_and_broken_entries_are_dropped(self):
        have = [{"name": "Schon da", "url": "http://da.example/x"}]
        entries = [entry(1, url="http://da.example/x"), entry(2, name="SCHON DA!"), entry(3, url="http://z.example/a?zt=1"),
                   entry(4, url="ftp://z.example/"), entry(5, name=" "), entry(6), entry(7, url="http://s6.example/a"),
                   entry(8, name="Sender 6 - AAC (128kbps)"),
                   entry(9, codec="AAC,H.264")]
        good, dropped = w.usable(entries, have)
        self.assertEqual([e["stationuuid"] for e in good], ["u6"])
        self.assertEqual({k: v for k, v in dropped.items() if v},
                         {"vorhanden": 2, "Token": 1, "Video": 1, "ungültig": 2, "doppelt": 2})

    def test_playlist_uses_the_resolved_address(self):
        self.assertEqual(w.stream_url(entry(1, url="http://a/x.m3u?y", url_resolved="http://a/s")), "http://a/s")
        self.assertEqual(w.stream_url(entry(1, url="http://a/x.m3u8", url_resolved="http://b")), "http://a/x.m3u8")

    def test_language_codes(self):
        self.assertEqual(w.languages(entry(1, languagecodes="por,pt")), ["pt"])
        self.assertEqual(w.languages(entry(1, languagecodes="ken")), [])
        self.assertEqual(w.languages(entry(1, languagecodes="es,qu")), ["es", "qu"])

    def test_halves_without_filling_up(self):
        entries = [entry(n) for n in range(1, 21)] + [entry(30, tags="folklore"), entry(31, languagecodes="qu")]
        chosen, _ = w.choose(entries, [], "PE", everything)
        self.assertEqual(self.names(chosen, "beliebt"), [f"Sender {n}" for n in range(1, 6)])
        self.assertEqual(self.names(chosen, "exotisch"), ["Sender 31", "Sender 30"])

    def test_failed_streams_are_replaced_and_never_returned(self):
        chosen, dropped = w.choose([entry(n) for n in range(1, 21)], [], "PE",
                                   lambda urls: ["s2." not in u and "s9." not in u for u in urls])
        self.assertEqual(self.names(chosen, "beliebt"), [f"Sender {n}" for n in (1, 3, 4, 5, 6)])
        self.assertEqual(dropped["Test nicht bestanden"], 1)
        self.assertEqual(w.choose([entry(n) for n in range(1, 99)], [], "PE", lambda u: [False] * len(u))[0], [])

    def test_one_provider_gets_at_most_two(self):
        entries = [entry(n, homepage="https://www.kette.example/" + str(n)) for n in range(1, 9)] + [entry(9), entry(10)]
        chosen, _ = w.choose(entries, [], "PE", everything)
        self.assertEqual(self.names(chosen, "beliebt"), ["Sender 1", "Sender 2", "Sender 9", "Sender 10"])
        for e in entries:
            e.pop("_tested", None)
            e["homepage"] = "https://zeno.fm/radio/" + e["name"]
        self.assertEqual(len(self.names(w.choose(entries, [], "PE", everything)[0], "beliebt")), 5)

    def test_one_kind_of_music_gets_at_most_two(self):
        entries = [entry(n) for n in range(1, 6)] + [entry(n, tags="forró") for n in range(10, 15)] + [entry(20, tags="samba")]
        chosen, _ = w.choose(entries, [], "BR", everything)
        self.assertEqual(self.names(chosen, "exotisch"), ["Sender 10", "Sender 11", "Sender 20"])

    def test_same_station_with_and_without_frequency(self):
        good, dropped = w.usable([entry(1, name="Sheger FM 102.1"), entry(2, name="Sheger FM"), entry(3, name="Kiss FM 100"),
                                  entry(4, name="Kiss FM 200")], [])
        self.assertEqual((len(good), dropped["doppelt"]), (3, 1))

    def test_check_needs_both_runs(self):
        results = {"http://a": [True, True], "http://b": [True, False], "http://c": [False]}
        with mock.patch.object(w.station_info, "is_public_url", lambda u: u != "http://intern"), \
                mock.patch.object(w.station_import, "check_reachable", lambda u: results[u].pop(0)), \
                mock.patch.object(w, "RETEST_PAUSE", 0):
            self.assertEqual(w.Checker()(["http://a", "http://b", "http://c", "http://intern"]),
                             [True, False, False, False])


@unittest.skipIf(w is None, "scripts/ fehlt")
class RowTests(unittest.TestCase):
    def test_unknown_stays_empty(self):
        row = w.csv_row(entry(1, homepage="hthttps://x.example", codec="UNKNOWN", bitrate=0), "", 0, "2026-12-27")
        self.assertEqual([row[k] for k in ("homepage", "language", "genre", "state", "bemerkung")], [""] * 5)
        self.assertEqual(w.csv_row(entry(1), "AAC+", 64, "x")["bemerkung"], "AAC+, 64 kbit/s")
        self.assertLessEqual(set(row), set(w.csv_import.COLUMNS))

    def test_only_empty_fields_and_only_the_same_stream(self):
        station = {"name": "S", "url": "http://s1.example/a"}
        found = entry(1, homepage="https://h.example/", tags="pop", languagecodes="es")
        self.assertEqual(w.missing_fields(station, {"country": "DE", "genre": "Rock", "language": "de"}, found),
                         {"homepage": "https://h.example/"})
        self.assertEqual(w.missing_fields({**station, "url": "http://s1.example/b"}, {}, found), {})


if __name__ == "__main__":
    unittest.main()
