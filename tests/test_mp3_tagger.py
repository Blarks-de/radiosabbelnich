"""Tests für python/mp3_tagger.py: python3 -m unittest discover -s tests"""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))
import mp3_tagger  # noqa: E402
import song_info  # noqa: E402
from mutagen.id3 import APIC, COMM, ID3, TALB, TDRC, TIT2, TPE1, TXXX  # noqa: E402

# 40 stille MPEG-1-Layer-III-Frames (128 kbit/s, 44,1 kHz): reicht mutagen.
SOUND = (b"\xff\xfb\x90\x00" + b"\x00" * 413) * 40
ANSWER = {"artist": "Blackstreet", "title": "No Diggity", "album": "Another Level", "year": 1996}


class WriteTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "Blackstreet - No Diggity.mp3")
        with open(self.path, "wb") as f:
            f.write(SOUND)

    def tag(self, *frames, version=3):
        tags = ID3()
        for frame in frames:
            tags.add(frame)
        if version == 3:
            tags.update_to_v23()
        tags.save(self.path, v2_version=version)

    def test_untagged_file_gets_everything_and_keeps_name_and_sound(self):
        self.assertEqual(mp3_tagger.write_missing(self.path, ANSWER),
                         {"artist": "Blackstreet", "title": "No Diggity",
                          "album": "Another Level", "date": "1996"})
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["Blackstreet - No Diggity.mp3"])
        self.assertEqual(mp3_tagger._audio_bytes(self.path), SOUND)
        self.assertEqual(ID3(self.path).version[:2], (2, 3))
        self.assertEqual(mp3_tagger.write_missing(self.path, {**ANSWER, "album": "X"}), {})

    def test_existing_frames_survive_in_both_versions(self):
        for version in (3, 4):
            with self.subTest(version):
                self.tag(TPE1(3, "blackstreet"), TIT2(3, "no diggity"), TXXX(3, "Quelle", "CD"),
                         COMM(3, "deu", "", "schön"), APIC(3, "image/png", 3, "", b"bild"),
                         version=version)
                self.assertEqual(mp3_tagger.write_missing(self.path, ANSWER),
                                 {"album": "Another Level", "date": "1996"})
                tags = ID3(self.path)
                self.assertEqual(tags.version[:2], (2, version))
                self.assertEqual((str(tags["TPE1"]), str(tags["TIT2"]), str(tags["TDRC"])),
                                 ("blackstreet", "no diggity", "1996"))
                self.assertEqual((str(tags["TXXX:Quelle"]), str(tags.getall("COMM")[0]),
                                  tags.getall("APIC")[0].data), ("CD", "schön", b"bild"))
                self.assertEqual(mp3_tagger._audio_bytes(self.path), SOUND)

    def test_never_overwrites_or_mixes_editions(self):
        self.tag(TPE1(3, "B"), TIT2(3, "N"), TDRC(3, "2004"))
        self.assertEqual(mp3_tagger.write_missing(self.path, ANSWER), {})
        self.tag(TPE1(3, "B"), TIT2(3, "N"), TALB(3, "90er Hits"))
        self.assertEqual(mp3_tagger.write_missing(self.path, ANSWER), {})
        self.tag(TPE1(3, "B"), TIT2(3, "N"), TALB(3, "another level"))
        self.assertEqual(mp3_tagger.write_missing(self.path, ANSWER), {"date": "1996"})

    def test_artist_inside_title_tag_is_not_doubled(self):
        self.tag(TIT2(3, "Blackstreet - No Diggity"))
        self.assertEqual(set(mp3_tagger.write_missing(self.path, ANSWER)), {"album", "date"})

    def test_failure_leaves_file_untouched(self):
        with mock.patch.object(mp3_tagger.os, "replace", side_effect=OSError("belegt")), \
                self.assertRaises(OSError):
            mp3_tagger.write_missing(self.path, ANSWER)
        with open(self.path, "rb") as f:
            self.assertEqual(f.read(), SOUND)
        self.assertEqual(len(os.listdir(os.path.dirname(self.path))), 1)

    def test_writes_only_after_playback_and_only_with_answer(self):
        tags = {"artist": None, "title": "Blackstreet - No Diggity", "album": None, "year": None}
        for answer in (ANSWER, None):
            playing = iter([True, True, False])
            with mock.patch.object(song_info, "final_answer", return_value=answer), \
                    mock.patch.object(mp3_tagger.time, "sleep"), \
                    mock.patch.object(mp3_tagger, "write_missing", return_value={}) as write:
                mp3_tagger._run(self.path, tags, lambda: next(playing))
            self.assertEqual(next(playing, "leer"), "leer")
            self.assertEqual(write.called, bool(answer))

    def test_notice_for_the_start_page_expires(self):
        self.addCleanup(mp3_tagger._notices.clear)
        with mock.patch.object(song_info, "final_answer", return_value=ANSWER), \
                mock.patch.object(mp3_tagger.time, "sleep"):
            playing = iter([True, False, False])
            mp3_tagger._run(self.path, {}, lambda: next(playing))
            mp3_tagger._run(self.path, {}, lambda: next(playing))  # nichts mehr zu tun
        self.assertEqual(mp3_tagger.recent_notices(), [
            {"file": "Blackstreet - No Diggity.mp3",
             "tags": ["Blackstreet", "No Diggity", "Another Level", "1996"]}])
        with mock.patch.object(mp3_tagger, "NOTICE_SECONDS", -1):
            self.assertEqual(mp3_tagger.recent_notices(), [])

    def test_final_answer_waits_for_musicbrainz_and_knows_the_order(self):
        tags = {"artist": None, "title": "No Diggity - Blackstreet", "album": None, "year": None}
        key, found = ("No Diggity", "Blackstreet", True), {"album": "Another Level", "year": 1996}
        with mock.patch.dict(song_info._quick, {key: (found, True)}), \
                mock.patch.object(song_info, "get", return_value=found):
            with mock.patch.dict(song_info._cache, clear=True):
                self.assertIsNone(song_info.final_answer(tags))
            with mock.patch.dict(song_info._cache, {key: found}):
                self.assertEqual(song_info.final_answer(tags), ANSWER)


if __name__ == "__main__":
    unittest.main()
