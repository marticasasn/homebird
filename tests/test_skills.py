import unittest

from homebird.channels.base import Inbound
from homebird.skills.calendar.skill import parse_events
from homebird.skills.news_digest.skill import parse_feed
from homebird.skills.reminders.skill import parse_when
from tests.helpers import make_app

RSS = b"""<rss><channel><item><title>One</title><link>https://a/1</link></item>
<item><title>Two</title><link>https://a/2</link></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Hi</title>
<link href="https://b/1"/></entry></feed>"""
ICS = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20270115T100000Z\r\nSUMMARY:Dentist\r\n"
       "LOCATION:Main St\\, 4\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nDTSTART:20270115T090000Z\r\n"
       "SUMMARY:Weekly\r\n RRULE:x\r\nRRULE:FREQ=WEEKLY\r\nEND:VEVENT\r\n"
       "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20270301\r\nSUMMARY:Far away\r\nEND:VEVENT\r\n"
       "END:VCALENDAR\r\n")


class ReminderTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_when("30m call", 1000, "UTC"), (2800, "call"))
        self.assertEqual(parse_when("2d x y", 0, "UTC")[0], 172800)
        self.assertIsNone(parse_when("soon", 0, "UTC"))
        self.assertIsNone(parse_when("2026-13-40 99:00 x", 0, "UTC"))

    def test_reminder_is_local_no_button_then_fires(self):
        app, chan, _, clock = make_app()
        chan.inbox = [Inbound(111, 111, "/remind 30m stretch")]
        app.step()
        _, text, buttons = chan.sent[-1]
        self.assertIsNone(buttons)  # local action: no approval button
        self.assertEqual(app.db_rows("reminders"), 1)
        self.assertEqual(app.db_rows("proposals"), 0)
        events = [r["event"] for r in reversed(app.approvals.audit_log())]
        self.assertEqual(events, ["local", "executed"])  # still audited
        chan.sent.clear()
        for _ in range(3):
            clock.t += 9 * 60
            app.step()
        clock.t += 4 * 60
        app.step()
        self.assertEqual(chan.sent[-1][1], "Reminder: stretch")
        app.step()
        self.assertEqual(len(chan.sent), 1)  # only once

    def test_past_time_stores_nothing(self):
        app, chan, _, _ = make_app()
        chan.inbox = [Inbound(111, 111, "/remind 2020-01-01 10:00 x")]
        app.step()
        self.assertEqual(app.db_rows("reminders"), 0)


class OutwardActionTests(unittest.TestCase):
    """The guarantee: anything not declared local still needs the button."""

    def _app(self, local):
        from homebird.core import skills as skills_mod
        from homebird.core.skills import Skill
        sent = []

        def send(ctx, msg, args):
            return ctx.propose("mailer", "send", {"to": "a@b.c", "body": args},
                               f"Send to a@b.c: {args}", msg.chat_id)
        skill = Skill("mailer", commands={"send": send},
                      executors={"send": lambda ctx, p: sent.append(p) or "Sent."},
                      local_actions=frozenset(local))
        orig = skills_mod.load
        skills_mod.load = lambda names: {"mailer": skill}
        try:
            app, chan, _, _ = make_app(skills=("mailer",))
        finally:
            skills_mod.load = orig
        return app, chan, sent

    def test_undeclared_action_needs_button_and_runs_once(self):
        app, chan, sent = self._app(local=())
        chan.inbox = [Inbound(111, 111, "/send hi")]
        app.step()
        self.assertEqual(sent, [])  # nothing before the button
        buttons = chan.sent[-1][2]
        self.assertEqual([b[0] for b in buttons], ["Approve", "Reject"])
        chan.inbox = [Inbound(111, 111, button=buttons[0][1])] * 2
        app.step()
        self.assertEqual(len(sent), 1)

    def test_approval_message_is_short_and_says_what_and_where(self):
        app, chan, _ = self._app(local=())
        chan.inbox = [Inbound(111, 111, "/send hi")]
        app.step()
        _, text, buttons = chan.sent[-1]
        pid, short_hash = buttons[0][1].split(":")[1:]
        self.assertEqual(text, "Approve?\nSend to a@b.c: hi\n"
                               f"(mailer.send · expires in 24h · ref {pid})")
        self.assertNotIn(short_hash, text)  # the hash rides on the button, not in the text

    def test_reject_runs_nothing(self):
        app, chan, sent = self._app(local=())
        chan.inbox = [Inbound(111, 111, "/send hi")]
        app.step()
        chan.inbox = [Inbound(111, 111, button=chan.sent[-1][2][1][1])]
        app.step()
        self.assertEqual(sent, [])

    def test_only_declared_actions_skip_the_button(self):
        app, chan, sent = self._app(local=("other",))
        chan.inbox = [Inbound(111, 111, "/send hi")]
        app.step()
        self.assertEqual(sent, [])
        self.assertIsNotNone(chan.sent[-1][2])

    def test_skill_cannot_declare_local_for_another_skill(self):
        app, chan, sent = self._app(local=("send",))
        ctx = app.ctx["mailer"]
        out = ctx.propose("reminders", "add", {}, "x", 1)
        self.assertTrue(hasattr(out, "hash"))  # a Proposal, not executed


class NewsTests(unittest.TestCase):
    def test_rss_and_atom(self):
        self.assertEqual(parse_feed(RSS, 5), [("One", "https://a/1"), ("Two", "https://a/2")])
        self.assertEqual(parse_feed(RSS, 1), [("One", "https://a/1")])
        self.assertEqual(parse_feed(ATOM, 5), [("Hi", "https://b/1")])

    def test_dtd_refused(self):
        with self.assertRaises(ValueError):
            parse_feed(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', 5)

    def test_command(self):
        app, chan, _, _ = make_app(skills=("news-digest",), fetch=lambda url: RSS)
        app.ctx["news-digest"].options["feeds"] = ["https://f/x"]
        chan.inbox = [Inbound(111, 111, "/news")]
        app.step()
        self.assertIn("- One https://a/1", chan.sent[0][1])


class CalendarTests(unittest.TestCase):
    def test_parse(self):
        events = parse_events(ICS, "UTC")
        self.assertEqual([e[1] for e in events], ["Dentist", "Far away"])
        self.assertEqual(events[0][2], "Main St, 4")

    def test_command_window(self):
        app, chan, _, _ = make_app(skills=("calendar",), fetch=lambda url: ICS.encode())
        app.ctx["calendar"].options["url"] = "https://x/c.ics"
        chan.inbox = [Inbound(111, 111, "/agenda 7")]
        app.step()
        text = chan.sent[0][1]
        self.assertIn("Dentist", text)
        self.assertNotIn("Far away", text)


if __name__ == "__main__":
    unittest.main()
