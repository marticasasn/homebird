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
        self.web.submit = self.process
        self.remote = "https://private.example"
        self.server = SimpleNamespace(channel=self.web, origins=origins(8765, self.remote))
        self.host = "127.0.0.1:8765"

    def process(self, args, replies):
        self.web.process(args, replies)
        while not any(kind in ("result", "failure") for kind, _ in list(replies.queue)):
            self.web.process(*self.web.requests.get(timeout=2))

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

    def test_phone_requires_pairing(self):
        self.call("/api/phone", status=401)
        self.pair()
        with patch("homebird.core.phone.status", return_value={"state": "off"}):
            self.assertEqual(self.call("/api/phone"), {"state": "off"})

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
        self.assertEqual(self.call("/api/threads")[0]["title"], "Homebird")

    def test_images_fallback_and_limits(self):
        self.pair()
        self.call("/api/threads", "POST")
        path = "/api/threads/1/messages"

        def send(raw, status=200):
            return self.call(path, "POST", {"text": "hola", "image": base64.b64encode(raw).decode()}, status)

        for raw in (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"RIFF0000WEBP", b"0000ftypheic"):
            self.assertIn(b"heic" if raw.endswith(b"heic") else b"no_vision", send(raw))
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
            for _ in range(2):
                future = pool.submit(self.call, path, "POST", {"text": "hola"})
                self.process(*self.web.requests.get(timeout=2))
                self.assertIn(b"event: done", future.result())
        self.web.submit = self.process
        self.assertEqual(len(self.call(path)), 4)
        self.app.cfg.daily_limit = 2
        self.call(path, "POST", {"text": "hola"}, 429)
        self.app.cfg.daily_limit = 20
        self.app.cfg.budget_calls = 2
        self.assertEqual(self.call("/api/threads/1/queue"), {"parked": False})
        self.assertIn(b"event: queued", self.call(path, "POST", {"text": "hola"}))
        self.assertEqual(self.call("/api/usage")["queued"], 1)
        # A reloaded page can still see the parked request, and cancel it.
        parked = self.call("/api/threads/1/queue")
        self.assertTrue(parked["parked"])
        self.assertIn("choices", parked)
        self.call("/api/threads/1/stop", "POST", {})
        self.assertEqual(self.call("/api/threads/1/queue"), {"parked": False})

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

    def test_notices_no_telegram(self):
        self.app.cfg.web = {"enabled": True}
        self.app.auth.allowed = set()
        self.web.api = API(self.app, self.codes.append)
        self.pair()
        self.app.notifier.add("Recordatorio", "high")
        with patch.object(self.web, "poll", return_value=[]):
            self.app.step()
        self.app.send_proposal(0, "abcd", "hash", "studio", "export", "Exportar")
        self.web.api = API(self.app, self.codes.append)
        self.assertEqual(self.call("/api/threads")[0]["unread"], 2)
        messages = self.call("/api/threads/0/messages")
        self.assertEqual(messages[0]["text"], "Recordatorio")
        self.assertIn("ok:abcd:hash", messages[1]["buttons"])
        self.assertEqual(self.call("/api/threads")[0]["unread"], 0)
        self.call("/api/threads/0", "DELETE", status=409)

    def test_stop_and_disconnect(self):
        from queue import Queue
        from threading import Event

        self.pair()
        self.call("/api/threads", "POST")
        path = "/api/threads/1/messages"
        release = Event()
        self.addCleanup(release.set)

        def stream(messages, model):
            yield "principio"
            release.wait(3)
            yield " final"

        self.provider.stream = stream
        args = ("POST", path, {"text": "hola"}, self.cookie.split("=")[1])
        replies = Queue()
        self.web.process(args, replies)
        self.assertEqual(replies.get(timeout=1)[0], "start")
        self.assertEqual(replies.get(timeout=1)[0], "delta")
        self.assertFalse(release.is_set())
        self.call("/api/tasks")
        self.call("/api/threads/1/stop", "POST")
        last = self.call(path)[-1]
        self.assertEqual((last["text"], last["interrupted"]), ("principio", 1))
        release.set()
        self.web.process(args, Queue())  # El navegador ya no consume la cola.
        self.web.process(*self.web.requests.get(timeout=2))
        self.assertEqual(self.call(path)[-1]["text"], "principio final")

    def test_session_local(self):
        from threading import Event
        from homebird.core import chatgpt_auth as auth

        self.pair()
        release = Event()
        self.addCleanup(release.set)
        with patch.object(auth, "login", side_effect=lambda: release.wait(2)), \
                patch.object(auth, "session_code", return_value="login_needed"):
            self.call("/api/chatgpt/login", "POST")
            self.assertEqual(self.call("/api/chatgpt/status")["state"], "login")
            self.call("/api/chatgpt/logout", "POST", status=409)
            release.set()
        self.host = "private.example"
        self.call("/api/chatgpt/login", "POST", status=403)
        self.call("/api/open", "POST", status=403)

    def test_studio(self):
        from homebird.core.skills import load
        cfg = self.app.cfg
        self.app = App(cfg, self.web, self.app.providers, load(["studio"]), self.app.db)
        self.web.api = API(self.app, self.codes.append)
        self.pair()
        root = "/api/studio/"
        self.call(root + "clients", "POST", {"name": "Taller"})
        self.call(root + "clients/1", "PATCH", {"tone": "cercano"})
        self.assertEqual(self.call(root + "gaps", "POST")[0]["tone"], "cercano")
        self.provider.answers = ["mal", '["a","b","c"]']
        task = {"client_id": 1, "task": "hooks"}
        self.assertEqual(self.call(root + "model", "POST", task)["items"], ["a", "b", "c"])
        self.assertEqual(self.call(root + "model", "POST", task)["items"], ["a", "b", "c"])
        self.assertEqual(len(self.provider.calls), 2)
        cfg.budget_calls = 2
        ideas = {"client_id": 1, "task": "ideas"}
        self.assertEqual(self.call(root + "model", "POST", ideas)["code"], "queued")
        self.assertEqual(self.call("/api/usage")["queued"], 1)
        self.provider.answers = ['["a","b","c","d","e"]']
        cfg.budget_calls = 10
        work = self.web.api.recover()
        work(lambda callback: self.web.requests.put(callback))
        self.web.requests.get(timeout=1)()
        self.assertIsNone(self.web.api.recover())
        self.assertEqual(len(self.provider.calls), 3)
        self.assertEqual(self.call(root + "posts"), [])
        self.call(root + "posts", "POST", {"client_id": 1, "type": "photo"})
        post = root + "posts/1"
        for state in ("draft", "ready", "draft", "ready", "client_ok", "draft",
                      "ready", "client_ok", "published"):
            self.call(post + "/status", "POST", {"status": state, "reason": "Corregir"})
            if state == "draft":
                self.call(post, "PATCH", {"caption": "Edición"})
        self.call(post + "/status", "POST", {"status": "draft", "reason": "Corregir"}, 400)
        history = self.call(post + "/history")
        self.assertEqual(sum(r["reason"] == "Corregir" for r in history), 2)
        self.assertEqual(self.call("/api/approvals"), [])

    def test_offline_notes_and_history(self):
        self.pair()
        self.app.cfg.routes = [{"provider": "none"}]
        self.app.cfg.web["history_tokens"] = 10
        self.call("/api/threads", "POST")
        path = "/api/threads/1/messages"
        for text in ("a"*100, "b"):
            self.assertIn(b"no_model", self.call(path, "POST", {"text": text}))
        self.assertEqual(len(self.call(path)), 2)
        self.assertEqual(len(self.web.api.context("1")), 2)
        self.assertEqual(self.call("/api/usage")["level"], "unknown")
        self.assertEqual(self.provider.calls, [])
        self.call("/api/modules", "PATCH", {"video": 1}, 400)
        self.call("/api/modules", "PATCH", {"video": False})
        self.call("/api/video", status=404)

    def test_engine_choice_is_shared_by_every_device(self):
        self.call("/api/engine", status=401)
        self.pair()
        self.assertIsNone(self.call("/api/engine")["engine"])
        for bad in ("other", None, ["chatgpt"]):
            self.call("/api/engine", "PATCH", {"engine": bad}, 400)
        self.call("/api/engine", "PATCH", {"engine": "chatgpt"})
        self.pair()
        self.assertEqual(self.call("/api/engine")["engine"], "chatgpt")

    def test_codes(self):
        from homebird.providers.chatgpt import _failure
        self.pair()
        self.call("/api/threads", "POST")
        for failure, code in ((_failure(401), b"login_needed"), (_failure(403), b"plan_not_eligible"),
                              (OSError("oculto"), b"offline"),
                              (ValueError("oculto"), b"other"), (_failure(429), b"plan_limit")):
            self.provider.stream = Mock(side_effect=failure)
            body = self.call("/api/threads/1/messages", "POST", {"text": "hola"})
            self.assertIn(code, body)
            self.assertNotIn(b"oculto", body)

    def test_expired_open(self):
        from homebird.core import web_open
        self.app.cfg.web = {"enabled": True}
        with patch("webbrowser.open", return_value=True) as browser, patch("time.time", return_value=self.now):
            web_open.launch(self.app.cfg)
        secret = browser.call_args.args[0].split("#")[1]
        self.now += 91
        self.call("/api/open", "POST", {"secret": secret}, 403)

    def test_logout(self):
        from threading import Event
        self.pair()
        called = Event()
        with patch("homebird.core.chatgpt_auth.logout", side_effect=called.set):
            self.assertEqual(self.call("/api/chatgpt/logout", "POST"), {"state": "logout"})
            self.assertTrue(called.wait(1))
