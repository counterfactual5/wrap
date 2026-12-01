"""The assembly's own wiring: the bed, and which shot's tail fades.

`pipeline.assemble_timeline` decides, per shot, whether its tail fades when
the film is joined. That decision belongs to the FILM, not to a shot: a fade
is only right where something else carries the sound through the cut — a bed
under the whole timeline, or a next shot that is silent by design. A fade on
the WRONG shot dips to silence at a cut and comes back up at the next one,
which is the hole this engine measured on a real film (-17.3 -> -35.2 ->
-25.5 dBFS over 7.940-8.150 s) and which the whole-film `seam_audio_hole`
gate only finds once the film has been rendered.

The shots here are deliberately of DIFFERENT lengths. With equal lengths a
borrowed length is indistinguishable from the right one, so the pairing
"this shot's length, this shot's fade" would be unguarded: the fade's start
is measured from the end of that shot's own track, and a length belonging to
another shot would move the ramp — or push it past the end of a shorter
track, where the fade is silently no fade at all.

So the wiring is pinned here, at the layer that makes it: these tests drive
the real assembly (ffmpeg mocked) and read the filter graph it hands to
ffmpeg. A mis-wired plan — the successors read as the shots before, the bed
read from somewhere else, a length read from another shot — fails here
instead of on a rendered film.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.path.insert(0, ROOT)

import pipeline  # noqa: E402
from tests.helpers import preserve_manifest  # noqa: E402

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


def _fake_loudnorm(input_args, filter_flag, base_filter, target_duration, out_path, **kwargs):
    """The mastering step, faked: it only has to leave an audio file."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(b"\0" * 16)
    return {"integrated_lufs": -16.0, "true_peak_dbfs": -1.5, "mode": "linear"}


class _FakeFfmpeg:
    """Stands in for ffmpeg: records the filter graphs, writes the outputs."""

    def __init__(self):
        self.graphs = []

    def run(self, cmd, *args, **kwargs):
        if cmd[0] == "ffprobe":
            return subprocess.CompletedProcess(
                cmd, 0,
                '{"streams": [{"codec_type": "video"}, {"codec_type": "audio"}]}', "")
        if "-filter_complex" in cmd:
            self.graphs.append(cmd[cmd.index("-filter_complex") + 1])
        out = cmd[-1]
        if isinstance(out, str) and os.path.splitext(out)[1] in (".mp4", ".m4a", ".wav"):
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(b"\0" * 16)
        return subprocess.CompletedProcess(cmd, 0, "", "")


class TestTheAssemblyPlanIsWired(unittest.TestCase):
    """The plan the assembly builds, read off the filter graph it hands to ffmpeg."""

    def _assemble(self, specs, tl_extra=None):
        """Assemble a timeline of these specs; return the audio filter graph."""
        tmp = tempfile.mkdtemp(prefix="wrap-assembly-")
        self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "build"), exist_ok=True)
        os.makedirs(os.path.join(tmp, ".tmp"), exist_ok=True)
        shots = []
        for spec in specs:
            path = os.path.join(tmp, f"{spec['id']}.poster.json")
            with open(path, "w") as f:
                json.dump(spec, f)
            # The rendered shot the assembly picks up (no rebuild in a test).
            with open(os.path.join(tmp, "build", f"{spec['id']}.mp4"), "wb") as f:
                f.write(b"\0" * 16)
            shots.append({"spec": path, "beat": "hook", "reason": "test"})

        tl = {"id": "assembly-plan", "shots": shots}
        tl.update(tl_extra or {})

        fake = _FakeFfmpeg()
        with preserve_manifest():
            with mock.patch.object(pipeline, "ROOT", tmp), \
                    mock.patch("subprocess.run", fake.run), \
                    mock.patch.object(pipeline, "gate_full_video", return_value=("", 0)), \
                    mock.patch("core.audio.integrity.verify_audio", side_effect=lambda p: p), \
                    mock.patch("core.audio.run_two_pass_loudnorm", side_effect=_fake_loudnorm):
                pipeline.assemble_timeline(tl, os.path.join("build", "out.mp4"))
        self.assertEqual(len(fake.graphs), 1,
                         "the assembly must build exactly one audio filter graph")
        return fake.graphs[0]

    def test_00_no_bed_and_two_audible_shots_leave_the_cut_alone(self):
        """The measured case: two shots that carry sound, nothing under them.

        A fade at that cut IS the hole (the level drops to silence and comes
        back up), so the graph must not fade the first shot's tail.
        """
        graph = self._assemble([_shot("shot-a"), _shot("shot-b")])
        self.assertNotIn("[0:a]afade", graph,
                         "a cut between two audible shots with no bed must not fade")
        self.assertEqual(graph.count("afade"), 1,
                         f"only the film's last shot may fade: {graph}")

    def test_01_the_last_shot_always_fades(self):
        """Nothing follows it: the fade keeps the film from stopping on a click."""
        graph = self._assemble([_shot("shot-a"), _shot("shot-b")])
        self.assertIn(f"[1:a]afade=t=out:st={SECONDS - 0.04:.3f}:d=0.040", graph)

    def test_02_a_bed_under_the_timeline_carries_every_cut(self):
        """The bed is the timeline's own `bgm`: it lies under every shot."""
        tmp = tempfile.mkdtemp(prefix="wrap-bed-")
        self.addCleanup(shutil.rmtree, tmp, True)
        bed = os.path.join(tmp, "bed.wav")
        with open(bed, "wb") as f:
            f.write(b"\0" * 16)
        graph = self._assemble([_shot("shot-a"), _shot("shot-b")], tl_extra={"bgm": bed})
        self.assertIn("[0:a]afade", graph,
                      "a bed under the film carries the sound through every cut")
        self.assertEqual(graph.count("afade"), 2, f"both cuts fade under a bed: {graph}")

    def test_03_a_silent_next_shot_makes_the_fade_a_fade(self):
        """The successor decides: a silent next shot turns the cut into a fade.

        This is the alignment of the successor list. Read one shot early or
        late (the successors as the shots before, say) and this fade lands on
        the wrong shot — on a cut where the next shot carries sound, which is
        exactly the hole.
        """
        graph = self._assemble([_shot("shot-a"), _shot("shot-b", audible=False)])
        self.assertIn("[0:a]afade", graph,
                      "the shot before a silent-by-design shot must fade into it")
        self.assertEqual(graph.count("afade"), 2, f"both tails fade here: {graph}")

    def test_04_the_successor_is_the_shot_AFTER_this_one(self):
        """The counter-proof for the alignment: the silent shot is the SECOND one.

        Its predecessor fades (the cut leads into silence) and the silent shot
        itself only fades as the film's end.
        """
        graph = self._assemble([_shot("shot-a", audible=False), _shot("shot-b")])
        self.assertNotIn("[0:a]afade", graph,
                         "a silent shot followed by an audible one must not fade: "
                         "the next shot carries sound, so a fade there is a hole")
        self.assertEqual(graph.count("afade"), 1, f"only the last shot fades: {graph}")

    def test_05_no_bed_is_read_as_no_bed(self):
        """The engine's own "none" sentinel means no bed, so no cut is covered."""
        graph = self._assemble([_shot("shot-a"), _shot("shot-b")],
                               tl_extra={"bgm": "none"})
        self.assertNotIn("[0:a]afade", graph,
                         "timeline bgm 'none' is no bed, so the cut must not fade")

    def test_06_a_shot_with_its_own_bgm_does_not_make_a_bed(self):
        """The bed is the TIMELINE's. A shot that declares its own `audio.bgm`
        is that shot's business — the fixture has to be such a shot, or the
        rule is not being tested at all."""
        graph = self._assemble([_shot("shot-a", bgm="bed.wav"), _shot("shot-b")])
        self.assertNotIn("[0:a]afade", graph,
                         "a shot's own bgm must not make a bed for the film")
        self.assertEqual(graph.count("afade"), 1, f"only the last shot fades: {graph}")


class TestEachShotFadesFromItsOwnLength(unittest.TestCase):
    """A shot's fade starts at the end of that shot's OWN track."""

    def _graph(self, shots):
        tmp = tempfile.mkdtemp(prefix="wrap-length-")
        self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "build"), exist_ok=True)
        os.makedirs(os.path.join(tmp, ".tmp"), exist_ok=True)
        timeline_shots = []
        for spec in shots:
            path = os.path.join(tmp, f"{spec['id']}.poster.json")
            with open(path, "w") as f:
                json.dump(spec, f)
            with open(os.path.join(tmp, "build", f"{spec['id']}.mp4"), "wb") as f:
                f.write(b"\0" * 16)
            timeline_shots.append({"spec": path, "beat": "hook", "reason": "test"})
        tl = {"id": "length-plan", "shots": timeline_shots}
        fake = _FakeFfmpeg()
        with preserve_manifest():
            with mock.patch.object(pipeline, "ROOT", tmp), \
                    mock.patch("subprocess.run", fake.run), \
                    mock.patch.object(pipeline, "gate_full_video", return_value=("", 0)), \
                    mock.patch("core.audio.integrity.verify_audio", side_effect=lambda p: p), \
                    mock.patch("core.audio.run_two_pass_loudnorm", side_effect=_fake_loudnorm):
                pipeline.assemble_timeline(tl, os.path.join("build", "out.mp4"))
        return fake.graphs[0]

    def test_00_the_last_shot_fades_from_its_own_end(self):
        """Two shots of different lengths.

        The last shot is the SHORT one, so its ramp must start at the end of
        a three-second track — not at the end of the five-second track
        before it, and not past the end of its own track (where the fade
        would silently be no fade at all).
        """
        graph = self._graph([_shot("shot-a", frames=FRAMES),
                             _shot("shot-b", frames=SHORT_FRAMES)])
        self.assertIn(f"[1:a]afade=t=out:st={SHORT_SECONDS - 0.04:.3f}:d=0.040",
                      graph)
        self.assertNotIn(f"[1:a]afade=t=out:st={SECONDS - 0.04:.3f}:d=0.040",
                         graph)
        self.assertNotIn("[0:a]afade", graph,
                         "the first shot is followed by an audible one, so that "
                         f"cut must not fade either: {graph}")

    def test_01_a_fading_shot_uses_its_own_length_too(self):
        """The first shot fades into a silent second one — on its own clock."""
        graph = self._graph([_shot("shot-a", frames=SHORT_FRAMES),
                             _shot("shot-b", audible=False, frames=FRAMES)])
        self.assertIn(f"[0:a]afade=t=out:st={SHORT_SECONDS - 0.04:.3f}:d=0.040",
                      graph)


if __name__ == "__main__":
    unittest.main()
