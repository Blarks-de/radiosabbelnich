"""Entscheidung, Tagesgrenze und Datenschutz ohne echte Netzverbindung."""
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import usage_report as usage


class Tagesmeldung(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "usage" / "state.json"
        self.radio = usage.Reporter(self.file, "1.49.0")
        for key, result in (("send", True), ("utc_day", 100)):
            p = patch.object(usage, key, return_value=result)
            setattr(self, key, p.start())
            self.addCleanup(p.stop)

    def test_schweigen_ohne_zustimmung(self):
        self.radio.tick()
        self.assertFalse(self.file.exists())
        with ThreadPoolExecutor(4) as pool:
            result = list(pool.map(self.radio.preference, ["claim"] * 8))
        self.assertEqual(sum(r["show"] for r in result), 1)
        other = usage.Reporter(self.file, "1.50.0")
        self.assertFalse(other.preference("claim")["show"])
        other.tick()
        other.preference("no")
        other.tick()
        with self.assertRaises(ValueError):
            other.preference("yes")
        self.send.assert_not_called()

    def test_neustart_und_widerruf(self):
        self.radio.preference("claim")
        self.radio.preference("yes")
        self.radio.tick()
        self.send.assert_called_once_with({"gap": 0, "version": "1.49.0", "long": False})
        other = usage.Reporter(self.file, "1.50.0")
        other.tick()
        other.preference("off")
        self.utc_day.return_value = 101
        other.tick()
        self.assertEqual(self.send.call_count, 1)
        other.preference("on")
        other.tick()
        self.send.assert_called_with({"gap": 1, "version": "1.50.0", "long": False})
        self.utc_day.return_value = 190
        other.tick()
        self.send.assert_called_with({"gap": 30, "version": "1.50.0", "long": True})

    def test_ausfall_kein_zweiter_versuch(self):
        self.radio.preference("on")
        self.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.radio.tick()
        self.radio.tick()
        self.assertEqual(self.send.call_count, 1)
        self.utc_day.return_value = 101
        self.send.side_effect = None
        self.radio.tick()
        self.assertEqual(self.send.call_args.args[0]["gap"], 0)

    def test_defekte_datei_bleibt_stumm(self):
        self.file.parent.mkdir()
        self.file.write_text('{"enabled": "true"}')
        with self.assertRaises(ValueError):
            self.radio.tick()
        self.send.assert_not_called()
