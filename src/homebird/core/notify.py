"""Notices with urgency and quiet hours.

'high' goes out at once. 'normal' and 'low' wait while quiet hours last and are
delivered together afterwards (noise becomes one summary, not many pings).
"""
from datetime import datetime
from .zones import zone as ZoneInfo


def in_quiet(quiet, now_ts, tz="UTC"):
    """quiet is 'HH:MM-HH:MM' (may wrap midnight); '' disables it."""
    if not quiet:
        return False
    start, end = quiet.split("-")
    t = datetime.fromtimestamp(now_ts, ZoneInfo(tz)).strftime("%H:%M")
    if start <= end:
        return start <= t < end
    return t >= start or t < end


class Notifier:
    def __init__(self, db, clock, quiet="", tz="UTC"):
        self.db, self.clock, self.quiet, self.tz = db, clock, quiet, tz
        db.execute("CREATE TABLE IF NOT EXISTS notices(id INTEGER PRIMARY KEY, ts INTEGER, "
                   "urgency TEXT, text TEXT, sent INTEGER DEFAULT 0)")
        db.commit()

    def add(self, text, urgency="normal"):
        self.db.execute("INSERT INTO notices(ts, urgency, text) VALUES(?,?,?)",
                        (self.clock(), urgency, text))
        self.db.commit()

    def flush(self, send):
        """Deliver what is allowed now. send(text) -> None. Returns count sent."""
        quiet = in_quiet(self.quiet, self.clock(), self.tz)
        rows = self.db.execute("SELECT * FROM notices WHERE sent=0 ORDER BY id").fetchall()
        rows = [r for r in rows if r["urgency"] == "high" or not quiet]
        if not rows:
            return 0
        if len(rows) == 1:
            send(rows[0]["text"])
        else:
            send("Summary:\n" + "\n".join("- " + r["text"] for r in rows))
        self.db.executemany("UPDATE notices SET sent=1 WHERE id=?", [(r["id"],) for r in rows])
        self.db.commit()
        return len(rows)
