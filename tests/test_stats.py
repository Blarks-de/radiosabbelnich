"""Tests für python/stats.py und die Zählstellen im Hauptloop:
python3 -m unittest discover -s tests"""
import os
import sqlite3
import sys
import tempfile
import threading
import time as real_time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import logbook  # noqa: E402
import now_playing  # noqa: E402
import stats  # noqa: E402

try:
    import numpy as np
    import radiosabbelnich
except ImportError:  # ohne numpy bleiben die Hauptloop-Tests aus
    radiosabbelnich = None

A = {"id": "a", "name": "Plapper FM"}
B = {"id": "b", "name": "Musik FM"}
NOW = 1_800_000_000.0
DAY = 86400.0


class StatsDbTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "title_log.db")
        self.log = logbook.TitleLog(self.path)
        self.stats = stats.StationStats(self.path)

    def listen(self, station, hours, zaps=0, kind="speech", when=NOW, listener=True):
        self.stats.window(station, False, listener, when, hours * 3600)
        for _ in range(zaps):
            self.stats.zap(station, kind, listener, when)

    def build(self, days=None, tz="UTC"):
        self.stats.close()
        return stats.build(self.path, days, NOW, tz)

    def air(self, artist, title, when=NOW, order_sure=1, station=A):
        self.log.record(station["id"], station["name"], artist, title, "Stream",
                        when, when, order_sure=order_sure)


class RankingTests(StatsDbTest):
    def test_sorted_by_zaps_per_hour_with_best_marked(self):
        self.listen(A, 2, zaps=10)
        self.listen(B, 4, zaps=2)
        data = self.build()
        self.assertEqual([(r["id"], r["zaps_per_hour"]) for r in data["ranking"]],
                         [("a", 5.0), ("b", 0.5)])
        self.assertEqual(data["best_station_id"], "b")

    def test_manual_counts_german_does_not(self):
        self.listen(A, 1, zaps=2, kind="manual")
        self.listen(A, 0, zaps=7, kind="german")
        row = self.build()["ranking"][0]
        self.assertEqual((row["zaps_per_hour"], row["zaps_manual"], row["zaps_german"]), (2.0, 2, 7))

    def test_little_data_is_not_ranked(self):
        self.listen(A, 2, zaps=1)
        self.listen(B, 0.5)
        data = self.build()
        self.assertEqual([r["ranked"] for r in data["ranking"]], [True, False])
        self.assertIsNone(data["ranking"][1]["zaps_per_hour"])
        self.assertIsNone(data["best_station_id"])  # nur einer vergleichbar

    def test_probe_share_needs_enough_samples(self):
        self.listen(A, 1)
        self.listen(B, 1)
        for i in range(20):
            self.stats.probe(A, i < 5, True, NOW)
        self.stats.probe(B, True, True, NOW)
        shares = {r["id"]: r["probe_speech_share"] for r in self.build()["ranking"]}
        self.assertEqual(shares, {"a": 0.25, "b": None})

    def test_flushes_add_up_and_listener_rows_are_merged(self):
        self.listen(A, 1, zaps=1)
        self.stats.flush()
        self.listen(A, 1, zaps=1)
        self.listen(A, 2, listener=False)
        row = self.build()["ranking"][0]
        self.assertEqual((row["seconds"], row["zaps_speech"]), (4 * 3600, 2))

    def test_range_filter(self):
        self.listen(A, 2, zaps=2, when=NOW - 20 * DAY)
        self.listen(B, 2, zaps=2)
        self.assertEqual([r["id"] for r in self.build(days=7)["ranking"]], ["b"])
        self.assertEqual(len(self.build(days=30)["ranking"]), 2)

    def test_heatmap_uses_local_hour(self):
        self.listen(A, 1, zaps=3, when=1_800_000_000)  # 15.01.2027 08:00 UTC
        values = self.build(tz="Europe/Berlin")["heatmap"][0]["values"]
        self.assertEqual((values[9], values[8]), (3.0, None))

    def test_unknown_time_zone_falls_back(self):
        self.listen(A, 1)
        self.assertEqual(len(self.build(tz="../nirgends")["heatmap"]), 1)

    def test_missing_database(self):
        self.assertEqual(stats.build(self.path + ".fehlt", None, NOW)["ranking"], [])


class SongTests(StatsDbTest):
    def test_spellings_are_merged(self):
        for i, (artist, title) in enumerate([
                ("Slash", "Crossroads"), ("SLASH", "crossroads "),
                ("Slash", "Crossroads (feat. Gary Clark Jr.)"), ("Slash feat. Myles", "Crossroads"),
                ("Slash", "Crossroads")]):
            self.air(artist, title, when=NOW - (10 - i) * 3600)
        data = self.build()
        self.assertEqual(data["songs"], [{"artist": "Slash", "title": "Crossroads", "count": 5}])
        self.assertEqual(data["artists"], [{"artist": "Slash", "count": 5}])

    def test_swapped_order_follows_the_sure_entries(self):
        self.air("Innuendo", "Queen", when=NOW - 7200, order_sure=0)
        self.air("Innuendo", "Queen", when=NOW - 3600, order_sure=0)
        self.air("Queen", "Innuendo")
        self.assertEqual(self.build()["songs"],
                         [{"artist": "Queen", "title": "Innuendo", "count": 3}])

    def test_live_version_and_little_feat_stay_apart(self):
        self.air("Queen", "Radio Ga Ga (live)", when=NOW - 3600)
        self.air("Queen", "Radio Ga Ga")
        self.assertEqual(len(self.build()["songs"]), 2)
        self.assertEqual(stats.strip_feat("Little Feat"), "Little Feat")
        self.assertEqual(stats.strip_feat("6 ft Under"), "6 ft Under")

    def test_range_and_per_station(self):
        self.air("Europe", "Carrie", when=NOW - 40 * DAY, station=B)
        self.air("Queen", "innuendo", when=NOW - 3600)
        self.air("Queen", "Innuendo")
        data = self.build(days=30)
        self.assertEqual(data["airings"], 2)
        self.assertEqual(data["stations"], [{"name": "Plapper FM", "airings": 2, "songs": 1}])


@unittest.skipIf(radiosabbelnich is None, "numpy fehlt")
class ChristmasStatsTests(StatsDbTest):
    def test_counts_per_station_and_song(self):
        counter = stats.StationStats(self.path)
        a, b = {"id": "a", "name": "A"}, {"id": "b", "name": "B"}
        for station, title, action in ((a, "Last Christmas", "skipped"), (a, "last christmas", "heard"),
                                       (b, "Jingle Bells", "heard")):
            counter.christmas(station, "Wham!", title, action, True, 1000.0)
        counter.close()
        got = stats.build(self.path, None, 2000.0)["christmas"]
        self.assertEqual((got["total"], got["skipped"]), (3, 1))
        self.assertEqual(got["stations"], [{"name": "A", "count": 2, "skipped": 1},
                                           {"name": "B", "count": 1, "skipped": 0}])
        self.assertEqual([(s["title"].casefold(), s["count"]) for s in got["songs"]],
                         [("last christmas", 2), ("jingle bells", 1)])

    def test_empty_without_table_or_database(self):
        self.assertEqual(stats.build(self.path + ".fehlt", None, 0)["christmas"]["total"], 0)


class MainLoopTests(unittest.TestCase):
    """Der echte Hauptloop mit Fake-Stream, Fake-VAD und Fake-Uhr: pro
    Lesevorgang vergeht eine Sekunde. Sender "a" läuft, geredet wird nur dort,
    wo das jeweilige Skript es sagt."""

    START = 1_800_000_000.0

    def run_loop(self, duration, speaking, news=None, silent=None, extra="",
                 prebuffer=0, script=None, dead_urls=(), songs=None, settings_extra="",
                 missing=None, fingerprint_db=None, pause_mp3="/x/pause.mp3"):
        """speaking(url, sek)/silent(sek)/missing(sek) -> bool, news=(von, bis) in Sekunden.
        script: {sek: f(state)}, läuft im Hauptloop-Thread. Puffer-Threads lassen
        die Uhr stehen; `dead_urls` (veränderbar) liefern ihnen nichts mehr."""
        test = self
        script = dict(script or {})
        states = []
        opened = self.opened = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = self.db = os.path.join(tmp.name, "title_log.db")
        clock = [self.START]

        def run_script():
            if threading.current_thread() is threading.main_thread():
                for due in [sec for sec in script if sec <= clock[0] - test.START]:
                    script.pop(due)(states[0])

        class Clock:
            def time(self):
                return clock[0]

            monotonic = time

            def sleep(self, seconds):
                clock[0] += seconds
                run_script()  # angehalten liest der Loop keine Fenster

            def strftime(self, fmt):
                return "x"

        class Source:
            reads_titles, song, radio_text, url = True, None, None, None

            def __init__(self, rate):
                self.left = None

            def start(self, url, realtime=False):
                opened.append(url)
                self.url = url
                artist, title = (songs or {}).get(url, (None, None))
                self.song = now_playing.Song(text="Titel " + url[-1], source="stream",
                                             artist=artist, title=title)
                self.left = 60 if url.endswith(".mp3") else None  # MP3: 60 s lang

            def stop(self):
                pass

            def read_window(self, seconds, timeout=None):
                empty = np.array([], dtype=np.int16)
                if threading.current_thread() is not threading.main_thread():
                    real_time.sleep(0.002)
                    if self.url in dead_urls:
                        return empty, empty
                    mono = np.full(100, 1000, dtype=np.int16)
                    return mono, np.repeat(mono, 2)
                run_script()
                clock[0] += seconds
                at = clock[0] - test.START
                if at > duration:
                    raise KeyboardInterrupt
                if self.left is not None:
                    self.left -= seconds
                    if self.left < 0:
                        return empty, empty
                if missing and missing(at):
                    return empty, empty
                size = radiosabbelnich.SAMPLE_RATE  # ein volles Fenster
                if silent and silent(at):
                    mono = np.zeros(size, dtype=np.int16)
                else:
                    talk = self.left is None and speaking(self.url, at)
                    mono = np.full(size, 2000 if talk else 1000, dtype=np.int16)
                return mono, np.repeat(mono, 2)

        class Detector:
            available = True

            def __init__(self, rate):
                pass

            def classify(self, pcm):
                speech = pcm[0] == 2000
                return ("speech" if speech else "music"), float(speech)

            def reset(self):
                pass

        def slot(cfg):
            at = clock[0] - test.START
            return "slot" if news and news[0] <= at < news[1] else None

        stations = os.path.join(tmp.name, "stations.json")
        settings = os.path.join(tmp.name, "settings.json")
        with open(stations, "w", encoding="utf-8") as f:
            f.write('[{"id": "a", "name": "A", "url": "http://a", "category": "x", "enabled": true},'
                    ' {"id": "b", "name": "B", "url": "http://b", "category": "x", "enabled": true}'
                    + extra + ']')
        with open(settings, "w", encoding="utf-8") as f:
            f.write('{"prebuffer_count": ' + str(prebuffer) + ', "news_break": {"enabled": true, "mp3_folder": "/x",'
                    ' "require_speech_in_window": false}' + settings_extra + '}')

        r = radiosabbelnich

        class State(r.webui.SwitcherState):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                states.append(self)

        written = self.written = []  # Zeitpunkt jeder Ausgabe an Icecast
        icecast = mock.Mock()
        icecast.return_value.write.side_effect = lambda pcm: written.append(clock[0] - test.START)

        pause_music = mock.Mock()
        pause_music.start.return_value = pause_music
        pause_music.take.side_effect = lambda: pause_mp3 and radiosabbelnich.news_folders.Track(pause_mp3, "pause.mp3")

        argv = ["x", "--icecast-url", "icecast://x@y/z",
                *(["--fingerprint-db", fingerprint_db] if fingerprint_db else ["--no-fingerprint"]),
                "--no-song-recognition", "--title-log-db", db, "--log-file", "",
                "--song-recognition-db", os.path.join(tmp.name, "songs.db")]
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(r.webui, "SwitcherState", State), \
                mock.patch.object(r.webui.stations_store, "STATIONS_FILE", stations), \
                mock.patch.object(r.settings_store, "SETTINGS_FILE", settings), \
                mock.patch.object(r.logging_setup, "setup", return_value=None), \
                mock.patch.object(r, "StreamSource", Source), \
                mock.patch.object(r, "SpeechDetector", Detector), \
                mock.patch.object(r, "IcecastOutput", icecast), \
                mock.patch.object(r, "time", Clock()), \
                mock.patch.object(r.news_break, "active_slot", slot), \
                mock.patch.object(r.news_folders, "NewsFolders", return_value=pause_music):
            r.main()

        conn = sqlite3.connect(db)
        self.addCleanup(conn.close)
        return {row[0]: row[1:] for row in conn.execute(
            "SELECT station_id, SUM(seconds), SUM(speech_seconds), SUM(zaps_speech),"
            " SUM(probes), SUM(probes_speech) FROM station_stats GROUP BY station_id")}

    def recorded(self, *kinds):
        conn = sqlite3.connect(self.db)
        try:
            return [row for row in conn.execute("SELECT type, station_id, reason FROM events ORDER BY id")
                    if row[0] in kinds]
        finally:
            conn.close()

    def test_events_name_the_reason_of_a_switch(self):
        self.run_loop(40, lambda url, sec: url.endswith("a") and sec < 20,
                      script={30: lambda state: state.request_switch("a")})
        self.assertEqual(self.recorded("start", "switch"),
                         [("start", "a", None), ("switch", "b", "speech"), ("switch", "a", "manual")])

    def probe(self, state, wanted="x"):
        state.request_probe(wanted and {"id": wanted, "name": wanted.upper(), "url": "http://" + wanted})

    def test_probe_plays_without_zapping_and_returns(self):
        seen = {}
        self.run_loop(60, lambda url, sec: url == "http://x", script={
            10: self.probe,
            30: lambda state: seen.update(id=state.probe_id, now=state.current_station()["id"],
                                          home=state.current_id),
            40: lambda state: self.probe(state, False),
            50: lambda state: seen.update(after=state.probe_id, back=state.current_station()["id"])})
        self.assertEqual(seen, {"id": "x", "now": "x", "home": "a", "after": None, "back": "a"})
        self.assertEqual(self.opened, ["http://a", "http://x", "http://a"])
        self.assertEqual(self.recorded("switch"), [])

    def test_probe_from_one_station_to_the_next_returns_to_the_first(self):
        self.run_loop(60, lambda url, sec: False, script={
            10: self.probe, 20: lambda state: self.probe(state, "y"), 30: lambda state: self.probe(state, False)})
        self.assertEqual(self.opened, ["http://a", "http://x", "http://y", "http://a"])

    def test_silent_probe_gives_up_by_itself(self):
        seen = {}
        self.run_loop(60, lambda url, sec: False, missing=lambda sec: 11.2 <= sec < 14, script={
            10: self.probe, 30: lambda state: seen.update(id=state.probe_id, error=state._switch_error["id"])})
        self.assertEqual(seen, {"id": None, "error": "x"})
        self.assertEqual(self.opened, ["http://a", "http://x", "http://a"])

    def test_choosing_a_station_or_zapping_ends_the_probe(self):
        self.run_loop(60, lambda url, sec: False, script={
            10: self.probe, 20: lambda state: state.request_switch("b")})
        self.assertEqual(self.opened[-1], "http://b")
        self.assertEqual(self.recorded("switch"), [("switch", "b", "manual")])
        self.run_loop(60, lambda url, sec: False, script={
            10: self.probe, 20: lambda state: state.request_skip()})
        self.assertEqual(self.opened, ["http://a", "http://x", "http://a"])

    def test_probe_while_stopped_returns_to_silence(self):
        seen = {}
        self.run_loop(60, lambda url, sec: False, script={
            5: lambda state: state.request_playback("stop"), 10: self.probe,
            20: lambda state: seen.update(probing=state.stopped),
            30: lambda state: self.probe(state, False),
            40: lambda state: seen.update(after=state.stopped),
            50: lambda state: state.request_playback("play")})  # sonst endet der Testlauf nie
        self.assertEqual(seen, {"probing": False, "after": True})
        self.assertEqual(self.opened, ["http://a", "http://x", "http://a"])

    def test_stop_during_probe_stops_everything(self):
        seen = {}
        self.run_loop(60, lambda url, sec: False, script={
            10: self.probe, 20: lambda state: state.request_playback("stop"),
            40: lambda state: seen.update(stopped=state.stopped, id=state.probe_id),
            50: lambda state: state.request_playback("play")})
        self.assertEqual(seen, {"stopped": True, "id": None})

    def test_events_show_a_dead_station_from_reconnect_to_switch(self):
        self.run_loop(40, lambda url, sec: False, missing=lambda sec: 10 <= sec < 16)
        self.assertEqual(self.recorded("reconnect", "station_blocked", "switch")[:4],
                         [("reconnect", "a", "no_audio")] * 2
                         + [("station_blocked", "a", "no_audio"), ("switch", "b", "no_audio")])

    XMAS_ON = ', "christmas": {"mode": "always"}'
    XMAS = ("Wham!", "Last Christmas")

    def test_christmas_song_is_skipped_only_when_switched_on(self):
        songs = {"http://a": self.XMAS, "http://b": ("Queen", "Radio Ga Ga")}
        self.run_loop(20, lambda url, sec: False, songs=songs)
        self.assertEqual(self.opened, ["http://a"])
        self.run_loop(20, lambda url, sec: False, songs=songs, settings_extra=self.XMAS_ON)
        self.assertEqual(self.opened, ["http://a", "http://b"])

    def test_christmas_everywhere_stops_after_five_skips(self):
        songs = {"http://a": self.XMAS, "http://b": self.XMAS}
        self.run_loop(60, lambda url, sec: False, songs=songs, settings_extra=self.XMAS_ON)
        self.assertEqual(len(self.opened), 1 + 5)

    def test_stop_sends_silence_and_play_reconnects(self):
        states = []
        self.run_loop(60, lambda url, sec: False, script={
            10: lambda state: state.request_playback("stop"),
            20: lambda state: states.append((state.stopped, list(state.buffered()))),
            40: lambda state: state.request_playback("play"),
            45: lambda state: states.append(state.stopped)})
        self.assertEqual((states, self.opened), ([(True, []), False], ["http://a", "http://a"]))
        # Icecast wirft die Quelle nach 10 s ohne Daten hinaus.
        gaps = [b - a for a, b in zip(self.written, self.written[1:])]
        self.assertLess(max(gaps), 5)

    def test_stop_keeps_watchdog_and_news_break_quiet(self):
        states = []
        self.run_loop(120, lambda url, sec: False, news=(5, 60), script={
            10: lambda state: state.request_playback("stop"),
            50: lambda state: states.append((state.stopped, state.news_break_active, state.current_id)),
            70: lambda state: state.request_playback("play")})
        self.assertEqual(states, [(True, False, "a")])
        self.assertEqual(self.opened, ["http://a", "/x/pause.mp3", "http://a"])

    def test_choosing_a_station_ends_the_stop(self):
        states = []
        self.run_loop(60, lambda url, sec: False, script={
            10: lambda state: state.request_playback("stop"),
            30: lambda state: state.request_switch("b"),
            40: lambda state: states.append((state.stopped, state.current_id))})
        self.assertEqual(states, [(False, "b")])

    def test_christmas_button_remembers_the_title_and_switches(self):
        songs = {"http://a": ("Chris Rea", "Josephine"), "http://b": ("Queen", "Radio Ga Ga")}
        marked = []

        def press(state):
            state.request_christmas_mark()

        def look(state):
            marked.append(state.christmas_marks.get("Chris Rea", "Josephine"))

        self.run_loop(20, lambda url, sec: False, songs=songs, script={5: press, 10: look})
        self.assertEqual((marked, self.opened), ([True], ["http://a", "http://b"]))
        self.assertEqual(self.christmas_rows(), [("a", "Josephine", "marked")])

    def christmas_rows(self):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute("SELECT station_id, title, action FROM christmas_log").fetchall()
        finally:
            conn.close()

    def test_christmas_songs_are_logged_even_when_not_skipped(self):
        songs = {"http://a": self.XMAS}
        self.run_loop(20, lambda url, sec: False, songs=songs)
        self.assertEqual(self.christmas_rows(), [("a", "Last Christmas", "heard")])

    def test_christmas_skip_is_logged(self):
        songs = {"http://a": self.XMAS, "http://b": ("Queen", "Radio Ga Ga")}
        self.run_loop(20, lambda url, sec: False, songs=songs, settings_extra=self.XMAS_ON)
        self.assertEqual(self.christmas_rows(), [("a", "Last Christmas", "skipped")])

    def test_zap_is_charged_to_the_talking_station(self):
        rows = self.run_loop(100, lambda url, at: url == "http://a")
        seconds, speech, zaps, _, _ = rows["a"]
        self.assertEqual(zaps, 1)
        self.assertEqual(speech, 3)  # die drei Fenster bis zum Wegschalten
        self.assertEqual(rows["b"][2], 0)
        self.assertEqual(rows["b"][3:], (1, 0))  # einmal geprüft, Musik

    def test_radio_goes_on_without_a_pause_mp3(self):
        seen = []
        rows = self.run_loop(60, lambda url, sec: False, news=(20, 40), pause_mp3=None,
                             script={30: lambda state: seen.append((state.news_break_active, state.current_id))})
        self.assertEqual((seen, self.opened), ([(False, "a")], ["http://a"]))
        self.assertGreater(rows["a"][0], 55)
        self.assertGreaterEqual(len(self.written), 58)  # keine Lücke im Stream

    def test_news_break_counts_neither_time_nor_zap(self):
        # Pause von Sekunde 30 an, die MP3 dauert 60 s.
        rows = self.run_loop(200, lambda url, at: False, news=(30, 40))
        self.assertEqual(sum(r[2] for r in rows.values()), 0)
        total = sum(r[0] for r in rows.values())
        self.assertTrue(125 <= total <= 142, total)  # 200 s ohne die rund 60 s Pause

    def test_silence_of_a_dead_station_is_not_listening_time(self):
        rows = self.run_loop(100, lambda url, at: False, silent=lambda at: 20 < at <= 50)
        self.assertLessEqual(rows["a"][0], 21)
        self.assertEqual(rows["a"][2], 0)  # Watchdog-Wechsel ist kein Zapp

    def gap_rows(self):
        conn = sqlite3.connect(self.db)
        try:
            return conn.execute("SELECT station_id, kind, ts - ?, seconds FROM station_gaps ORDER BY ts",
                                (self.START,)).fetchall()
        finally:
            conn.close()

    def test_silence_becomes_a_gap(self):
        self.run_loop(60, lambda url, at: False, silent=lambda at: 20 < at <= 25 or at == 40)
        self.assertEqual(self.gap_rows(), [("a", "silence", 20.0, 5.0)])  # 1 s ist zu kurz

    def test_dead_air_is_one_marked_gap(self):
        self.run_loop(100, lambda url, at: False, silent=lambda at: 20 < at <= 50)
        self.assertEqual(self.gap_rows(), [("a", "dead_air", 20.0, 30.0)])

    def test_reconnect_is_a_dropout_not_silence(self):
        self.run_loop(60, lambda url, at: False, missing=lambda at: 20 < at <= 22)
        (station, kind, begin, seconds), = self.gap_rows()
        self.assertEqual((station, kind, begin), ("a", "dropout", 20.0))
        self.assertGreaterEqual(seconds, 1)

    def test_silence_in_the_news_mp3_is_no_gap(self):
        self.run_loop(200, lambda url, at: False, news=(30, 40), silent=lambda at: 50 < at <= 60)
        self.assertEqual(self.gap_rows(), [])

    def test_gap_check_can_be_switched_off(self):
        self.run_loop(60, lambda url, at: False, silent=lambda at: 20 < at <= 25,
                      settings_extra=', "gap_check": {"enabled": false}')
        self.assertEqual(self.gap_rows(), [])

    def test_weighted_station_gets_the_larger_share(self):
        # Überall wird alle 10 s geredet: es wird laufend durchrotiert.
        extra = (', {"id": "c", "name": "C", "url": "http://c", "category": "x", "enabled": true,'
                 ' "weight": 2}')
        rows = self.run_loop(900, lambda url, at: at % 10 < 4, extra=extra)
        probes = {sid: row[3] for sid, row in rows.items()}
        self.assertGreater(probes["c"], 1.4 * probes["a"], probes)
        self.assertGreater(probes["c"], 1.4 * probes["b"], probes)

    FOUR = "".join(
        ', {"id": "%s", "name": "%s", "url": "http://%s", "category": "x", "enabled": true}'
        % (i, i.upper(), i) for i in "cd")

    @staticmethod
    def click(station_id, from_buffer=True):
        def action(state):
            state.mark_buffer_click(station_id if from_buffer else None)
            state.request_switch(station_id)
        return action

    def test_switch_to_partly_filled_buffer_keeps_playing(self):
        # Sender "b" hat beim Klick erst `fill` von 10 Fenstern gesammelt: die
        # Ausgabe darf nicht aussetzen, bis die Verzögerung aufgefüllt ist.
        promote = radiosabbelnich.PrebufferedSource.promote
        for fill in (1, 3, 9):
            with self.subTest(fill=fill):
                def partly_filled(buffered, fill=fill):
                    windows, source = promote(buffered)
                    return windows[-fill:], source

                def click(state):
                    real_time.sleep(0.2)  # Puffer-Thread erst füllen lassen
                    state.request_switch("b")

                with mock.patch.object(radiosabbelnich.PrebufferedSource, "promote", partly_filled):
                    self.run_loop(30, lambda url, at: False, prebuffer=1, script={10: click})
                times = [10] + [t for t in self.written if t > 10]
                longest = max(b - a for a, b in zip(times, times[1:]))
                self.assertLessEqual(longest, 2, times[:6])

    def test_switch_to_buffered_station_outputs_audio_at_once(self):
        # Klick im Fenster bis Sekunde 11: dort geht das letzte Fenster des
        # alten Senders raus UND sofort das erste aus dem Puffer -- nicht erst
        # nach einem weiteren Lesefenster.
        def click(state):
            real_time.sleep(0.2)  # Puffer-Thread erst füllen lassen
            state.request_switch("b")

        self.run_loop(20, lambda url, at: False, prebuffer=1, script={10: click})
        self.assertEqual(self.written.count(11.0), 2, self.written[8:14])
        self.assertLessEqual(max(b - a for a, b in zip(self.written, self.written[1:])), 2)

    def test_buffer_click_is_no_zap_and_keeps_the_old_station_buffered(self):
        seen = {}

        def look(key):
            def action(state):
                seen[key] = (state.current_id, state.buffered())
            return action

        rows = self.run_loop(40, lambda url, at: False, extra=self.FOUR, prebuffer=2,
                             script={5: look("before"), 10: self.click("c"), 20: look("after")})
        self.assertEqual(seen["before"][0], "a")
        self.assertEqual([r["id"] for r in seen["before"][1]], ["b", "c"])
        current, buffered = seen["after"]
        self.assertEqual(current, "c")
        self.assertEqual([(r["id"], r["back"]) for r in buffered], [("a", True), ("d", False)])
        self.assertEqual(buffered[0]["title"], "Titel a")
        self.assertEqual(sum(r[2] for r in rows.values()), 0)  # kein Zapp
        self.assertEqual(self.opened.count("http://a"), 1)  # Verbindung lief weiter
        self.assertEqual(self.opened.count("http://c"), 1)  # aus dem Puffer übernommen

    def test_click_on_a_station_that_just_died_changes_nothing(self):
        dead, seen = set(), {}

        def kill_and_click(state):
            dead.add("http://c")
            real_time.sleep(0.1)
            self.click("c")(state)

        def look(state):
            seen.update(current=state.current_id, rows=state.buffered(),
                        error=state.switch_error(), dead=state.is_dead("c"))

        self.run_loop(30, lambda url, at: False, extra=self.FOUR, prebuffer=2,
                      script={10: kill_and_click, 15: look}, dead_urls=dead)
        self.assertEqual(seen["current"], "a")
        self.assertEqual(seen["error"]["id"], "c")
        self.assertTrue(seen["dead"])
        self.assertEqual([r["id"] for r in seen["rows"]], ["b", "d"])

    def test_buffer_box_is_limited_and_empty_without_prebuffering(self):
        many = "".join(
            ', {"id": "%s", "name": "%s", "url": "http://%s", "category": "x", "enabled": true}'
            % (i, i.upper(), i) for i in "cdefghi")
        for count, expected in ((0, 0), (1, 1), (5, 5), (7, 5)):
            seen = []
            self.run_loop(10, lambda url, at: False, extra=many, prebuffer=count,
                          script={5: lambda state: seen.append(state.buffered())})
            self.assertEqual(len(seen[0]), expected, count)


if __name__ == "__main__":
    unittest.main()
