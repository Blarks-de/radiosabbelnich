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
        self.original_send = usage.send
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
        self.send.assert_called_once_with({"gap": 0, "version": "1.49.0", "long": False, "mode": "daily", "geo": False})
        other = usage.Reporter(self.file, "1.50.0")
        other.tick()
        other.preference("off")
        self.utc_day.return_value = 101
        other.tick()
        self.assertEqual(self.send.call_count, 1)
        other.preference("on")
        other.tick()
        self.send.assert_called_with({"gap": 1, "version": "1.50.0", "long": False, "mode": "daily", "geo": False})
        self.utc_day.return_value = 190
        other.tick()
        self.send.assert_called_with({"gap": 30, "version": "1.50.0", "long": True, "mode": "daily", "geo": False})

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

    def test_ein_ping_auch_nach_neustart_und_erneutem_speichern(self):
        self.radio.preference("claim")
        self.radio.preference("once", geo=True)
        self.radio.tick()
        other = usage.Reporter(self.file, "1.50.0")
        self.utc_day.return_value = 200
        other.tick()
        self.assertFalse(other.preference("claim")["show"])
        with self.assertRaises(ValueError):
            other.preference("yes")
        other.preference("off")
        other.preference("single")
        other.tick()
        self.send.assert_called_once_with({"gap": 0, "version": "1.49.0", "long": False,
                                           "mode": "once", "geo": True})
        self.assertTrue(other.preference()["attempted"])
        other.preference("on")
        other.tick()
        self.assertEqual(self.send.call_args.args[0]["gap"], 30)
        self.assertFalse(self.send.call_args.args[0]["geo"])

    def test_ein_ping_kein_retry_bei_fehler(self):
        self.radio.preference("single")
        self.send.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            self.radio.tick()
        self.utc_day.return_value = 101
        self.radio.tick()
        self.send.assert_called_once()
        self.assertFalse(self.send.call_args.args[0]["geo"])

    def test_frueheres_ja_ohne_ort_und_wechsel_auf_einmal(self):
        self.file.parent.mkdir()
        self.file.write_text('{"enabled":true,"attempt":99,"last":99,"first":99}')
        self.radio.tick()
        self.assertFalse(self.radio.preference()["geo"])
        self.assertFalse(self.send.call_args.args[0]["geo"])
        self.radio.preference("single")
        self.utc_day.return_value = 101
        self.radio.tick()
        self.send.assert_called_once()

    def test_ort_nur_bei_ausdruecklicher_zustimmung(self):
        self.radio.preference("claim")
        with self.assertRaises(ValueError):
            self.radio.preference("yes", geo="true")
        self.assertFalse(self.radio.preference("no", geo=True)["geo"])
        self.radio.tick()
        self.send.assert_not_called()
        self.radio.preference("on", geo=True)
        self.radio.tick()
        self.assertTrue(self.send.call_args.args[0]["geo"])
        self.assertFalse(self.radio.preference("off")["geo"])

    @patch.object(usage, "HTTPSConnection")
    def test_projektdomain_ohne_umleitung(self, connect):
        conn = connect.return_value
        conn.getresponse.return_value.status = 204
        self.assertTrue(self.original_send({}))
        connect.assert_called_once_with("radiosabbelnich.de", timeout=6)
        self.assertEqual(conn.request.call_args.args[:2], ("POST", "/radio/aktiv"))
        conn.close.assert_called_once()

    def test_defekte_datei_bleibt_stumm(self):
        self.file.parent.mkdir()
        self.file.write_text('{"enabled": "true"}')
        with self.assertRaises(ValueError):
            self.radio.tick()
        self.send.assert_not_called()
