"""The loop: channel -> auth -> queue -> command / model -> reply.

Anything with side effects goes through Approvals. Plain text goes to the
model chosen by the router table; the model has no tools. The model may only
propose a task as JSON (/new); tasks.validate() decides, your button saves it.
"""
import logging
import os
import time
from datetime import datetime
from .zones import zone as ZoneInfo

from . import router, recipes
from .approvals import Approvals, Proposal
from .auth import Auth
from .budget import PAUSED
from .quota import Quota
from .db import get_setting, set_setting
from .notify import Notifier
from .queue import JobQueue
from .scheduler import Scheduler
from .profile_context import with_profile
from .setup import Setup, planned, write_profile
from .skills import Context
from .tasks import Tasks, describe, from_model, model_prompt, parse_fast, schedule_text, validate
from ..channels.base import Inbound
from ..providers.base import ProviderError

log = logging.getLogger("homebird")


def _duration(seconds):
    """24h, 90 min: how long a proposal stays valid, in words a person reads."""
    return f"{seconds // 3600}h" if seconds % 3600 == 0 else f"{max(1, seconds // 60)} min"

HELP = ("Commands: /setup (answer a few questions), /new (create a task by talking), /tasks, "
        "/budget, /pending (waiting approvals), /audit, /help.\n"
        "Try: every Monday at 9 remind me to send the report.\n"
        "With a model connected, other messages go to it. Prefix with ! to use the largest model.")


NO_MODEL = ('No model connected. Try /new every Monday at 9 remind me to plan, /tasks or /setup. '
            'For chat, set provider = "ollama" and model = "llama3.2" under [[routes]] in '
            'config.toml, start Ollama and restart Homebird.')


def provider_help(name):
    hint = {"ollama": "Check that Ollama is running and the model is installed.",
            "claude_cli": "Check that the Claude CLI is installed and signed in."}
    return f"Could not get an answer from {name}. " + hint.get(
        name, "Check the provider and model in config.toml and restart Homebird.")


class App:
    def __init__(self, cfg, channel, providers, skills, db, fetch=None, clock=time.time):
        self.cfg, self.channel, self.providers, self.skills = cfg, channel, providers, skills
        self.clock = lambda: int(clock())
        self.auth = Auth(cfg.allowed_users)
        self.approvals = Approvals(db, self.clock, cfg.approval_ttl)
        self.notifier = Notifier(db, self.clock, cfg.quiet_hours, cfg.timezone)
        self.queue = JobQueue(db, self.clock)
        self.queue.requeue_stale()
        self.ctx = {}
        for name, skill in skills.items():
            self.ctx[name] = Context(db, cfg.skill_options.get(name, {}), self.clock,
                                     cfg.timezone, self.notifier, self.approvals, fetch, skill)
            if skill.setup:
                skill.setup(self.ctx[name])
        self.commands = {c: (s, fn) for s in skills.values() for c, fn in s.commands.items()}
        self.db, self.jobs = db, {j: (s.name, fn) for s in skills.values() for j, fn in s.jobs.items()}
        self.memory_dir = cfg.memory_dir or os.path.join(os.path.dirname(cfg.db_path) or ".", "memory")
        self.budget, self.tasks = Quota(db, self.clock, cfg), Tasks(db, self.clock)
        self.setup = Setup(cfg, self.jobs, self.save_profile)
        self.scheduler = Scheduler(self.tasks, self.budget, self.notifier, lambda: cfg.timezone,
                                   lambda prompt: self.ask(prompt, cfg.routes[0], True), self.run_job)
        profile = get_setting(db, "profile")
        if profile and not profile.get("skipped"):
            self.apply_profile(profile)

    # --- user settings, model calls, tasks ---------------------------------
    def apply_profile(self, p):
        self.cfg.timezone, self.cfg.quiet_hours = p["timezone"], p["quiet_hours"]
        self.cfg.budget_calls = p["budget_calls"]
        self.notifier.quiet, self.notifier.tz = p["quiet_hours"], p["timezone"]
        for ctx in self.ctx.values():
            ctx.tz = p["timezone"]

    def save_profile(self, p):
        def write():
            set_setting(self.db, "profile", p)
            write_profile(self.memory_dir, p)
            self.tasks.clear_recipes()
            for tag, spec in planned(p, self.jobs):
                self.tasks.add(spec, recipe=tag)
            self.apply_profile(p)
            return "Saved. You can read what I know in the memory folder (profile.md). Try /tasks or /new."
        return self.approvals.run_local("setup", "save", {"recipes": p["recipes"]}, write)

    def ask(self, prompt, route, use_profile=False):
        """The one place that calls a model, so every call is counted. With use_profile the
        user's name and work go in as a bounded data block (see profile_context)."""
        name = route["provider"]
        if name == "none":
            raise ProviderError(NO_MODEL)
        provider = self.providers.get(name)
        if provider is None:
            raise ProviderError("Check provider and model under [[routes]] in config.toml and restart Homebird.")
        if self.budget.usage(name)["level"] == "out":
            raise ProviderError("Model quota reached", "plan_limit")
        failure = None
        out = ""
        if use_profile:
            prompt = with_profile(prompt, get_setting(self.db, "profile"))
        try:
            out = provider.run(prompt, route.get("model", ""))
            return out
        except ProviderError as exc:
            failure = exc
            if name == "chatgpt" or exc.code == "plan_limit":
                raise
            raise ProviderError(provider_help(name)) from None
        finally:
            self.budget.record(name, prompt, out, failure)

    def model_answer(self, prompt, route):
        try:
            return self.ask(prompt, route, True) or "(empty answer)"
        except ProviderError as exc:
            return str(exc)

    def run_job(self, name):
        skill, fn = self.jobs[name]
        if not recipes.selected(self).get(skill):
            return ""
        out = fn(self.ctx[skill], None, "")
        return out if isinstance(out, str) else ""

    def say(self, msg, pair):
        self.reply(msg, pair[0], pair[1])

    def propose_task(self, msg, spec):
        p = self.approvals.propose("core", "task_add", spec, "New task. " + describe(spec), msg.chat_id)
        self.send_proposal(msg.chat_id, p.id, p.hash, "core", "task_add", p.preview)

    def new_task(self, msg, args):
        spec = parse_fast(args)
        if spec is None:
            if not args:
                return self.reply(msg, "Say what and when, e.g. /new every Monday at 9 send me the agenda")
            if self.budget.exhausted():
                return self.reply(msg, "The model budget is used up today. Try a simple form: "
                                       "/new every Monday at 9 remind me to ...")
            prompt = model_prompt(args, self.jobs)
            try:
                spec, why = from_model(self.ask(prompt, router.pick(self.cfg.routes, prompt)), self.jobs)
            except ProviderError as exc:
                return self.reply(msg, f"{exc} Nothing was saved.")
            if spec is None:
                return self.reply(msg, f"I could not turn that into a task ({why}). Nothing was saved.")
        self.propose_task(msg, spec)

    def core_exec(self, action, payload):
        spec, why = validate(payload, self.jobs)  # checked again at execution
        if action != "task_add" or spec is None:
            raise ValueError(why or "unknown action")
        return f"Task #{self.tasks.add(spec)} saved: {schedule_text(spec['schedule'])}."

    def show_tasks(self, msg):
        rows = self.tasks.all()
        for r in rows:
            paused = r["status"] != "active"
            self.channel.send(msg.chat_id, f"#{r['id']}{' (paused)' if paused else ''} {describe(r)}",
                              [("Resume" if paused else "Pause", f"tp:{r['id']}"), ("Delete", f"td:{r['id']}")])
        if not rows:
            self.reply(msg, "No tasks yet. Try /setup or /new.")

    def task_button(self, kind, tid):
        rows = {r["id"]: r for r in self.tasks.all()}
        if tid not in rows:
            return "That task no longer exists."
        if kind == "td":  # deleting only touches our own database: a local action, audited
            return self.approvals.run_local("tasks", "delete", {"id": tid},
                                            lambda: self.tasks.delete(tid) or "Task deleted.")
        status = "paused" if rows[tid]["status"] == "active" else "active"
        self.tasks.set_status(tid, status)
        return f"Task #{tid} is now {status}."

    # --- input ---------------------------------------------------------
    def step(self):
        """One pass: read the channel, work the queue, run ticks, deliver notices."""
        for item in self.channel.poll():
            if self.auth.check(item.user_id):
                self.queue.put({"user_id": item.user_id, "chat_id": item.chat_id,
                                "text": item.text, "button": item.button})
        while (job := self.queue.take()) is not None:
            job_id, data = job
            try:
                self.handle(Inbound(**data), job_id)
                self.queue.finish(job_id)
            except Exception as exc:
                log.error("job failed: %s", type(exc).__name__)
                self.queue.finish(job_id, ok=False)
        enabled = recipes.selected(self)
        for name, skill in self.skills.items():
            if skill.tick and enabled.get(name):
                skill.tick(self.ctx[name])
        self.budget.replay(self)
        self.scheduler.tick()
        owner = self.auth.owner
        if owner is None and self.cfg.web.get("enabled") and not self.cfg.token:
            owner = 0
        if owner is not None:
            self.notifier.flush(lambda text: self.channel.send(owner, text))

    def run(self):
        log.info("homebird running; allowed users: %d", len(self.auth.allowed))
        while True:
            self.step()

    # --- handling ------------------------------------------------------
    def reply(self, inbound, text, buttons=None):
        self.channel.send(inbound.chat_id, text, buttons)

    def handle(self, msg, job_id=None):
        if msg.button:
            return self.on_button(msg)
        text = msg.text.strip()
        if text.startswith("/"):
            cmd, _, args = text[1:].partition(" ")
            return self.on_command(msg, cmd.split("@")[0].lower(), args.strip())
        if self.setup.active(msg.chat_id):
            return self.say(msg, self.setup.answer(msg.chat_id, text=text))
        if get_setting(self.db, "profile") is None:  # first message from the owner
            return self.say(msg, self.setup.start(msg.chat_id))
        if (spec := parse_fast(text)) is not None:
            return self.propose_task(msg, spec)
        if self.over_limit():
            return self.reply(msg, "Daily limit reached. Try again tomorrow.")
        route = router.pick(self.cfg.routes, text)
        if route["provider"] == "none":
            return self.reply(msg, NO_MODEL)
        if self.budget.exhausted():
            if job_id is not None:
                self.budget.defer("chat", job_id, route["provider"])
            if self.budget.warn_once():
                self.reply(msg, PAUSED)
            return
        self.budget.chat(self, msg, route, job_id)

    def over_limit(self, incoming=0):
        tz = ZoneInfo(self.cfg.timezone)
        start = datetime.fromtimestamp(self.clock(), tz).replace(hour=0, minute=0, second=0)
        return self.queue.count_today(int(start.timestamp())) + incoming > self.cfg.daily_limit

    def on_command(self, msg, cmd, args):
        if cmd == "setup" or (cmd == "start" and get_setting(self.db, "profile") is None):
            return self.say(msg, self.setup.start(msg.chat_id))
        if cmd == "new":
            return self.new_task(msg, args)
        if cmd == "tasks":
            return self.show_tasks(msg)
        if cmd == "budget":
            return self.reply(msg, self.budget.report())
        if cmd in ("start", "help"):
            extra = "\n".join(s.help for s in self.skills.values() if s.help)
            return self.reply(msg, HELP + ("\n" + extra if extra else ""))
        if cmd == "pending":
            return self.show_pending(msg)
        if cmd == "audit":
            rows = self.approvals.audit_log(10)
            return self.reply(msg, "\n".join(f"{r['proposal_id']} {r['event']} {r['detail']}"
                                             for r in rows) or "Empty.")
        if cmd in self.commands:
            skill, fn = self.commands[cmd]
            if not recipes.selected(self).get(skill.name):
                return self.reply(msg, "Module disabled.")
            out = fn(self.ctx[skill.name], msg, args)
            if isinstance(out, Proposal):  # a skill asked for an action: show the button
                return self.send_proposal(msg.chat_id, out.id, out.hash, out.skill,
                                          out.action, out.preview)
            return self.reply(msg, out) if out else None
        self.reply(msg, "Unknown command. /help")

    def show_pending(self, msg):
        rows = self.approvals.pending(msg.user_id) if msg.chat_id == msg.user_id else []
        if not rows:
            return self.reply(msg, "Nothing waiting for approval.")
        for r in rows:
            self.send_proposal(msg.chat_id, r["id"], r["payload_hash"][:12],
                               r["skill"], r["action"], r["preview"])

    def send_proposal(self, chat_id, pid, short_hash, skill, action, preview):
        text = (f"Approve?\n{preview}\n"
                f"({skill}.{action} · expires in {_duration(self.approvals.ttl)} · ref {pid})")
        self.channel.send(chat_id, text, [("Approve", f"ok:{pid}:{short_hash}"),
                                          ("Reject", f"no:{pid}")])

    def execute(self, skill, action, payload):
        if skill == "core":
            return self.core_exec(action, payload)
        if not recipes.selected(self).get(skill):
            raise ValueError("module_disabled")
        return self.skills[skill].executors[action](self.ctx[skill], payload)

    def on_button(self, msg):
        kind, _, rest = msg.button.partition(":")
        if kind == "su":
            if msg.button == "su:skip" and get_setting(self.db, "profile") is None:
                set_setting(self.db, "profile", {"skipped": True})
            return self.say(msg, self.setup.answer(msg.chat_id, button=msg.button))
        if kind in ("tp", "td"):
            return self.reply(msg, self.task_button(kind, int(rest)) if rest.isdigit() else "Unknown button.")
        if msg.chat_id != msg.user_id:
            return self.reply(msg, "Use your private chat.")
        pid, _, short_hash = rest.partition(":")
        if kind == "fallback":
            return self.budget.switch(self, msg, pid, short_hash)
        if kind == "ok":
            _, text = self.approvals.approve(pid, short_hash, msg.user_id, self.execute)
        elif kind == "no":
            text = self.approvals.reject(pid, msg.user_id)
        else:
            text = "Unknown button."
        self.reply(msg, text)
