import io
import json
import os
import re
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for folder in ("python", "scripts", "tests"):
    sys.path.insert(0, os.path.join(ROOT, folder))

try:
    import numpy as np

    import trailer
    import trailer_pruefung as tp
    import zap_recorder
except ImportError:
    np = trailer = tp = zap_recorder = None
try:
    import test_stats
except ImportError:
    test_stats = None

NOW = 1_800_000_000.0


def sound(seed: int, seconds: float) -> "np.ndarray":
    """Tonfolge mit Rauschen: genug Merkmale, je Startwert verschieden."""
    rng = np.random.default_rng(seed)
    parts = []
    for _ in range(int(seconds * 5)):
        t = np.arange(trailer.RATE // 5) / trailer.RATE
        parts.append(sum(np.sin(2 * np.pi * f * t) * np.exp(-6 * t) for f in rng.uniform(300, 6000, 5)))
    pcm = np.concatenate(parts) * 4000 + rng.normal(0, 30, sum(p.size for p in parts))
    return pcm.clip(-32000, 32000).astype(np.int16)


@unittest.skipUnless(trailer, "braucht numpy")
class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = os.path.join(tmp.name, "trailer")
        self.zapp = os.path.join(tmp.name, "zapp")
        os.mkdir(self.folder)
        os.mkdir(self.zapp)
        for patch in (mock.patch.object(trailer, "FOLDER", self.folder),
                      mock.patch.object(zap_recorder, "FOLDER", self.zapp)):
            patch.start()
            self.addCleanup(patch.stop)

    def record(self, number: int, pcm, sent_at=8.0, heard_at=6.0) -> str:
        """Eine ZAPPEN-Aufnahme, geschrieben vom echten Rekorder."""
        recorder = zap_recorder.ZapRecorder(self.zapp, 500, trailer.RATE)
        recorder.save({"ts": NOW + number, "station_id": "sender", "station_name": f"Sender {number}",
                       "duration": pcm.size / trailer.RATE, "sent_at": sent_at, "heard_at": heard_at,
                       "player_delay": 2.0, "windows": [pcm]})
        recorder.close()
        return trailer.load_recordings(self.zapp)[0]["name"]

    def answer(self, name: str, category="trailer", start=5.0, run=1, truth=None, snapped=None):
        answers = tp.Answers(self.folder)
        answers.add({"name": name, "run": run, "truth": truth}, "m",
                    {"category": category, "start": start, "end": start + 5, "reason": "R"},
                    start if snapped is None else snapped, 0.0)
        answers.conn.close()

    def db(self):
        db = trailer.TrailerDB()
        self.addCleanup(db.conn.close)
        return db


class LearnTests(Base):
    def test_only_a_yes_learns_and_only_once(self):
        promo = sound(1, 8)
        name = self.record(1, np.concatenate([sound(2, 5), promo]))
        db = self.db()
        self.assertEqual(db.fingerprints(), [])
        db.mark(name, 5.0)
        again = self.record(2, np.concatenate([sound(3, 7), promo]))
        db.mark(again, 7.0)
        other = self.record(3, sound(4, 9))
        db.mark(other, None)
        page = db.build()
        self.assertEqual(([t["id"] for t in page["trailers"]], page["recordings"], page["marked"]), ([1], [], 2))
        self.assertTrue(os.path.exists(os.path.join(self.folder, "clips", "1.flac")))
        db.remove(1)
        self.assertEqual((db.build()["trailers"], os.listdir(os.path.join(self.folder, "clips"))), ([], []))

    def test_silence_before_the_first_sound_is_skipped(self):
        promo = sound(1, 8)
        pcm = np.concatenate([np.zeros(3 * trailer.RATE, np.int16), promo])
        self.assertAlmostEqual(trailer.skip_silence(pcm) / trailer.RATE, 3.0, delta=0.05)
        self.assertEqual(trailer.skip_silence(pcm[:1000 * 3]), 0)

    def test_refuses_what_cannot_be_learned(self):
        name = self.record(1, np.concatenate([sound(1, 4), np.zeros(6 * trailer.RATE, np.int16)]))
        db = self.db()
        for bad, start, key in ((name, 5.0, "quiet"), (name, 99, "invalid"), (name, -1, "invalid"),
                                (name, "1", "invalid"), (name, True, "invalid"), (name, float("nan"), "invalid"),
                                ("../../etc/passwd", 1.0, "invalid"), (None, 1.0, "invalid"),
                                ("weg.flac", 1.0, "gone")):
            with self.assertRaisesRegex(ValueError, key):
                db.mark(bad, start)
        self.assertEqual((db.fingerprints(), len(db.build()["recordings"])), ([], 1))

    def test_answers_stay_hidden_until_enough_marks_and_music_is_not_suggested(self):
        names = {c: self.record(i, sound(i, 9)) for i, c in enumerate(("trailer", "musik", "unsicher", "gesabbel"))}
        for category, name in names.items():
            self.answer(name, category)
        db = self.db()
        page = db.build()
        self.assertTrue(page["blind"])
        self.assertEqual({(r["answer"], r["suggested"]) for r in page["recordings"]}, {(None, True)})
        self.assertNotIn("musik", json.dumps(page))
        with db.conn:
            db.conn.executemany("INSERT INTO marks VALUES (?, 1.0, 0)", [(f"x{i}.flac",) for i in range(20)])
        page = db.build()
        self.assertFalse(page["blind"])
        self.assertEqual({r["answer"]["category"]: r["suggested"] for r in page["recordings"]},
                         {"trailer": True, "musik": False, "unsicher": False, "gesabbel": False})


class WatchTests(Base):
    def learned(self):
        self.promo = sound(1, 8)
        name = self.record(1, np.concatenate([sound(2, 5), self.promo]))
        self.db().mark(name, 5.0)
        watch = trailer.TrailerWatch(trailer.RATE)
        self.addCleanup(watch.close)
        return watch

    def feed(self, watch, pcm, key="k", at=NOW):
        for i in range(0, pcm.size - trailer.RATE + 1, trailer.RATE):
            while watch._queue.full():
                time.sleep(0.01)
            watch.window(key, "Sender", pcm[i:i + trailer.RATE], at + i / trailer.RATE)

    def hits(self, watch):
        watch.close()
        self.assertFalse(watch.broken)
        return self.db().build()["hits"]

    def test_trailer_is_noted_once_with_sound(self):
        watch = self.learned()
        # Versetzt zum Sekundenraster und leiser, danach geht das Programm weiter.
        self.feed(watch, np.concatenate([sound(5, 4.4), (self.promo * 0.6).astype(np.int16), sound(6, 9)]))
        hits = self.hits(watch)
        self.assertEqual([(h["trailer_id"], h["station_name"], h["correct"]) for h in hits], [(1, "Sender", None)])
        self.assertGreaterEqual(hits[0]["score"], trailer.THRESHOLD)
        self.assertTrue(os.path.exists(os.path.join(self.folder, "hits", "1.flac")))
        db = self.db()
        db.rate_hit(1, True)
        self.assertIs(db.build()["hits"][0]["correct"], True)
        with self.assertRaises(ValueError):
            db.rate_hit(1, "ja")

    def test_other_sound_is_no_hit(self):
        watch = self.learned()
        for i in range(4):
            self.feed(watch, sound(100 + i, 10), key=i)
        self.assertEqual(self.hits(watch), [])

    def test_station_change_does_not_mix_two_stations(self):
        watch = self.learned()
        pcm = self.promo[:2 * trailer.RATE]
        self.feed(watch, pcm, key="a")
        self.feed(watch, self.promo[2 * trailer.RATE:4 * trailer.RATE], key="b")
        self.assertEqual(self.hits(watch), [])

    def test_costs_nothing_without_trailers_and_reloads_after_a_yes(self):
        watch = trailer.TrailerWatch(trailer.RATE)
        self.feed(watch, sound(9, 1))
        while watch._index is None:
            time.sleep(0.01)
        self.feed(watch, sound(9, 5))
        self.assertTrue(watch._queue.empty())
        self.assertFalse(os.path.exists(os.path.join(self.folder, trailer.DB_NAME)))
        promo = sound(1, 8)
        self.db().mark(self.record(1, promo), 0.0)
        watch.reload()
        self.feed(watch, np.concatenate([promo, sound(6, 9)]))
        self.assertEqual(len(self.hits(watch)), 1)

    def test_old_hits_are_removed_with_their_sound(self):
        with mock.patch.object(trailer, "MAX_HITS", 2):
            db = self.db()
            for i in range(4):
                db.add_hit({"ts": NOW, "trailer_id": 1, "station_name": "S", "score": 30}, [sound(1, 1)])
        self.assertEqual([h["id"] for h in db.build()["hits"]], [4, 3])
        self.assertEqual(sorted(os.listdir(os.path.join(self.folder, "hits"))), ["3.flac", "4.flac"])


class SnapTests(Base):
    def test_finds_the_cut_nearby(self):
        rng = np.random.default_rng(1)
        low = (np.sin(2 * np.pi * 300 * np.arange(trailer.RATE * 20) / trailer.RATE) * 6000
               + rng.normal(0, 50, trailer.RATE * 20)).astype(np.int16)
        pcm = np.concatenate([low, rng.normal(0, 4000, trailer.RATE * 10).astype(np.int16)])
        for start in (18.0, 20.0, 22.5):
            self.assertAlmostEqual(trailer.snap(pcm, start), 20.0, delta=0.1)
        self.assertLessEqual(abs(trailer.snap(pcm, 10.0) - 10), 3)
        self.assertEqual(trailer.snap(pcm[:1000], 0.5), 0.5)


class ScriptTests(Base):
    def test_answers_are_checked_strictly(self):
        good = {"kategorie": "trailer", "anfang": 70.5, "ende": 91, "begruendung": "x"}
        self.assertEqual(tp.parse_answer(json.dumps(good), 90.2)["end"], 90.2)
        for change in ({"kategorie": "x"}, {"anfang": -1}, {"anfang": 95}, {"ende": 60}, {"anfang": "1:10"},
                       {"anfang": float("nan")}):
            with self.assertRaises(ValueError):
                tp.parse_answer(json.dumps({**good, **change}), 90.2)
        for text in (None, "", "[]", "{}"):
            with self.assertRaises(ValueError):
                tp.parse_answer(text, 90.2)

    def test_measurement_end_to_end_without_network(self):
        names = [self.record(i, np.concatenate([sound(i, 5), sound(50 + i, 6)])) for i in range(3)]
        db = self.db()
        for name in names:
            db.mark(name, 5.0)
        music = os.path.join(self.folder, "musik")
        os.mkdir(music)
        zap_recorder.write_flac(os.path.join(music, "song.mp3"), [sound(99, 130)], trailer.RATE)
        asked = []

        class Fake(tp.ki.Gemini):
            def ask(self, prompt, parts, schema):
                asked.append(parts[0])
                self_length = float(re.search(r"ist ([\d.]+) Sek", parts[0])[1])
                return json.dumps({"kategorie": "trailer", "anfang": 6.0, "ende": self_length,
                                   "begruendung": "x"}), 100, 10

        def run(*args):
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["x", *args]), redirect_stdout(out):
                tp.main()
            return out.getvalue()

        with mock.patch.object(tp, "FOLDER", self.folder), mock.patch.object(tp, "RECORDINGS", self.zapp), \
                mock.patch.object(tp, "ARTIFICIAL", 1), mock.patch.object(tp.ki, "FOLDER", self.folder), \
                mock.patch.dict(tp.ki.PROVIDERS, {"gemini": Fake}), \
                mock.patch.object(tp.ki.Limiter, "before_request"), \
                mock.patch.object(tp.ki, "read_env", return_value={"GEMINI_API_KEY": "k"}):
            with self.assertRaisesRegex(SystemExit, "Erst 3"):
                run("genauigkeit")
            with mock.patch.object(sys, "stdin", io.StringIO()), self.assertRaisesRegex(SystemExit, "Nichts gesendet"):
                run("genauigkeit", "--anzahl", "3", "--musik", music)
            self.assertEqual(asked, [])
            text = run("genauigkeit", "--anzahl", "3", "--musik", music, "--ja")
            self.assertEqual(len(asked), 8)  # (3 markierte + 1 gebaute) x 2
            self.assertIn("Deine Markierungen: 6 Antworten", text)
            self.assertIn("wie genannt: Median 1.0 s daneben", text)
            self.assertIn("Bekannte Schnittstellen: 2 Antworten", text)
            run("genauigkeit", "--anzahl", "3", "--musik", music, "--ja")
            self.assertEqual(len(asked), 8)  # nichts doppelt gesendet
            self.assertNotIn("Marke", "".join(asked))
            self.record(9, sound(9, 9))
            run("pruefen", "--ja")
            self.assertEqual(len(asked), 9)  # nur die noch offene


@unittest.skipUnless(test_stats and test_stats.radiosabbelnich, "nur im Container")
class InMainLoopTests(Base):
    def test_a_hit_never_switches(self):
        """Alles gilt als Trailer: Ablauf und Ausgabe bleiben dieselben."""
        def run():
            loop = test_stats.MainLoopTests()
            self.addCleanup(loop.doCleanups)
            loop.run_loop(60, lambda url, sec: url.endswith("a") and 30 < sec < 40)
            return loop.recorded("switch"), loop.opened, loop.written

        without = run()
        db = self.db()
        with db.conn:
            db.conn.execute("INSERT INTO trailers (name, station_name, start, ts, hashes) VALUES ('x','x',0,0,?)",
                            (trailer.zlib.compress(b"[]"),))
        with mock.patch.object(trailer.Index, "__bool__", lambda self: True), \
                mock.patch.object(trailer.Index, "best", lambda self, pcm: (1, 999)):
            with_hits = run()
        self.assertEqual(with_hits, without)
        self.assertTrue(self.db().build()["hits"])


if __name__ == "__main__":
    unittest.main()
