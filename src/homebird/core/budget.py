"""Usage counter per provider and day, with a daily cap.

Counts model calls and characters; the cost is only an estimate and only when the
user sets a price for the provider (usd_per_mtok). Routine tasks never call this.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from .db import get_setting, set_setting


PAUSED = ("Daily model budget reached. Chat and tasks using the model pause until tomorrow. "
          "Other tasks keep running.")


class Budget:
    def __init__(self, db, clock, cfg):
        self.db, self.clock, self.cfg = db, clock, cfg
        db.execute("CREATE TABLE IF NOT EXISTS usage(day TEXT, provider TEXT, calls INTEGER, "
                   "chars INTEGER, PRIMARY KEY(day, provider))")
        db.commit()

    def day(self):
        return datetime.fromtimestamp(self.clock(), ZoneInfo(self.cfg.timezone)).strftime("%Y-%m-%d")

    def record(self, provider, prompt, answer=""):
        self.db.execute("INSERT INTO usage VALUES(?,?,1,?) ON CONFLICT(day, provider) DO UPDATE "
                        "SET calls=calls+1, chars=chars+excluded.chars",
                        (self.day(), provider, len(prompt) + len(answer)))
        self.db.commit()

    def totals(self, prefix):
        """(calls, estimated_usd) for days starting with prefix; usd is None without prices."""
        rows = self.db.execute("SELECT provider, SUM(calls), SUM(chars) FROM usage "
                               "WHERE day LIKE ? GROUP BY provider", (prefix + "%",)).fetchall()
        usd = [r[2] / 4 / 1e6 * self.cfg.usd_per_mtok[r[0]]
               for r in rows if r[0] in self.cfg.usd_per_mtok]
        return sum(r[1] for r in rows), (sum(usd) if usd else None)

    def exhausted(self):
        calls, usd = self.totals(self.day())
        return calls >= self.cfg.budget_calls or bool(
            self.cfg.budget_usd and usd is not None and usd >= self.cfg.budget_usd)

    def warn_once(self):
        """True the first time it is asked on a given day (so the user is told once)."""
        if get_setting(self.db, "budget_warned") == self.day():
            return False
        set_setting(self.db, "budget_warned", self.day())
        return True

    def report(self):
        today, month = self.totals(self.day()), self.totals(self.day()[:7])
        lines = [f"Today: {today[0]} of {self.cfg.budget_calls} model answers" + self._usd(today[1]),
                 f"This month: {month[0]} model answers" + self._usd(month[1])]
        rows = self.db.execute("SELECT provider, calls FROM usage WHERE day=?",
                               (self.day(),)).fetchall()
        lines += [f"  {r[0]}: {r[1]}" for r in rows]
        if self.exhausted():
            lines.append(PAUSED)
        return "\n".join(lines)

    def _usd(self, usd):
        return "" if usd is None else f" (about ${usd:.2f}, estimate)"
