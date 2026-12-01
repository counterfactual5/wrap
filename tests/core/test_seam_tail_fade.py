"""A shot's tail fade belongs to the film, not to the shot.

Measured on a real two-shot film whose shots carry their native clip audio and
which has no BGM bed: with a 40 ms fade-out baked into every shot at encode
time, EVERY cut read as a hole (-17.3 -> -35.2 -> -25.5 dBFS over
7.940-8.150 s) and the film's own `seam_audio_hole` gate failed it.

The fade is only right where something else carries the sound through the cut
— a bed under the whole timeline, or a next shot that is silent. So the shot's
encode carries no fade (`test_compose_video_sync` pins that), and the fade is
planned where the film is joined.
"""
import array
import math
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, ROOT)

from core.assembly.timeline import (  # noqa: E402
    AssemblyError,
    TAIL_FADE_SECONDS,
    audio_concat_graph,
    tail_fade_plan,
    tail_fade_seconds,
)

SR = 44100


def _rms_db(samples, start, end):
    seg = samples[int(start * SR):int(end * SR)]
    if not seg:
        return -999.0
    return 10.0 * math.log10(max(sum(s * s for s in seg) / len(seg), 1e-20))


class TestTailFadePlan(unittest.TestCase):
    def test_00_native_audio_audible_next_shot_no_bed_never_fades_a_cut(self):
        # The measured case: every shot carries its clip's track, nothing
        # lies under the film. A fade at any of these cuts IS the hole.
        plan = tail_fade_plan([4.0, 4.0, 4.0], [False, False], has_bed=False)
        self.assertEqual(plan[:2], [0.0, 0.0],
                         "a cut between two audible shots with no bed must not fade")

    def test_01_the_last_shot_fades_even_without_a_bed(self):
        # Nothing follows it: the fade only keeps the film from stopping on
        # a click, and nothing can dip-and-recover after it.
        plan = tail_fade_plan([4.0, 4.0, 4.0], [False, False], has_bed=False)
        self.assertEqual(plan[2], TAIL_FADE_SECONDS)

    def test_02_a_bed_under_the_timeline_carries_every_cut(self):
        plan = tail_fade_plan([4.0, 4.0, 4.0], [False, False], has_bed=True)
        self.assertEqual(plan, [TAIL_FADE_SECONDS] * 3)

    def test_03_a_silent_next_shot_makes_the_fade_a_fade(self):
        # The level goes down and STAYS down: that is a fade, never a
        # dip-and-recover, and it keeps the track from stopping dead.
        plan = tail_fade_plan([4.0, 4.0, 4.0], [True, False], has_bed=False)
        self.assertEqual(plan, [TAIL_FADE_SECONDS, 0.0, TAIL_FADE_SECONDS])

    def test_04_a_shot_never_fades_more_than_it_has(self):
        self.assertEqual(tail_fade_seconds(4.0), TAIL_FADE_SECONDS)
        self.assertAlmostEqual(tail_fade_seconds(0.22), 0.02)
        self.assertEqual(tail_fade_seconds(0.2), 0.0)
        self.assertEqual(tail_fade_seconds(0.1), 0.0)

    def test_05_next_is_silent_may_stop_before_the_last_shot(self):
        plan = tail_fade_plan([4.0, 4.0], [False], has_bed=False)
        self.assertEqual(plan, [0.0, TAIL_FADE_SECONDS])

    def test_06_a_too_short_successor_list_is_refused_not_guessed(self):
        """A missing entry would drop a fade without a word.

        Three shots and one successor: the second shot's successor (the
        third) is unknown, so the fade the second shot owes into a silent
        third would silently not happen. The level would not dip where it
        should — and nothing downstream would say so.
        """
        with self.assertRaises(AssemblyError):
            tail_fade_plan([4.0, 4.0, 4.0], [False], has_bed=False)

    def test_07_a_too_long_successor_list_is_refused(self):
        with self.assertRaises(AssemblyError):
            tail_fade_plan([4.0, 4.0], [False, False, False], has_bed=False)

    def test_08_both_agreed_lengths_are_accepted(self):
        """One entry per shot (the last one unused) and one per shot minus
        the last are both right; anything else is not."""
        self.assertEqual(tail_fade_plan([4.0, 4.0], [False], has_bed=False),
                         [0.0, TAIL_FADE_SECONDS])
        self.assertEqual(tail_fade_plan([4.0, 4.0], [False, False], has_bed=False),
                         [0.0, TAIL_FADE_SECONDS])


class TestTheJoinUsesEachShotOwnLength(unittest.TestCase):
    """The fade's start is measured from the END of that shot's own track.

    The length travels with the fade, so a length belonging to another shot
    cannot be used: the ramp would land in the wrong place, or past the end
    of a shorter track, where the fade is silently no fade at all.
    """

    def test_00_the_start_comes_from_that_shots_own_length(self):
        graph = audio_concat_graph([(4.0, 0.04), (1.0, 0.04)], 2)
        self.assertIn("[0:a]afade=t=out:st=3.960:d=0.040", graph)
        self.assertIn("[1:a]afade=t=out:st=0.960:d=0.040", graph)

    def test_01_a_shot_with_no_fade_is_left_alone(self):
        graph = audio_concat_graph([(4.0, 0.0), (1.0, 0.04)], 2)
        self.assertIn("[0:a]anull[a0]", graph)
        self.assertIn("[1:a]afade=t=out:st=0.960:d=0.040", graph)


class TestThePlanMustCoverEveryClip(unittest.TestCase):
    """The plan has to cover every clip the film joins.

    ffmpeg's own backstop is one-sided: a graph that references fewer tracks
    than the command feeds it is ACCEPTED (exit 0, empty stderr) and the
    extra track's audio is silently dropped — so the mismatch has to be
    refused here, where the graph is built.
    """

    def test_00_a_plan_that_covers_fewer_clips_is_refused(self):
        with self.assertRaises(AssemblyError):
            audio_concat_graph([(4.0, 0.0)], 2)

    def test_01_a_plan_that_covers_more_clips_is_refused(self):
        with self.assertRaises(AssemblyError):
            audio_concat_graph([(4.0, 0.0), (4.0, 0.0)], 1)

    def test_02_a_plan_that_covers_every_clip_is_accepted(self):
        self.assertEqual(audio_concat_graph([(4.0, 0.0)], 1),
                         "[0:a]concat=n=1:v=0:a=1[aout]")


class TestAudioConcatGraph(unittest.TestCase):
    def test_00_without_a_fade_it_is_the_plain_join(self):
        self.assertEqual(audio_concat_graph([(4.0, 0.0), (4.0, 0.0)], 2),
                         "[0:a][1:a]concat=n=2:v=0:a=1[aout]")

    def test_01_only_the_planned_shot_is_faded_on_its_own_clock(self):
        graph = audio_concat_graph([(4.0, 0.0), (6.0, 0.04)], 2)
        self.assertEqual(graph,
                         "[0:a]anull[a0];"
                         "[1:a]afade=t=out:st=5.960:d=0.040[a1];"
                         "[a0][a1]concat=n=2:v=0:a=1[aout]")

    def test_02_a_short_shot_fades_from_its_own_length(self):
        graph = audio_concat_graph([(0.22, 0.02)], 1)
        self.assertIn("afade=t=out:st=0.200:d=0.020", graph)


class TestTheJoinCarriesThePlan(unittest.TestCase):
    """End to end with real ffmpeg: two 1 s tone clips joined by the graph."""

    def _joined(self, d, shot_fades):
        from tests.helpers import make_test_clip
        a = make_test_clip(os.path.join(d, "a.mp4"), seconds=1.0, w=64, h=64,
                           with_audio=True)
        b = make_test_clip(os.path.join(d, "b.mp4"), seconds=1.0, w=64, h=64,
                           with_audio=True)
        res = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-i", a, "-i", b,
             "-filter_complex", audio_concat_graph(shot_fades, 2),
             "-map", "[aout]", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"],
            stdout=subprocess.PIPE, check=True, timeout=120)
        samples = array.array("f")
        samples.frombytes(res.stdout)
        return samples

    def _plan(self, has_bed):
        return [(1.0, fade) for fade in
                tail_fade_plan([1.0, 1.0], [False], has_bed=has_bed)]

    def test_00_no_fade_the_cut_is_continuous(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._joined(d, self._plan(has_bed=False))
            # Outgoing side, right before the cut, against its own earlier level.
            drop = _rms_db(s, 0.90, 0.96) - _rms_db(s, 0.96, 1.0)
            self.assertLess(drop, 1.5,
                            f"the outgoing track dips {drop:.1f} dB before the cut")
            # Incoming side: at level from its first samples.
            self.assertLess(abs(_rms_db(s, 1.0, 1.04) - _rms_db(s, 0.90, 0.96)), 1.5)

    def test_01_with_a_fade_the_tail_ramps_down(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._joined(d, self._plan(has_bed=True))
            drop = _rms_db(s, 0.90, 0.96) - _rms_db(s, 0.99, 1.0)
            self.assertGreater(drop, 10.0,
                               f"the planned fade is not in the join (drop {drop:.1f} dB)")


if __name__ == "__main__":
    unittest.main()
