"""Experimental: Homebird as a Claude Code "channel" (an MCP server over stdio).

Pure protocol, stdlib only, no network and no Claude needed to test it.
Homebird filters senders (allowlist) BEFORE calling push(); this module never
decides who may talk. See docs: code.claude.com/docs/en/channels-reference
(research preview: the contract may change).
"""
import json
import re
import sys

PROTOCOL_VERSION = "2025-06-18"
_IDENT = re.compile(r"^[A-Za-z0-9_]+$")
_VERDICT = re.compile(r"^\s*(y|yes|n|no)\s+([a-km-z]{5})\s*$", re.I)


class ChannelServer:
    def __init__(self, name="homebird", on_reply=None, on_permission=None,
                 relay_permissions=False, instructions=None):
        self.name = name
        self.on_reply = on_reply or (lambda chat_id, text: None)
        self.on_permission = on_permission or (lambda req: None)
        self.relay_permissions = relay_permissions
        self.instructions = instructions or (
            f'Messages arrive as <channel source="{name}" chat_id="...">. '
            "Reply with the reply tool, passing the chat_id from the tag.")

    # --- outbound to Claude Code (notifications) -------------------------
    def push(self, content, meta=None):
        meta = {k: str(v) for k, v in (meta or {}).items() if _IDENT.match(str(k))}
        return {"jsonrpc": "2.0", "method": "notifications/claude/channel",
                "params": {"content": content, "meta": meta}}

    def verdict(self, request_id, allow):
        return {"jsonrpc": "2.0", "method": "notifications/claude/channel/permission",
                "params": {"request_id": request_id.lower(),
                           "behavior": "allow" if allow else "deny"}}

    @staticmethod
    def parse_verdict(text):
        """'yes abcde' -> (request_id, True); anything else -> None."""
        m = _VERDICT.match(text or "")
        if not m:
            return None
        return m.group(2).lower(), m.group(1).lower().startswith("y")

    # --- inbound from Claude Code (requests / notifications) -------------
    def handle(self, msg):
        """Return the list of messages to write back for one incoming message."""
        method, mid = msg.get("method"), msg.get("id")
        if method == "initialize":
            exp = {"claude/channel": {}}
            if self.relay_permissions:
                exp["claude/channel/permission"] = {}
            return [self._ok(mid, {
                "protocolVersion": msg.get("params", {}).get("protocolVersion", PROTOCOL_VERSION),
                "capabilities": {"experimental": exp, "tools": {}},
                "serverInfo": {"name": self.name, "version": "0.0.1"},
                "instructions": self.instructions})]
        if method == "tools/list":
            return [self._ok(mid, {"tools": [{
                "name": "reply", "description": "Send a message back over this channel",
                "inputSchema": {"type": "object", "required": ["chat_id", "text"],
                                "properties": {"chat_id": {"type": "string"},
                                               "text": {"type": "string"}}}}]})]
        if method == "tools/call":
            p = msg.get("params", {})
            if p.get("name") != "reply":
                return [self._err(mid, -32602, f"unknown tool: {p.get('name')}")]
            a = p.get("arguments") or {}
            self.on_reply(str(a.get("chat_id", "")), str(a.get("text", "")))
            return [self._ok(mid, {"content": [{"type": "text", "text": "sent"}]})]
        if method == "notifications/claude/channel/permission_request" and self.relay_permissions:
            self.on_permission(msg.get("params", {}))
            return []
        if method == "ping":
            return [self._ok(mid, {})]
        if mid is not None:  # unknown request: must answer
            return [self._err(mid, -32601, f"method not found: {method}")]
        return []  # unknown notification (e.g. notifications/initialized)

    @staticmethod
    def _ok(mid, result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _err(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def serve(server, stdin=None, stdout=None):
    """Blocking newline-delimited JSON-RPC loop (MCP stdio transport)."""
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        for out in server.handle(msg):
            stdout.write(json.dumps(out) + "\n")
            stdout.flush()
