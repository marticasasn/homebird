"""Recorrido HTTP de extremo a extremo, exclusivamente en bucle local."""
import base64
import json
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from homebird.channels.web import Web
from homebird.core import chatgpt_auth as auth, db, skills, web_open
from homebird.core.app import App
from homebird.core.config import Config
from homebird.providers.chatgpt import ChatGPT


class Upstream(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        messages = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["input"]
        self.server.calls.append(messages)
        if messages[-1]["content"] == "desconectar":
            self.server.release.wait(3)
        text = '["Pie de foto"]' if "Reescribe" in messages[0]["content"] else "respuesta"
        self.send_response(200)
        self.end_headers()
        event = dict(type="response.output_text.delta", delta=text)
        self.wfile.write(b"data: " + json.dumps(event).encode() + b"\n\n")
        self.wfile.write(b'data: {"type":"response.completed","response":{}}\n\n')


class LocalServer(unittest.TestCase):
    enabled = ("studio",)
    upstream = Upstream

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        media, export = root / "media", root / "export"
        media.mkdir()
        export.mkdir()
        self.export = export
        upstream = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), self.upstream))
        self.calls = upstream.calls = []
        self.release = upstream.release = threading.Event()
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        self.addCleanup(upstream.shutdown)
        self.enterContext(patch.object(auth, "RESOURCE", f"http://127.0.0.1:{upstream.server_port}"))
        self.enterContext(patch.object(auth, "_path", return_value=root / "session.json"))
        record = dict(access_token="simulado", scope=auth.DIRECT, expires=time.time() + 600)
        auth.paths.write_private(auth._path(), {"active": "1", "1": json.dumps(record)})
        cfg = Config(db_path=str(root / "app.db"), web=dict(enabled=True, port=0, history_messages=3),
                     routes=[dict(provider="chatgpt", model="demo")],
                     skill_options={"studio": dict(media_dir=str(media), export_dir=str(export))})
        for name in self.enabled:
            cfg.skill_options.setdefault(name, dict(export_dir=str(export)))
        conn = db.connect(cfg.db_path)
        self.addCleanup(conn.close)
        self.web = Web(cfg)
        app = App(cfg, self.web, {"chatgpt": ChatGPT()}, skills.load(self.enabled), conn)
        db.set_setting(conn, "profile", {"job": "Fotografía freelance"})
        with patch("homebird.channels.web.display"):
            self.web.start(app)
        self.web.api.display = lambda _: None
        self.addCleanup(self.web.close)
        cfg.web["port"] = self.web.server.server_port
        with patch("webbrowser.open", return_value=True) as browser:
            web_open.launch(cfg)
        url = urlsplit(browser.call_args.args[0])
        self.origin = f"{url.scheme}://{url.netloc}"
        self.fragment = url.fragment
        self.browser = self.device()

    def device(self):
        return build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))

    def call(self, path, body=None, method=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.origin + "/api/" + path, data, {
            "Origin": self.origin, "X-Homebird": "1", "Content-Type": "application/json"}, method=method)
        with self.browser.open(req, timeout=4) as response:
            if response.headers.get_content_type() == "text/html":
                return response.read().decode()
            if response.headers.get_content_type() == "text/event-stream":
                self.assertIn(b"event: done", response.read())
            else:
                return json.load(response)

    def drive(self, function):
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(function)
            while not result.done():
                try:
                    self.web.process(*self.web.requests.get(timeout=.05))
                except Empty:
                    pass
            result.result()


class Flow(LocalServer):
    def flow(self):
        from urllib.error import HTTPError
        self.call("open", {"secret": self.fragment})
        with self.assertRaises(HTTPError) as reused:
            self.call("open", {"secret": self.fragment})
        self.assertEqual(reused.exception.code, 403)
        code = self.call("pair/code", {})
        self.assertGreater(code["expires"], time.time())
        self.browser = self.device()
        self.call("pair", {"code": code["code"]})
        self.assertEqual(len(self.call("devices")), 2)
        cid = self.call("studio/clients", {"name": "Taller"})["id"]
        tid = self.call("threads", {"client_id": cid})["id"]
        path = f"threads/{tid}/messages"
        self.call(path, {"text": "primero"})
        self.call(path, {"text": "segundo"})
        messages = self.calls[-1]
        self.assertIn("freelance", messages[0]["content"])
        self.assertIn("Taller", messages[1]["content"])
        self.assertEqual([m["content"] for m in messages[2:]], ["primero", "respuesta", "segundo"])
        image = base64.b64encode(b"RIFF0000WEBP").decode()
        self.call(path, {"text": "foto", "image": image})
        self.assertNotIn("primero", str(self.calls[-1]))
        self.assertEqual(self.calls[-1][-1]["content"][0]["image_url"], "data:image/webp;base64," + image)
        self.call(path, {"text": "otra", "image": base64.b64encode(b"0000ftypheic").decode()})
        self.assertEqual(len(self.calls), 3)
        task = self.call("studio/model", dict(client_id=cid, task="rewrite", text="Pie"))
        self.assertEqual(task["items"], ["Pie de foto"])
        post = self.call("studio/posts", dict(type="photo", client_id=cid, caption=task["items"][0],
                                              planned="2030-01-02T10:00"))
        self.assertEqual(self.call("studio/week", {"day": "2030-01-02"}), [post])
        proposal = self.call(f"studio/posts/{post['id']}/export", {})
        self.assertFalse(list(self.export.iterdir()))
        approve = f"approvals/{proposal['id']}/approve"
        self.assertFalse(self.call(approve, {"hash": "incorrecto"})["ok"])
        self.assertTrue(self.call(approve, {"hash": proposal["hash"]})["ok"])
        self.assertEqual(next(self.export.glob("*/caption.txt")).read_text(), "Pie de foto")

    def disconnect(self):
        self.call("open", {"secret": self.fragment})
        tid = self.call("threads", {})["id"]
        path = f"threads/{tid}/messages"
        req = Request(self.origin + "/api/" + path, b'{"text":"desconectar"}', {
            "Origin": self.origin, "X-Homebird": "1", "Content-Type": "application/json"})
        with self.browser.open(req, timeout=4) as response:
            self.assertEqual(response.readline(), b"event: start\n")
        self.assertEqual(len(self.call(path)), 1)
        self.release.set()
        for _ in range(50):
            messages = self.call(path)
            if len(messages) == 2:
                break
            time.sleep(.02)
        self.assertEqual(messages[-1]["text"], "respuesta")

    def test_disconnect(self):
        self.drive(self.disconnect)

    def test_browser(self):
        self.drive(self.flow)
