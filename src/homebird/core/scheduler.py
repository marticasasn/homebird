"""Runs due tasks. A task can only produce text for the owner, through the notifier
(so quiet hours apply). Routine tasks use no model; model tasks stop at the budget."""
import logging
from datetime import datetime
from .zones import zone as ZoneInfo

from .db import get_setting, set_setting

from .budget import PAUSED
from ..providers.base import ProviderError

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
        self.resume(ready)
        self.deliver(ready)

    def resume(self, ready):
        pending = self.tasks.db.execute("SELECT id,payload FROM deferred WHERE kind='task'").fetchall()
        current = {str(t["id"]): t for t in self.tasks.all()}
        for key, stamp in pending:
            task = current.get(key)
            if task is None or task["status"] != "active" or str(task["created"]) != stamp:
                self.budget.drop("task", key)
            elif not any(t["id"] == task["id"] for t in ready):
                ready.append(task)

    def deliver(self, ready):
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
        name = self.budget.cfg.routes[0]["provider"]
        if self.budget.pending or self.budget.usage(name)["level"] in ("low", "out"):
            self.budget.defer("task", t["id"], name, str(t["created"]))
            if self.budget.exhausted():
                return PAUSED if self.budget.warn_once() else None
            if not self.budget.pending and (state := self.budget.notice(name)):
                return f"Model quota {state['level']}. Background work paused."
            return None
        self.budget.drop("task", t["id"])
        try:
            return f"Task #{t['id']}:\n{self.ask(t['instructions'])}"
        except ProviderError as exc:
            if exc.code == "plan_limit":
                self.budget.defer("task", t["id"], name, str(t["created"]))
                return "Model limit reached. Task queued." if self.budget.notice(name) else None
            return str(exc)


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
