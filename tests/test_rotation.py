import collections
import json
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python"))

import rotation  # noqa: E402
import stations_store  # noqa: E402


def stations(*weights):
    return [{"id": f"s{i:02d}", "name": f"S{i:02d}", "weight": w} for i, w in enumerate(weights)]


def old_order(ids, current):
    """So hat do_switch() bis v1.19 durchprobiert: reihum ab dem Nachfolger."""
    pos = ids.index(current) if current in ids else -1
    return [ids[(pos + 1 + i) % len(ids)] for i in range(len(ids))]


def old_prebuffer(ids, current, count, dead=()):
    alive = [i for i in ids if i not in dead or i == current]
    if current not in alive or len(alive) <= 1 or count <= 0:
        return []
    pos = alive.index(current)
    return [alive[(pos + 1 + i) % len(alive)] for i in range(min(count, len(alive) - 1))]


def play(rota, start, steps):
    """Immer der erste Kandidat läuft (überall Musik)."""
    current, played = start, []
    for _ in range(steps):
        current = rota.candidates(current)[0]
        rota.sync(current)
        played.append(current)
    return played


class UnweightedTests(unittest.TestCase):
    """Alle Gewichte 0: genau das Verhalten wie vor der Gewichtung."""

    def test_cycle_is_the_alphabetical_list(self):
        for n in range(1, 40):
            self.assertEqual(rotation.build_cycle(stations(*[0] * n)), [f"s{i:02d}" for i in range(n)])

    def test_same_order_and_prebuffer_as_before(self):
        rng = random.Random(1)
        for n in (1, 2, 3, 7, 21):
            rota = rotation.Rotation()
            rota.update(stations(*[0] * n), "s00")
            ids = [f"s{i:02d}" for i in range(n)]
            for _ in range(200):
                current = rng.choice(ids + ["weg"])  # auch Sprünge und Unbekannte
                dead = set(rng.sample(ids, rng.randrange(n)))
                count = rng.randrange(0, 8)
                rota.sync(current)
                self.assertEqual(rota.candidates(current), old_order(ids, current))
                self.assertEqual(rota.upcoming(current, count, dead),
                                 old_prebuffer(ids, current, count, dead))


class WeightedTests(unittest.TestCase):
    def test_weight_nine_means_ten_times_as_often(self):
        rota = rotation.Rotation()
        rota.update(stations(*[0] * 5, 9, *[0] * 15), "s00")
        counts = collections.Counter(play(rota, "s00", 30 * 100))
        self.assertEqual(counts["s05"], 1000)
        self.assertEqual({v for k, v in counts.items() if k != "s05"}, {100})

    def test_random_weights_keep_ratio_and_never_repeat(self):
        rng = random.Random(2)
        for _ in range(500):
            test = stations(*[rng.randrange(10) for _ in range(rng.randrange(2, 25))])
            cycle = rotation.build_cycle(test)
            tickets = [s["weight"] + 1 for s in test]
            expected = {s["id"]: min(k, sum(tickets) - k) for s, k in zip(test, tickets)}
            self.assertEqual(collections.Counter(cycle), expected)
            self.assertFalse([i for i in range(len(cycle)) if cycle[i] == cycle[i - 1]], cycle)

    def test_no_repeat_beats_weight(self):
        self.assertEqual(sorted(rotation.build_cycle(stations(9, 0))), ["s00", "s01"])
        cycle = rotation.build_cycle(stations(9, 0, 0))
        self.assertEqual(collections.Counter(cycle), {"s00": 2, "s01": 1, "s02": 1})

    def test_heavy_station_is_spread_out(self):
        cycle = rotation.build_cycle(stations(9, *[0] * 20))
        positions = [i for i, sid in enumerate(cycle) if sid == "s00"]
        gaps = [(b - a) % len(cycle) for a, b in zip(positions, positions[1:] + positions[:1])]
        self.assertTrue(all(2 <= g <= 4 for g in gaps), gaps)

    def test_prebuffered_stations_are_played_in_that_order(self):
        rota = rotation.Rotation()
        rota.update(stations(3, 0, 7, 0, 0, 1, 0, 0), "s00")
        current = "s00"
        for _ in range(100):
            planned = rota.upcoming(current, 3)
            self.assertEqual(len(set(planned)), 3)
            self.assertNotIn(current, planned)
            current = rota.candidates(current)[0]
            rota.sync(current)
            self.assertEqual(current, planned[0])

    def test_every_station_is_tried_once_current_last(self):
        rota = rotation.Rotation()
        rota.update(stations(9, 0, 4, 0), "s02")
        candidates = rota.candidates("s02")
        self.assertEqual(sorted(candidates), ["s00", "s01", "s02", "s03"])
        self.assertEqual(candidates[-1], "s02")

    def test_reading_does_not_move_the_position(self):
        rota = rotation.Rotation()
        rota.update(stations(9, 0, 0, 0), "s00")
        before = rota.candidates("s00")
        rota.candidates("s02")
        self.assertEqual(rota.candidates("s00"), before)

    def test_rebuild_only_on_change(self):
        rota = rotation.Rotation()
        self.assertTrue(rota.update(stations(0, 0), "s00"))
        self.assertFalse(rota.update(stations(0, 0), "s00"))
        self.assertTrue(rota.update(stations(1, 0), "s00"))


class HistoryTests(unittest.TestCase):
    def test_back_walks_through_what_was_heard(self):
        history = rotation.History()
        for sid in "abcd":
            history.note(sid)
        active = set("abcd")
        for current, expected in (("d", "c"), ("c", "b"), ("b", "a")):
            self.assertEqual(history.back(current, active), expected)
            history.note(expected)
        self.assertIsNone(history.previous("a", active))

    def test_forward_after_back_and_inactive_stations(self):
        history = rotation.History()
        for sid in "abc":
            history.note(sid)
        self.assertEqual(history.previous("c", {"a", "c"}), "a")
        history.back("c", set("abc"))
        history.note("x")  # etwas anderes kam dazwischen
        self.assertEqual(history.previous("x", set("abcx")), "c")

    def test_repeated_notes_and_limit(self):
        history = rotation.History()
        self.assertTrue(history.note("a"))
        self.assertFalse(history.note("a"))
        for i in range(200):
            history.note(i)
        self.assertEqual(len(history._entries), rotation.HISTORY_LENGTH)


class StoreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "stations.json")
        patcher = mock.patch.object(stations_store, "STATIONS_FILE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, *entries):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump([dict(id=f"s{i}", name=f"S{i}", url="http://x", category="Lokal",
                            enabled=True, language="", **e) for i, e in enumerate(entries)], f)

    def test_missing_or_broken_weight_becomes_zero(self):
        self.write({}, {"weight": 12}, {"weight": "viel"}, {"weight": True}, {"weight": 3})
        self.assertEqual([s["weight"] for s in stations_store.load_all()], [0, 0, 0, 0, 3])
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual([s["url"] for s in json.load(f)], ["http://x"] * 5)

    def test_set_and_validate(self):
        self.write({})
        self.assertEqual(stations_store.set_weight("s0", "7")["weight"], 7)
        for bad in (10, -1, 1.5, None, True, "x"):
            with self.assertRaises(ValueError):
                stations_store.set_weight("s0", bad)

    def test_update_without_weight_keeps_it(self):
        self.write({"weight": 5})
        station = stations_store.update("s0", "Neu", "http://y", "Lokal", True, "")
        self.assertEqual(station["weight"], 5)


if __name__ == "__main__":
    unittest.main()
