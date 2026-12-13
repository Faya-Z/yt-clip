"""Offline regressions for the automatic YouTube workflow."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import moments
import youtube_source as youtube


class AutoTests(unittest.TestCase):
    def test_single_link_only(self):
        for uri in [
            "https://youtu.be/Abcde123456?t=3",
            "https://www.youtube.com/live/Abcde123456",
            "youtube.com/watch?v=Abcde123456&list=ignore",
        ]:
            self.assertEqual(youtube.video_id(uri), "Abcde123456")
        for url in [
            "https://youtube.com.evil.invalid/watch?v=Abcde123456",
            "https://youtube.com/@channel",
            "https://youtube.com/playlist?list=abc",
            "file:///etc/hosts",
        ]:
            self.assertRaises(ValueError, youtube.video_id, url)
        self.assertRaises(ValueError, youtube.validate_duration, 200, 119)
        self.assertRaises(
            ValueError, youtube.validate_info, {"id": "Abcde123456", "is_live": True}, "Abcde123456"
        )

    def test_original_word_times_and_replay(self):
        rows = {
            "events": [
                {
                    "tStartMs": 1040,
                    "dDurationMs": 1400,
                    "segs": [{"utf8": "It"}, {"utf8": " worked!", "tOffsetMs": 510}],
                }
            ]
        }
        ydl = Mock()

        class Reply:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def read(self, n):
                return json.dumps(rows).encode()

        ydl.urlopen.return_value = Reply()
        info = {
            "duration": 60,
            "automatic_captions": {
                "en-orig": [{"url": "https://www.youtube.com/api/timedtext", "ext": "json3"}]
            },
            "heatmap": [{"start_time": 4, "end_time": 7, "value": 0.7}],
        }
        with tempfile.TemporaryDirectory() as temp:
            result = youtube.get_signals(ydl, info, "Abcde123456", "", Path(temp), lambda *_: None)
        self.assertEqual(result["words"][1][0], 1.55)
        self.assertEqual(result["heat"], [[4.0, 7.0, 0.7]])
        self.assertEqual(result["chat"], {})

    def test_no_short_input_fallback(self):
        data = dict(m=[0] * 128, db=[-76] * 128)
        self.assertEqual(moments.rank(data, 0, 32, [], {4: [65, 48, 20]}, [(13, 1)], [13]), [])

    def test_no_count_quota(self):
        data = dict(m=[0] * 4800, db=[-60] * 4800)
        for k in range(22):
            i = (25 + k * 50) * 4
            data["m"][i : i + 18] = [20] * 18
            data["db"][i : i + 14] = [-9] * 14
        picks = moments.rank(data, 0, 1200, [], {}, [], [])
        self.assertEqual(len(picks), 22)
        for c in picks:
            self.assertGreater(c["end"] - c["peak"], 2)
            self.assertGreaterEqual(c["end"] - c["start"], 8)

    def test_reaction_share(self):
        bins = {i: [35, 30, 4] for i in range(90)}
        for i in [43, 44, 45]:
            bins[i] = [36, 31, 17]
        rows = list(moments.audience(bins, 90 * 12))
        self.assertTrue(any("over 9s" in label for _, _, label in rows))
        self.assertFalse(moments.qualifies({"chat": (1, "burst"), "mark": (1, "time")}))

    def test_unfinished_question(self):
        data = dict(m=[0] * 400, db=[-60] * 400)
        data["db"][192:205] = [-14] * 13
        data["m"][190:204] = [13] * 14
        result = moments.rank(
            data,
            0,
            100,
            [[43, 44, "Can", 0.9], [46, 47, "we", 0.95], [49, 51, "win?", 0.98]],
            {16: [20, 19, 13]},
            [],
            [],
        )
        self.assertEqual(result, [])
