import io
import json
import unittest

from homebird.channels.mcp_channel import ChannelServer, serve


class ChannelServerTest(unittest.TestCase):
    def test_initialize_declares_channel_capability(self):
        r = ChannelServer().handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                    "params": {"protocolVersion": "2025-06-18"}})[0]
        exp = r["result"]["capabilities"]["experimental"]
        self.assertIn("claude/channel", exp)
        self.assertNotIn("claude/channel/permission", exp)  # off unless asked
        self.assertIn("tools", r["result"]["capabilities"])
        self.assertIn("reply", r["result"]["instructions"])

    def test_permission_relay_is_opt_in(self):
        r = ChannelServer(relay_permissions=True).handle(
            {"id": 1, "method": "initialize", "params": {}})[0]
        self.assertIn("claude/channel/permission", r["result"]["capabilities"]["experimental"])

    def test_push_filters_bad_meta_keys(self):
        n = ChannelServer().push("hi", {"chat_id": 5, "bad-key": "x"})
        self.assertEqual(n["method"], "notifications/claude/channel")
        self.assertEqual(n["params"], {"content": "hi", "meta": {"chat_id": "5"}})
        self.assertNotIn("id", n)  # a notification, not a request

    def test_reply_tool_calls_back(self):
        got = []
        s = ChannelServer(on_reply=lambda c, t: got.append((c, t)))
        r = s.handle({"id": 2, "method": "tools/call",
                      "params": {"name": "reply", "arguments": {"chat_id": "7", "text": "ok"}}})[0]
        self.assertEqual(got, [("7", "ok")])
        self.assertEqual(r["result"]["content"][0]["text"], "sent")
        self.assertEqual(len(s.handle({"id": 3, "method": "tools/list"})[0]["result"]["tools"]), 1)

    def test_unknown_tool_and_method(self):
        s = ChannelServer()
        self.assertIn("error", s.handle({"id": 1, "method": "tools/call", "params": {"name": "x"}})[0])
        self.assertIn("error", s.handle({"id": 2, "method": "nope"})[0])
        self.assertEqual(s.handle({"method": "notifications/initialized"}), [])

    def test_permission_request_forwarded_only_when_enabled(self):
        got = []
        req = {"method": "notifications/claude/channel/permission_request",
               "params": {"request_id": "abcde", "tool_name": "Bash"}}
        ChannelServer(on_permission=got.append).handle(req)
        self.assertEqual(got, [])
        ChannelServer(on_permission=got.append, relay_permissions=True).handle(req)
        self.assertEqual(got[0]["request_id"], "abcde")

    def test_verdict_parsing(self):
        p = ChannelServer.parse_verdict
        self.assertEqual(p("Yes ABCDE"), ("abcde", True))
        self.assertEqual(p("n abcde"), ("abcde", False))
        self.assertIsNone(p("yes"))
        self.assertIsNone(p("yes abcle"))  # 'l' is not in the id alphabet
        v = ChannelServer().verdict("ABCDE", False)
        self.assertEqual(v["params"], {"request_id": "abcde", "behavior": "deny"})

    def test_serve_loop_over_streams(self):
        lines = [json.dumps({"id": 1, "method": "ping"}), "not json", ""]
        out = io.StringIO()
        serve(ChannelServer(), io.StringIO("\n".join(lines)), out)
        self.assertEqual(json.loads(out.getvalue())["id"], 1)


if __name__ == "__main__":
    unittest.main()
