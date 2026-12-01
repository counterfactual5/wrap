"""S2 re-encodes every clip to the shot's fps, and `-r` does not resample motion.

A 24 fps clip in a 30 fps shot has every fifth frame repeated — a 1,1,1,2
cadence that reads as a judder on every camera move, and nothing downstream can
tell those copies from real frames (measured on a delivered film: 72 of its 360
frames were copies of their predecessor). The stage now measures the two rates
and says so; these tests pin the arithmetic, the probe and the message.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, ROOT)

from core.media.framerate import format_rate, parse_rate, rate_conversion  # noqa: E402


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


s2 = _load("s2_framerate", os.path.join(ROOT, "stages", "02_prepare.py"))


class TestParseRate(unittest.TestCase):
    def test_00_reads_every_form_ffprobe_writes(self):
        self.assertEqual(parse_rate("24/1"), 24.0)
        self.assertAlmostEqual(parse_rate("24000/1001"), 23.976, places=2)
        self.assertEqual(parse_rate("29.97"), 29.97)
        self.assertEqual(parse_rate(25), 25.0)

    def test_01_no_rate_is_none_not_zero(self):
        self.assertIsNone(parse_rate(None))
        self.assertIsNone(parse_rate("0/0"))
        self.assertIsNone(parse_rate("N/A"))
        self.assertIsNone(parse_rate("abc"))
        self.assertIsNone(parse_rate("0/1"))


class TestRateConversion(unittest.TestCase):
    def test_00_the_measured_case_24_to_30_duplicates_a_fifth(self):
        conv = rate_conversion(24.0, 30.0)
        self.assertEqual(conv["kind"], "duplicate")
        self.assertAlmostEqual(conv["share"], 0.2)
        self.assertAlmostEqual(conv["ratio"], 1.25)

    def test_01_the_same_rate_converts_nothing(self):
        self.assertIsNone(rate_conversion(24.0, 24.0))
        self.assertIsNone(rate_conversion(23.976023976023978, 23.976023976023978))

    def test_02_a_whole_multiple_is_a_constant_cadence(self):
        # Every frame is shown the same number of times: nothing uneven.
        self.assertIsNone(rate_conversion(24.0, 48.0))
        self.assertIsNone(rate_conversion(15.0, 30.0))
        self.assertIsNone(rate_conversion(30.0, 15.0))

    def test_03_a_slower_target_drops_source_frames(self):
        conv = rate_conversion(30.0, 24.0)
        self.assertEqual(conv["kind"], "drop")
        self.assertAlmostEqual(conv["share"], 0.2)

    def test_04_a_whole_ratio_above_two_is_still_uneven(self):
        # 24 -> 60: holds of two and three frames alternate.
        conv = rate_conversion(24.0, 60.0)
        self.assertEqual(conv["kind"], "duplicate")
        self.assertAlmostEqual(conv["share"], 0.6)

    def test_05_drop_frame_rates_count_like_their_integer_twins(self):
        self.assertIsNotNone(rate_conversion(parse_rate("24000/1001"), parse_rate("30000/1001")))
        self.assertIsNone(rate_conversion(parse_rate("24000/1001"), parse_rate("48000/1001")))

    def test_06_an_unknown_rate_says_nothing(self):
        self.assertIsNone(rate_conversion(None, 30.0))
        self.assertIsNone(rate_conversion(24.0, 0))

    def test_07_a_rate_prints_without_float_noise(self):
        self.assertEqual(format_rate(24.0), "24")
        self.assertEqual(format_rate(parse_rate("24000/1001")), "23.976")
        self.assertEqual(format_rate(None), "?")


class TestTheProbe(unittest.TestCase):
    def test_00_reads_the_clip_s_own_rate(self):
        from tests.helpers import make_test_clip
        with tempfile.TemporaryDirectory() as d:
            path = make_test_clip(os.path.join(d, "c24.mp4"), seconds=0.5, fps=24,
                                  w=64, h=64)
            self.assertEqual(s2._video_source_fps(path), 24.0)
            path = make_test_clip(os.path.join(d, "c30.mp4"), seconds=0.5, fps=30,
                                  w=64, h=64)
            self.assertEqual(s2._video_source_fps(path), 30.0)

    def test_01_an_unreadable_file_yields_none(self):
        self.assertIsNone(s2._video_source_fps("/nonexistent/nope.mp4"))


class TestS2SaysSo(unittest.TestCase):
    """The stage's own output: a converted rate is named, a native one is not."""

    def _prepare(self, clip_fps, shot_fps):
        from tests.helpers import make_test_clip, preserve_manifest, register_test_asset
        shot_id = f"rate-{clip_fps}-to-{shot_fps}"
        spec = {
            "id": shot_id,
            "canvas": {"w": 64, "h": 64},
            "fps": shot_fps,
            "durationInFrames": 15,
            "layers": [
                {"id": "clip", "type": "video", "asset": f"rate-clip-{clip_fps}",
                 "rect": [0, 0, 64, 64], "z": 0},
            ],
            "gates": [],
        }
        spec_path = os.path.join(ROOT, ".tmp", f"{shot_id}.poster.json")
        os.makedirs(os.path.dirname(spec_path), exist_ok=True)
        with open(spec_path, "w") as f:
            json.dump(spec, f)
        prepared_dir = os.path.join(ROOT, "build", "prepared", shot_id)
        try:
            with preserve_manifest():
                register_test_asset(f"rate-clip-{clip_fps}",
                                    os.path.relpath(make_test_clip(
                                        os.path.join(ROOT, ".tmp", f"rate-clip-{clip_fps}.mp4"),
                                        seconds=0.5, fps=clip_fps, w=64, h=64), ROOT))
                res = subprocess.run(
                    [sys.executable, "stages/02_prepare.py", "--spec", spec_path],
                    cwd=ROOT, capture_output=True, text=True, timeout=300)
            return res
        finally:
            if os.path.exists(spec_path):
                os.remove(spec_path)
            shutil.rmtree(prepared_dir, ignore_errors=True)

    def test_00_a_converted_rate_is_named_with_its_share(self):
        res = self._prepare(24, 30)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("the clip is 24 fps but the shot is 30 fps", res.stdout)
        self.assertIn("20.0% of the rendered frames will repeat their predecessor", res.stdout)
        self.assertIn("[rate 24 -> 30 fps", res.stdout)

    def test_01_the_clip_s_own_rate_is_not_a_conversion(self):
        res = self._prepare(30, 30)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn("repeat their predecessor", res.stdout)
        self.assertNotIn("never be shown", res.stdout)
        self.assertNotIn("[rate", res.stdout)


if __name__ == "__main__":
    unittest.main()
