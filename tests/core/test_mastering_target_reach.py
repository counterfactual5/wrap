"""The mastering chain must REACH its target, and must say what it reached.

A generated clip's native track is often quiet but peaky: the body sits far
below the loudness target while one transient rides at the true-peak ceiling.
For such a source the target loudness and the peak ceiling cannot both be
satisfied by a linear gain — the ceiling binds first — and loudnorm's linear
mode then gives up. Measured on a real H3 clip: a -26.8 LUFS source came out
at -28.8 LUFS while the log still printed "mastered to -16 LUFS".

That is two defects at once, and this file pins both:

  1. the chain must land inside the loudness window the S4 gate enforces
     ([-19, -13] LUFS), for a WIDE-dynamic-range source as well as a narrow one;
  2. the number the chain reports must be the one it MEASURED, not the one it
     aimed for.
"""
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, REPO_ROOT)

from core.audio.mastering import measure_loudness, run_two_pass_loudnorm

# The window S4 enforces for a shot's integrated loudness.
GATE_LO, GATE_HI = -19.0, -13.0


def _write_quiet_peaky_wav(path, seconds=4, fps=100):
    """A quiet ambience with one near-full-scale transient.

    This is the shape that breaks a linear normalizer: the body sits around
    -30 LUFS while a single crackle reaches the peak ceiling, so the gain that
    would reach the loudness target would push the peak over it.
    """
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", "anoisesrc=color=pink:amplitude=0.2:sample_rate=44100:duration=3",
        "-f", "lavfi", "-i", "sine=frequency=3000:sample_rate=44100:duration=0.05",
        "-filter_complex",
        ("[0:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
         "volume=-20dB[bed];"
         "[1:a]aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo,"
         "adelay=1500|1500,volume=6dB[tr];"
         "[bed][tr]amix=inputs=2:duration=first:normalize=0[out]"),
        "-map", "[out]", "-t", "3", "-c:a", "pcm_s16le", path,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"could not build the fixture: {proc.stderr}")


class TestMasteringReachesItsTarget(unittest.TestCase):
    def test_00_a_wide_range_source_lands_in_the_gate_window(self):
        """The chain must not silently miss the target on a peaky source."""
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "peaky.wav")
            out = os.path.join(tmp, "out.m4a")
            _write_quiet_peaky_wav(src)

            before, _ = measure_loudness(src)
            self.assertIsNotNone(before)
            self.assertLess(before, GATE_LO,
                            "the fixture must start BELOW the gate window, or it "
                            "tests nothing")

            result = run_two_pass_loudnorm(["-i", src], "-af", None, 3.0, out)

            self.assertIsNotNone(result.get("integrated_lufs"),
                                 "the chain must report what it achieved")
            achieved = result["integrated_lufs"]
            self.assertGreaterEqual(
                achieved, GATE_LO,
                f"mastered track measures {achieved} LUFS — below the gate floor")
            self.assertLessEqual(
                achieved, GATE_HI,
                f"mastered track measures {achieved} LUFS — above the gate ceiling")

    def test_01_the_reported_number_is_the_measured_one(self):
        """A chain that cannot hit its target must not claim it did."""
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "peaky.wav")
            out = os.path.join(tmp, "out.m4a")
            _write_quiet_peaky_wav(src)

            result = run_two_pass_loudnorm(["-i", src], "-af", None, 3.0, out)
            measured, _ = measure_loudness(out)

            self.assertAlmostEqual(result["integrated_lufs"], measured, places=1,
                                   msg="the reported loudness must be the measured one")

    def test_02_a_narrow_source_still_uses_the_linear_path(self):
        """Speech-like material keeps the tight linear normalization."""
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "speech_like.wav")
            out = os.path.join(tmp, "out.m4a")
            proc = subprocess.run(
                ["ffmpeg", "-v", "error", "-y",
                 "-f", "lavfi", "-i",
                 "sine=frequency=220:sample_rate=44100:duration=3",
                 "-af", "volume=-18dB", "-c:a", "pcm_s16le", src],
                capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            result = run_two_pass_loudnorm(["-i", src], "-af", None, 3.0, out)
            self.assertEqual(result.get("mode"), "linear",
                             "a narrow-range source must keep the linear path")
            achieved = result["integrated_lufs"]
            self.assertGreaterEqual(achieved, GATE_LO)
            self.assertLessEqual(achieved, GATE_HI)


if __name__ == "__main__":
    unittest.main()
