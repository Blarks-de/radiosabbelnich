"""Tests für python/remote_api.py und die Request-Plätze in webui.SwitcherState:
python3 -m unittest discover -s tests"""
import io
import json
import os
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import remote_api  # noqa: E402
import webui  # noqa: E402

TOKEN = "t" * 40
STATIONS = [{"id": n.lower(), "name": n, "url": f"http://example.org/{n}", "enabled": True}
            for n in ("Alpha Rock", "Beta", "Beta Blues", "Gamma")]


class FakeLoop(threading.Thread):
    """Holt Requests ab wie der Hauptloop und braucht für einen Wechsel etwas."""

    def __init__(self, state):
        super().__init__(daemon=True)
        self.state, self.running, self.played = state, True, []

    def run(self):
        s = self.state
        while self.running:
            s.set_real_station(next(x for x in STATIONS if x["id"] == s.current_id))
            s.loop_tick()
            action = s.pop_playback_request()
            if action == "stop":
                s.set_stopped(True)
            elif s.stopped and (action == "play" or s.resume_wanted()):
                s.set_stopped(False)
            mode = s.pop_mode_change_request()
            if mode:
                s.set_mode(mode)
            s.pop_music_play_request()
            wanted = s.pop_manual_request()
            if wanted:
                time.sleep(0.03)
                s.set_current(wanted)
                self.played.append(wanted)
            if s.pop_skip_request():
                self.played.append("zap")
            time.sleep(0.005)


class ApiTest(unittest.TestCase):
    def setUp(self):
        for target in ("load_all", ):
            p = mock.patch.object(webui.stations_store, target, return_value=[dict(s) for s in STATIONS])
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(webui.settings_store, "load",
                              return_value=json.loads(json.dumps(webui.settings_store.DEFAULTS)))
        p.start()
        self.addCleanup(p.stop)
        self.state = webui.SwitcherState()
        self.state.set_current("beta")
        self.loop = FakeLoop(self.state)
        self.api = self.make()

    def test_track_position(self):
        now = time.time()
        song = webui.station_titles.Song("A - B", "stream", "A", "B", now - 60)
        self.state.set_stream_song("beta", True, song, "A - B", delay=10)
        self.assertIsNone(self.state.track_position(song))  # Dauer unbekannt
        got = self.state.track_position(song, 200.0)
        self.assertEqual((got["duration"], round(got["position"])), (200.0, 50))
        known = webui.station_titles.replace(song, ends_at=now - 60 + 180 + 5, duration_known=True)
        self.assertAlmostEqual(self.state.track_position(known)["duration"], 180.0, places=3)
        unknown_start = webui.station_titles.replace(song, starts_at=None)
        self.assertEqual(self.state.track_position(unknown_start, 200.0), {"duration": 200.0, "position": None})
        self.state.set_music_status(True, "a.mp3", 0, 1, duration=100.0)
        got = self.state.track_position()
        self.assertEqual((got["duration"], round(got["position"])), (100.0, 0))
        self.state.set_music_status(False)
        self.assertIsNone(self.state.track_position())

    def make(self, token=TOKEN, nets=""):
        return remote_api.RemoteApi(
            self.state, lambda: webui._build_status(self.state, {}), token, nets)

    def start_loop(self):
        self.loop.start()
        self.addCleanup(setattr, self.loop, "running", False)

    def call(self, method, name, body=None, ip="192.168.1.2", token=TOKEN, api=None, **headers):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else b""
        head = {"Content-Length": str(len(raw)), **{k.replace("_", "-"): v for k, v in headers.items()}}
        if token is not None:
            head["Authorization"] = "Bearer " + token
        with mock.patch.object(webui.station_titles, "current_icy", return_value=(None, None)):
            return (api or self.api).handle(method, "/api/v1/" + name, head, ip, io.BytesIO(raw))

    def test_off_without_usable_token_or_nets(self):
        for api in (self.make(""), self.make("kurz"), self.make(nets="quatsch")):
            self.assertFalse(api.enabled)
            self.assertEqual(self.call("GET", "status", api=api)[0], 404)
        self.assertTrue(self.api.enabled)

    def test_access(self):
        self.assertEqual(self.call("GET", "status")[0], 200)
        for token in (None, "", "falsch", "ü" * 40, TOKEN[:-1], TOKEN + "x"):
            self.assertEqual(self.call("GET", "status", token=token)[0], 401)
        self.assertEqual(self.call("GET", "status", ip="100.64.0.5")[0], 200)
        for ip in ("8.8.8.8", "100.128.0.1", "2001:db8::1", "quatsch"):
            self.assertEqual(self.call("GET", "status", ip=ip)[0], 403)
        self.assertEqual(self.call("GET", "status", X_Forwarded_For="192.168.1.2")[0], 403)
        narrow = self.make(nets="192.168.1.9/32")
        self.assertEqual(self.call("GET", "status", api=narrow)[0], 403)

    def test_token_never_logged(self):
        with self.assertLogs("api", "DEBUG") as logs:
            self.make()
            self.call("GET", "status", token="geheim" * 8)
        self.assertNotIn("geheim", "".join(logs.output))
        self.assertNotIn(TOKEN, "".join(logs.output))

    def test_bad_requests(self):
        self.assertEqual(self.call("GET", "quatsch")[0], 404)
        self.assertEqual(self.call("GET", "next")[0], 405)
        self.assertEqual(self.call("POST", "status")[0], 405)
        self.assertEqual(self.call("POST", "play", b"{kaputt")[0], 400)
        self.assertEqual(self.call("POST", "play", ["beta"])[0], 400)
        self.assertEqual(self.call("POST", "play", {"station": 5})[0], 400)
        self.assertEqual(self.call("POST", "play", b" " * 5000)[0], 413)

    def test_stations(self):
        body = self.call("GET", "stations")[1]
        self.assertEqual([s["name"] for s in body["stations"]], [s["name"] for s in STATIONS])

    def test_find_station(self):
        for wanted, found in (("gamma", "gamma"), ("BETA", "beta"), ("alpha", "alpha rock"), ("blues", "beta blues")):
            self.assertEqual(remote_api.find_station(STATIONS, wanted)["id"], found)
        with self.assertRaises(remote_api.ApiError) as e:
            remote_api.find_station(STATIONS, "bet")
        self.assertEqual((e.exception.status, len(e.exception.body["candidates"])), (409, 2))
        with self.assertRaises(remote_api.ApiError) as e:
            remote_api.find_station(STATIONS, "delta")
        self.assertEqual(e.exception.status, 404)

    def test_answer_carries_new_station(self):
        self.start_loop()
        code, body = self.call("POST", "play", {"station": "gamma"})
        self.assertEqual((code, body["station"]["id"], body["state"]), (200, "gamma", "playing"))

    def test_rapid_next_moves_one_station_each(self):
        self.start_loop()
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.call("POST", "next")[0]))
                   for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results, [200] * 4)
        # vier Sender, vier Schritte: einmal rum
        self.assertEqual(sorted(self.loop.played), sorted(s["id"] for s in STATIONS))
        self.assertEqual(self.state.current_id, "beta")

    def test_stop_play_and_resume_by_choice(self):
        self.start_loop()
        self.assertEqual(self.call("POST", "stop")[1]["state"], "stopped")
        self.assertEqual(self.call("POST", "stop")[1]["state"], "stopped")
        self.assertEqual(self.call("POST", "play")[1]["state"], "playing")
        self.call("POST", "stop")
        self.assertEqual(self.call("POST", "next")[1]["state"], "playing")

    def test_music_mode(self):
        self.start_loop()
        body = self.call("POST", "mp3")[1]
        self.assertEqual((body["mode"], body["station"]), ("music", None))
        self.assertEqual(self.call("POST", "zap")[0], 409)
        body = self.call("POST", "play", {"station": "gamma"})[1]
        self.assertEqual((body["mode"], body["station"]["id"]), ("radio", "gamma"))

    def test_pending_and_overload(self):
        with mock.patch.object(remote_api, "COMMAND_TIMEOUT", 0.05):  # kein Loop
            code, body = self.call("POST", "zap")
            self.assertEqual((code, body["pending"]), (202, True))
        self.assertEqual(self.state._request_waiters, [])
        self.api._queue.extend(object() for _ in range(remote_api.MAX_WAITING + 1))
        self.assertEqual(self.call("POST", "zap")[0], 429)


if __name__ == "__main__":
    unittest.main()
