"""The film's audio plan is derived from the FILM, not from any one shot.

`core.assembly.timeline.assembly_audio_plan` is where the assembly reads
its two facts: the bed the timeline declares, and whether the shot AFTER a
given shot is silent by design. The second one is an off-by-one waiting to
happen — the successor list is `specs[1:]`, not `specs` and not `specs[:-1]`
— and an off-by-one there fades the wrong shot, which is the hole this
engine measured on a real film (-17.3 -> -35.2 -> -25.5 dBFS over
7.940-8.150 s) and which the whole-film `seam_audio_hole` gate only finds
once the film has been rendered.

The wiring is pinned where it happens in
`tests/pipeline/test_assembly_audio_plan.py`; here the derivation itself is
pinned, so the plan cannot drift without one of the two suites noticing.
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, ROOT)

from core.assembly.timeline import (  # noqa: E402
    AssemblyError,
    TAIL_FADE_SECONDS,
    assembly_audio_plan,
    timeline_bgm,
    timeline_has_bed,
)

FPS = 30
FRAMES = 150
SECONDS = FRAMES / FPS


def _shot(sid, audible=True):
    """A shot spec: audible (it declares a soundtrack) or silent by design."""
    spec = {"id": sid,
            "canvas": {"w": 1920, "h": 1080},
            "fps": FPS,
            "durationInFrames": FRAMES,
            "layers": []}
    if audible:
        spec["audio"] = {"voiceover": "A line of narration."}
    return spec


class TestTheTimelineBed(unittest.TestCase):
    """The bed is the TIMELINE's own `bgm` — never a shot's."""

    def test_00_a_declared_bgm_is_a_bed(self):
        self.assertEqual(timeline_bgm({"bgm": "assets/bed.wav"}), "assets/bed.wav")
        self.assertTrue(timeline_has_bed({"bgm": "assets/bed.wav"}))

    def test_01_the_none_sentinel_is_no_bed(self):
        self.assertEqual(timeline_bgm({"bgm": "none"}), "")
        self.assertFalse(timeline_has_bed({"bgm": "none"}))

    def test_02_an_absent_or_blank_bgm_is_no_bed(self):
        for tl in ({}, {"bgm": ""}, {"bgm": "   "}, {"bgm": None}):
            with self.subTest(bgm=tl.get("bgm")):
                self.assertFalse(timeline_has_bed(tl))

    def test_03_the_bed_is_read_from_the_timeline_not_a_shot(self):
        """A shot's own soundtrack is that shot's business, not the film's."""
        tl = {"bgm": ""}
        plan = assembly_audio_plan(tl, [_shot("shot-a"), _shot("shot-b")],
                                   [SECONDS, SECONDS])
        self.assertFalse(plan["has_bed"],
                         "a shot that carries sound does not make a bed")


class TestTheAssemblyAudioPlan(unittest.TestCase):
    """The plan: the bed, and every shot's tail fade."""

    def test_00_no_bed_and_two_audible_shots_leave_the_cut_alone(self):
        plan = assembly_audio_plan({}, [_shot("shot-a"), _shot("shot-b")],
                                   [SECONDS, SECONDS])
        self.assertFalse(plan["has_bed"])
        self.assertEqual(plan["fades"], [0.0, TAIL_FADE_SECONDS],
                         "a cut between two audible shots with no bed must not fade")

    def test_01_a_bed_carries_every_cut(self):
        plan = assembly_audio_plan({"bgm": "assets/bed.wav"},
                                   [_shot("shot-a"), _shot("shot-b")],
                                   [SECONDS, SECONDS])
        self.assertTrue(plan["has_bed"])
        self.assertEqual(plan["fades"], [TAIL_FADE_SECONDS] * 2)

    def test_02_the_successor_is_the_shot_AFTER_this_one(self):
        """The alignment: `next_is_silent[i]` describes shot i+1, not shot i."""
        plan = assembly_audio_plan({}, [_shot("shot-a"), _shot("shot-b", audible=False)],
                                   [SECONDS, SECONDS])
        self.assertEqual(plan["next_is_silent"], [True],
                         "the second shot is the silent one")
        self.assertEqual(plan["fades"], [TAIL_FADE_SECONDS, TAIL_FADE_SECONDS],
                         "the shot before a silent-by-design shot fades into it")

    def test_03_the_alignment_is_not_read_one_shot_early_or_late(self):
        """The counter-proof for the off-by-one.

        With the successors read as `specs` (the shot itself) the silent shot
        would fade its own tail; read as `specs[:-1]` (the shot before) the
        audible shot would not fade at all. Both are wrong, and both must
        show up here.
        """
        plan = assembly_audio_plan({}, [_shot("shot-a"), _shot("shot-b", audible=False)],
                                   [SECONDS, SECONDS])
        self.assertNotEqual(plan["next_is_silent"], [False],
                            "the successor list must not describe the shot itself")
        self.assertNotEqual(plan["next_is_silent"], [],
                            "the successor list must not stop before the last shot")

    def test_04_the_last_shot_fades_even_without_a_bed(self):
        """Nothing follows it: the fade keeps the film from stopping on a click."""
        plan = assembly_audio_plan({}, [_shot("shot-a")], [SECONDS])
        self.assertEqual(plan["fades"], [TAIL_FADE_SECONDS])

    def test_05_a_short_shot_never_fades_more_than_it_has(self):
        plan = assembly_audio_plan({}, [_shot("shot-a")], [0.1])
        self.assertEqual(plan["fades"], [0.0])


class TestThePlanRefusesAMismatchedFilm(unittest.TestCase):
    """The plan is refused when the film does not line up with itself."""

    def test_00_one_length_per_shot_is_required(self):
        with self.assertRaises(AssemblyError):
            assembly_audio_plan({}, [_shot("shot-a"), _shot("shot-b")], [SECONDS])

    def test_01_the_successor_list_is_derived_not_supplied(self):
        """The list is built from the specs, so it cannot be too short."""
        plan = assembly_audio_plan({}, [_shot("shot-a"), _shot("shot-b")],
                                   [SECONDS, SECONDS])
        self.assertEqual(len(plan["next_is_silent"]), 1,
                         "one successor for the first shot; the last has none")


if __name__ == "__main__":
    unittest.main()
