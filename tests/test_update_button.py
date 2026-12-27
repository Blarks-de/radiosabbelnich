"""Tests für den Update-Knopf (update_check.py, scripts/update_helper.sh):
python3 -m unittest discover -s tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(ROOT, "python"))
import update_check  # noqa: E402

try:
    import webui
except ImportError:  # auf dem Host fehlen dafür Pakete
    webui = None

NOW = 1_800_000_000.0


class StatusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def put(self, name, content="", age=0):
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        os.utime(path, (NOW - age, NOW - age))

    def last(self, state, age=0, reason=""):
        self.put("status.json", json.dumps({"state": state, "step": "build", "reason": reason,
                                            "to": "v2.0.0", "updated_at": NOW - age}))

    def get(self):
        d = update_check.helper_status(self.dir, NOW)
        return d["state"], d["can_install"]

    def test_only_with_helper(self):
        self.assertEqual(self.get(), ("idle", False))
        self.put("helper.json", "{}")
        self.assertEqual(self.get(), ("idle", True))

    def test_states(self):
        self.put("helper.json", "{}")
        for state, age, want in [("running", 5, ("running", False)), ("running", 3000, ("failed", True)),
                                 ("ok", 5, ("ok", True)), ("rolled_back", 5, ("rolled_back", False)),
                                 ("failed", 400, ("failed", True)), ("failed", 4000, ("idle", True))]:
            with self.subTest(state=state, age=age):
                self.last(state, age)
                self.assertEqual(self.get(), want)
        self.put("status.json", "kaputt")
        self.assertEqual(self.get(), ("idle", True))

    def test_request_expires_when_nobody_answers(self):
        self.put("helper.json", "{}")
        self.put("request", age=5)
        self.assertEqual(self.get(), ("requested", False))
        self.put("request", age=60)
        self.assertEqual(self.get(), ("idle", True))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "request")))

    def test_is_newer(self):
        self.assertTrue(update_check.is_newer("v1.10.0 build x", "v1.9.9 build y"))
        self.assertFalse(update_check.is_newer("v1.9.9", "v1.9.9"))
        self.assertFalse(update_check.is_newer("", "v1.9.9"))


@unittest.skipUnless(webui, "webui nicht importierbar")
class ApiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.settings = {"enabled": True, "last_checked_at": time.time(),
                         "last_known_remote_version": "v99.0.0 build x", "update_available": True}
        for target, name, value in [
                (update_check.helper_status, "__defaults__", (self.dir, None)),
                (update_check.request_install, "__defaults__", (self.dir,)),
                (webui, "_VERSION_STRING", "v1.0.0 build x"),
                (webui.stations_store, "load_all", lambda: []),
                (webui.stations_store, "load_active", lambda: []),
                (webui.settings_store, "load", lambda: {**webui.settings_store.DEFAULTS, "update_check": self.settings})]:
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        server = webui.ThreadingHTTPServer(("127.0.0.1", 0), webui.make_handler(
            webui.SwitcherState(), {}, os.path.join(self.dir, "f.db"),
            music_library_db_path=os.path.join(self.dir, "m.db"), music_library_covers_dir=self.dir))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/api/update"

    def post(self, path="/start", content_type="application/json"):
        request = urllib.request.Request(self.url + path, b"{}", {"Content-Type": content_type})
        try:
            with urllib.request.urlopen(request, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code

    def requested(self):
        return os.path.exists(os.path.join(self.dir, "request"))

    def test_start_needs_helper_update_and_json(self):
        self.assertEqual(self.post(), 409)
        with open(os.path.join(self.dir, "helper.json"), "w"):
            pass
        self.assertEqual(self.post(content_type="text/plain"), 409)  # fremde Webseite
        self.settings["last_known_remote_version"] = "v0.0.1"
        self.assertEqual(self.post(), 409)
        self.assertFalse(self.requested())
        self.settings["last_known_remote_version"] = "v99.0.0"
        self.assertEqual(self.post(), 200)
        self.assertTrue(self.requested())
        self.assertEqual(self.post(), 409)  # läuft schon

    def test_manual_check_is_rate_limited(self):
        with mock.patch.object(update_check, "check_now", side_effect=OSError("weg")) as check:
            self.assertEqual(self.post("/check"), 200)
            check.assert_not_called()
            self.settings["last_checked_at"] = None
            self.assertEqual(self.post("/check"), 502)


# Nachbau von docker/curl: "Images" sind Dateien mit der Version, der Container
# ist ein Verweis darauf. BROKEN_VERSION startet, antwortet aber nicht.
FAKE_DOCKER = r'''#!/bin/bash
S="$FAKE_STATE"; echo "$*" >> "$S/calls"
case "$*" in
  "compose config --format json") echo '{"name": "rsn", "services": {"radiosabbelnich": {}}}' ;;
  "compose exec -T radiosabbelnich cat /app/VERSION") cat "$S/img/$(cat "$S/container")" ;;
  "compose port radiosabbelnich 5000") echo "0.0.0.0:5000" ;;
  "compose build radiosabbelnich")
      [ -e "$S/build_fails" ] && exit 1
      id="id$(ls "$S/img" | wc -l)"; cp VERSION "$S/img/$id"; echo "$id" > "$S/tag_rsn-radiosabbelnich" ;;
  "compose up -d"|"compose up -d --no-build") cp "$S/tag_rsn-radiosabbelnich" "$S/container" ;;
  "inspect -f {{.Image}} radiosabbelnich") cat "$S/container" ;;
  "inspect -f {{.State.Running}} {{.RestartCount}} radiosabbelnich") echo "true 0" ;;
  "image inspect -f {{.Id}} "*) cat "$S/tag_${*: -1}" 2>/dev/null ;;
  "tag "*) if [ -e "$S/tag_$2" ]; then cp "$S/tag_$2" "$S/tag_$3"; else echo "$2" > "$S/tag_$3"; fi ;;
  "rmi "*|"compose logs"*) ;;
  *) echo "unerwartet: $*" >&2; exit 1 ;;
esac
'''
FAKE_CURL = r'''#!/bin/bash
! grep -q "^${BROKEN_VERSION:-nie}" "$FAKE_STATE/img/$(cat "$FAKE_STATE/container")"
'''


@unittest.skipUnless(shutil.which("git") and shutil.which("flock"), "git/flock fehlt (Container)")
class HelperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.state, self.bin = os.path.join(self.tmp, "state"), os.path.join(self.tmp, "bin")
        os.makedirs(os.path.join(self.state, "img"))
        os.makedirs(self.bin)
        for name, text in (("docker", FAKE_DOCKER), ("curl", FAKE_CURL)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as f:
                f.write(text)
            os.chmod(path, 0o755)
        self.up, self.repo = os.path.join(self.tmp, "up"), os.path.join(self.tmp, "mein repo")
        os.makedirs(os.path.join(self.up, "data", "update"))
        os.makedirs(os.path.join(self.up, "scripts"))
        shutil.copy(os.path.join(ROOT, "scripts", "update_helper.sh"), os.path.join(self.up, "scripts"))
        self.write(self.up, "data/update/.gitkeep", "")
        self.write(self.up, "data/settings.json", "{}")
        self.write(self.up, ".gitignore", "data/update/*\n!data/update/.gitkeep\n")
        self.write(self.up, "VERSION", "v1.0.0 build a\n")
        self.git(self.up, "init", "-q", "-b", "main")
        self.commit()
        self.git(self.tmp, "clone", "-q", self.up, self.repo)
        self.write(self.state, "img/id0", "v1.0.0 build a\n")
        self.write(self.state, "container", "id0\n")
        self.write(self.repo, "data/settings.json", '{"vom": "Dienst"}')
        self.write(self.repo, "data/update/request", "")

    def write(self, base, name, text):
        with open(os.path.join(base, name), "w") as f:
            f.write(text)

    def read(self, name):
        with open(os.path.join(self.repo, name)) as f:
            return f.read()

    def git(self, cwd, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git(self.up, "add", "-A")
        self.git(self.up, "commit", "-q", "-m", "x")

    def release(self, **files):
        self.write(self.up, "VERSION", "v1.1.0 build b\n")
        for name, text in files.items():
            self.write(self.up, name, text)
        self.commit()

    def run_helper(self, **env):
        self.proc = subprocess.run(
            ["bash", "scripts/update_helper.sh", "run"], cwd=self.repo, capture_output=True, text=True, timeout=60,
            env={**os.environ, "PATH": self.bin + ":" + os.environ["PATH"], "FAKE_STATE": self.state,
                 "RSN_HEALTH_INTERVAL": "0.01", "RSN_HEALTH_TIMEOUT": "2", **env})
        self.assertFalse(os.path.exists(os.path.join(self.repo, "data/update/request")))
        last = json.loads(self.read("data/update/status.json"))
        with open(os.path.join(self.state, "container")) as f, \
                open(os.path.join(self.state, "img", f.read().strip())) as image:
            running = image.read().split()[0]
        # Was der Dienst selbst geschrieben hat, übersteht jeden Ausgang.
        self.assertEqual(self.read("data/settings.json"), '{"vom": "Dienst"}')
        return last["state"], last["reason"], self.read("VERSION").split()[0], running

    def calls(self):
        with open(os.path.join(self.state, "calls")) as f:
            return f.read()

    def test_update(self):
        self.release()
        self.assertEqual(self.run_helper(), ("ok", "", "v1.1.0", "v1.1.0"), self.proc.stdout + self.proc.stderr)

    def test_nothing_new_does_not_restart(self):
        self.assertEqual(self.run_helper(), ("ok", "", "v1.0.0", "v1.0.0"))
        self.assertNotIn("compose up", self.calls())

    def test_failed_build_keeps_radio_running(self):
        self.release()
        self.write(self.state, "build_fails", "")
        self.assertEqual(self.run_helper(), ("failed", "build", "v1.0.0", "v1.0.0"))
        self.assertNotIn("compose up", self.calls())

    def test_broken_version_is_rolled_back(self):
        self.release()
        self.assertEqual(self.run_helper(BROKEN_VERSION="v1.1.0"), ("rolled_back", "start", "v1.0.0", "v1.0.0"),
                         self.proc.stdout + self.proc.stderr)

    def test_conflict_and_missing_remote_change_nothing(self):
        self.release(**{"data/settings.json": '{"neu": 1}'})
        self.assertEqual(self.run_helper(), ("failed", "local", "v1.0.0", "v1.0.0"))
        self.write(self.repo, "data/update/request", "")
        shutil.rmtree(self.up)
        self.assertEqual(self.run_helper(), ("failed", "network", "v1.0.0", "v1.0.0"))
        self.assertNotIn("compose build", self.calls())

    def test_local_commits_are_not_overwritten(self):
        self.release()
        self.write(self.repo, "eigenes", "x")
        self.git(self.repo, "add", "eigenes")
        self.git(self.repo, "commit", "-q", "-m", "eigenes")
        self.assertEqual(self.run_helper(), ("failed", "local", "v1.0.0", "v1.0.0"))

    def test_status_symlink_is_replaced_not_followed(self):
        target = os.path.join(self.tmp, "fremd")
        self.write(self.tmp, "fremd", "unberührt")
        os.symlink(target, os.path.join(self.repo, "data/update/status.json"))
        self.run_helper()
        with open(target) as f:
            self.assertEqual(f.read(), "unberührt")


if __name__ == "__main__":
    unittest.main()
