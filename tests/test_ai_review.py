"""Tests für die KI-Prüfung der Samples (python/ai_review.py und
scripts/ki_pruefung.py): python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from collections import Counter
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "python"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
try:
    import ai_review
    import ki_pruefung as kp
    from sample_recorder import KINDS, MATCH, NEW_KEPT, NEW_SWITCHED
except ImportError:  # numpy fehlt
    ai_review = None

GOOD = {"kategorie": "werbung", "sicherheit": 92, "begruendung": "Ein Spot."}


def recording(i, kind, station="a"):
    return {"name": f"{i}.flac", "ts": 1_800_000_000.0 + i, "station_id": station, "station_name": station.upper(),
            "clip_id": i, "kind": kind, "duration": 18.0, "sample_start": 8.0, "sample_end": 10.0}


@unittest.skipUnless(ai_review, "braucht numpy")
class LogicTests(unittest.TestCase):
    def test_traffic_light(self):
        for category, confidence, color in (
                ("werbung", 85, "green"), ("gesabbel", 100, "green"), ("jingle", 90, "green"),
                ("werbung", 84, "yellow"), ("musik", 85, "red"), ("musik", 84, "yellow"),
                ("unsicher", 100, "yellow"), ("unsicher", 0, "yellow")):
            with self.subTest(category, confidence=confidence):
                self.assertEqual(ai_review.traffic_light(category, confidence), color)
        self.assertEqual(ai_review.traffic_light("musik", 85, 90), "yellow")
        self.assertEqual(ai_review.traffic_light("jingle", 60, 60), "green")

    def test_good_answers(self):
        self.assertEqual(ai_review.parse_answer(json.dumps(GOOD)),
                         {"category": "werbung", "confidence": 92, "reason": "Ein Spot."})
        self.assertEqual(ai_review.parse_answer(json.dumps({**GOOD, "sicherheit": 92.0}))["confidence"], 92)

    def test_bad_answers(self):
        bad = [None, "", "Werbung", "[]", "```json\n" + json.dumps(GOOD) + "\n```", json.dumps(GOOD)[:-5],
               json.dumps({**GOOD, "extra": 1}), json.dumps({"kategorie": "musik", "sicherheit": 90})]
        for change in ({"kategorie": "Werbung"}, {"kategorie": ["musik"]}, {"sicherheit": 101}, {"sicherheit": -1},
                       {"sicherheit": "92"}, {"sicherheit": True}, {"sicherheit": 0.92}, {"sicherheit": None},
                       {"begruendung": " "}, {"begruendung": None}):
            bad.append(json.dumps({**GOOD, **change}))
        bad.append('{"kategorie": "musik", "sicherheit": NaN, "begruendung": "x"}')
        bad.append('{"kategorie": "musik", "sicherheit": Infinity, "begruendung": "x"}')
        for text in bad:
            with self.subTest(text), self.assertRaises(ValueError):
                ai_review.parse_answer(text)

    def test_selection_prefers_not_switched_but_stays_mixed(self):
        rows = ([recording(i, NEW_KEPT, "ab"[i % 2]) for i in range(100)]
                + [recording(100 + i, NEW_SWITCHED) for i in range(100)]
                + [recording(200 + i, MATCH) for i in range(4)])
        chosen = ai_review.select(rows, 50, random.Random(1))
        self.assertEqual(Counter(r["kind"] for r in chosen), {NEW_KEPT: 36, NEW_SWITCHED: 10, MATCH: 4})
        self.assertEqual(len({r["clip_id"] for r in chosen}), 50)

    def test_selection_fills_up_and_spreads_over_stations(self):
        rows = ([recording(i, NEW_KEPT) for i in range(5)]
                + [recording(100 + i, NEW_SWITCHED, "abcdefghij"[0 if i < 91 else i - 90]) for i in range(100)])
        chosen = ai_review.select(rows, 50, random.Random(1))
        self.assertEqual(Counter(r["kind"] for r in chosen), {NEW_KEPT: 5, NEW_SWITCHED: 45})
        self.assertEqual(len({r["station_id"] for r in chosen}), 10)

    def test_same_sample_only_once(self):
        rows = [{**recording(i, MATCH), "clip_id": 1} for i in range(60)]
        self.assertEqual(len(ai_review.select(rows, 50)), 1)

    def test_kinds_are_known_everywhere(self):
        self.assertEqual(set(kp.KIND_NAMES), set(KINDS))


@unittest.skipUnless(ai_review, "braucht numpy")
class RunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        os.mkdir(os.path.join(self.folder, "auswahl"))
        with ai_review.ReviewDB(self.folder, create=True) as db:
            db.add_samples([recording(i, NEW_KEPT) for i in range(1, 5)])
        for i in range(1, 5):
            open(os.path.join(self.folder, "auswahl", f"{i}.flac"), "wb").close()
        self.sent = []
        self.output = io.StringIO()
        self.now = 1_800_003_600.0  # 15.01.2027, 1 Uhr an der Pazifikküste

    def sleep(self, seconds):
        self.now += seconds

    def check(self, answers, per_minute=None, per_day=None):
        """answers: je Anfrage ein Text oder eine Ausnahme."""
        answers = iter(answers)

        def ask(prompt, parts, schema):
            self.sent.append(parts)
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer, 1000, 100

        provider = mock.Mock(model="m", ask=ask)
        limiter = kp.Limiter(self.folder, "p", per_minute, per_day, clock=lambda: self.now, sleep=self.sleep)
        self.addCleanup(limiter.conn.close)
        with mock.patch.object(kp, "convert", return_value=b"x"), contextlib.redirect_stdout(self.output):
            return kp.run_checks(self.folder, provider, (0.30, 2.50), limiter)

    def answer(self, category="werbung", confidence=90):
        return json.dumps({"kategorie": category, "sicherheit": confidence, "begruendung": "Grund"})

    def build(self):
        with ai_review.ReviewDB(self.folder) as db:
            return db.build(1000)

    def test_checked_samples_are_not_sent_again(self):
        self.assertEqual(self.check([self.answer(), "Unsinn", self.answer(), self.answer()]), 1)
        self.assertEqual(self.check([self.answer()]), 0)
        self.assertEqual(self.check([]), 0)
        self.assertEqual(len(self.sent), 5)
        cost = self.build()["cost"]
        self.assertAlmostEqual(cost["usd"], 5 * (0.0003 + 0.00025))  # die kaputte Antwort kostet mit
        self.assertEqual(cost["checked"], 4)
        self.assertAlmostEqual(cost["projected_usd"], cost["usd"] / 4 * 1000)

    def test_rate_limit_is_retried_and_fatal_error_resumable(self):
        limit = kp.ProviderError("HTTP 429", retry=True)
        with self.assertRaises(SystemExit):
            self.check([limit, limit, self.answer(), kp.ProviderError("HTTP 401", fatal=True)])
        with ai_review.ReviewDB(self.folder) as db:
            self.assertEqual([s["id"] for s in db.unchecked("m")], [2, 3, 4])
            self.assertEqual(len(db.unchecked("anderes")), 4)

    def test_connection_test_shows_the_answer_and_stays_out_of_the_selection(self):
        limiter = kp.Limiter(self.folder, "p")
        self.addCleanup(limiter.conn.close)
        provider = mock.Mock(ask=mock.Mock(return_value=(self.answer("musik", 77), 1000, 100)))
        with mock.patch.object(kp, "convert", return_value=b"x"), contextlib.redirect_stdout(self.output):
            kp.connection_test(self.folder, provider, (0.30, 2.50), limiter, recording(3, MATCH))
        for part in ("musik", "77 %", "Grund"):
            self.assertIn(part, self.output.getvalue())
        self.assertEqual(kp.revealed_clips(self.folder), {3})
        os.remove(os.path.join(self.folder, ai_review.DB_NAME))
        with mock.patch.object(kp, "load_recordings", return_value=[recording(i, MATCH) for i in range(1, 5)]), \
                mock.patch.object(kp.shutil, "copyfile"):
            chosen = kp.make_selection(self.folder, 3)
        self.assertEqual({row["clip_id"] for row in chosen}, {1, 2, 4})

    def test_minute_limit_is_kept(self):
        start = self.now
        self.check([self.answer()] * 4, per_minute=2)
        self.assertTrue(60 <= self.now - start < 65)

    def test_daily_limit_pauses_until_the_reset_and_goes_on(self):
        self.now += 5 * 3600
        reset = kp.next_reset(self.now)
        self.assertEqual(self.check([self.answer()] * 4, per_day=3), 0)
        self.assertTrue(reset <= self.now < reset + 1)
        self.assertEqual(len(self.sent), 4)
        self.assertIn("Tageslimit", self.output.getvalue())

    def test_limits_survive_a_restart_of_the_script(self):
        with self.assertRaises(SystemExit):
            self.check([self.answer(), self.answer(), kp.ProviderError("x", fatal=True)], per_day=3)
        start = self.now
        self.check([self.answer()] * 2, per_day=3)
        self.assertGreater(self.now - start, 3600)

    def test_reported_limits_pause_instead_of_failing(self):
        minute, day = kp.ProviderError("m", limit="minute"), kp.ProviderError("d", limit="day")
        start, reset = self.now, kp.next_reset(self.now)
        self.assertEqual(self.check([minute, self.answer(), day, self.answer(), self.answer(), self.answer()]), 0)
        self.assertGreaterEqual(self.now, reset)
        # Dauernd "Minutenlimit": dann ist es wohl doch das Tageslimit.
        self.setUp()
        self.assertEqual(self.check([minute] * 6 + [self.answer()] * 4), 0)
        self.assertGreaterEqual(self.now, kp.next_reset(start))

    def test_gives_up_after_several_failures(self):
        with self.assertRaises(SystemExit):
            self.check(["x"] * 4)
        self.assertEqual(len(self.sent), kp.MAX_FAILURES_IN_A_ROW)

    def test_neither_ai_nor_output_get_hints(self):
        self.check([self.answer("musik")] * 4)
        text = kp.SYSTEM_PROMPT + "".join(p for parts in self.sent for p in parts if isinstance(p, str))
        for hint in ("umgeschaltet", "gelernt", "erkannt", "Fingerprint"):
            self.assertNotIn(hint, text)
        self.assertNotIn("musik", self.output.getvalue().lower())

    def test_blind_until_rated_and_only_once(self):
        self.check([self.answer("musik", 97)] * 4)
        with ai_review.ReviewDB(self.folder) as db:
            for row in db.rows_for_page():
                self.assertFalse({"ai", "kind", "clip_id", "file"} & set(row))
            self.assertTrue(db.rate(1, "speech"))
            self.assertFalse(db.rate(1, "music"))
            self.assertFalse(db.rate(2, "quatsch"))
            self.assertFalse(db.rate(99, "music"))
            rows = db.rows_for_page()
        self.assertEqual((rows[0]["ai"]["color"], rows[0]["rating"], rows[0]["kind"]), ("red", "speech", NEW_KEPT))
        self.assertNotIn("ai", rows[1])

    def test_summary(self):
        self.check([self.answer("musik", 97), self.answer("werbung", 97), self.answer("jingle", 50),
                    self.answer("unsicher", 97)])
        with ai_review.ReviewDB(self.folder) as db:
            for i, rating in enumerate(("speech", "music", "speech", "unknown"), 1):
                db.rate(i, rating)
        summary = self.build()["summary"]
        self.assertEqual((summary["false_red"], summary["false_green"]), ([1], [2]))
        self.assertEqual(summary["hits"], {"total": {"hits": 1, "n": 3}, "red": {"hits": 0, "n": 1},
                                           "yellow": {"hits": 1, "n": 1}, "green": {"hits": 0, "n": 1}})
        with ai_review.ReviewDB(self.folder) as db:
            db.threshold = 98
        self.assertEqual(self.build()["summary"]["false_red"], [])


@unittest.skipUnless(ai_review, "braucht numpy")
class GeminiTests(unittest.TestCase):
    ANSWER = {"status": "completed", "steps": [
        {"type": "thought", "content": [{"type": "text", "text": "hm"}]},
        {"type": "model_output", "content": [{"type": "text", "text": "{}"}]}],
        "usage": {"total_input_tokens": 700, "total_output_tokens": 40, "total_thought_tokens": 5}}

    def test_answer_and_tokens(self):
        self.assertEqual(kp.Gemini.parse(self.ANSWER), ("{}", 700, 45))
        self.assertEqual(kp.Gemini.parse({**self.ANSWER, "status": "incomplete"}), (None, 700, 45))
        self.assertEqual(kp.Gemini.parse({}), (None, 0, 0))

    def error(self, status, code, message="m", headers=None):
        return kp.Gemini.error(status, {"code": code, "message": message}, headers or {})

    def test_errors(self):
        for status, retry in ((503, True), (500, True), (408, True), (400, False), (402, False), (403, False)):
            error = self.error(status, "x")
            self.assertEqual((error.retry, error.fatal, error.limit), (retry, not retry, None), status)

    def test_limits(self):
        for code, message, limit in (("rate_limit_exceeded", "m", "minute"), ("quota_exceeded", "m", "day"),
                                     (429, "Quota: GenerateRequestsPerDayPerProject", "day"), ("x", "m", "minute")):
            error = self.error(429, code, message)
            self.assertEqual((error.limit, error.fatal), (limit, False), (code, message))
        self.assertEqual(self.error(429, "x", headers={"retry-after": "90"}).wait, 90)
        self.assertTrue(self.error(429, "x", "Quota exceeded, limit: 0, model: y").fatal)  # sonst ewige Pause

    def test_request_keeps_key_in_header_and_disables_storage(self):
        request, body = sent_request(kp.Gemini("geheim", "m"), self.ANSWER)
        self.assertNotIn("geheim", request.full_url + request.data.decode())
        self.assertIs(body["store"], False)
        self.assertEqual([b["type"] for b in body["input"]], ["text", "audio", "audio"])


def sent_request(provider, answer):
    with mock.patch.object(kp.urllib.request, "urlopen") as urlopen:
        urlopen.return_value.__enter__.return_value = io.BytesIO(json.dumps(answer).encode())
        provider.ask("p", ["t", b"a", b"b"], ai_review.ANSWER_SCHEMA)
    request = urlopen.call_args[0][0]
    return request, json.loads(request.data)


@unittest.skipUnless(ai_review, "braucht numpy")
class OpenAITests(unittest.TestCase):
    ANSWER = {"status": "completed", "error": None, "output": [
        {"type": "reasoning", "summary": []},
        {"type": "message", "content": [{"type": "output_text", "text": "{}"}]}],
        "usage": {"input_tokens": 900, "output_tokens": 250, "output_tokens_details": {"reasoning_tokens": 200}}}

    def test_answer_and_tokens(self):
        self.assertEqual(kp.OpenAI.parse(self.ANSWER), ("{}", 900, 250))
        self.assertEqual(kp.OpenAI.parse({**self.ANSWER, "status": "incomplete"}), (None, 900, 250))
        refusal = [{"type": "message", "content": [{"type": "refusal", "refusal": "nein"}]}]
        self.assertEqual(kp.OpenAI.parse({**self.ANSWER, "output": refusal})[0], None)

    def test_request(self):
        request, body = sent_request(kp.OpenAI("geheim", "m"), self.ANSWER)
        self.assertNotIn("geheim", request.full_url + request.data.decode())
        self.assertIs(body["store"], False)
        content = body["input"][0]["content"]
        self.assertEqual([c["type"] for c in content], ["input_text", "input_audio", "input_audio"])
        self.assertTrue(content[1]["audio_url"].startswith("data:audio/wav;base64,"))
        form = body["text"]["format"]
        self.assertTrue(form["strict"])
        self.assertEqual(form["schema"]["required"], ai_review.ANSWER_SCHEMA["required"])
        self.assertNotIn("maximum", json.dumps(form))
        self.assertIn("maximum", json.dumps(ai_review.ANSWER_SCHEMA))

    def test_errors(self):
        for status, code, retry in ((429, "rate_limit_exceeded", True), (429, "slow_down", True),
                                    (429, "credit_balance_exhausted", False), (429, "insufficient_quota", False),
                                    (503, "server_is_overloaded", True), (400, "x", False), (401, "x", False)):
            error = kp.OpenAI.error(status, {"code": code, "message": "sk-abc"}, {})
            self.assertEqual((error.retry, error.fatal, error.limit), (retry, not retry, None), (status, code))
        self.assertNotIn("sk-abc", str(kp.OpenAI.error(401, {"message": "sk-abc"}, {})))
        self.assertFalse(kp.OpenAI.error(503, {}, {"x-should-retry": "false"}).retry)
        self.assertEqual(kp.OpenAI.error(503, {}, {"retry-after-ms": "1500"}).wait, 1.5)


@unittest.skipUnless(ai_review, "braucht numpy")
class ConfigurationTests(unittest.TestCase):
    def test_gemini_is_the_default_and_openai_needs_an_explicit_setting(self):
        for env in ({}, {"KI_ANBIETER": ""}, {"OPENAI_API_KEY": "x", "OPENAI_MODEL": "y"}):
            name, cls, model, _, limits = kp.configure(env)
            self.assertEqual((name, cls, model, limits), ("gemini", kp.Gemini, "gemini-3.5-flash-lite", (5, None)))
        name, cls, model, _, limits = kp.configure({"KI_ANBIETER": "openai", "GEMINI_LIMIT_PRO_TAG": "5"})
        self.assertEqual((name, cls, model, limits), ("openai", kp.OpenAI, "gpt-6.3-astra", (None, None)))
        self.assertEqual(kp.configure({}, provider="openai")[0], "openai")

    def test_model_limits_and_bad_values(self):
        env = {"GEMINI_LIMIT_PRO_MINUTE": "10", "GEMINI_LIMIT_PRO_TAG": "200"}
        self.assertEqual(kp.configure(env)[4], (10, 200))
        self.assertEqual(kp.configure({"GEMINI_MODEL": "neu"}, prices=(1, 2))[2:4], ("neu", (1, 2)))
        for bad in ({"KI_ANBIETER": "sonstwer"}, {"GEMINI_MODEL": "neu"}, {"GEMINI_LIMIT_PRO_TAG": "0"},
                    {"GEMINI_LIMIT_PRO_MINUTE": "viele"}):
            with self.subTest(bad), self.assertRaises(SystemExit):
                kp.configure(bad)

    def run_main(self, env, *argv):
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(kp, "FOLDER", folder), \
                mock.patch.object(kp, "read_env", return_value=env), \
                mock.patch.object(sys, "argv", ["x", *argv]), \
                mock.patch.object(kp.urllib.request, "urlopen", side_effect=AssertionError("gesendet")), \
                contextlib.redirect_stdout(output):
            with ai_review.ReviewDB(folder, create=True) as db:
                db.add_samples([recording(1, NEW_KEPT)])
            with self.assertRaises(SystemExit) as stop:
                kp.main()
        return output.getvalue(), str(stop.exception)

    def test_shows_everything_before_sending_and_never_switches(self):
        text, stop = self.run_main({"OPENAI_API_KEY": "geheim"}, "pruefen", "--ja")
        for part in ("gemini", "gemini-3.5-flash-lite", "Aufnahmen: 1", "USD", "kostenlosen"):
            self.assertIn(part, text)
        self.assertIn("GEMINI_API_KEY", stop)  # kein Ausweichen auf den vorhandenen OpenAI-Schlüssel
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            text, stop = self.run_main({"GEMINI_API_KEY": "geheim"}, "pruefen")
        self.assertIn("Nichts gesendet", stop)
        self.assertNotIn("geheim", text + stop)

    @unittest.skipUnless(shutil.which("ffmpeg"), "braucht ffmpeg")
    def test_conversion_keeps_length_and_original(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.flac")
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=r=44100:d=5", path], check=True)
            with open(path, "rb") as f:
                original = f.read()
            for args, seconds in (((), 5), ((1.0, 3.0), 2)):
                with wave.open(io.BytesIO(kp.convert(path, "wav", *args))) as wav:
                    self.assertEqual((wav.getnframes(), wav.getframerate()), (seconds * 44100, 44100))
                self.assertEqual(kp.convert(path, "flac", *args)[:4], b"fLaC")
            with open(path, "rb") as f:
                self.assertEqual(f.read(), original)


if __name__ == "__main__":
    unittest.main()
