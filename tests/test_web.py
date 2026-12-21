import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from homebird.channels.base import Inbound
from homebird.channels.web import Handler, Web, origins
from homebird.core import db
from homebird.core.app import App
from homebird.core.config import Config
from homebird.core.web import API, MAX_IMAGE
from homebird.providers.fake import FakeProvider


class Socket:
    def __init__(self, data):
        self.data, self.output = data, io.BytesIO()

    def settimeout(self, value):
        pass

    def makefile(self, mode, size):
        return io.BytesIO(self.data)

    def sendall(self, data):
        self.output.write(data)


class WebTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        cfg = Config(db_path=str(Path(folder.name) / "test.db"), allowed_users=[1, 2],
                     routes=[{"provider": "fake"}])
        self.web = Web(cfg)
        self.now, self.codes, self.cookie = 100, [], ""
        self.provider = FakeProvider()
        conn = db.connect(cfg.db_path)
        self.addCleanup(conn.close)
        self.app = App(cfg, self.web, {"fake": self.provider}, {}, conn, clock=lambda: self.now)
        self.web.api = API(self.app, self.codes.append)
        self.web.submit = self.web.process
        self.remote = "https://private.example"
        self.server = SimpleNamespace(channel=self.web, origins=origins(8765, self.remote))
        self.host = "127.0.0.1:8765"

    def call(self, path, method="GET", data=None, status=200, csrf="1", origin=None, extra=""):
        body = json.dumps(data).encode() if data is not None else b""
        origin = origin or self.server.origins.get(self.host, "")
        headers = (f"{method} {path} HTTP/1.1\r\nHost: {self.host}\r\nOrigin: {origin}\r\n"
                   f"Cookie: {self.cookie}\r\nX-Homebird: {csrf}\r\n{extra}"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
        sock = Socket(headers.encode() + body)
        Handler(sock, ("local", 0), self.server)
        head, body = sock.output.getvalue().split(b"\r\n\r\n", 1)
        self.headers = head.decode()
        self.assertEqual(int(head.split()[1]), status)
        self.assertIn("default-src 'none'", self.headers)
        return json.loads(body) if "application/json" in self.headers else body

    def pair(self):
        result = self.call("/api/pair", "POST", {"code": self.codes[-1]})
        self.cookie = self.headers.split("Set-Cookie: ")[1].split(";")[0]
        self.assertIn("SameSite=Strict", self.headers)
        self.assertIn("HttpOnly", self.headers)
        return result["id"]

    def test_device(self):
        self.call("/api/tasks", status=401)
        device = self.pair()
        self.assertNotIn("; Secure", self.headers)
        row = self.app.db.execute("SELECT digest FROM devices").fetchone()
        self.assertNotEqual(row[0], self.cookie.split("=")[1])
        self.assertEqual(self.call("/api/devices")[0]["id"], device)
        self.assertEqual(self.call("/api/tasks"), [])
        self.call(f"/api/devices/{device}", "DELETE")
        self.call("/api/tasks", status=401)

    def test_proxy_host_and_csrf(self):
        self.host = "other.example"
        self.call("/", status=403)
        self.host = "private.example"
        self.call("/", extra="Host: other.example\r\n", status=403)
        self.call("/api/pair", "POST", {}, 403, csrf="")
        self.pair()
        self.assertIn("; Secure", self.headers)
        for method in ("POST", "PATCH", "DELETE"):
            self.call("/api/threads", method, {}, 403, origin="https://other.example")
            self.call("/api/threads", method, {}, 403, csrf="")
        with self.assertRaises(ValueError):
            origins(8765, "http://private.example")

    def test_expired_reused_rate(self):
        code = {"code": self.codes[-1]}
        self.pair()
        self.call("/api/pair", "POST", code, 403)
        self.now += 600
        for _ in range(5):
            self.call("/api/pair", "POST", {"code": self.codes[-1]}, 403)
        self.call("/api/pair", "POST", code, 429)

    def test_threads_stream(self):
        self.pair()
        self.assertEqual(self.call("/api/threads", "POST"), {"id": 1})
        thread = "/api/threads/1"
        self.call(thread, "PATCH", {"title": "Trabajo"})
        self.assertEqual(self.call("/api/threads")[0]["title"], "Trabajo")
        path = thread + "/messages"
        self.provider.stream = lambda prompt, model: iter(["a", "b"])
        body = self.call(path, "POST", {"text": "hola"})
        self.assertIn("text/event-stream", self.headers)
        self.assertEqual(body.count(b"event: delta"), 2)
        self.assertIn(b"event: done", body)
        self.assertEqual(self.call(path)[1]["text"], "ab")
        self.call(thread, "DELETE")
        self.call(path, status=404)
        self.assertEqual(self.call("/api/threads"), [])

    def test_images_fallback_and_limits(self):
        self.pair()
        self.call("/api/threads", "POST")
        path = "/api/threads/1/messages"

        def send(raw, status=200):
            return self.call(path, "POST", {"text": "hola", "image": base64.b64encode(raw).decode()}, status)

        for raw in (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF0000WEBP", b"0000ftypheic"):
            self.assertIn(b"echo: hola", send(raw))
            image = self.call(path)[-2]["image"]
            self.assertEqual(self.call("/api/images/" + image), raw)
        send(b"html", 415)
        send(b"x" * (MAX_IMAGE + 1), 413)
        self.call("/api/threads", "POST", {"title": "a" * 70000}, 413)
        for bad in ("../test.db", "%2e%2e/test.db", "/etc/passwd"):
            self.call("/api/images/" + bad, status=404)
        self.call("/api/threads/1", "DELETE")
        self.assertFalse(list(self.web.api.folder.iterdir()))

    def test_ownership(self):
        ap = self.app.approvals
        execute = self.app.execute = Mock(return_value="ok")
        other = ap.propose("s", "a", {}, "privado", 2)
        self.assertFalse(ap.approve(other.id, other.hash, 1, execute)[0])
        ap.reject(other.id, 1)
        self.assertEqual(len(ap.pending(2)), 1)
        self.app.handle(Inbound(2, 1, button=f"ok:{other.id}:{other.hash}"))
        execute.assert_not_called()
        self.pair()
        self.assertEqual(self.call("/api/approvals"), [])
        for action in ("approve", "reject"):
            p = ap.propose("s", "a", {}, "prueba", 1)
            row = self.call("/api/approvals")[0]
            self.call(f"/api/approvals/{p.id}/{action}", "POST", {"hash": row["payload_hash"][:12]})
        execute.assert_called_once_with("s", "a", {})
        self.assertEqual(self.call("/api/approvals"), [])

    @patch("homebird.channels.web.display")
    @patch("homebird.channels.web.threading.Thread")
    @patch("homebird.channels.web.ThreadingHTTPServer")
    def test_start(self, server, thread, display):
        for telegram in (None, Mock()):
            web = Web(self.app.cfg, telegram)
            web.start(self.app)
            server.assert_called_with(("127.0.0.1", 8765), Handler)
            web.send(1, "hola")
            if telegram:
                telegram.send.assert_called_once_with(1, "hola", None)
            web.close()
        self.assertEqual(thread.call_count, 3)

    def test_worker_queue_and_limits(self):
        from concurrent.futures import ThreadPoolExecutor

        self.pair()
        self.call("/api/threads", "POST")
        del self.web.submit
        path = "/api/threads/1/messages"
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(self.call, path, "POST", {"text": "hola"}) for _ in range(2)]
            for _ in futures:
                self.web.process(*self.web.requests.get(timeout=2))
            for future in futures:
                self.assertIn(b"event: done", future.result())
        self.web.submit = self.web.process
        self.assertEqual(len(self.call(path)), 4)
        self.app.cfg.daily_limit = 2
        self.call(path, "POST", {"text": "hola"}, 429)
        self.app.cfg.daily_limit = 20
        self.app.cfg.budget_calls = 2
        self.call(path, "POST", {"text": "hola"}, 429)

    def test_session_restart_expiry_and_owner(self):
        self.pair()
        self.web.api = API(self.app, self.codes.append)
        self.call("/api/tasks")
        self.app.auth.allowed = {2}
        self.web.api = API(self.app, self.codes.append)
        self.call("/api/tasks", status=401)
        self.pair()
        self.now += 366 * 86400
        self.call("/api/tasks", status=401)

    @patch("homebird.__main__.providers.build", return_value={})
    @patch("homebird.__main__.config.load")
    @patch("homebird.__main__.Telegram")
    @patch("homebird.__main__.db.connect")
    @patch("homebird.__main__.App.run", autospec=True)
    @patch("homebird.channels.web.display")
    @patch("homebird.channels.web.threading.Thread")
    @patch("homebird.channels.web.ThreadingHTTPServer")
    def test_main_modes(self, server, thread, display, run, connect, telegram, load, build):
        from homebird.__main__ import main

        connect.return_value = self.app.db
        cfg = load.return_value = self.app.cfg
        cfg.web = {"enabled": True, "origin": self.remote}
        cfg.skills = []
        main()
        telegram.assert_not_called()
        self.assertIsNone(run.call_args.args[0].channel.telegram)
        cfg.token = "test"
        main()
        self.assertIs(run.call_args.args[0].channel.telegram, telegram.return_value)
        cfg.web = {}
        main()
        self.assertIs(run.call_args.args[0].channel, telegram.return_value)
        self.assertEqual(server.call_count, 2)
