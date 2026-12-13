"""No network or speech-model dependency. Run with python -m unittest discover -s tests."""

import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fixture import generate

import app
import evidence
import media
import moments
import scan


class Temporary(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.stop = threading.Event()

    def write(self, name, text):
        f = self.folder / name
        f.write_text(text, encoding="utf8")
        return f


class Signals(Temporary):
    def test_normalise_captions(self):
        f = self.write(
            "sample.vtt",
            "WEBVTT\n\n00:01.000 --> 00:02.100 align:start\n<i>No way</i>\n\n00:02.100 --> 00:03.500\nNo way\nwe won!",
        )
        w = evidence.subtitles(f)
        self.assertEqual([x[2] for x in w], ["No", "way", "we", "won!"])
        self.assertEqual((w[0][0], w[-1][1]), (1, 3.5))
        self.assertAlmostEqual(evidence.seconds("1:05:04.55"), 3904.55)

    def test_overlap_word_once(self):
        t = [
            (0, 600, [[584, 585, "why", 0.8], [591, 592, "yes", 0.99], [592, 593, "now", 0.9]]),
            (
                585,
                900,
                [[591, 592, "yes", 0.97], [592, 593, "now", 0.75], [599, 600, "done", 0.88]],
            ),
        ]
        self.assertEqual([w[2] for w in scan.combine(t)], ["why", "yes", "now", "done"])
        self.assertEqual(list(scan.windows(0, 630)), [(0, 600), (585, 630)])

    def test_csv_chat_spam_and_lag(self):
        f = self.write(
            "chat.csv",
            "time,user,message\n"
            + "64,bob,LOL\n" * 500
            + "".join(f"64,u{x},wow\n" for x in range(9)),
        )
        self.assertEqual(evidence.chat(f, 0, 150, 3), {20: [11, 10, 11]})

    def test_nested_chat(self):
        f = self.write(
            "chat.json",
            json.dumps(
                {
                    "comments": [
                        {
                            "content_offset_seconds": 21,
                            "commenter": {"name": str(i)},
                            "message": {"body": "lol"},
                        }
                        for i in range(3300)
                    ]
                }
            ),
        )
        self.assertEqual(evidence.chat(f, 0, 60, 0)[7][0], 3300)
        self.assertEqual(evidence.chat(f, 0, 60, 0)[7][1], 3300)

    def test_live_chat_replay_json_lines(self):
        def message(k):
            item = {
                "liveChatTextMessageRenderer": {
                    "authorExternalChannelId": str(k),
                    "message": {"runs": [{"text": "WOW"}]},
                }
            }
            act = {"addChatItemAction": {"item": item}}
            return json.dumps(
                {"replayChatItemAction": {"videoOffsetTimeMsec": "64000", "actions": [act]}}
            )

        fp = self.write("test.live_chat.json", "\n".join(message(k) for k in range(5)))
        self.assertEqual(evidence.chat(fp, 0, 80, 3), {20: [5, 5, 5]})

    def test_uncertain_words_do_not_become_hooks(self):
        guessed = [[0, 0.4, "Maybe", 0.08], [0.4, 0.9, "that", 0.10], [0.9, 1.3, "one", 0.44]]
        repeated = [[i, i + 0.25, "again", 0.97] for i in range(8)]
        for rows in (guessed, repeated):
            self.assertTrue(moments.unreliable(rows))
            self.assertEqual(moments.quotes(rows, 2), [])
        self.assertFalse(moments.unreliable([[0, 1, "Hi", None]]))

    def test_replay_file(self):
        f = self.write(
            "m.json", json.dumps({"heatmap": [{"start_time": 20, "end_time": 24, "value": 0.95}]})
        )
        self.assertEqual(evidence.replay(f, 0, 100), [(22, 0.95)])

    def test_no_forced_picks(self):
        flat = {"m": [0] * 1000, "db": [-5] * 1000}
        self.assertEqual(moments.rank(flat, 0, 250, [], {}, [], []), [])
        flat["db"] = [-50] * 1000
        flat["db"][100:118] = [-1] * 18
        self.assertEqual(moments.rank(flat, 0, 250, [], {}, [], []), [])
        # Isolated chat, replay or marker leads must not create filler.
        r = moments.rank(flat, 0, 250, [], {40: [40, 24, 12]}, [(184, 0.98)], [49])
        self.assertEqual(r, [])

    def test_dialogue(self):
        words = [
            [91, 92, "This", 0.93],
            [92, 93, "is", 0.93],
            [93, 93.5, "it.", 0.94],
            [99, 99.8, "What", 0.96],
            [99.8, 100.2, "happened?", 0.8],
            [101, 101.5, "We", 0.97],
            [101.5, 101.9, "won!", 0.92],
        ]
        data = {"m": [1] * 800, "db": [-24] * 800}
        self.assertEqual(moments.rank(data, 0, 200, words, {}, [], []), [])
        r = moments.rank(data, 0, 200, words, {33: [22, 21, 10]}, [], [])
        self.assertEqual(len(r), 1)
        self.assertIn("Question and reply", r[0]["signals"])
        self.assertIn("We won!", r[0]["quotes"])
        self.assertLess(r[0]["start"], 99)
        self.assertGreater(r[0]["end"], 102)

    def test_precision_and_stale_source(self):
        source = self.write("movie.mp4", "ABC")
        meta = media.stamp(source) | dict(name=source.name, duration=5)
        note = dict(
            version=1,
            source=source.name,
            bytes=3,
            modified_ns=int(meta["mtime"]),
            start_seconds=0,
            end_seconds=3.5,
        )
        self.assertEqual(media.check_note(meta, note), (0, 3.5))
        with self.assertRaises(ValueError):
            media.check_note(meta, note | {"modified_ns": note["modified_ns"] + 1})
        source.write_text("changed")
        with self.assertRaises(ValueError):
            media.unchanged(meta)

    def test_invalid_ranges_and_lines(self):
        self.assertRaises(
            ValueError, app.interval, dict(duration=120), dict(start=20, end=120), (0, 120)
        )
        self.assertRaises(
            ValueError, app.interval, dict(duration=90), dict(start=-1, end=3), (0, 90)
        )
        self.assertRaises(
            ValueError, app.interval, dict(duration=90), dict(start=8, end=21), (10, 30)
        )
        self.assertRaises(
            ValueError, app.srt, [dict(a=0, b=3, text="hi"), dict(a=2, b=4, text="there")], 5
        )
        self.assertIn(
            "00:00:00,350 --> 00:00:01,600\nOK", app.srt([dict(a=0.35, b=1.6, text="*OK*")], 2)
        )

    def test_skip_broken_overlay(self):
        self.assertRaises(ValueError, media.write_strip, self.folder, [dict(at=0, png="YWJj")], 30)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg is required")
class MediaTests(Temporary):
    def test_real_scan_cache_no_copy(self):
        source = self.folder / "Series ① two parts.mp4"
        generate(source)
        meta = media.probe(source)
        with (
            patch.object(scan, "CACHE", self.folder),
            patch.object(scan, "FEATURES", self.folder / "features"),
        ):
            self.stop.set()
            with self.assertRaises(media.Cancelled):
                scan.detect(meta, 0, 640, self.stop, lambda *_: None)
            self.stop.clear()
            for cached in (0, 2):
                data = scan.scan(meta, dict(mode="signals"), self.stop, lambda *_: None)
                self.assertEqual(data["cached"], cached)
                # The silent change at 324s needs independent support.
                self.assertEqual(len(data["picks"]), 2)
                for t in (86, 590):
                    self.assertTrue(any(p["start"] <= t <= p["end"] for p in data["picks"]))
                self.assertTrue(all(not p["start"] <= 190 <= p["end"] for p in data["picks"]))
            heat = self.write("heat.csv", "time,value\n324,1.0\n")
            supported = scan.scan(
                meta, dict(mode="signals", heat=str(heat)), self.stop, lambda *_: None
            )
            self.assertEqual(len(supported["picks"]), 3)
            self.assertTrue(any(p["start"] <= 324 <= p["end"] for p in supported["picks"]))
            self.assertEqual(len(list(self.folder.rglob("*.mp4"))), 1)

    def test_timed_overlay_and_audio(self):
        import base64

        source = self.folder / "demo.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=black:s=160x90:r=15:d=3",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=500:duration=3",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-c:a",
                "aac",
                source,
            ],
            check=True,
        )
        meta = media.probe(source)

        def strip(colour):
            data = subprocess.check_output(
                [
                    "ffmpeg",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color={colour}:s=720x240,format=rgba",
                    "-frames:v",
                    "1",
                    "-threads",
                    "1",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "png",
                    "-",
                ]
            )
            return base64.b64encode(data).decode()

        blank = strip("black@0")
        frames = [dict(at=0, png=blank), dict(at=0.6, png=strip("white")), dict(at=1.4, png=blank)]
        out = media.render(meta, 0.25, 2.75, 120, frames, self.folder, self.stop, lambda *_: None)
        self.assertTrue(media.probe(out)["audio"])
        values = subprocess.check_output(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-i",
                out,
                "-vf",
                "fps=2,crop=120:120:200:180,scale=1:1,format=gray",
                "-f",
                "rawvideo",
                "-",
            ]
        )
        self.assertEqual([x > 150 for x in values], [False, True, True, False, False])

    def test_silent_source_export(self):
        source = self.folder / "silent.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=256x144:rate=15:duration=3",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                source,
            ],
            check=True,
        )
        meta = media.probe(source)
        self.assertFalse(meta["audio"])
        data = media.analyse_chunk(meta, 0, 3, self.folder, False, self.stop, lambda *_: None)
        self.assertEqual(set(data["db"]), {-96})
        f = media.render(meta, 0.25, 2.5, 100, [], self.folder, self.stop, lambda *_: None)
        info = media.probe(f)
        self.assertEqual((info["w"], info["h"], info["audio"]), (720, 1280, False))


if __name__ == "__main__":
    unittest.main()
