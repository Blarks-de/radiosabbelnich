"""Tests für die Media Session der Startseite und von /musik (webui.py).
Der JavaScript-Teil braucht `node` und läuft nur auf dem Host:
python3 -m unittest discover -s tests"""
import ast
import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
# Repo: python/, Container: alles flach.
WEBUI = next(p for p in (os.path.join(ROOT, "python", "webui.py"), os.path.join(ROOT, "webui.py"))
             if os.path.isfile(p))
ICON = "http://radio.test/icon-512.png?v=2"

# Gerade so viel Browser, wie der Code braucht.
STUBS = """
const location = {href: 'http://radio.test/'};
const window = {MediaMetadata: 1};
class MediaMetadata { constructor(m) { Object.assign(this, m); sets += 1; } }
let sets = 0;
const positions = [];
const handlers = {};
Object.defineProperty(globalThis, 'navigator', {value: API ? {mediaSession: {
  metadata: null,
  setPositionState(p) { positions.push(p ? [p.duration, Math.round(p.position)] : null); },
  setActionHandler(a, h) { if (a === 'previoustrack') throw new TypeError(a); handlers[a] = h; },
}} : {}});
let logo = null;
let clicks = [];
const document = {querySelector: () => logo, getElementById: (id) => (id === 'player' ? audioEl : {click: () => clicks.push(id)})};
const audioEl = {paused: true, src: false, readyState: 4, currentTime: 10,
  buffered: {length: 1, end: () => 15}, hasAttribute() { return this.src; }};
let wantPlaying = false;
const meta = () => { const {title, artist, album, artwork} = navigator.mediaSession.metadata;
                     return [title, artist, album, artwork[0].src]; };
const out = [];
"""


def load_strings():
    """Die Seiten aus dem Quelltext: webui lässt sich auf dem Host nicht importieren."""
    with open(WEBUI, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    return {n.targets[0].id: n.value.value for n in tree.body
            if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
            and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}


def block(page, start, end):
    match = re.search(re.escape(start) + r".*?" + re.escape(end), page, re.S)
    return match.group(0)


@unittest.skipUnless(shutil.which("node"), "node fehlt")
class MediaSessionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = load_strings()

    def run_js(self, page, script, api=True):
        html = self.strings[page]
        code = [f"const API = {json.dumps(api)};", STUBS, self.strings["_MEDIA_SESSION_JS"]]
        if page == "_PAGE_HTML":
            code.append(block(html, "const logoArtwork", "\n"))
        code += [block(html, "function updateMediaSession(", "\n}\n"),
                 "let musicActive = false;" if page == "_MUSIC_PAGE_HTML" else "",
                 block(html, "setMediaActions({", "\n});\n").replace(
                     "document.getElementById('player').paused", "audioEl.paused"),
                 script, "console.log(JSON.stringify(out));"]
        done = subprocess.run(["node", "-"], input="\n".join(code), capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def radio(self, *statuses):
        calls = "".join(f"updateMediaSession({json.dumps(s)}); out.push(meta());" for s in statuses)
        return self.run_js("_PAGE_HTML", "audioEl.src = true;" + calls)

    def test_pages_are_valid_javascript(self):
        for page in ("_PAGE_HTML", "_MUSIC_PAGE_HTML"):
            html = (self.strings[page].replace("%%MEDIA_SESSION_JS%%", self.strings["_MEDIA_SESSION_JS"])
                    .replace("%%UPDATE_JS%%", self.strings["_UPDATE_JS"]).replace("%%I18N_JSON%%", "{}"))
            scripts = "\n".join(re.findall(r"<script>(.*?)</script>", html, re.S))
            done = subprocess.run(["node", "--check", "-"], input=scripts, capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 0, f"{page}: {done.stderr}")

    def test_radio_sources(self):
        tags = {"title": "Tag", "artist": "Wer", "album": "Platte"}
        base = {"mode": "radio", "current_name": "Alpha"}
        self.assertEqual(self.radio(
            {**base, "now_playing_song": {"title": "Lied", "artist": "Band"}, "now_playing_tags": tags,
             "radio_text": "x", "release_info": {"album": "LP", "year": 1980}},
            {**base, "now_playing_song": {"title": "Lied", "artist": None}, "now_playing_tags": tags},
            {**base, "now_playing_tags": tags, "radio_text": "x"},
            {**base, "now_playing_tags": {"title": None, "pending": True}, "radio_text": "Nur Text"},
            {**base, "stopped": True},
            {"mode": "music", "current_name": "Alpha", "now_playing_tags": None},
        ), [["Lied", "Band", "LP", ICON],
            ["Lied", "Alpha", "Platte", ICON],  # Interpret nie aus einer anderen Quelle als der Titel
            ["Tag", "Wer", "Platte", ICON],
            ["Nur Text", "Alpha", "Alpha", ICON],
            ["Alpha", "Alpha", "Alpha", ICON],
            ["RadioSabbelNich"] * 3 + [ICON]])

    def test_radio_only_sets_changes_and_clears_without_source(self):
        self.assertEqual(self.run_js("_PAGE_HTML", """
            const s = {mode: 'radio', current_name: 'Alpha'};
            updateMediaSession(s); out.push(sets);
            audioEl.src = true;
            updateMediaSession(s); updateMediaSession({...s}); out.push(sets);
            logo = {src: 'http://radio.test/logos/a.png'};
            updateMediaSession(s); out.push(sets, meta()[3]);
            logoArtwork.set(logo.src, MEDIA_ICON);
            updateMediaSession(s); out.push(meta()[3]);
            audioEl.src = false;
            updateMediaSession(s); out.push(navigator.mediaSession.metadata);
        """), [0, 1, 2, "http://radio.test/logos/a.png", ICON, None])

    def test_radio_actions_respect_toggle(self):
        # previoustrack wirft im Stub: die übrigen Aktionen müssen trotzdem da sein.
        self.assertEqual(self.run_js("_PAGE_HTML", """
            out.push(Object.keys(handlers));
            handlers.pause(); out.push(clicks.length);
            handlers.play(); out.push(clicks.length);
            wantPlaying = true;
            handlers.play(); out.push(clicks.length);
            handlers.pause(); out.push(clicks.length);
            handlers.nexttrack(); out.push(clicks);
        """), [["nexttrack", "play", "pause"], 0, 1, 1, 2,
               ["btn-start-stop", "btn-start-stop", "btn-next-station"]])

    def test_music(self):
        self.assertEqual(self.run_js("_MUSIC_PAGE_HTML", """
            const show = (m) => { updateMediaSession(m); out.push(meta().slice(0, 3)); };
            show({active: true, file: 'a.mp3', label: 'B - L', tags: {title: 'Lied', artist: 'Band', album: 'LP'}});
            show({active: true, file: 'a.mp3', label: 'B - L', tags: null});
            show({active: true, file: 'a.mp3', label: null, tags: null});
            show({active: false, file: 'a.mp3', tags: null});
            handlers.pause(); out.push(clicks.length);
            handlers.play(); out.push(clicks.length);
            musicActive = true;
            handlers.play(); out.push(clicks.length);
            handlers.pause(); out.push(clicks.length);
        """), [["Lied", "Band", "LP"], ["B - L", "", ""], ["a.mp3", "", ""], ["RadioSabbelNich", "", ""],
               0, 1, 1, 2])

    def test_position(self):
        self.assertEqual(self.run_js("_PAGE_HTML", """
            audioEl.src = true; audioEl.paused = false;
            const show = (title, duration, position) => updateMediaSession({current_name: 'A',
              now_playing_song: {title, artist: 'B'}, track_position: duration && {duration, position}});
            show('1', 200, 65);      // 5 s liegen noch im Puffer des Players
            show('1', 200, 65.5);    // kleine Abweichung: bleibt
            show('1', 200, 90);
            show('2', 180, -8);      // Titel ist da, der Ton noch nicht
            show('3', 170, 400);     // über das Ende hinaus
            show('3', 170, 410);
            show('4', 160, null);    // Beginn unbekannt
            show('4', 160, null);
            show('5', null);
            show('5', null);
            out.push(...positions);
        """), [[200, 60], [200, 85], [180, 0], [170, 170], [160, 0], None])

    def test_without_api(self):
        self.assertEqual(self.run_js("_PAGE_HTML", """
            audioEl.src = true;
            updateMediaSession({current_name: 'Alpha'}); out.push(sets, Object.keys(handlers).length);
        """, api=False), [0, 0])


if __name__ == "__main__":
    unittest.main()
