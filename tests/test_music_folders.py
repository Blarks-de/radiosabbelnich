import json
import os
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import music_folders  # noqa: E402
import settings_store  # noqa: E402

try:
    import music_scan
except ImportError:  # auf dem Host fehlt mutagen
    music_scan = None
try:
    import test_stats
except ImportError:
    test_stats = None


class Folders(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.root = os.path.join(self.base, "musik")
        os.mkdir(self.root)

    def add(self, *names):
        for name in names:
            path = os.path.join(self.root, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"x")

    def paths(self, *names):
        return [os.path.join(self.root, n) if n else self.root for n in names]


class MusicFoldersTests(Folders):
    def open(self, *names):
        folders = music_folders.MusicFolders(self.paths(*names), self.root, os.path.join(self.base, "state/x.db"))
        self.addCleanup(lambda: folders._db and folders._db.close())
        self.assertEqual(folders.tracks(), ([], True))  # noch nichts gelesen
        self.scan(folders)
        return folders

    def scan(self, folders):
        while not folders._scan_step():
            pass

    def test_list_order_then_alphabet_and_each_file_once(self):
        self.add("a/Zebra.mp3", "a/apfel.flac", "a/tief/Mitte.ogg", "b/1.wav", "a/bild.jpg")
        self.assertEqual(self.open("b", "a").tracks(),
                         (["b/1.wav", "a/apfel.flac", "a/tief/Mitte.ogg", "a/Zebra.mp3"], False))
        # "" enthält alles, danach bringt "a" nichts Neues mehr.
        folders = self.open("a", "")
        self.assertEqual(folders.tracks()[0], ["a/apfel.flac", "a/tief/Mitte.ogg", "a/Zebra.mp3", "b/1.wav"])
        self.assertEqual(folders.status()["total"], 4)

    def test_missing_and_forbidden_folders_are_skipped(self):
        self.add("a/1.mp3")
        folders = self.open("weg", "a", "../fremd")
        self.assertEqual(folders.tracks(), (["a/1.mp3"], False))
        self.assertEqual([f["state"] for f in folders.status()["folders"]], ["missing", "ok", "forbidden"])
        self.assertFalse(folders.status()["unusable"])

    def test_new_files_only_after_refresh_and_changes_to_the_list(self):
        self.add("a/1.mp3")
        folders = self.open("a")
        self.add("a/2.mp3", "b/3.mp3")
        folders.refresh()
        self.scan(folders)
        self.assertEqual(folders.tracks()[0], ["a/1.mp3"])  # eben erst gelesen
        folders._scanned_at.clear()
        folders.refresh()
        self.scan(folders)
        self.assertEqual(folders.tracks()[0], ["a/1.mp3", "a/2.mp3"])
        folders.set_folders(self.paths("b"))
        self.assertTrue(folders.tracks()[1])
        self.scan(folders)
        self.assertEqual(folders.tracks(), (["b/3.mp3"], False))

    def test_state_survives_a_restart(self):
        self.add("a/1.mp3")
        self.open("a")._db.close()
        os.rename(self.root, self.root + "-weg")
        folders = self.open("a")
        self.assertEqual(folders.tracks(), (["a/1.mp3"], False))


class SettingsTests(unittest.TestCase):
    def test_old_folder_becomes_the_first_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = os.path.join(tmp, "settings.json")
            with mock.patch.object(settings_store, "SETTINGS_FILE", file):
                for saved, expected in (({"path": "/app/music_library/Fav"}, ["/app/music_library/Fav"]),
                                        ({}, ["/app/music_library"]), ({"paths": []}, []),
                                        ({"paths": ["/x", "/x/"], "path": "/alt"}, ["/x"])):
                    with open(file, "w", encoding="utf-8") as f:
                        json.dump({"music_library": saved}, f)
                    self.assertEqual(settings_store.load()["music_library"], {"paths": expected})
                settings_store.update(music_library_paths=["/a", "/b"])
                self.assertEqual(settings_store.load()["music_library"]["paths"], ["/a", "/b"])
                self.assertEqual(settings_store.load()["news_break"]["mp3_folders"], ["/app/news_mp3"])
                with self.assertRaises(ValueError):
                    settings_store.update(music_library_paths="/a")
            self.assertEqual(settings_store.DEFAULTS["music_library"]["paths"], ["/app/music_library"])


@unittest.skipUnless(music_scan, "braucht mutagen")
class ScanTests(Folders):
    def setUp(self):
        super().setUp()
        self.db = os.path.join(self.base, "m.db")
        for patch in (mock.patch.object(music_scan, "open_tags", side_effect=lambda path, ext: mock.Mock(
                          get=lambda key: None, info=None)),
                      mock.patch.object(music_scan, "extract_year", return_value=None),
                      mock.patch.object(music_scan, "_extract_cover", return_value=None),
                      mock.patch.object(music_scan.music_bpm, "estimate_bpm", return_value=100.0)):
            patch.start()
            self.addCleanup(patch.stop)

    def scan(self, *names):
        return music_scan.scan_library(self.paths(*names), self.db, self.base, base=self.root)

    def rows(self):
        conn = sqlite3.connect(self.db)
        try:
            return sorted(r[0] for r in conn.execute("SELECT filepath FROM tracks"))
        finally:
            conn.close()

    def test_several_folders_relative_to_the_mount(self):
        self.add("a/1.mp3", "a/b/2.mp3", "c/3.mp3", "d/4.mp3")
        self.assertEqual(self.scan("a", "a/b", "c")["added"], 3)
        self.assertEqual(self.rows(), ["a/1.mp3", "a/b/2.mp3", "c/3.mp3"])
        os.rename(self.root + "/c", self.root + "/weg")
        self.assertEqual(self.scan("a", "c")["removed"], 0)  # Ordner fehlt gerade
        self.assertEqual(self.scan("a")["removed"], 1)       # aus der Liste genommen
        with self.assertRaises(ValueError):
            self.scan("c", "../fremd")

    def test_old_paths_are_converted_once(self):
        self.add("a/1.mp3")
        self.scan("a")
        conn = sqlite3.connect(self.db)
        with conn:
            conn.execute("UPDATE tracks SET filepath = '1.mp3'")
            conn.execute("PRAGMA user_version = 0")
        conn.close()
        for _ in range(2):
            music_scan.migrate_paths(self.db, self.paths("a"), self.root)
            self.assertEqual(self.rows(), ["a/1.mp3"])
        self.assertEqual(self.scan("a")["unchanged"], 1)
        open(self.base + "/leer.db", "w").close()
        music_scan.migrate_paths(self.base + "/leer.db", self.paths("a"), self.root)
        self.assertEqual(os.path.getsize(self.base + "/leer.db"), 0)


@unittest.skipUnless(test_stats and test_stats.radiosabbelnich, "nur im Container")
class InMainLoopTests(Folders):
    def play(self, ready, script=None, duration=60):
        """Startet im Player-Modus, ready(Aufrufnummer) liefert tracks()."""
        loop = test_stats.MainLoopTests()
        self.addCleanup(loop.doCleanups)
        calls = []

        class Player(music_folders.MusicFolders):
            def start(self):
                return self

            def tracks(self):
                calls.append(threading.current_thread().name)
                return ready(len(calls))

        with mock.patch.object(test_stats.radiosabbelnich.music_folders, "MusicFolders", Player), \
                mock.patch.object(test_stats.radiosabbelnich.audio_tags, "read_display_tags", return_value={}):
            loop.run_loop(duration, lambda url, sec: False, script=script,
                          settings_extra=', "current_mode": "music"')
        return [url for url in loop.opened if url.endswith(".mp3")], len(calls)

    def test_waits_for_the_folders_then_plays_in_order(self):
        opened, _ = self.play(lambda n: ([], True) if n < 5 else (["b/1.mp3", "a/2.mp3"], False), duration=100)
        self.assertEqual(opened[:2], ["/app/music_library/b/1.mp3", "/app/music_library/a/2.mp3"])

    def test_starts_with_what_is_there_if_one_folder_hangs(self):
        opened, tries = self.play(lambda n: (["a/1.mp3"], True), duration=50)
        self.assertEqual(opened[0], "/app/music_library/a/1.mp3")
        # 30 s lang im Abstand von 0,3 s nachgefragt
        self.assertAlmostEqual(tries, 101, delta=2)


if __name__ == "__main__":
    unittest.main()
