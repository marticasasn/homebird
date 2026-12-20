"""Runs due tasks. A task can only produce text for the owner, through the notifier
(so quiet hours apply). Routine tasks use no model; model tasks stop at the budget."""
import logging

log = logging.getLogger("homebird")


class Scheduler:
    def __init__(self, tasks, budget, notifier, tz, ask, run_job):
        """tz() -> zone name; ask(prompt) -> text (counts as a model call);
        run_job(name) -> text (a read-only skill job)."""
        self.tasks, self.budget, self.notifier = tasks, budget, notifier
        self.tz, self.ask, self.run_job = tz, ask, run_job

    def tick(self):
        for t in self.tasks.due(self.tz()):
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
            if self.budget.warn_once():
                return ("Daily model budget reached. Tasks that use the model are paused until "
                        "tomorrow; the others keep running.")
            return None
        return f"Task #{t['id']}:\n{self.ask(t['instructions'])}"
