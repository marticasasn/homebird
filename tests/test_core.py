import sqlite3
import tempfile
from pathlib import Path
import unittest

from homebird.channels.base import Inbound
from homebird.core import config, router
from homebird.core.approvals import Approvals, payload_hash
from homebird.core.notify import Notifier, in_quiet
from homebird.core.queue import JobQueue
from tests.helpers import Clock, make_app


def mem():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    return db


class AuthTests(unittest.TestCase):
    def test_empty_allowlist_answers_nobody(self):
        app, chan, _, _ = make_app(allowed=())
        chan.inbox = [Inbound(1, 1, "hello")]
        app.step()
        self.assertEqual(chan.sent, [])

    def test_stranger_ignored_owner_answered(self):
        app, chan, _, _ = make_app()
        chan.inbox = [Inbound(999, 999, "hello"), Inbound(111, 111, "hello")]
        app.step()
        self.assertEqual([c for c, _, _ in chan.sent], [111])

    def test_stranger_cannot_press_buttons(self):
        app, chan, _, _ = make_app()
        chan.inbox = [Inbound(999, 999, button="ok:abc:def")]
        app.step()
        self.assertEqual(chan.sent, [])

    def test_parse_users(self):
        self.assertEqual(config.parse_users("1, 2;x,3"), [1, 2, 3])
        self.assertEqual(config.parse_users(""), [])


class RouterTests(unittest.TestCase):
    ROUTES = [{"max_chars": 10, "model": "a"}, {"max_chars": 100, "model": "b"}]

    def test_by_length_and_force(self):
        self.assertEqual(router.pick(self.ROUTES, "short")["model"], "a")
        self.assertEqual(router.pick(self.ROUTES, "x" * 50)["model"], "b")
        self.assertEqual(router.pick(self.ROUTES, "!hi")["model"], "b")

    def test_app_uses_router(self):
        app, chan, prov, _ = make_app()
        chan.inbox = [Inbound(111, 111, "hi"), Inbound(111, 111, "x" * 40)]
        app.step()
        self.assertEqual([m for _, m in prov.calls], ["m-small", "m-large"])


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.ap = Approvals(mem(), self.clock)
        self.ran = []

    def execute(self, skill, action, payload):
        self.ran.append((skill, action, payload))
        return "ok"

    def test_runs_once(self):
        p = self.ap.propose("s", "a", {"x": 1}, "do x", 1)
        self.assertTrue(self.ap.approve(p.id, p.hash, 1, self.execute)[0])
        self.assertFalse(self.ap.approve(p.id, p.hash, 1, self.execute)[0])
        self.assertEqual(len(self.ran), 1)

    def test_wrong_hash_refused(self):
        p = self.ap.propose("s", "a", {"x": 1}, "do x", 1)
        self.assertFalse(self.ap.approve(p.id, "0" * 12, 1, self.execute)[0])
        self.assertEqual(self.ran, [])

    def test_tampered_payload_refused(self):
        p = self.ap.propose("s", "a", {"x": 1}, "do x", 1)
        self.ap.db.execute("UPDATE proposals SET payload='{\"x\": 2}'")
        self.assertFalse(self.ap.approve(p.id, p.hash, 1, self.execute)[0])
        self.assertEqual(self.ran, [])

    def test_expires_after_24h(self):
        p = self.ap.propose("s", "a", {}, "x", 1)
        self.clock.t += 24 * 3600 + 1
        ok, msg = self.ap.approve(p.id, p.hash, 1, self.execute)
        self.assertFalse(ok)
        self.assertIn("expired", msg)
        self.assertEqual(self.ap.pending(), [])

    def test_reject_then_approve_fails(self):
        p = self.ap.propose("s", "a", {}, "x", 1)
        self.ap.reject(p.id, 1)
        self.assertFalse(self.ap.approve(p.id, p.hash, 1, self.execute)[0])

    def test_audit_trail(self):
        p = self.ap.propose("s", "a", {}, "x", 1)
        self.ap.approve(p.id, p.hash, 1, self.execute)
        events = [r["event"] for r in reversed(self.ap.audit_log())]
        self.assertEqual(events, ["proposed", "approved", "executed"])

    def test_failure_is_recorded_without_message(self):
        def boom(*a):
            raise RuntimeError("secret detail")
        p = self.ap.propose("s", "a", {}, "x", 1)
        ok, msg = self.ap.approve(p.id, p.hash, 1, boom)
        self.assertFalse(ok)
        self.assertNotIn("secret", msg)

    def test_hash_is_stable(self):
        self.assertEqual(payload_hash("s", "a", {"b": 1, "a": 2}),
                         payload_hash("s", "a", {"a": 2, "b": 1}))


class QueueTests(unittest.TestCase):
    def test_order_and_recovery(self):
        q = JobQueue(mem(), Clock())
        q.put({"n": 1})
        q.put({"n": 2})
        job_id, data = q.take()
        self.assertEqual(data["n"], 1)
        q.requeue_stale()  # simulated crash
        self.assertEqual(q.take()[1]["n"], 1)
        q.finish(job_id)
        self.assertEqual(q.take()[1]["n"], 2)
        self.assertIsNone(q.take())


class NotifyTests(unittest.TestCase):
    def test_quiet_window_wraps_midnight(self):
        # 1_800_000_000 is 2027-01-15 08:00 UTC
        self.assertTrue(in_quiet("23:00-09:00", 1_800_000_000))
        self.assertFalse(in_quiet("23:00-08:00", 1_800_000_000))
        self.assertTrue(in_quiet("07:00-09:00", 1_800_000_000))
        self.assertFalse(in_quiet("", 1_800_000_000))

    def test_quiet_hours_hold_back_but_high_passes(self):
        clock, sent = Clock(), []
        n = Notifier(mem(), clock, "07:00-09:00")
        n.add("low one", "low")
        n.add("urgent", "high")
        n.flush(sent.append)
        self.assertEqual(sent, ["urgent"])
        clock.t += 3 * 3600
        n.flush(sent.append)
        self.assertEqual(sent[-1], "low one")
        self.assertEqual(n.flush(sent.append), 0)

    def test_timezone_respected(self):
        # 08:00 UTC is 09:00 in Madrid (winter): inside 08:30-10:00
        self.assertTrue(in_quiet("08:30-10:00", 1_800_000_000, "Europe/Madrid"))


class AppTests(unittest.TestCase):
    def test_daily_limit(self):
        app, chan, prov, _ = make_app(daily_limit=1)
        chan.inbox = [Inbound(111, 111, "a"), Inbound(111, 111, "b"), Inbound(111, 111, "c")]
        app.step()
        self.assertEqual(len(prov.calls), 1)
        self.assertIn("limit", chan.sent[-1][1])

    def test_provider_error_reported(self):
        from homebird.providers.base import ProviderError
        app, chan, prov, _ = make_app()
        prov.run = lambda *a: (_ for _ in ()).throw(ProviderError("down"))
        chan.inbox = [Inbound(111, 111, "hi")]
        app.step()
        self.assertIn("fake", chan.sent[0][1])
        self.assertIn("config.toml", chan.sent[0][1])
        self.assertNotIn("down", chan.sent[0][1])
        for name, hint in (("ollama", "running"), ("claude_cli", "signed in")):
            app.providers[name] = prov
            app.cfg.routes = [{"provider": name, "model": "test"}]
            for text in ("hi", "/new tell me a joke"):
                chan.inbox = [Inbound(111, 111, text)]
                app.step()
                self.assertIn(hint, chan.sent[-1][1])
                self.assertNotIn("down", chan.sent[-1][1])

    def test_default_and_example_need_no_model(self):
        for cfg in (config.Config(), config.load({}, "config.example.toml")):
            app, chan, prov, _ = make_app()
            app.cfg.routes = cfg.routes
            self.assertEqual(router.pick(cfg.routes, "!hello")["provider"], "none")
            for text in ("hi", "!hello", "/new tell me a joke"):
                chan.inbox = [Inbound(111, 111, text)]
                app.step()
                for hint in ("/new", "/tasks", "/setup", "config.toml", "ollama"):
                    self.assertIn(hint, chan.sent[-1][1])
            self.assertEqual(prov.calls, [])
            self.assertEqual(app.db_rows("usage"), 0)



class ConfigTests(unittest.TestCase):
    def test_flat_rate_cap(self):
        import tempfile
        from pathlib import Path
        for text, cap in (("[[routes]]\nprovider='chatgpt'", 200), ("[[routes]]\nprovider='openai'", 20),
                          ("budget_calls=7\n[[routes]]\nprovider='chatgpt'", 7)):
            with tempfile.TemporaryDirectory() as root:
                path = Path(root, "c.toml")
                path.write_text(text, encoding="utf-8")
                self.assertEqual(config.load({"HOMEBIRD_HOME": root}, path).budget_calls, cap)

    def test_empty_env_values_keep_defaults(self):
        with tempfile.TemporaryDirectory() as root:
            cfg = config.load({"HOMEBIRD_HOME": root, "HOMEBIRD_DB": "", "HOMEBIRD_CONFIG": ""})
            self.assertEqual(Path(cfg.db_path), Path(root) / "homebird.db")
        self.assertEqual(cfg.allowed_users, [])


if __name__ == "__main__":
    unittest.main()
