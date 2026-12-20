import subprocess
import unittest

from homebird.channels.telegram import Telegram
from homebird.providers.base import ProviderError
from homebird.providers.claude_cli import ClaudeCli, clean_env
from homebird.providers.ollama import Ollama


class ClaudeCliTests(unittest.TestCase):
    ENV = {"PATH": "/bin", "HOME": "/h", "HOMEBIRD_TELEGRAM_TOKEN": "tok",
           "ANTHROPIC_API_KEY": "key", "AWS_SECRET": "x"}

    def test_clean_env_whitelist(self):
        env = clean_env(["PATH", "HOME", "MISSING"], self.ENV)
        self.assertEqual(env, {"PATH": "/bin", "HOME": "/h"})

    def test_subprocess_gets_clean_env_and_no_tools(self):
        seen = {}

        def runner(cmd, **kw):
            seen.update(cmd=cmd, **kw)
            return subprocess.CompletedProcess(cmd, 0, stdout=" hi \n", stderr="")
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            prov = ClaudeCli(tmp + "/w", runner=runner, environ=self.ENV)
            self.assertEqual(prov.run("question", "sonnet"), "hi")
        self.assertNotIn("HOMEBIRD_TELEGRAM_TOKEN", seen["env"])
        self.assertNotIn("ANTHROPIC_API_KEY", seen["env"])
        self.assertEqual(seen["input"], "question")
        self.assertIn("--print", seen["cmd"])
        i = seen["cmd"].index("--tools")
        self.assertEqual(seen["cmd"][i + 1], "")  # empty list: no built-in tools
        self.assertIn("--strict-mcp-config", seen["cmd"])  # no account connectors either
        self.assertNotIn("question", seen["cmd"])  # prompt never on the command line

    def test_failure_raises(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            bad = ClaudeCli(tmp, runner=lambda c, **k: subprocess.CompletedProcess(c, 1, "", ""))
            with self.assertRaises(ProviderError):
                bad.run("x", "m")

            def missing(c, **k):
                raise FileNotFoundError("claude")
            with self.assertRaises(ProviderError):
                ClaudeCli(tmp, runner=missing).run("x", "m")


class OllamaTests(unittest.TestCase):
    def test_request_and_reply(self):
        seen = {}

        def post(url, body, timeout):
            seen.update(url=url, body=body)
            return {"message": {"content": " yes "}}
        self.assertEqual(Ollama(post=post).run("q", "llama"), "yes")
        self.assertTrue(seen["url"].endswith("/api/chat"))
        self.assertFalse(seen["body"]["stream"])

    def test_bad_reply_raises(self):
        with self.assertRaises(ProviderError):
            Ollama(post=lambda *a: {}).run("q", "m")


class TelegramTests(unittest.TestCase):
    def test_parse_messages_and_buttons(self):
        calls = []

        def call(method, params):
            calls.append((method, params))
            if method == "getUpdates":
                return {"result": [
                    {"update_id": 5, "message": {"from": {"id": 1}, "chat": {"id": 2},
                                                 "text": "hi"}},
                    {"update_id": 6, "callback_query": {"id": "q", "from": {"id": 1},
                                                        "data": "ok:a:b",
                                                        "message": {"chat": {"id": 2}}}},
                    {"update_id": 7, "message": {"chat": {"id": 2}}}]}
            return {}
        tg = Telegram("T", call=call)
        items = tg.poll()
        self.assertEqual([(i.user_id, i.chat_id, i.text, i.button) for i in items],
                         [(1, 2, "hi", None), (1, 2, "", "ok:a:b")])
        self.assertEqual(tg.offset, 8)
        tg.send(2, "x", [("Yes", "ok:1:2")])
        self.assertIn("inline_keyboard", calls[-1][1]["reply_markup"])

    def test_errors_do_not_leak_token(self):
        def call(method, params):
            raise OSError("https://api.telegram.org/botSECRET/getUpdates")
        with self.assertLogs("homebird.telegram", "WARNING") as logs:
            self.assertEqual(Telegram("SECRET", call=call).poll(), [])
        self.assertNotIn("SECRET", "".join(logs.output))


if __name__ == "__main__":
    unittest.main()
