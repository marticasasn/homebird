"""Telegram via the Bot API, long polling, stdlib only. No webhook, no open port."""
import json
import logging
import urllib.request

from .base import Channel, Inbound

log = logging.getLogger("homebird.telegram")


class Telegram(Channel):
    def __init__(self, token, call=None):
        self.token, self.offset = token, 0
        self._call = call or self._http

    def _http(self, method, params, timeout=40):
        url = f"https://api.telegram.org/bot{self.token}/{method}"
        req = urllib.request.Request(url, json.dumps(params).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return json.loads(resp.read())

    def poll(self):
        try:
            data = self._call("getUpdates", {"offset": self.offset, "timeout": 25})
        except Exception as exc:  # never log the exception text: it holds the URL/token
            log.warning("getUpdates failed: %s", type(exc).__name__)
            return []
        return [i for u in data.get("result", []) if (i := self._parse(u))]

    def _parse(self, update):
        self.offset = max(self.offset, update["update_id"] + 1)
        if "callback_query" in update:
            q = update["callback_query"]
            self._safe("answerCallbackQuery", {"callback_query_id": q["id"]})
            msg = q.get("message", {})
            return Inbound(q["from"]["id"], msg.get("chat", {}).get("id", q["from"]["id"]),
                           button=q.get("data", ""))
        msg = update.get("message")
        if msg and "text" in msg and "from" in msg:
            return Inbound(msg["from"]["id"], msg["chat"]["id"], msg["text"])
        return None

    def _safe(self, method, params):
        try:
            return self._call(method, params)
        except Exception as exc:
            log.warning("%s failed: %s", method, type(exc).__name__)

    def send(self, chat_id, text, buttons=None):
        params = {"chat_id": chat_id, "text": text[:4000]}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [
                [{"text": label, "callback_data": data} for label, data in buttons]]}
        self._safe("sendMessage", params)
