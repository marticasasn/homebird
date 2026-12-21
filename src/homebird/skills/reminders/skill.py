"""Reminders. Deterministic: no model involved.

/remind 30m call the dentist      (m, h or d)
/remind 2026-12-20 09:00 buy gift (in the configured timezone)
A reminder only writes to Homebird's own database, so it is a declared local action:
no button, but it is audited. Anything that leaves the machine still needs a button.
"""
import re
from datetime import datetime
from ...core.zones import zone as ZoneInfo

from homebird.core.skills import Skill

UNITS = {"m": 60, "h": 3600, "d": 86400}


def parse_when(args, now, tz):
    """Returns (due_ts, text) or None."""
    m = re.match(r"(\d+)([mhd])\s+(.+)$", args, re.S)
    if m:
        return now + int(m[1]) * UNITS[m[2]], m[3].strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})\s+(.+)$", args, re.S)
    if m:
        try:
            when = datetime.strptime(f"{m[1]} {m[2]}", "%Y-%m-%d %H:%M")
        except ValueError:
            return None
        return int(when.replace(tzinfo=ZoneInfo(tz)).timestamp()), m[3].strip()
    return None


def setup(ctx):
    ctx.db.execute("CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY, "
                   "due INTEGER, text TEXT, sent INTEGER DEFAULT 0)")
    ctx.db.commit()


def remind(ctx, msg, args):
    parsed = parse_when(args, ctx.clock(), ctx.tz)
    if not parsed:
        return "Usage: /remind 30m text   or   /remind 2026-12-20 09:00 text"
    due, text = parsed
    if due <= ctx.clock():
        return "That time is in the past."
    when = datetime.fromtimestamp(due, ZoneInfo(ctx.tz)).strftime("%Y-%m-%d %H:%M")
    return ctx.propose("reminders", "add", {"due": due, "text": text},
                       f"Remind you at {when} ({ctx.tz}): {text}", msg.chat_id)


def add(ctx, payload):
    ctx.db.execute("INSERT INTO reminders(due, text) VALUES(?,?)",
                   (payload["due"], payload["text"]))
    ctx.db.commit()
    return "Reminder saved."


def tick(ctx):
    rows = ctx.db.execute("SELECT id, text FROM reminders WHERE sent=0 AND due<=?",
                          (ctx.clock(),)).fetchall()
    for row in rows:
        ctx.notifier.add("Reminder: " + row["text"], "normal")
        ctx.db.execute("UPDATE reminders SET sent=1 WHERE id=?", (row["id"],))
    ctx.db.commit()


SKILL = Skill("reminders", commands={"remind": remind}, executors={"add": add},
              local_actions=frozenset({"add"}), setup=setup, tick=tick, help="/remind 30m text  (saved locally, no approval needed)")
