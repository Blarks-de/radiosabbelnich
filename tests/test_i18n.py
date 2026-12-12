import glob
import os
import re
import sys
import unittest
from collections import Counter
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "python"))

import i18n  # noqa: E402

PLACEHOLDER_RE = re.compile(r"\{\w+\}|%[sd]")
TAG_RE = re.compile(r"<[^>]+>")
# Repo: web/flags/, Container: flags/.
FLAG_DIR = next((d for d in (os.path.join(ROOT, "web", "flags"), os.path.join(ROOT, "flags"))
                 if os.path.isdir(d)), "")
LANGUAGE_FILES = sorted(glob.glob(os.path.join(ROOT, "language", "*.lng")))


class SprachdateienTest(unittest.TestCase):
    def test_sprachdateien_vorhanden(self):
        # i18n schreibt die Codes klein ("zh-Hans" in der Datei -> "zh-hans").
        codes = {i18n._parse_lng_file(p)[0].get("code", "").lower() for p in LANGUAGE_FILES}
        self.assertEqual(codes, {"de", "da", "fr", "es", "it", "pt", "pl", "tr",
                                 "nl", "nds", "cs", "uk", "gsw", "nb", "sv", "fi",
                                 "ar", "zh-hans", "zh-hant"})

    def test_keys_platzhalter_und_tags_wie_basis(self):
        base = i18n._BASE_STRINGS
        for path in LANGUAGE_FILES:
            _, strings = i18n._parse_lng_file(path)
            name = os.path.basename(path)
            with self.subTest(name):
                self.assertEqual(sorted(set(base) - set(strings)), [], "Keys fehlen")
                self.assertEqual(sorted(set(strings) - set(base)), [], "unbekannte Keys")
            for key in set(base) & set(strings):
                with self.subTest(name, key=key):
                    for regex in (PLACEHOLDER_RE, TAG_RE):
                        self.assertEqual(Counter(regex.findall(strings[key])),
                                         Counter(regex.findall(base[key])))
                    # Führende Leerzeichen tragen Bedeutung (angehängte Texte).
                    self.assertEqual(strings[key][:1] == " ", base[key][:1] == " ")

    def test_keine_doppelten_keys(self):
        for path in LANGUAGE_FILES:
            with open(path, encoding="utf-8") as f:
                keys = [line.partition("=")[0] for line in f
                        if "=" in line and not line.startswith("#")]
            with self.subTest(os.path.basename(path)):
                self.assertEqual([k for k, n in Counter(keys).items() if n > 1], [])

    def test_jede_sprache_hat_eine_flagge(self):
        # Auf dem Host liegt language/ nicht neben i18n.py (nur im Container).
        with mock.patch.object(i18n, "LANGUAGE_DIR", os.path.join(ROOT, "language")):
            _, names, flags, dirs = i18n._discover_languages()
        self.assertEqual(dirs, {"ar": "rtl"})
        self.assertEqual(len(names), len(LANGUAGE_FILES) + 1)
        for code in sorted(names):
            with self.subTest(code):
                flag = flags.get(code, "")
                self.assertTrue(flag, "'#!flag=' fehlt")
                self.assertTrue(os.path.isfile(os.path.join(FLAG_DIR, flag + ".svg")))


if __name__ == "__main__":
    unittest.main()
