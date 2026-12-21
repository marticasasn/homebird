import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from homebird.providers import OpenAI, build
from homebird.providers.base import ProviderError
from tests.helpers import make_app


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, body, self.headers.get("Authorization") == "Bearer dummy"))
        code, wait = self.server.results.pop(0)
        if code == 408:
            self.server.release.wait(1)
            return
        self.send_response(code)
        self.send_header("Retry-After", wait)
        self.send_header("Location", "/redirect")
        self.end_headers()
        self.wfile.write(self.server.body if code == 200 else b"dummy")


class ApiTest(unittest.TestCase):
    def setUp(self):
        server = self.server = ThreadingHTTPServer(("localhost", 0), Handler)
        server.calls = []
        server.results = [(200, "0")]
        server.release = threading.Event()
        self.answer({"total_tokens": 17})
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(server.release.set)
        env = patch.dict(os.environ, TEST_API="dummy", no_proxy="localhost")
        env.start()
        self.addCleanup(env.stop)
        self.opts = {"base_url": f"http://localhost:{server.server_port}/v1/",
                     "api_key_env": "TEST_API"}
        self.api = OpenAI(self.opts)

    def answer(self, usage):
        self.server.body = json.dumps({"choices": [{"message": {"content": " ok "}}],
                                       "usage": usage}).encode()

    def test_budget(self):
        app, *_ = make_app(providers={"groq": self.opts}, usd_per_mtok={"groq": 1e6}, budget_usd=17)
        app.providers = build(app.cfg)
        route = {"provider": "groq"}
        self.assertEqual(app.ask("hi", route), "ok")
        self.assertTrue(app.budget.exhausted())
        self.assertEqual(self.server.calls, [("/v1/chat/completions",
                         {"model": "llama-3.1-8b-instant",
                          "messages": [{"role": "user", "content": "hi"}]}, True)])
        self.server.results = [(200, "0")] * 2
        self.answer({"prompt_tokens": 2, "completion_tokens": 3})
        with self.assertRaises(ProviderError):
            app.ask("hi", route)
        app.cfg.budget_usd = 0
        app.ask("hi", route)
        self.answer(None)
        app.ask("hi", dict(route, model="custom"))
        self.assertEqual(self.server.calls[-1][1]["model"], "custom")
        self.assertEqual(app.budget.totals(""), (3, 23))

    def test_profiles(self):
        router = OpenAI(name="openrouter")
        self.assertEqual(router.url, "https://openrouter.ai/api/v1/chat/completions")
        self.assertEqual(router.key_env, "OPENROUTER_API_KEY")
        self.assertEqual(router.model, "openai/gpt-4o-mini")
        self.assertEqual(OpenAI(name="groq").url, "https://api.groq.com/openai/v1/chat/completions")

    @patch("homebird.providers.openai.time.sleep")
    def test_retry(self, sleep):
        self.server.results.insert(0, (429, "3"))
        self.assertEqual(self.api.run("hi"), "ok")
        sleep.assert_called_once_with(3)
        self.server.results = [(429, "0")] * 2
        with self.assertRaisesRegex(ProviderError, "429"):
            self.api.run("hi")
        self.server.results = [(429, "3600")]
        with self.assertRaisesRegex(ProviderError, "429"):
            self.api.run("hi")
        self.assertEqual(sleep.call_count, 2)

    def test_errors(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaisesRegex(ProviderError, "API key missing"):
            self.api.run("hi")
        self.server.body = b"dummy"
        self.server.results = [(302, "0"), (401, "0"), (200, "0"), (408, "0")]
        for reason in ("302", "401", "invalid answer", "timed out"):
            self.api.timeout = 0.1
            with self.assertRaisesRegex(ProviderError, reason) as error:
                self.api.run("hi")
            self.assertNotIn("dummy", str(error.exception))
        self.assertEqual(len(self.server.calls), 4)
