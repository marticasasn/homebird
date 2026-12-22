import json
import unittest
from queue import Queue
from unittest.mock import patch

from homebird.channels.web import Handler
from homebird.channels.video_http import interval
from homebird.core.video import engine
from homebird.core.video.plan import OUTPUT
from homebird.core.web_video import Videos
from tests import test_web


class VideoWeb(unittest.TestCase):
    setUp = test_web.WebTests.setUp
    pair = test_web.WebTests.pair
    process = test_web.WebTests.process
    call = test_web.WebTests.call

    def project(self, post=False):
        self.pair()
        values = {"language": "es"}
        if post:
            self.call("/api/studio/clients", "POST", {"name": "Taller"})
            self.call("/api/studio/posts", "POST", {"client_id": 1, "type": "reel"})
            values["post_id"] = 1
        self.call("/api/video", "POST", values)
        self.path = "/api/video/1"
        self.call(self.path+"/files", "POST", {"size": 6})
        self.video = self.web.api.video
        self.queue = Queue()
        self.video.dispatch = self.queue.put

    def chunk(self, offset, raw, status=200, csrf="1", number=1, declared=None):
        headers = (f"POST {self.path}/files/{number}/{offset} HTTP/1.1\r\nHost: {self.host}\r\n"
                   f"Origin: http://{self.host}\r\nCookie: {self.cookie}\r\nX-Homebird: {csrf}\r\n"
                   "Content-Type: application/octet-stream\r\n"
                   f"Content-Length: {declared or len(raw)}\r\n\r\n")
        sock = test_web.Socket(headers.encode()+raw)
        Handler(sock, ("local", 0), self.server)
        self.assertEqual(int(sock.output.getvalue().split()[1]), status)

    def test_full_part_after_restart(self):
        self.project()
        with patch("shutil.disk_usage") as usage:
            usage.return_value.free = 0
            self.chunk(0, b"abc", 507)
        folder = next(self.video.root.iterdir())
        (folder/"1.part").write_bytes(b"abcdef")
        self.assertEqual(self.call(self.path)["files"][0]["offset"], 5)
        with patch.object(engine, "probe", return_value={"duration": 2}):
            self.chunk(5, b"g")
        self.assertEqual((folder/"1").read_bytes(), b"abcdeg")

    def test_resume(self):
        self.project()
        self.chunk(0, b"abc", 403, csrf="0")
        self.chunk(0, b"abc", 413, declared=9 << 20)
        self.chunk(0, b"abc", 400, declared=5)
        self.assertEqual(self.call(self.path)["files"][0]["offset"], 3)
        self.chunk(0, b"abc", 409)
        with patch.object(engine, "probe", side_effect=ValueError):
            self.chunk(3, b"def", 422)
        self.assertEqual(self.call(self.path)["files"][0]["offset"], 0)
        self.cookie = ""
        self.chunk(0, b"abc", 401)

    def draft(self, post=False):
        self.project(post)
        with patch.object(engine, "probe", return_value={"duration": 2}):
            self.chunk(0, b"abcdef")

        def fake(files, dest, **kw):
            self.assertEqual(kw["language"], "es")
            dest.write_bytes(b"jpeg")
            f = files[0]
            clip = {"file": f, "in": 0, "out": 2, "speed": 1, "focus": [.5, .5]}
            return dict(sources={f: dict(duration=2)}, transcripts={f: [[0, 1, "Hola"]]},
                        plan=dict(clips=[clip], title="", style="white", subtitles=True,
                                  music=None, output=OUTPUT))
        with patch.object(engine, "poster"), patch.object(engine, "draft", fake):
            self.call(self.path+"/analyse", "POST")
            self.queue.get(timeout=3)()
        return self.call(self.path)

    def test_edit(self):
        p = self.draft()
        self.assertEqual(p["state"], "draft")
        self.call(self.path+"/files", "POST", dict(audio=True, size=1))
        with patch.object(engine, "run", return_value=(b"audio", "")):
            self.chunk(0, b"x", number=2)
        music = dict(file="2", volume=.3, ducking=True)
        edit = dict(cues=[dict(file="1", index=0, text="Adiós")], music=music, style="yellow",
                    title="Mar", subtitles=False, clips=[dict(p["plan"]["clips"][0], out=1)])
        result = self.call(self.path, "PATCH", edit)
        self.assertEqual(result["transcripts"]["1"][0][2], "Adiós")
        self.assertEqual(result["plan"]["music"], music)
        self.call(self.path, "PATCH", dict(music=dict(music, file="../otro")), 400)
        self.assertEqual(self.call(self.path+"/undo", "POST")["plan"], p["plan"])

    def test_model(self):
        p = self.draft()
        self.provider.accepts_images = True
        bad = json.dumps(dict(p["plan"], music=dict(file="2", volume=.2, ducking=True)))
        with patch.object(self.provider, "stream", side_effect=[["invalid"], [bad]]) as stream:
            self.call(self.path+"/model", "POST", dict(wish="Recorta"))
            for _ in range(2):
                self.queue.get(timeout=3)()
            self.assertTrue(stream.call_args.kwargs["images"][0].startswith("data:image/jpeg"))
        result = self.call(self.path)
        self.assertEqual(result["error"], "invalid_plan_kept")
        self.assertEqual(result["plan"], p["plan"])
        self.assertEqual(self.web.api.pending, 0)
        self.provider.accepts_images = False
        self.provider.answers = [json.dumps(dict(p["plan"], title="Mar"))]
        self.call(self.path+"/model", "POST", dict(wish="Pon título"))
        self.queue.get(timeout=3)()
        self.assertEqual(self.call(self.path)["plan"]["title"], "Mar")

    def test_cancel_restart_and_range(self):
        self.draft()
        with patch.object(engine, "render", lambda p, path, *args: path.write_bytes(b"abcdef")):
            self.call(self.path+"/render", "POST")
            callback = self.queue.get(timeout=3)
            self.call(self.path+"/preview", "POST", status=409)
            self.call(self.path+"/cancel", "POST")
            callback()
            self.assertEqual(self.call(self.path)["error"], "cancelled")
            self.call(self.path+"/render", "POST")
            self.queue.get(timeout=3)()
            body = self.call(self.path+"/final", extra="Range: bytes=1-3\r\n", status=206)
            self.assertEqual(body, b"bcd")
            self.assertIn("Content-Range: bytes 1-3/6", self.headers)
            self.call(self.path+"/download", extra="Range: bytes=6-\r\n", status=416)
            self.assertEqual(interval("bytes=-2", 6), (4, 5))
            self.call(self.path+"/preview", "POST")
            self.queue.get(timeout=3)
            self.web.api.video = Videos(self.web.api)
            self.assertEqual(self.call(self.path)["error"], "interrupted")

    def test_filters(self):
        caps = dict(ass=False, subtitles=False, loudnorm=False, tonemap=False, zscale=False)
        with patch.object(engine, "filters", return_value=caps):
            p = dict(clips=[dict(file="a")], title="", subtitles=False)
            self.assertEqual(engine.effects(p, {"a": dict(hdr=False)}), ("null", ""))
            with self.assertRaisesRegex(ValueError, "zscale"):
                engine.effects(p, {"a": dict(hdr=True)})
            with self.assertRaisesRegex(ValueError, "ass"):
                engine.effects(dict(p, title="Mar"), {"a": dict(hdr=False)})

    def test_cleanup_and_delete(self):
        self.draft()
        folder, = self.video.root.iterdir()
        self.call(self.path, "PATCH", {"title": "Corte"})
        with patch.object(engine, "render", lambda p, path, *args: path.write_bytes(b"mp4")):
            for action in ("render", "preview", "render", "preview"):
                self.call(self.path+"/"+action, "POST")
                callback = self.queue.get(timeout=3)
                self.call(self.path, "DELETE", status=409)
                callback()
        p = self.call(self.path)
        self.assertEqual(p["bytes"], 16)
        self.assertEqual({f.name for f in folder.glob("*.mp4")}, {p["final"], p["preview"]})
        self.assertEqual((folder/"1").read_bytes(), b"abcdef")
        with self.video.lock:
            self.call(self.path, "DELETE", status=409)
        self.call(self.path, "DELETE")
        self.assertFalse(folder.exists())
        self.assertFalse(self.app.db.execute("SELECT id FROM video_versions").fetchall())
        self.call(self.path, status=404)

    def test_frames_cached_and_deleted(self):
        self.draft()
        folder, = self.video.root.iterdir()
        calls = []

        def fake(file, at, dest):
            calls.append(round(at, 3))
            dest.write_bytes(b"jpeg")
        with patch.object(engine, "frame", fake):
            self.assertEqual(self.get_frame("1/0"), 200)
            self.assertEqual(self.get_frame("1/0"), 200)
            self.assertEqual(self.get_frame("1/15"), 200)
            self.assertEqual(self.get_frame("1/16"), 404)
            self.assertEqual(self.get_frame("2/0"), 404)
        self.assertEqual(calls, [.062, 1.938])
        self.assertTrue((folder/"frame-1-0.jpg").is_file())
        self.assertEqual(self.call(self.path)["bytes"], 6+4+4+4)
        self.call(self.path, "DELETE")
        self.assertFalse(folder.exists())

    def test_frame_failure_is_404_and_leaves_nothing(self):
        self.draft()
        folder, = self.video.root.iterdir()
        with patch.object(engine, "run", side_effect=ValueError("ffmpeg")):
            self.assertEqual(self.get_frame("1/3"), 404)
        self.assertEqual(sorted(x.name for x in folder.iterdir()), sorted(
            x.name for x in folder.iterdir() if not x.name.startswith("frame-")))

    def get_frame(self, tail):
        headers = (f"GET {self.path}/frames/{tail} HTTP/1.1\r\nHost: {self.host}\r\n"
                   f"Cookie: {self.cookie}\r\n\r\n")
        sock = test_web.Socket(headers.encode())
        Handler(sock, ("local", 0), self.server)
        return int(sock.output.getvalue().split()[1])

    def test_link_post_after_creation(self):
        self.with_studio()
        self.draft(post=True)
        self.assertIsNone(self.call(self.path+"/post", "POST", {"post_id": None})["post_id"])
        linked = self.call(self.path+"/post", "POST", {"post_id": 1})
        self.assertEqual((linked["post_id"], linked["client_id"]), (1, 1))
        self.call(self.path+"/post", "POST", {"post_id": 99}, 400)
        self.assertIsNone(self.call(self.path+"/post", "POST", {"post_id": None})["post_id"])
        self.call(self.path+"/post", "POST", {"post_id": "x"}, 400)

    def test_no_delete_through_link(self):
        self.project()
        folder, = self.video.root.iterdir()
        outside = folder.rename(self.video.root.parent/"outside")
        (outside/"original").write_bytes(b"x")
        folder.symlink_to(outside)
        self.call(self.path, "DELETE", status=409)
        self.assertTrue((outside/"original").exists())

    def test_without_dir_fd(self):
        # El camino de Windows, sin descriptores de directorio.
        with patch("homebird.core.web_video.DIR_FD", False):
            self.test_cleanup_and_delete()
            self.test_no_delete_through_link()

    def with_studio(self):
        from pathlib import Path
        from homebird.core.skills import load
        cfg = self.app.cfg
        root = Path(cfg.db_path).parent
        media, export = root/"media", root/"export"
        media.mkdir()
        export.mkdir()
        cfg.skill_options["studio"] = dict(media_dir=str(media), export_dir=str(export))
        self.app = test_web.App(cfg, self.web, self.app.providers, load(["studio"]), self.app.db)
        self.web.api = test_web.API(self.app, self.codes.append)
        return media

    def test_post_shows_its_attached_files(self):
        media = self.with_studio()
        self.pair()
        self.call("/api/studio/clients", "POST", {"name": "Forn"})
        (media/"a.mp4").write_bytes(b"0123456789")
        (media/"b.PNG").write_bytes(b"png")
        (media/"notes.txt").write_bytes(b"no")
        outside = media.parent/"outside.mp4"
        outside.write_bytes(b"private")
        (media/"link.mp4").symlink_to(outside)
        names = ["a.mp4", "b.PNG", "notes.txt", "gone.mp4", "link.mp4", str(outside)]
        self.call("/api/studio/posts", "POST", {"client_id": 1, "type": "reel", "media": names})
        path = "/api/studio/posts/1/media/"
        self.assertEqual(self.call(path+"0"), b"0123456789")
        self.assertIn("video/mp4", self.headers)
        self.assertEqual(self.call(path+"0", status=206, extra="Range: bytes=2-4\r\n"), b"234")
        self.assertEqual(self.call(path+"1"), b"png")
        self.assertIn("image/png", self.headers)
        for index in range(2, 7):
            self.call(path+str(index), status=404)
        self.cookie = "homebird=x"
        self.call(path+"0", status=401)

    def test_attachment_survives(self):
        media = self.with_studio()
        self.draft(post=True)
        with patch.object(engine, "render", lambda p, path, *args: path.write_bytes(b"mp4")):
            self.call(self.path+"/render", "POST")
            self.queue.get(timeout=3)()
        self.call(self.path+"/attach", "POST")
        self.call(self.path, "DELETE")
        name, = self.call("/api/studio/posts/1")["media"]
        self.assertEqual((media/name).read_bytes(), b"mp4")
