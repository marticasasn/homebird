"""Runs due tasks. A task can only produce text for the owner, through the notifier
(so quiet hours apply). Routine tasks use no model; model tasks stop at the budget."""
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from .db import get_setting, set_setting

from .budget import PAUSED

log = logging.getLogger("homebird")


class Scheduler:
    def __init__(self, tasks, budget, notifier, tz, ask, run_job):
        """tz() -> zone name; ask(prompt) -> text (counts as a model call);
        run_job(name) -> text (a read-only skill job)."""
        self.tasks, self.budget, self.notifier = tasks, budget, notifier
        self.tz, self.ask, self.run_job = tz, ask, run_job

    def tick(self):
        tz = self.tz()
        now = self.tasks.clock()
        gap = now - get_setting(self.tasks.db, "scheduler_tick", now)
        ready, missed = self.tasks.due(tz)
        if gap > 600 or missed:
            self.notifier.add(recovery_notice(gap, missed, tz))
        set_setting(self.tasks.db, "scheduler_tick", now)
        for t in ready:
            try:
                text = self.run(t)
            except Exception as exc:  # class only: messages may hold data
                log.error("task %s failed: %s", t["id"], type(exc).__name__)
                text = f"Task #{t['id']} failed ({type(exc).__name__})."
            if text:
                self.notifier.add(text, "normal")

    def run(self, t):
        if t["type"] == "reminder":
            return "Reminder: " + t["instructions"]
        if t["type"] == "skill":
            return f"{t['skill']}:\n{self.run_job(t['skill'])}"
        if self.budget.exhausted():
            return PAUSED if self.budget.warn_once() else None
        return f"Task #{t['id']}:\n{self.ask(t['instructions'])}"


def recovery_notice(gap, missed, tz):
    lines = []
    if gap > 600:
        lines.append(f"Scheduler paused for {gap // 60} min.")
    if gap > 86400:
        lines.append("Telegram may have lost messages during this time.")
    if missed:
        lines.append(f"Missed tasks (first due time, {tz}). Next runs stay scheduled.")
        for task, slot in missed:
            when = datetime.fromtimestamp(slot, ZoneInfo(tz))
            label = task["skill"] or task["instructions"]
            lines.append(f"#{task['id']} {when:%Y-%m-%d %H:%M} {label[:48]}")
    return "\n".join(lines)
