import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from homebird.core.video import engine
from homebird.core.video.plan import OUTPUT, captions, cuts, parse_reply, validate


class VideoTests(unittest.TestCase):
    def setUp(self):
        self.clip = {"file": "clip", "in": 0, "out": 2, "focus": [.5, .5], "speed": 1}
        self.plan = dict(clips=[self.clip], output=OUTPUT.copy(), music=None,
                         title="", subtitles=True, style="white")

    def test_validation(self):
        self.assertEqual(parse_reply(json.dumps(self.plan), self.plan, {"clip": 2}), self.plan)
        for key, value in [("file", "other"), ("in", -1), ("out", 3), ("speed", True),
                           ("speed", float("nan")), ("focus", [0, 2]), ("filter", "bad")]:
            with self.assertRaises(ValueError):
                validate(dict(self.plan, clips=[dict(self.clip, **{key: value})]), {"clip": 2})

    def test_model_boundaries(self):
        for change in (dict(music=dict(file="other", volume=.1, ducking=True)),
                       dict(clips=[dict(self.clip, out=3)])):
            with self.assertRaises(ValueError):
                parse_reply(json.dumps(dict(self.plan, **change)), self.plan, {"clip": 4})

    def test_escaping(self):
        self.plan["title"] = "{\\pos(1,1)}\nDialogue: evil"
        result = captions(self.plan, {"clip": [(0, 1, "it's 50%: a,b;[v]")]})
        self.assertNotIn("\\pos", result)
        self.assertEqual(result.count("\nDialogue:"), 2)
        self.assertIn("it's 50%", result)

    def test_cuts(self):
        self.assertEqual(cuts(6, [(1, 3), (4, 4.5)]), [(0, 1.2), (2.8, 6)])
        self.assertEqual(cuts(6, [(0, 6)]), [(0, 6)])
        self.assertEqual(cuts(6, [(0, 2), (4, 6)]), [(1.8, 4.2)])

    @patch.object(engine, "filters", return_value=dict.fromkeys(
        ("zscale", "tonemap", "ass", "subtitles", "loudnorm"), True))
    def test_command(self, filters):
        self.clip["file"] = __file__
        self.plan["title"] = "evil"
        args = engine.command(self.plan, {__file__: dict(audio=False, hdr=True)}, False)
        graph = args[args.index("-filter_complex")+1]
        self.assertIn("tonemap", graph)
        self.assertIn("anullsrc", graph)
        self.assertNotIn("evil", graph)
        self.assertIn("libx264", args)

    @patch("shutil.which", return_value=None)
    def test_missing(self, which):
        with self.assertRaisesRegex(ValueError, "ffmpeg"):
            engine.programs()
        with self.assertRaisesRegex(ValueError, "whisper-cli"):
            engine.transcribe("", "", "")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Falta FFmpeg")
class RenderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def make(self, name, pattern):
        file = self.root/name
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                        pattern, "-t", "1.5", str(file)], check=True)
        return file

    def test_preview(self):
        file = self.make("-a' [x];%.mp4", "testsrc2=s=160x90")
        original = file.read_bytes()
        srt = self.root/"a.srt"
        srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHola")
        project = engine.draft([file], self.root/"sheet.jpg", srt)
        project["plan"]["clips"][0]["speed"] = 1.5
        dest = self.root/"out.mp4"
        with self.assertRaises(InterruptedError):
            engine.render(project, dest, True, cancel=lambda: True)
        with patch("shutil.disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaisesRegex(ValueError, "Espacio"):
                engine.render(project, dest, True)
        progress = []
        info = engine.render(project, dest, True, progress.append)
        self.assertEqual(progress[-1], 1)
        self.assertTrue(info["audio"])
        self.assertAlmostEqual(info["duration"], 1, places=1)
        with self.assertRaises(ValueError):
            engine.render(project, file, True)
        self.assertEqual(original, file.read_bytes())

    def test_concat(self):
        files = [self.make("first.mp4", "color=red:s=90x160"),
                 self.make("second.mp4", "testsrc2=s=160x90")]
        project = engine.draft(files, self.root/"sheet.jpg")
        info = engine.render(project, self.root/"both.mp4", True)
        expected = sum(i["duration"] for i in project["sources"].values())
        self.assertAlmostEqual(info["duration"], expected, delta=1/30)

    def test_black(self):
        file = self.make("black.mp4", "color=black:s=120x160")
        project = engine.draft([file], self.root/"sheet.jpg")
        with self.assertRaisesRegex(ValueError, "negro"):
            engine.render(project, self.root/"out.mp4", True)
