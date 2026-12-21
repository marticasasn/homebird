import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from queue import Queue
from unittest.mock import patch
from urllib.error import HTTPError

from homebird.channels.web import Web
from homebird.core import db, router
from homebird.core.app import App
from homebird.core.quota import Quota, SHORT, WEEK
from homebird.core.video.capabilities import font
from homebird.providers.ollama import Ollama
from homebird.providers.openai import Answer, limits
from homebird.skills.studio.export import windows_source
from tests.helpers import make_app
from tests.test_web_flow import LocalServer, Upstream


class QuotaTests(unittest.TestCase):
    def test_windows_and_notices(self):
        app, _, _, clock = make_app()
        q = app.budget
        a = Answer("ok")
        a.tokens = 12
        a.limits = limits({"x-ratelimit-limit-tokens": "100", "x-ratelimit-remaining-tokens": "15",
                           "x-ratelimit-reset-tokens": "1m2.5s"})
        q.record("a", "x", a)
        state = q.notice("a")
        self.assertEqual((state["source"], state["used"], state["level"]), ("provider", 85, "low"))
        self.assertIsNone(q.notice("a"))
        self.assertEqual(state["resets_at"], clock()+63)
        self.assertEqual(q.window("b", WEEK)["calls"], 0)
        clock.t += SHORT
        q = Quota(app.db, clock, app.cfg)
        self.assertEqual(q.window("a", SHORT)["calls"], 0)
        self.assertEqual(q.window("a", WEEK)["tokens"], 12)
        clock.t += WEEK-SHORT
        self.assertEqual(q.window("a", WEEK)["calls"], 0)

    def test_headers_and_unknown_reset(self):
        from homebird.providers.base import ProviderError
        from homebird.providers.openai import limited
        app, _, _, clock = make_app()
        q = app.budget
        error = ProviderError("limit", "plan_limit")
        q.record("a", "hello", error=error)
        self.assertIsNone(q.usage("a")["resets_at"])
        self.assertEqual(q.notice("a")["level"], "out")
        self.assertIsNone(q.notice("a"))
        headers = {"x-ratelimit-limit-requests": "2", "x-ratelimit-remaining-requests": "0",
                   "x-ratelimit-reset-requests": "13s"}
        q.record("b", "hello", error=limited(error, headers))
        self.assertEqual(q.usage("b")["source"], "provider")
        clock.t += 13
        self.assertEqual(q.usage("b")["level"], "ok")

    def test_cli_and_stream(self):
        from homebird.providers.claude_cli import ClaudeCli
        from homebird.core.web_model import Generation
        from homebird.providers.chatgpt import ChatGPT
        data = dict(type="result", result="ok", usage=dict(input_tokens=2, output_tokens=3))
        def runner(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(data))
        cli = ClaudeCli(self.enterContext(tempfile.TemporaryDirectory()), runner=runner)
        self.assertEqual(cli.run("x", "demo").tokens, 5)
        def stream(messages, model, images, usage):
            usage.update(total_tokens=7)
            yield "ok"
        provider = ChatGPT()
        provider._stream = stream
        job = Generation(provider, {}, [], [], None)
        self.assertEqual(list(job.chunks()), ["ok"])
        self.assertEqual(job.tokens, 7)

    def test_chat_fallback(self):
        from homebird.channels.base import Inbound
        from homebird.providers.base import ProviderError
        from homebird.providers.fake import FakeProvider
        app, channel, provider, _ = make_app(quota=dict(consent=["local"], fallback_order=["local"]))
        app.providers["local"] = local = FakeProvider()
        app.cfg.routes.append(dict(provider="local", model="demo"))
        self.assertEqual(router.pick(app.cfg.routes, "!x")["provider"], "fake")
        owner = app.auth.owner
        channel.inbox = [Inbound(owner, owner, "text")]
        with patch.object(provider, "run", side_effect=ProviderError("limit", "plan_limit")):
            app.step()
        button = channel.sent[-1][2][0][1]
        for _ in range(2):
            channel.inbox = [Inbound(owner, owner, button=button)]
            app.step()
        self.assertEqual(len(local.calls), 1)
        self.assertEqual(app.budget.usage("fake")["queued"], 0)

    def test_windows_console_and_thumbnail(self):
        from homebird.channels import web
        from homebird.core.web_model import scaled_image
        from unittest.mock import mock_open
        with patch.object(web.os, "name", "nt"), patch("builtins.open", mock_open()) as opened:
            web.display("demo")
            opened.assert_called_once_with("CONOUT$", "w")
        raw = b"x"*2048
        with patch("shutil.which", return_value=None):
            self.assertEqual(scaled_image("image/png", raw), ("image/png", raw))
        with patch("shutil.which", return_value="ffmpeg"), patch("subprocess.run") as run:
            run.return_value.stdout = b"\xff\xd8"
            self.assertEqual(scaled_image("image/png", raw)[0], "image/jpeg")
            self.assertIn("1280", str(run.call_args.args[0]))

    def test_schedule(self):
        app, _, provider, clock = make_app(budget_calls=5)
        for _ in range(4):
            app.budget.record("fake", "x")
        app.tasks.add(dict(type="llm", instructions="ideas", schedule="every 1h", skill=None, use_llm=True))
        clock.t += 3600
        app.step()
        app.step()
        self.assertEqual(app.budget.usage("fake")["queued"], 1)
        self.assertFalse(provider.calls)
        clock.t += 86400
        app.step()
        app.step()
        self.assertEqual(len(provider.calls), 1)

    def test_route_and_windows_export(self):
        routes = [dict(max_chars=1), dict(max_chars=200)]
        self.assertIs(router.pick(routes, "caption: sample"), routes[0])
        with patch("sys.platform", "win32"):
            self.assertEqual(font(), "Segoe UI")
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        (root/"a").write_bytes(b"test")
        with windows_source(root, ["a"]) as f:
            self.assertEqual(f.read(), b"test")
        with self.assertRaises(ValueError):
            windows_source(root, ["a:stream"])


class Throttled(Upstream):
    def do_POST(self):
        if self.path == "/api/chat":
            self.rfile.read(int(self.headers["Content-Length"]))
            self.server.calls.append("local")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"message":{"content":"local"},"eval_count":1,"prompt_eval_count":2}')
        elif len(self.server.calls) == 2:
            self.rfile.read(int(self.headers["Content-Length"]))
            self.server.calls.append("limited")
            self.send_response(429)
            self.send_header("Retry-After", "60")
            self.end_headers()
        else:
            super().do_POST()


class LiveQuota(LocalServer):
    upstream = Throttled

    def restart(self):
        app = self.web.api.app
        cfg = app.cfg
        self.web.close()
        app.db.close()
        conn = db.connect(cfg.db_path)
        self.addCleanup(conn.close)
        cfg.web["port"] = 0
        self.web = Web(cfg)
        app = App(cfg, self.web, app.providers, app.skills, conn, clock=lambda: self.now)
        with patch("homebird.channels.web.display"):
            self.web.start(app)
        self.addCleanup(self.web.close)
        self.origin = "http://127.0.0.1:" + str(self.web.server.server_port)

    def test_http(self):
        from homebird.core import chatgpt_auth
        app = self.web.api.app
        db.set_setting(app.db, "profile", {"skipped": True})
        app.providers["ollama"] = Ollama({"host": chatgpt_auth.RESOURCE})
        app.cfg.providers["ollama"] = {"model": "demo"}
        app.cfg.quota = dict(reserve=60, fallback_order=["ollama"])
        app.cfg.budget_calls = 5
        app.cfg.timezone = "UTC"
        self.now = (app.clock()//86400+1)*86400-30
        app.budget.clock = lambda: self.now
        self.drive(self.before)
        self.restart()
        self.drive(self.after)
        self.now += 60
        self.web.process(self.web.api.recover, Queue())
        self.web.process(*self.web.requests.get(timeout=3))
        self.assertIsNone(self.web.api.recover())
        self.drive(self.final)
        self.assertEqual(len(self.calls), 5)

    def before(self):
        self.call("open", {"secret": self.fragment})
        self.assertTrue(self.call("modules")["studio"])
        self.assertFalse(self.call("modules", {"studio": False}, "PATCH")["studio"])
        self.call("threads", {})
        for level in ("ok", "low", "out"):
            self.call("threads/1/messages", {"text": "hola"})
            state = self.call("usage")
            self.assertEqual(state["level"], level)
        self.assertEqual(state["queued"], 1)
        self.assertEqual(state["resets_at"], self.now+60)
        # Notices are stored as a code plus data: the screens turn the code into words and never paint the JSON.
        notes = [json.loads(m["text"]) for m in self.call("threads/0/messages")]
        self.assertEqual({n["code"] for n in notes}, {"quota_low", "quota_out"})
        with self.assertRaises(HTTPError) as denied:
            self.call("threads/1/retry", {"provider": "ollama"})
        self.assertEqual(denied.exception.code, 403)
        self.assertEqual(len(self.calls), 3)

    def after(self):
        self.assertFalse(self.call("modules")["studio"])
        self.assertEqual(self.call("usage")["queued"], 1)
        self.web.cfg.quota["consent"] = ["ollama"]
        self.call("threads/1/retry", {"provider": "ollama"})
        self.assertEqual(self.call("threads/1/messages")[-1]["text"], "local")
        self.call("threads", {})
        self.call("threads/2/messages", {"text": "otro"})
        self.assertEqual(self.call("usage")["queued"], 1)

    def final(self):
        state = self.call("usage")
        self.assertEqual(state["queued"], 0)
        self.assertEqual(state["windows"]["5h"]["calls"], 4)
        self.assertEqual(state["used"], 1)
        self.assertEqual(self.call("threads/2/messages")[-1]["text"], "respuesta")
