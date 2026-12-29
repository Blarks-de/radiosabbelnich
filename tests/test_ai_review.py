"""Tests für die KI-Prüfung der Samples (python/ai_review.py und
scripts/ki_pruefung.py): python3 -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import random
import sys
import tempfile
import unittest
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

    def check(self, answers):
        """answers: je Anfrage ein Text oder eine Ausnahme."""
        answers = iter(answers)

        def ask(prompt, parts, schema, max_tokens):
            self.sent.append(parts)
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer, 1000, 100

        provider = mock.Mock(model="m", ask=ask)
        with mock.patch.object(kp, "cut_section", return_value=b"x"), contextlib.redirect_stdout(self.output):
            return kp.run_checks(self.folder, provider, (0.30, 2.50), sleep=lambda s: None)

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

    def http_error(self, status, code):
        body = json.dumps({"error": {"code": code, "message": "m"}}).encode()
        return kp.Gemini._http_error(kp.urllib.error.HTTPError("u", status, "x", {}, io.BytesIO(body)))

    def test_errors(self):
        for status, code, retry in ((429, "rate_limit_exceeded", True), (429, "quota_exceeded", False),
                                    (503, "service_unavailable", True), (400, "invalid", False), (403, "x", False)):
            error = self.http_error(status, code)
            self.assertEqual((error.retry, error.fatal), (retry, not retry), (status, code))

    def test_request_keeps_key_in_header_and_disables_storage(self):
        with mock.patch.object(kp.urllib.request, "urlopen") as urlopen:
            urlopen.return_value.__enter__.return_value = io.BytesIO(json.dumps(self.ANSWER).encode())
            kp.Gemini("geheim", "m").ask("p", ["t", b"a", b"b"], {}, 10)
        request = urlopen.call_args[0][0]
        self.assertNotIn("geheim", request.full_url + request.data.decode())
        body = json.loads(request.data)
        self.assertIs(body["store"], False)
        self.assertEqual([b["type"] for b in body["input"]], ["text", "audio", "audio"])


if __name__ == "__main__":
    unittest.main()
