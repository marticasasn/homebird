"""Cuotas locales. Los plazos de reintento no son restablecimientos del plan."""
import json
from datetime import datetime, timedelta

from ..channels.base import Inbound
from ..providers.base import ProviderError

from .budget import Budget
from .db import get_setting, set_setting
from .zones import zone

SHORT, WEEK = 18000, 604800


class Quota(Budget):
    def __init__(self, db, clock, cfg):
        super().__init__(db, clock, cfg)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS samples(provider TEXT, ts INTEGER, tokens INTEGER);
            CREATE INDEX IF NOT EXISTS sample_time ON samples(provider,ts);
            CREATE TABLE IF NOT EXISTS deferred(kind TEXT, id TEXT, provider TEXT, payload TEXT,
                PRIMARY KEY(kind,id));
        """)
        self.pending = 0

    def window(self, name, seconds, since=None):
        start = self.clock()-seconds
        if since is not None:
            start = max(start, since-1)
        calls, tokens, first = self.db.execute(
            "SELECT count(*),coalesce(sum(tokens),0),min(ts) FROM samples WHERE provider=? AND ts>?",
            (name, start)).fetchone()
        return dict(calls=calls, tokens=tokens, expires=None if first is None else first+seconds)

    def record(self, provider, prompt, answer="", error=None):
        now = self.clock()
        tokens = getattr(answer, "tokens", None)
        if tokens is None:
            tokens = (len(prompt)+len(answer)+3)//4
        self.db.execute("DELETE FROM samples WHERE ts<=?", (now-WEEK,))
        self.db.execute("INSERT INTO samples VALUES(?,?,?)", (provider, now, tokens))
        super().record(provider, prompt, answer)
        limits = getattr(answer, "limits", None) or getattr(error, "limits", None)
        if limits is not None:
            set_setting(self.db, "limits:"+provider,
                        [(unit, used, cap, now+delay) for unit, used, cap, delay in limits])
        if getattr(error, "code", None) == "plan_limit":
            delay = getattr(error, "retry_after", None)
            previous = get_setting(self.db, "blocked:"+provider, {})
            calls = self.window(provider, SHORT, previous.get("retry"))["calls"]-1
            set_setting(self.db, "blocked:"+provider,
                        dict(retry=now+max(1, delay if delay is not None else 900),
                             reset=None if delay is None else now+delay,
                             learned=calls if calls > 0 else previous.get("learned")))

    def daily(self):
        now = datetime.fromtimestamp(self.clock(), zone(self.cfg.timezone))
        tomorrow = (now+timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return self.totals(self.day())[0]+self.pending, self.cfg.budget_calls, int(tomorrow.timestamp())

    def usage(self, name):
        used, cap, end = self.daily()
        short, week = self.window(name, SHORT), self.window(name, WEEK)
        block = get_setting(self.db, "blocked:"+name, {})
        queued = self.db.execute("SELECT count(*) FROM deferred WHERE provider=?", (name,)).fetchone()[0]
        result = dict(provider=name, queued=queued, windows={"5h": short, "week": week},
                      used=used, limit=cap, resets_at=end, source="estimate", unit="calls")
        if name == "none":
            return dict(result, level="unknown", limit=None, resets_at=None)
        if self.exhausted() or used >= cap:
            if used < cap:
                result.update(used=self.totals(self.day())[1], limit=self.cfg.budget_usd, unit="usd")
            return dict(result, level="out")
        limits = [row for row in get_setting(self.db, "limits:"+name, []) if row[3] > self.clock()]
        if block.get("retry", 0) > self.clock():
            for unit, n, maximum, reset in limits:
                if n == maximum:
                    return dict(result, level="out", used=n, limit=maximum, source="provider",
                                unit=unit, resets_at=max(reset, block["retry"]))
            return dict(result, level="out", used=short["calls"], limit=block["learned"],
                        resets_at=block["reset"], retry_at=block["retry"])
        return self.evaluate(result, limits, block)

    def evaluate(self, result, limits, block):
        name = result["provider"]
        threshold = 1-self.reserve()
        daily = result["used"]/result["limit"]
        if limits:
            unit, n, maximum, reset = max(limits, key=lambda x: x[1]/x[2])
            if n/maximum >= daily or daily < threshold:
                result.update(source="provider", unit=unit, used=n, limit=maximum, resets_at=reset)
        elif block.get("learned"):
            recent = self.window(name, SHORT, block["retry"])
            if recent["calls"] and recent["calls"] >= block["learned"]*threshold:
                return dict(result, level="low", used=recent["calls"], limit=block["learned"],
                            resets_at=recent["expires"])
        ratio = result["used"]/result["limit"]
        return dict(result, level="out" if ratio >= 1 else "low" if ratio >= threshold else "ok")

    def reserve(self):
        return self.cfg.quota.get("reserve", 20)/100

    def defer(self, kind, key, name, payload=""):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO deferred VALUES(?,?,?,?)", (kind, key, name, payload))

    def drop(self, kind, key):
        with self.db:
            self.db.execute("DELETE FROM deferred WHERE kind=? AND id=?", (kind, key))

    def notice(self, name):
        state = self.usage(name)
        key = "notice:"+name
        previous = get_setting(self.db, key, {})
        if previous.get("level") != state["level"] or (previous.get("until") or float("inf")) <= self.clock():
            set_setting(self.db, key, dict(level=state["level"], until=state["resets_at"]))
            if state["level"] in ("out", "low"):
                return state

    def choices(self, app, current, image=False):
        cfg = app.cfg
        result = {}
        for name in cfg.quota.get("fallback_order", []):
            provider = app.providers.get(name)
            if not provider or name == current or name not in cfg.quota.get("consent", []):
                continue
            if (image and not provider.accepts_images) or app.budget.usage(name)["level"] == "out":
                continue
            route = next((r for r in cfg.routes if r["provider"] == name), None)
            if name in ("openai", "groq", "openrouter") and not app.cfg.provider_keys.get(provider.key_env):
                continue
            if name == "chatgpt":
                from .chatgpt_auth import session_code
                if session_code() != "authorized":
                    continue
            if name == "claude_cli":
                import shutil
                if not shutil.which(provider.binary):
                    continue
            if route:
                result[name] = route
            elif cfg.providers.get(name, {}).get("model"):
                result[name] = dict(provider=name, model=cfg.providers[name]["model"])
        return result

    def switch(self, app, msg, key, selected):
        route = self.choices(app, self.cfg.routes[0]["provider"]).get(selected)
        row = self.db.execute("SELECT j.payload FROM deferred d JOIN jobs j ON j.id=d.id "
                              "WHERE d.kind='chat' AND d.id=?", (key,)).fetchone()
        if row and route and msg.user_id == app.auth.owner == msg.chat_id:
            original = Inbound(**json.loads(row[0]))
            if original.user_id == original.chat_id == msg.user_id:
                self.drop("chat", key)
                return self.chat(app, original, route, key)
        app.reply(msg, "Request or provider unavailable.")

    def chat(self, app, msg, route, job_id):
        name = route["provider"]
        try:
            text = app.ask(msg.text.strip(), route, True) or "(empty answer)"
        except ProviderError as exc:
            if exc.code != "plan_limit" or job_id is None:
                return app.reply(msg, str(exc))
            self.defer("chat", job_id, name)
            buttons = []
            if app.auth.owner == msg.user_id == msg.chat_id:
                buttons = [(f"Send to {n} (may cost money)", f"fallback:{job_id}:{n}")
                           for n in self.choices(app, name)]
            if self.notice(name) or buttons:
                reset = self.usage(name)["resets_at"]
                when = datetime.fromtimestamp(reset, zone(self.cfg.timezone)) if reset else None
                text = f"Queued until {when}." if when else "Queued. Reset time unknown."
                app.reply(msg, text, buttons or None)
            return
        app.reply(msg, text)
        notice = self.notice(name)
        if notice and notice["level"] == "low":
            app.reply(msg, "Model quota low. Background work paused.")
        elif notice and notice["level"] == "out" and not self.exhausted():
            app.reply(msg, "Model quota reached. New messages will wait in the queue.")

    def replay(self, app):
        rows = self.db.execute("SELECT d.id,d.provider,j.payload FROM deferred d JOIN jobs j "
                               "ON j.id=d.id WHERE kind='chat' ORDER BY j.id").fetchall()
        for key, name, payload in rows:
            if self.usage(name)["level"] == "out":
                continue
            msg = Inbound(**json.loads(payload))
            route = self.cfg.routes[0]
            if route["provider"] != name:
                route = self.choices(app, "").get(name)
            if route and app.auth.check(msg.user_id):
                self.drop("chat", key)
                self.chat(app, msg, route, key)
