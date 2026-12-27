"""Tests für python/csv_import.py:
python3 -m unittest discover -s tests"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import csv_import  # noqa: E402
import station_info  # noqa: E402
import stations_store  # noqa: E402

try:
    import webui
except ImportError:  # auf dem Host fehlen dafür Pakete
    webui = None

HEADER = ",".join(csv_import.COLUMNS)


def line(**values):
    return ",".join('"' + values.get(c, "").replace('"', '""') + '"' for c in csv_import.COLUMNS)


def table(*rows):
    return "\r\n".join([HEADER, *(r if isinstance(r, str) else line(**r) for r in rows)]).encode()


def station(sid, name, url, **extra):
    return {"id": sid, "name": name, "url": url, "category": "Lokal", "enabled": True,
            "language": "", "weight": 3, **extra}


ONE = station("eins", "Radio Eins", "https://a.example/eins/mp3-192/mediaplayer")
TWO = station("zwei", "Radio Zwei", "http://b.example/zwei")


class CsvTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.file = os.path.join(self.dir, "stations.json")
        patch = mock.patch.object(stations_store, "STATIONS_FILE", self.file)
        patch.start()
        self.addCleanup(patch.stop)
        self.put(ONE, TWO)
        self.infos = station_info.StationInfo(os.path.join(self.dir, "t.db"), "test",
                                              lambda: {"enabled": False}, lambda: [])

    def put(self, *stations):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(stations, f)

    def preview(self, *rows):
        return csv_import.preview(table(*rows), self.infos)

    def run_import(self, *rows):
        data = table(*rows)
        return csv_import.apply(data, csv_import.preview(data, self.infos)["digest"], self.infos)

    def origin(self, station_id="eins"):
        o = self.infos.origins(stations_store.load_all())[station_id]
        return o["country"], o["state"]

    def auto_origin(self, country, state, station=ONE):
        self.infos.store_csv([(station, {}, (country, state))])


class FileTests(CsvTestCase):
    def bad(self, data, text):
        with self.assertRaisesRegex(ValueError, text):
            csv_import.read_rows(data)

    def test_unusable_files(self):
        self.bad(b"", "Spalten fehlen")
        self.bad(b"name,country\nA,DE", "url")
        self.bad(HEADER.encode(), "keine Sender")
        self.bad(HEADER.encode() + b"\nK\xf6ln,http://x.example/", "UTF-8")
        self.bad(b"name,url,geheim\nA,http://x.example/,1", "geheim")
        self.bad(b"name,url,url\nA,http://x.example/,1", "doppelte")
        self.bad(b'name,url\n"A,http://x.example/', "besch")

    def test_limits(self):
        self.bad(b"x" * (csv_import.MAX_BYTES + 1), "2 MB")
        with mock.patch.object(csv_import, "MAX_ROWS", 2):
            self.assertEqual(len(csv_import.read_rows(b"name,url\na,b\nc,d\n")), 2)
            self.bad(b"name,url\na,b\nc,d\ne,f\n", "mehr als 2")

    def test_bom_blank_lines_and_line_numbers(self):
        rows = csv_import.read_rows(b'\xef\xbb\xbfname,url\n"A\nB",u\n\nC,u2\n')
        self.assertEqual([(n, r["name"]) for n, r in rows], [(2, "A\nB"), (5, "C")])

    def test_faulty_rows_do_not_stop_the_rest(self):
        p = self.preview("nur,drei,zellen", dict(url="http://x.example/a"),
                         dict(name="Lang", url="http://x.example/b", bemerkung="x" * 2001),
                         *(dict(name="N", url=u) for u in (
                             "", "javascript:alert(1)", "file:///etc/passwd", "http://", "http://a b/",
                             "http://x.example:99999/", "http://x.example/\x01", "concat:a|b")),
                         dict(name="Gut", url="HTTPS://x.example/gut"))
        self.assertEqual([e["reason"] for e in p["invalid"]], ["row", "name", "row"] + ["url"] * 8)
        self.assertEqual([e["name"] for e in p["new"]], ["Gut"])


class MatchTests(CsvTestCase):
    def test_by_address(self):
        p = self.preview(dict(name="Ganz anders", url="http://a.example/eins/mp3-192/web?x=1"))
        self.assertEqual([e["id"] for e in p["existing"]], ["eins"])

    def test_port_and_query_separate_stations(self):
        p = self.preview(dict(name="A", url="http://b.example:8010/zwei"),
                         dict(name="B", url="http://b.example/zwei?mount=2"))
        self.assertEqual(len(p["new"]), 2)

    def test_by_name(self):
        p = self.preview(dict(name="RADIO-eins!", url="http://neu.example/1"),
                         dict(name="Radio Zwei+", url="http://neu.example/2"))
        self.assertEqual([e["id"] for e in p["existing"]], ["eins"])
        self.assertEqual([e["name"] for e in p["new"]], ["Radio Zwei+"])

    def test_symbol_only_names_stay_apart(self):
        p = self.preview(dict(name="!!!", url="http://n.example/1"), dict(name="???", url="http://n.example/2"))
        self.assertEqual(len(p["new"]), 2)

    def test_ambiguous_name_is_only_reported(self):
        self.put(ONE, {**TWO, "name": "radio eins"})
        p = self.preview(dict(name="Radio Eins", url="http://neu.example/1", country="DE"))
        self.assertEqual((p["existing"][0]["notes"], p["writes"]), (["ambiguous"], 0))

    def test_address_beats_name_in_any_order(self):
        by_name = dict(name="Radio Eins", url="http://neu.example/1", city="falsch")
        by_url = dict(name="Umbenannt", url=ONE["url"], city="richtig")
        for rows in ((by_name, by_url), (by_url, by_name)):
            p = self.preview(*rows)
            self.assertEqual([e["name"] for e in p["existing"]], ["Umbenannt"])
            self.assertEqual([e["reason"] for e in p["skipped"]], ["duplicate"])
            self.run_import(*rows)
            self.assertEqual(self.infos.csv_data("eins")["city"], "richtig")

    def test_duplicates_within_the_file(self):
        p = self.preview(dict(name="Neu", url="http://n.example/1"), dict(name="Neu", url="http://n.example/2"),
                         dict(name="Neu 2", url="http://n.example/1"))
        self.assertEqual((len(p["new"]), len(p["skipped"])), (1, 2))

    def test_same_name_in_other_country_is_only_reported(self):
        self.auto_origin("DE", "by")
        row = dict(name="Radio Eins", url="http://neu.example/1", country="FR", city="Paris")
        self.assertEqual(self.preview(row)["existing"][0]["notes"], ["other_country"])
        self.run_import(row)
        self.assertEqual((self.origin(), self.infos.csv_data("eins")), (("DE", "by"), {}))


class ImportTests(CsvTestCase):
    def test_new_station(self):
        self.assertEqual(self.run_import(dict(name="Neu", url="http://n.example/1", country="de",
                                              state="Hessen", language="DE", city="Kassel")),
                         {"added": 1, "updated": 0})
        new = stations_store.load_all()[-1]
        self.assertEqual({k: new[k] for k in ("enabled", "category", "language", "weight")},
                         {"enabled": False, "category": "Unsortiert", "language": "de", "weight": 0})
        self.assertEqual(self.origin(new["id"]), ("DE", "he"))
        self.assertEqual(self.infos.csv_data(new["id"])["city"], "Kassel")

    def test_language_only_with_exactly_one_code(self):
        for text, code in (("de", "de"), (" EN ", "en"), ("gsw", "gsw"), ("de,en", ""), ("de/en", ""),
                           ("de en", ""), ("deutsch", ""), ("", "")):
            self.assertEqual(csv_import.single_language(text), code, text)

    def test_existing_stations_stay_untouched(self):
        with open(self.file, "rb") as f:
            before = f.read()
        self.run_import(dict(name="Anders", url=ONE["url"], language="fr", country="DE", state="nw"),
                        dict(name="Radio Zwei", url="http://neu.example/2", country="AT"))
        with open(self.file, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual((self.origin(), self.origin("zwei")), (("DE", "nw"), ("AT", "")))

    def test_dead_stations(self):
        for status in ("verdacht_tot", "eingestellt"):
            rows = (dict(name="Neu", url="http://n.example/1", status=status),
                    dict(name="Radio Eins", url=ONE["url"], status=status, country="FR", city="X"))
            p = self.preview(*rows)
            self.assertEqual((p["skipped"][0]["reason"], p["existing"][0]["notes"], p["writes"]),
                             ("status", ["status"], 0))
            self.assertEqual(self.run_import(*rows), {"added": 0, "updated": 0})
        self.assertEqual((self.origin(), self.infos.csv_data("eins")), (("", ""), {}))
        self.assertEqual(len(stations_store.load_all()), 2)

    def test_manual_origin_wins(self):
        self.infos.set_override("eins", "AT", "", "")
        row = dict(name="Radio Eins", url=ONE["url"], country="DE", state="by", city="Ulm")
        self.assertEqual(self.preview(row)["existing"][0]["notes"], ["manual"])
        self.run_import(row)
        self.assertEqual((self.origin(), self.infos.csv_data("eins")["city"]), (("AT", ""), "Ulm"))
        # auch darunter nicht: sonst käme der CSV-Wert nach dem Leeren des Feldes hoch
        self.infos.set_override("eins", "", "", "")
        self.assertEqual(self.origin(), ("", ""))

    def test_manual_logo_alone_does_not_block_the_origin(self):
        self.infos.set_override("eins", "", "", "https://x.example/logo.png")
        self.run_import(dict(name="Radio Eins", url=ONE["url"], country="CH"))
        self.assertEqual(self.origin(), ("CH", ""))

    def test_automatic_origin_is_replaced_but_not_emptied(self):
        self.auto_origin("DE", "he")
        for country, state, result in (("DE", "", ("DE", "he")), ("", "", ("DE", "he")),
                                       ("Germany", "by", ("DE", "he")), ("DE", "Atlantis", ("DE", "he")),
                                       ("", "by", ("DE", "by")), ("CH", "ZH", ("CH", ""))):
            self.run_import(dict(name="Radio Eins", url=ONE["url"], country=country, state=state))
            self.assertEqual(self.origin(), result, (country, state))

    def test_replaced_origin_is_not_proposed_again(self):
        self.auto_origin("DE", "he")
        self.run_import(dict(name="Radio Eins", url=ONE["url"], country="DE", state="by"))
        self.infos.net = mock.Mock()
        self.infos.net.api.return_value = [{"stationuuid": "1", "url": ONE["url"], "countrycode": "DE",
                                            "state": "Hessen"}]
        self.infos.net.stream_format.return_value = ("MP3", 192)
        self.infos._fetch(ONE, 1.0)
        self.assertEqual((self.origin(), self.infos.proposals([ONE])), (("DE", "by"), []))

    def test_second_import(self):
        rows = (dict(name="Neu", url="http://n.example/1", city="Bonn", genre="Pop"),
                dict(name="Radio Eins", url=ONE["url"], country="DE"))
        self.run_import(*rows)
        self.assertEqual(self.run_import(*rows), {"added": 0, "updated": 2})
        self.assertEqual(len(stations_store.load_all()), 3)
        self.run_import(dict(name="Neu", url="http://n.example/1", genre="Rock"))
        data = self.infos.csv_data("neu")
        self.assertEqual((data["city"], data["genre"]), ("Bonn", "Rock"))

    def test_preview_writes_nothing_and_outdated_preview_is_refused(self):
        data = table(dict(name="Neu", url="http://n.example/1"))
        digest = csv_import.preview(data, self.infos)["digest"]
        self.assertEqual(len(stations_store.load_all()), 2)
        stations_store.add("Neu", "http://m.example/1", "Lokal")
        with self.assertRaises(csv_import.PreviewOutdated):
            csv_import.apply(data, digest, self.infos)
        self.assertEqual(self.infos.csv_data("neu"), {})

    def test_deleted_station_loses_its_data(self):
        self.run_import(dict(name="Radio Eins", url=ONE["url"], city="Ulm"))
        self.infos.forget("eins")
        self.assertEqual(self.infos.csv_data("eins"), {})


@unittest.skipIf(webui is None, "Pakete der Weboberfläche fehlen")
class EndpointTests(CsvTestCase):
    def setUp(self):
        super().setUp()
        self.state = webui.SwitcherState()
        self.state.station_info = self.infos
        server = webui.ThreadingHTTPServer(("127.0.0.1", 0), webui.make_handler(
            self.state, {}, os.path.join(self.dir, "f.db"),
            music_library_db_path=os.path.join(self.dir, "m.db"), music_library_covers_dir=self.dir))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/api/config/"

    def call(self, path, data=None, **headers):
        request = urllib.request.Request(self.url + path, data, {
            "Content-Type": "text/csv", **{k.replace("_", "-"): v for k, v in headers.items()}})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e) if "json" in e.headers["Content-Type"] else {}

    def test_preview_then_apply(self):
        name = "<img src=x onerror=alert(1)>"
        data = table(dict(name=name, url="http://n.example/1", city="</script>"))
        status, preview = self.call("csv-import/preview", data)
        self.assertEqual((status, preview["new"][0]["name"]), (200, name))
        self.assertEqual(self.call("csv-import/apply?digest=falsch", data)[0], 409)
        self.assertEqual(self.call("csv-import/apply?digest=" + preview["digest"], data),
                         (200, {"ok": True, "added": 1, "updated": 0}))
        sid = stations_store.load_all()[-1]["id"]
        self.assertEqual(self.call(f"stations/{sid}/csv")[1]["csv"]["city"], "</script>")

    def test_refusals(self):
        data = table(dict(name="Neu", url="http://n.example/1"))
        for content_type in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data"):
            self.assertEqual(self.call("csv-import/preview", data, Content_Type=content_type)[0], 415)
        self.assertEqual(self.call("csv-import/preview", b"")[0], 400)
        self.assertEqual(self.call("csv-import/preview", b"\xff")[0], 400)
        self.assertEqual(self.call("csv-import/preview", b"x",
                                   Content_Length=str(csv_import.MAX_BYTES + 1))[0], 413)
        self.assertEqual(self.call("csv-import/anders", data)[0], 404)


if __name__ == "__main__":
    unittest.main()
