"""Tests für python/listener_watch.py: python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import listener_watch as lw  # noqa: E402

PHONE = "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Mobile Safari/537.36"
MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/159.0.0.0 Safari/537.36"
CAST = "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 Chrome/92.0 Safari/537.36 CrKey/1.56 DeviceType/SmartSpeaker"


class GroupTests(unittest.TestCase):
    def test_devices(self):
        for agent, device in ((PHONE, "mobile"), (MAC, "computer"), (CAST, "speaker"), ("", "other"),
                              ("AppleCoreMedia/1.0 (iPhone; U; CPU OS 18_0)", "mobile"),
                              ("VLC/3.0.24 LibVLC/3.0.24", "other"), ("Network_Module/1.0 (RX-V6A)", "speaker")):
            self.assertEqual(lw.device_of(agent), device, agent)

    def test_networks(self):
        for ip, network in (("100.64.0.9", "vpn"), ("192.168.1.4", "lan"), ("::1", "lan"),
                            ("8.8.8.8", "other"), ("?", "other")):
            self.assertEqual(lw.network_of(ip), network, ip)


class IcecastLogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.left = []
        self.access(PHONE, 999)  # stand schon vor dem Start da
        self.log = lw.IcecastLog(tmp.name, "/x.mp3", lambda *a: self.left.append(a))

    def write(self, name, line):
        with open(os.path.join(self.folder, name), "a", encoding="utf-8") as f:
            f.write(line)

    def access(self, agent, seconds, ip="100.64.0.9", path="/x.mp3", end="\n"):
        self.write("access.log", f'{ip} - - [24/Dec/2026:11:07:58 +0000] "GET {path} HTTP/1.1" 200 '
                                 f'{seconds * 24000} "http://radio/" "{agent}" {seconds}{end}')

    def test_slow_listener_is_matched_with_the_error_log(self):
        self.access(PHONE, 546)
        self.log.poll(0.0)
        self.assertEqual(self.left, [])  # wartet noch auf das Fehlerprotokoll
        self.write("error.log", "[2026-12-24  11:07:58] INFO source/send_to_listener Client 1 (100.64.0.9)"
                                " has fallen too far behind, removing\n")
        self.log.poll(2.0)
        self.assertEqual(self.left, [(1798110478.0, 546, "mobile", "vpn", 192, True)])

    def test_normal_end_is_reported_after_the_wait(self):
        self.access(MAC, 100)
        self.log.poll(0.0)
        self.log.poll(7.0)
        self.assertEqual([(x[2], x[5]) for x in self.left], [("computer", False)])

    def test_other_requests_and_probes_are_ignored(self):
        self.access(PHONE, 100, path="/admin/listclients?mount=/x.mp3")
        self.access(CAST, 1)
        self.write("access.log", "Unsinn\n")
        self.log.poll(0.0)
        self.log.poll(7.0)
        self.assertEqual(self.left, [])

    def test_rotation_and_half_lines_lose_nothing(self):
        path = os.path.join(self.folder, "access.log")
        self.access(PHONE, 10)
        os.rename(path, path + ".old")
        self.access(PHONE, 20)
        self.access(PHONE, 30, end="")
        self.log.poll(0.0)
        self.write("access.log", "\n")
        self.log.poll(1.0)
        self.log.poll(20.0)
        self.assertEqual([x[1] for x in self.left], [10, 20, 30])


class PlaybackReportTests(unittest.TestCase):
    def setUp(self):
        self.seen = []
        self.reports = lw.PlaybackReports(lambda *a: self.seen.append(a))

    def report(self, **changes):
        return {"id": "1", "ago_seconds": 10, "seconds": 4, "outcome": "recovered", "connection": "cellular",
                "connection_after": "wifi", "rtt_ms": 300, "online": True, **changes}

    def add(self, *reports, now=1000.0):
        return self.reports.add({"reports": list(reports)}, "100.64.0.9", PHONE, now)

    def test_repeated_report_counts_once_and_keeps_its_time(self):
        self.assertTrue(self.add(self.report()))
        self.assertTrue(self.add(self.report(ago_seconds=30), now=1020.0))
        self.assertEqual(len(self.seen), 1)
        begin, seconds, data = self.seen[0]
        self.assertEqual((begin, seconds, data["device"], data["connection"], data["connection_after"]),
                         (990.0, 4, "mobile", "cellular", "wifi"))

    def test_only_known_values_get_in(self):
        self.add(self.report(connection="<script>", geheim="x"))
        self.assertEqual(self.seen[0][2]["connection"], "unknown")
        self.assertNotIn("geheim", self.seen[0][2])
        for bad in ({"outcome": "x"}, {"outcome": []}, {"seconds": "4"}, {"seconds": None},
                    {"rtt_ms": float("nan")}, {"seconds": True}):
            with self.assertRaises((ValueError, TypeError), msg=bad):
                self.add(self.report(id="2", **bad))
        for body in (None, [], {}, {"reports": [1]}, {"reports": [self.report()] * 21}):
            with self.assertRaises(ValueError):
                self.reports.add(body, "", "", 0.0)

    def test_flood_is_slowed_down(self):
        for i in range(60):
            self.assertTrue(self.add(self.report(id=str(i))))
        self.assertFalse(self.add(self.report(id="x")))
        self.assertTrue(self.add(self.report(id="x"), now=1061.0))


if __name__ == "__main__":
    unittest.main()
