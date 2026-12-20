import sqlite3

from homebird.channels.fake import FakeChannel
from homebird.core import skills as skills_mod
from homebird.core.app import App
from homebird.core.config import Config
from homebird.core.db import set_setting
from homebird.providers.fake import FakeProvider


class Clock:
    def __init__(self, t=1_800_000_000):  # a fixed instant, mid-day UTC
        self.t = t

    def __call__(self):
        return self.t


def make_app(allowed=(111,), skills=("reminders",), fetch=None, clock=None, fresh=False, memory_dir=None, **cfg_kw):
    cfg = Config(allowed_users=list(allowed), skills=list(skills), quiet_hours="", **cfg_kw)
    cfg.memory_dir = memory_dir or ""
    cfg.routes = [{"tier": "s", "max_chars": 20, "provider": "fake", "model": "m-small"},
                  {"tier": "l", "max_chars": 9999, "provider": "fake", "model": "m-large"}]
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    if not fresh:  # most tests are not about the first-run setup
        set_setting(db, "profile", {"skipped": True})
    chan, prov, clock = FakeChannel(), FakeProvider(), clock or Clock()
    app = App(cfg, chan, {"fake": prov}, skills_mod.load(cfg.skills), db, fetch=fetch,
              clock=clock)
    app.db_rows = lambda table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    return app, chan, prov, clock
