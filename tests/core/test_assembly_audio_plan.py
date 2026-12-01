"""The film's audio plan is derived from the FILM, not from any one shot.

`core.assembly.timeline.assembly_audio_plan` is where the assembly reads
its two facts: the bed the timeline declares, and whether the shot AFTER a
given shot is silent by design. The second one is an off-by-one waiting to
happen — the successor list is the shots AFTER the first one, not the shots
themselves and not the ones before — and an off-by-one there fades the wrong
shot, which is the hole this engine measured on a real film (-17.3 -> -35.2
-> -25.5 dBFS over 7.940-8.150 s) and which the whole-film `seam_audio_hole`
gate only finds once the film has been rendered.

The plan also carries each shot's own LENGTH beside its own fade: the fade
starts at `seconds - fade` inside that shot's track, so a length belonging
to another shot would move the ramp, or push it past the end of a shorter
track, where the fade is silently no fade at all.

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
SHORT_FRAMES = 90
SHORT_SECONDS = SHORT_FRAMES / FPS


def _shot(sid, audible=True, bgm=None, frames=FRAMES):
    """A shot spec: audible (it declares a soundtrack) or silent by design."""
    spec = {"id": sid,
            "canvas": {"w": 1920, "h": 1080},
            "fps": FPS,
            "durationInFrames": frames,
            "layers": []}
    if audible:
        spec["audio"] = {"voiceover": "A line of narration."}
    if bgm is not None:
        spec.setdefault("audio", {})["bgm"] = bgm
    return spec


def _plan(tl, shots):
    """The plan for shots given as (spec, seconds) pairs."""
    return assembly_audio_plan(tl, shots)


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
        """A shot's own soundtrack is that shot's business, not the film's.

        The fixture is a shot that declares its OWN `audio.bgm` — a shot with
        a voiceover would not prove the rule, because a voiceover is not a
        bed and nothing would read it as one.
        """
        tl = {"bgm": ""}
        plan = _plan(tl, [(_shot("shot-a", bgm="bed.wav"), SECONDS),
                          (_shot("shot-b"), SECONDS)])
        self.assertFalse(plan["has_bed"],
                         "a shot that declares its own bgm does not make a bed")
        self.assertEqual(plan["shot_fades"],
                         [(SECONDS, 0.0), (SECONDS, TAIL_FADE_SECONDS)],
                         "no bed means the cut between two audible shots is left alone")


class TestTheAssemblyAudioPlan(unittest.TestCase):
    """The plan: the bed, and every shot's tail fade."""

    def test_00_no_bed_and_two_audible_shots_leave_the_cut_alone(self):
        plan = _plan({}, [(_shot("shot-a"), SECONDS), (_shot("shot-b"), SECONDS)])
        self.assertFalse(plan["has_bed"])
        self.assertEqual(plan["shot_fades"],
                         [(SECONDS, 0.0), (SECONDS, TAIL_FADE_SECONDS)],
                         "a cut between two audible shots with no bed must not fade")

    def test_01_a_bed_carries_every_cut(self):
        plan = _plan({"bgm": "assets/bed.wav"},
                     [(_shot("shot-a"), SECONDS), (_shot("shot-b"), SECONDS)])
        self.assertTrue(plan["has_bed"])
        self.assertEqual(plan["shot_fades"],
                         [(SECONDS, TAIL_FADE_SECONDS)] * 2)

    def test_02_the_successor_is_the_shot_AFTER_this_one(self):
        """The alignment: `next_is_silent[i]` describes shot i+1, not shot i."""
        plan = _plan({}, [(_shot("shot-a"), SECONDS),
                          (_shot("shot-b", audible=False), SECONDS)])
        self.assertEqual(plan["next_is_silent"], [True],
                         "the second shot is the silent one")
        self.assertEqual(plan["shot_fades"],
                         [(SECONDS, TAIL_FADE_SECONDS),
                          (SECONDS, TAIL_FADE_SECONDS)],
                         "the shot before a silent-by-design shot fades into it")

    def test_03_the_alignment_is_not_read_one_shot_early_or_late(self):
        """The counter-proof for the off-by-one.

        With the successors read as the shots themselves the silent shot
        would fade its own tail; read as the shots before, the audible shot
        would not fade at all. Both are wrong, and both must show up here.
        """
        plan = _plan({}, [(_shot("shot-a"), SECONDS),
                          (_shot("shot-b", audible=False), SECONDS)])
        self.assertNotEqual(plan["next_is_silent"], [False],
                            "the successor list must not describe the shot itself")
        self.assertNotEqual(plan["next_is_silent"], [],
                            "the successor list must not stop before the last shot")

    def test_04_the_last_shot_fades_even_without_a_bed(self):
        """Nothing follows it: the fade keeps the film from stopping on a click."""
        plan = _plan({}, [(_shot("shot-a"), SECONDS)])
        self.assertEqual(plan["shot_fades"], [(SECONDS, TAIL_FADE_SECONDS)])

    def test_05_a_short_shot_never_fades_more_than_it_has(self):
        plan = _plan({}, [(_shot("shot-a", frames=6), 6 / FPS)])
        self.assertEqual(plan["shot_fades"], [(6 / FPS, 0.0)])


class TestEachShotCarriesItsOwnLength(unittest.TestCase):
    """A shot's length belongs to that shot, not to the shot before it."""

    def test_00_the_length_travels_with_its_own_shot(self):
        plan = _plan({}, [(_shot("shot-a", frames=FRAMES), SECONDS),
                          (_shot("shot-b", frames=SHORT_FRAMES), SHORT_SECONDS)])
        self.assertEqual(plan["shot_fades"],
                         [(SECONDS, 0.0), (SHORT_SECONDS, TAIL_FADE_SECONDS)])

    def test_01_shots_of_different_lengths_fade_on_their_own_clocks(self):
        """Two shots, two lengths, two different fade windows.

        The fade starts at `seconds - fade` inside that shot's own track, so
        the short shot's fade must start at its own end, not at the long
        shot's.
        """
        plan = _plan({}, [(_shot("shot-a"), SECONDS), (_shot("shot-b"), SHORT_SECONDS)])
        self.assertEqual([round(s - f, 6) for s, f in plan["shot_fades"]],
                         [SECONDS, SHORT_SECONDS - TAIL_FADE_SECONDS])


class TestThePlanRefusesAMismatchedFilm(unittest.TestCase):
    """The plan is refused when the film does not line up with itself."""

    def test_00_the_successor_list_is_derived_not_supplied(self):
        """The list is built from the shots, so it cannot be too short."""
        plan = _plan({}, [(_shot("shot-a"), SECONDS), (_shot("shot-b"), SECONDS)])
        self.assertEqual(len(plan["next_is_silent"]), 1,
                         "one successor for the first shot; the last has none")

    def test_01_a_silent_successor_is_read_through_the_sentinel(self):
        """`audio.bgm: "none"` means the shot is silent BY DESIGN."""
        silent = _shot("shot-b")
        silent["audio"] = {"bgm": "none"}
        plan = _plan({}, [(_shot("shot-a"), SECONDS), (silent, SECONDS)])
        self.assertEqual(plan["next_is_silent"], [True])


if __name__ == "__main__":
    unittest.main()
