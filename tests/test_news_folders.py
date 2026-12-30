import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))

try:
    import folder_scan
    import news_folders as nf
except ImportError:  # auf dem Host fehlt mutagen
    nf = None
import settings_store  # noqa: E402


class MigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "settings.json")
        patch = mock.patch.object(settings_store, "SETTINGS_FILE", self.file)
        patch.start()
        self.addCleanup(patch.stop)

    def load(self, **news_break):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"news_break": news_break}, f)
        return settings_store.load()["news_break"]

    def test_old_folder_becomes_the_first_entry_and_the_rest_stays(self):
        nb = self.load(enabled=True, mp3_folder="/app/news_mp3/Favoriten", window_minutes=6.0)
        self.assertEqual(nb["mp3_folders"], ["/app/news_mp3/Favoriten"])
        self.assertEqual((nb["enabled"], nb["window_minutes"]), (True, 6.0))
        self.assertNotIn("mp3_folder", nb)
        # Eine andere Einstellung speichern schreibt die neue Form, der alte Wert kommt nicht zurück.
        settings_store.update(news_break_window_minutes=3)
        settings_store.update(news_break_mp3_folders=["/a", "/a/", " /b "])
        with open(self.file, encoding="utf-8") as f:
            saved = json.load(f)["news_break"]
        self.assertEqual(saved["mp3_folders"], ["/a", "/b"])
        self.assertNotIn("mp3_folder", saved)

    def test_empty_missing_and_broken_values(self):
        default = settings_store.DEFAULTS["news_break"]["mp3_folders"]
        self.assertEqual(self.load(mp3_folder="")["mp3_folders"], [])
        self.assertEqual(self.load(mp3_folder=None)["mp3_folders"], [])
        self.assertEqual(self.load(enabled=True)["mp3_folders"], default)
        self.assertEqual(self.load(mp3_folders="/x")["mp3_folders"], default)
        self.assertEqual(self.load(mp3_folders=["/x", 5])["mp3_folders"], ["/x"])
        self.assertEqual(self.load(mp3_folders=[], mp3_folder="/x")["mp3_folders"], [])

    def test_list_can_be_emptied_and_defaults_stay_untouched(self):
        self.load(mp3_folder="/x")
        settings_store.update(news_break_mp3_folders=[])
        self.assertEqual(settings_store.load()["news_break"]["mp3_folders"], [])
        for bad in ("/x", [1], {"a": 1}):
            with self.assertRaises(ValueError):
                settings_store.update(news_break_mp3_folders=bad)
        os.remove(self.file)
        settings_store.load()["news_break"]["mp3_folders"].append("/kaputt")
        self.assertNotIn("/kaputt", settings_store.DEFAULTS["news_break"]["mp3_folders"])


@unittest.skipUnless(nf, "braucht mutagen")
class FolderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.root = os.path.join(self.base, "mp3")
        self.state = os.path.join(self.base, "state", "x.db")
        os.mkdir(self.root)
        for patch in (mock.patch.object(nf.news_break, "active_slot", return_value="slot"),
                      mock.patch.object(nf.audio_tags, "read_display_tags", return_value={"title": "T"}),
                      mock.patch.object(nf.audio_tags, "read_duration_seconds", return_value=60.0)):
            patch.start()
            self.addCleanup(patch.stop)

    def add(self, *names):
        for name in names:
            path = os.path.join(self.root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"mp3")

    def folder(self, *names):
        return [os.path.join(self.root, n) if n else self.root for n in names]

    def cfg(self, *names, enabled=True):
        return {"enabled": enabled, "window_minutes": 2, "mp3_folders": self.folder(*names)}

    def open(self, *names, **kwargs):
        """Ohne Threads, die Schritte laufen im Test von Hand."""
        folders = nf.NewsFolders(self.cfg(*names, **kwargs), self.root, self.state)
        self.addCleanup(lambda: folders._db and folders._db.close())
        self.scan(folders)
        return folders

    def scan(self, folders):
        while not folders._scan_step():
            pass

    def take(self, folders):
        folders._prepare_step()
        track = folders.take()
        folders._prepare_step()  # speichert "gespielt" und legt den nächsten bereit
        return track and track.name

    def states(self, folders):
        return [(os.path.relpath(f["path"], self.root), f["state"], f["count"]) for f in folders.status()["folders"]]

    def test_subfolders_and_overlap_count_each_file_once(self):
        self.add("a/1.mp3", "a/b/2.MP3", "a/b/c/3.mp3", "a/b/bild.jpg", "x/1.mp3")
        os.symlink(self.folder("a/1.mp3")[0], self.folder("x")[0] + "/link.mp3")
        folders = self.open("a", "a/b", "x")
        self.assertEqual(self.states(folders), [("a", "ok", 3), ("a/b", "ok", 2), ("x", "ok", 2)])
        self.assertEqual(folders.status()["total"], 4)
        self.assertEqual(len({self.take(folders) for _ in range(4)}), 4)

    def test_depth_limit(self):
        self.add("1/2/3/4/5/ja.mp3", "1/2/3/4/5/6/nein.mp3")
        self.assertEqual(self.open("").status()["total"], 1)

    def test_no_repeat_before_every_title_played(self):
        self.add(*(f"{d}/{i}.mp3" for d in "ab" for i in range(10)))
        folders = self.open("a", "b")
        played = [self.take(folders) for _ in range(60)]
        for start in (0, 20, 40):
            self.assertEqual(len(set(played[start:start + 20])), 20)
        for cut in (20, 40):  # auch über die Rundengrenze nicht gleich wieder
            self.assertFalse(set(played[cut - 3:cut]) & set(played[cut:cut + 1]))
        self.assertNotEqual(played[:20], played[20:40])

    def test_every_title_is_equally_likely_regardless_of_folder_size(self):
        self.add("klein/0.mp3", *(f"gross/{i}.mp3" for i in range(9)))
        folders = self.open("klein", "gross")
        hits = sum("klein" in folders._pick() for _ in range(3000))
        self.assertTrue(200 < hits < 400, hits)

    def test_round_survives_a_restart(self):
        self.add(*(f"a/{i}.mp3" for i in range(12)))
        folders = self.open("a")
        first = [self.take(folders) for _ in range(7)]
        folders._db.close()
        folders = self.open("a")
        self.assertEqual(len(set(first + [self.take(folders) for _ in range(5)])), 12)
        folders._db.close()
        folders = self.open("a")  # Neustart genau an der Rundengrenze
        self.assertEqual(len({self.take(folders) for _ in range(12)}), 12)

    def test_new_files_join_the_running_round(self):
        self.add("a/1.mp3", "a/2.mp3")
        folders = self.open("a")
        first = self.take(folders)
        self.add("a/3.mp3", "a/4.mp3")
        folders._due_now.update(self.folder("a"))
        self.scan(folders)
        self.assertEqual({first} | {self.take(folders) for _ in range(3)}, {f"a/{i}.mp3" for i in range(1, 5)})

    def test_one_or_two_titles_still_work(self):
        self.add("a/1.mp3")
        folders = self.open("a")
        self.assertEqual([self.take(folders) for _ in range(3)], ["a/1.mp3"] * 3)
        self.add("a/2.mp3")
        folders._due_now.update(self.folder("a"))
        self.scan(folders)
        played = [self.take(folders) for _ in range(6)]
        self.assertTrue(all(x != y for x, y in zip(played[1:], played[2:])), played)

    def test_missing_and_empty_folders_are_skipped_and_reported_once(self):
        self.add("a/1.mp3", "leer/text.txt")
        with self.assertLogs(folder_scan.log, "INFO") as logs:
            folders = self.open("weg", "leer", "a")
            folders._due_now.update(self.folder("weg", "leer"))
            self.scan(folders)
        self.assertEqual(self.states(folders), [("weg", "missing", 0), ("leer", "empty", 0), ("a", "ok", 1)])
        self.assertFalse(folders.status()["unusable"])
        self.assertEqual(self.take(folders), "a/1.mp3")
        warnings = [r.getMessage() for r in logs.records if r.levelname == "WARNING"]
        self.assertEqual(len(warnings), 2, warnings)

    def test_folder_that_comes_back_continues_its_round(self):
        self.add(*(f"a/{i}.mp3" for i in range(4)), "b/x.mp3")
        folders = self.open("a", "b")
        seen = [self.take(folders) for _ in range(3)]
        os.rename(self.folder("a")[0], self.base + "/geparkt")
        folders._due_now.update(self.folder("a"))
        self.scan(folders)
        self.assertEqual(self.states(folders)[0], ("a", "missing", 0))
        self.assertEqual({self.take(folders) for _ in range(3)}, {"b/x.mp3"})
        os.rename(self.base + "/geparkt", self.folder("a")[0])
        folders._due_now.update(self.folder("a"))
        self.scan(folders)
        folders._track = None
        rest = {f"a/{i}.mp3" for i in range(4)} - set(seen)
        # x.mp3 hat inzwischen eine eigene Runde begonnen und ist ebenfalls offen.
        self.assertEqual({self.take(folders) for _ in range(len(rest) + 1)}, rest | {"b/x.mp3"})

    def test_nothing_usable(self):
        for names in ((), ("weg",)):
            folders = self.open(*names)
            self.assertTrue(folders.status()["unusable"])
            self.assertIsNone(self.take(folders))

    def test_only_folders_below_the_root(self):
        os.mkdir(self.base + "/draussen")
        with open(self.base + "/draussen/geheim.mp3", "wb") as f:
            f.write(b"x")
        self.add("a/1.mp3")
        os.symlink(self.base + "/draussen", self.folder("link")[0])
        os.symlink(self.base + "/draussen/geheim.mp3", self.folder("a")[0] + "/geheim.mp3")
        folders = self.open("../draussen", "link", "a")
        self.assertEqual([s[1:] for s in self.states(folders)], [("forbidden", 0), ("forbidden", 0), ("ok", 1)])
        for path, allowed in ((self.root, True), (self.root + "/neu", True), (self.root + "2", False),
                              (self.root + "/../draussen", False), ("/etc", False)):
            self.assertEqual(folder_scan.is_allowed(path, self.root), allowed, path)

    def test_removing_a_folder_touches_no_files(self):
        self.add("a/1.mp3", "b/2.mp3")
        folders = self.open("a", "b")
        folders._prepare_step()
        folders.configure(self.cfg("a"))
        self.scan(folders)
        self.assertEqual({self.take(folders) for _ in range(3)}, {"a/1.mp3"})
        self.assertTrue(os.path.exists(self.folder("b/2.mp3")[0]))

    def test_vanished_file_is_replaced_by_another(self):
        self.add("a/1.mp3", "a/2.mp3")
        folders = self.open("a")
        folders._prepare_step()
        gone = folders._track.path
        os.remove(gone)
        folders._checked_at -= nf.CHECK_SECONDS + 1
        folders._prepare_step()
        while folders._track is None:
            folders._prepare_step()
        self.assertNotEqual(folders.take().path, gone)

    def test_disabled_reads_nothing_again_and_state_file_is_optional(self):
        self.add("a/1.mp3")
        self.open("a")._db.close()
        folders = self.open("a", enabled=False)
        self.assertEqual((folders.status()["total"], folders._scanned_at), (1, {}))
        with open(self.base + "/datei", "w"):
            pass
        self.state = self.base + "/datei/x.db"  # nicht anlegbar
        self.assertEqual(self.take(self.open("a")), "a/1.mp3")

    def test_hanging_drive_blocks_neither_take_nor_status_nor_configure(self):
        self.add("a/1.mp3")
        hang = threading.Event()
        self.addCleanup(hang.set)
        real = os.scandir

        def scandir(path):
            hang.wait(20)
            return real(path)

        with mock.patch.object(folder_scan.os, "scandir", scandir):
            begin = time.monotonic()
            folders = nf.NewsFolders(self.cfg("a"), self.root, self.state).start()
            time.sleep(0.3)
            self.assertIsNone(folders.take())
            self.assertEqual(folders.status()["folders"][0]["state"], "pending")
            folders.configure(self.cfg("a", "b"))
            self.assertLess(time.monotonic() - begin, 1)
            hang.set()
            while folders.status()["total"] != 1 or folders._track is None:
                self.assertLess(time.monotonic() - begin, 10)
                time.sleep(0.02)
            self.assertEqual(folders.take().name, "a/1.mp3")
            folders.close()

    def test_stale_check_counts_as_not_available(self):
        self.add("a/1.mp3")
        folders = self.open("a")
        folders._prepare_step()
        folders._checked_at -= nf.STALE_SECONDS + 1
        self.assertIsNone(folders.take())


if __name__ == "__main__":
    unittest.main()
