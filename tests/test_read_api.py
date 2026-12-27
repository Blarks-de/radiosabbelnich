"""Tests für python/events.py und python/read_api.py:
python3 -m unittest discover -s tests"""
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import events  # noqa: E402
import listener_watch  # noqa: E402
import logbook  # noqa: E402
import read_api  # noqa: E402
import stats  # noqa: E402
import webui  # noqa: E402

TOKEN = "r" * 40
A = {"id": "a", "name": "Alpha", "url": "http://user:geheim@example.org/a?key=streamkey", "enabled": True,
     "category": "Rock", "language": "", "weight": 3}
B = {"id": "b", "name": "Beta", "url": "http://example.org/b", "enabled": False}
LISTENERS = [{"ip": "203.0.113.77", "user_agent": "VLC-Geheim", "connected_seconds": 5}]
STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z")
KINDS = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "timestamp": str}


class ReadApiTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "title_log.db")
        for target, attribute, value in (
                (webui.stations_store, "load_all", [dict(A), dict(B)]),
                (webui.settings_store, "load", json.loads(json.dumps(webui.settings_store.DEFAULTS))),
                (webui, "_fetch_listeners", LISTENERS),
                (webui.station_titles, "current_icy", (None, None))):
            p = mock.patch.object(target, attribute, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.titles = logbook.TitleLog(self.path)
        self.stats = stats.StationStats(self.path)
        self.events = events.EventLog(self.path)
        self.state = webui.SwitcherState()
        self.state.set_current("a")
        self.state.set_real_station(self.state.all_stations[0])
        self.state.events = self.events
        self.state.output = mock.Mock(last_write=time.monotonic())
        self.api = self.make()

    def make(self, token=TOKEN, nets="", other=""):
        return read_api.ReadApi(self.state, lambda: webui._build_status(self.state, {}), token, nets, other)

    def call(self, name, token=TOKEN, ip="192.168.1.2", method="GET", api=None, **headers):
        head = {k.replace("_", "-"): v for k, v in headers.items()}
        if token is not None:
            head["Authorization"] = "Bearer " + token
        return (api or self.api).handle(method, read_api.PREFIX + name, head, ip)

    def get(self, name):
        self.stats.close()
        self.events.close()
        self.titles.drain()
        status, body = self.call(name)
        self.assertEqual(status, 200, body)
        return body

    def fill(self, now=None):
        now = now or time.time()
        self.events.start(A, "1.2.3", now)
        self.events.tick(A, "radio", True, now, 1.0)
        self.events.heard(A, now)
        self.events.switch(B, A, "manual", 0.5, True, True, now)
        self.events.add("station_blocked", now, A, "no_audio", listener=True, blocked_seconds=600,
                        detail=events.clean_detail("http://user:geheim@example.org/a: 404"))
        self.events.listeners(2, listener_watch.count_groups([("100.64.0.9", "Android"), ("192.168.1.2", "VLC")]))
        self.events.listener_left(now, 60, "mobile", "vpn", 186, True)
        self.events.playback_stall(now, 4.0, {"device": "mobile", "connection": "cellular"})
        self.stats.window(A, True, True, now, 100)
        self.stats.window(A, False, False, now, 50)
        self.stats.gap_time(A, now, 150)
        self.stats.gap(A, "silence", now, 2.5, True)
        self.stats.christmas(A, "Wham!", "Last Christmas", "skipped", True, now)
        self.titles.record("a", "Alpha", "Queen", "Innuendo", "Stream", now - 7200, now - 7000, "x", 1)
        self.events._flush_heard()


class AccessTests(ReadApiTest):
    def test_only_with_token_from_private_net_and_get(self):
        self.assertEqual(self.call("status")[0], 200)
        self.assertEqual(self.call("status", token=None)[0], 401)
        self.assertEqual(self.call("status", token="falsch")[0], 401)
        self.assertEqual(self.call("status", token="ü" * 40)[0], 401)
        self.assertEqual(self.call("status", ip="203.0.113.5")[0], 403)
        self.assertEqual(self.call("status", X_Forwarded_For="10.0.0.1")[0], 403)
        self.assertEqual(self.call("status", method="POST")[0], 405)
        self.assertEqual(self.call("next")[0], 404)

    def test_off_without_a_proper_token_of_its_own(self):
        for token, other in (("", ""), ("kurz", ""), (TOKEN, TOKEN)):
            api = self.make(token, other=other)
            self.assertEqual(self.call("status", token=token, api=api)[0], 404)

    def test_schema_needs_the_token_too(self):
        self.assertEqual(self.call("schema", token=None)[0], 401)

    def test_no_secrets_in_any_answer(self):
        self.fill()
        for name in read_api.SCHEMA:
            text = json.dumps(self.get(name))
            for secret in ("203.0.113.77", "VLC-Geheim", "geheim", "streamkey", TOKEN):
                self.assertNotIn(secret, text, name)
        self.assertEqual(self.get("status")["listeners"], 1)


class SchemaTests(ReadApiTest):
    def check(self, value, spec, where):
        if value is None:
            self.assertTrue(spec.get("nullable"), where)
        elif spec["type"] == "object":
            self.assertEqual(set(value), set(spec["fields"]), where)
            for key, field in spec["fields"].items():
                self.check(value[key], field, f"{where}.{key}")
        elif spec["type"] == "array":
            self.assertTrue(value, f"{where}: Testdaten fehlen")
            for item in value:
                self.check(item, {"type": "object", "fields": spec["items"]}, where)
        elif spec["type"] == "map":
            self.assertIsInstance(value, dict)
            if isinstance(spec["keys"], dict):
                self.assertLessEqual(set(value), set(spec["keys"]), where)
        else:
            self.assertIsInstance(value, KINDS[spec["type"]], where)
            if spec["type"] == "timestamp":
                self.assertRegex(value, STAMP, where)

    def test_answers_match_the_schema(self):
        self.fill()
        for name, spec in read_api.SCHEMA.items():
            if name == "schema":
                continue
            query = "?from=" + read_api.iso(time.time() - 1) if name == "stats" else ""
            body = self.get(name + query)
            self.assertTrue(body.pop("ok"))
            self.assertRegex(body.pop("generated_at"), STAMP)
            self.check(body, {"type": "object", "fields": spec["fields"]}, name)

    def test_schema_lists_everything(self):
        self.assertEqual(set(self.get("schema")["endpoints"]), set(read_api.SCHEMA))


class PagingTests(ReadApiTest):
    def walk(self, limit):
        seen, after = [], 0
        while True:
            page = self.get(f"events?after={after}&limit={limit}")
            seen += [e["id"] for e in page["events"]]
            after = page["next_after"]
            if not page["has_more"]:
                return seen, after

    def test_pages_have_no_gaps_and_no_repeats(self):
        for i in range(25):
            self.events.add("silence", 1000.0 - i, A, seconds=1)
        seen, after = self.walk(10)
        self.assertEqual(seen, list(range(1, 26)))
        self.assertEqual(self.get(f"events?after={after}")["events"], [])
        self.assertEqual(self.get(f"events?after={after}")["next_after"], 25)
        self.events.add("silence", 1.0, A, seconds=1)  # früherer Zeitpunkt, später eingetragen
        self.assertEqual([e["id"] for e in self.get(f"events?after={after}")["events"]], [26])

    def test_ids_are_not_reused(self):
        self.events.add("silence", 1.0, A)
        self.events.close()
        conn = sqlite3.connect(self.path)
        with conn:
            conn.execute("DELETE FROM events")
        conn.close()
        self.events.add("silence", 1.0, A)
        self.assertEqual(self.get("events")["events"][0]["id"], 2)

    def test_bad_parameters_are_refused(self):
        for query in ("after=-1", "after=x", "after=²", "limit=0", "limit=1001", "limit=", "afer=5",
                      "after=1&after=2"):
            self.assertEqual(self.call("events?" + query)[0], 400, query)
        for query in ("bucket=week", "from=gestern", "from=2999-01-01T00:00:00Z", "bucket=day&from=2020-01-01"):
            self.assertEqual(self.call("stats?" + query)[0], 400, query)

    def test_open_title_holds_back_later_ones(self):
        now = time.time()
        for title, age in (("Alt", 9000), ("Offen", 60), ("Später eingetragen", 8000)):
            self.titles.record("a", "Alpha", "X", title, "Stream", now - age - 100, now - age)
        page = self.get("titles")
        self.assertEqual([t["title"] for t in page["titles"]], ["Alt"])
        self.assertEqual((page["next_after"], page["has_more"], page["last_id"]), (1, False, 3))


class StatsTests(ReadApiTest):
    HOUR = 1_800_000_000 // 3600 * 3600

    def test_hours_add_up_to_the_day(self):
        for hour in range(3):
            self.stats.window(A, hour == 0, hour < 2, self.HOUR + hour * 3600, 60)
        self.stats.zap(A, "speech", True, self.HOUR)
        day = self.HOUR // 86400 * 86400
        query = f"from={read_api.iso(day)}&to={read_api.iso(day + 86400)}"
        with mock.patch.object(read_api.time, "time", return_value=self.HOUR + 90000.0):
            hours = self.get("stats?" + query)["buckets"]
            days = self.get("stats?bucket=day&" + query)["buckets"]
        self.assertEqual((len(hours), len(days)), (24, 1))
        self.assertEqual(sum(h["totals"]["listening_seconds"] for h in hours), 180)
        total = days[0]["totals"]
        self.assertEqual((total["listening_seconds"], total["speech_seconds"], total["zaps_speech"],
                          total["with_listeners"]["listening_seconds"]), (180, 60, 1, 120))
        self.assertTrue(days[0]["complete"])

    def test_running_hour_is_incomplete(self):
        buckets = self.get("stats")["buckets"]
        self.assertEqual((buckets[-1]["complete"], buckets[0]["complete"]), (False, True))

    def test_time_zone_is_converted(self):
        self.assertEqual(read_api.parse_time("2026-01-01T02:00:00+02:00", "from"),
                         read_api.parse_time("2026-01-01T00:00:00Z", "from"))
        self.assertEqual(read_api.parse_time("2026-01-01T02:00:00 02:00", "from"),
                         read_api.parse_time("2026-01-01", "from"))


class StallTests(ReadApiTest):
    def test_hours_count_devices_and_stalls_per_connection(self):
        self.fill()
        bucket = self.get("stats")["buckets"][-1]
        self.assertEqual(bucket["listeners"]["samples_with"], {"mobile": 1, "computer": 0, "speaker": 0, "other": 1})
        self.assertEqual(bucket["playback_stalls"], {"cellular": 1})

    def test_station_is_left_out_after_a_switch(self):
        self.events.tick(A, "radio", True, 1000.0, 1.0)
        self.events.playback_stall(1500.0, 1, {})
        self.events.tick(B, "radio", True, 2000.0, 1.5)
        self.events.playback_stall(1500.0, 1, {})
        self.assertEqual([e["station"] and e["station"]["id"] for e in self.get("events")["events"]], ["a", None])


class EventLogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "title_log.db")

    def rows(self, sql="SELECT type, seconds, data FROM events ORDER BY id"):
        conn = sqlite3.connect(self.path)
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def test_old_gaps_are_taken_over_once(self):
        old = stats.StationStats(self.path)
        old.gap(B, "dropout", 200.0, 3, True)
        old.gap(A, "silence", 100.0, 2, False)
        old.window(A, False, True, 7300.0, 10)
        old.close()
        for _ in range(2):
            events.EventLog(self.path).close()
        self.assertEqual(self.rows("SELECT id, ts, type, station_id, listener FROM events ORDER BY id"),
                         [(1, 100.0, "silence", "a", 0), (2, 200.0, "dropout", "b", 1)])
        self.assertEqual(self.rows("SELECT * FROM station_heard"), [("a", 7200.0)])

    def test_start_knows_the_downtime(self):
        first = events.EventLog(self.path)
        first.tick(A, "radio", True, 1000.0, 1.0)
        first.close()
        second = events.EventLog(self.path)
        second.start(A, "1.0.0", 1300.0)
        second.close()
        self.assertEqual(json.loads(self.rows()[0][2]),
                         {"version": "1.0.0", "last_alive": 1000.0, "downtime_seconds": 300})

    def test_stall_is_recorded_unless_a_switch_explains_it(self):
        log = events.EventLog(self.path)
        log.tick(A, "radio", True, 0.0, 0.0)
        log.tick(A, "radio", True, 1.0, 1.0)
        log.switch(A, B, "speech", 5.0, False, True, 6.0)
        log.tick(B, "radio", True, 6.0, 6.0)
        log.tick(B, "radio", True, 10.0, 10.0)
        log.add("reconnect", 11.0, B)
        log.tick(B, "radio", True, 20.0, 20.0)
        log.close()
        self.assertEqual([(k, s, d and json.loads(d).get("during")) for k, s, d in self.rows() if k == "loop_stall"],
                         [("loop_stall", 4.0, None), ("loop_stall", 10.0, ["reconnect"])])

    def test_details_lose_their_addresses(self):
        text = events.clean_detail("Error opening https://u:p@host/x?token=1: Server\n returned 404")
        self.assertEqual(text, "Error opening <url> Server returned 404")
        self.assertIsNone(events.clean_detail(None))


if __name__ == "__main__":
    unittest.main()
