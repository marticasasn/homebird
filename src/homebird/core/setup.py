"""Guided setup by chat. Fixed questions, one per message, buttons where possible.
No model is involved, so it works before any provider is configured.

State lives in memory (a restart means starting over). Saving writes the user's choices to
the database (key 'profile'), a readable memory/profile.md, and the chosen recipe tasks.
"""
import os
import re
from .zones import zone as ZoneInfo

from .recipes import PROFESSIONS
from .tasks import describe, validate

RECIPES = {  # key -> (label, task spec, job it needs or None)
    "agenda": ("Morning agenda", {"type": "skill", "schedule": "daily 08:00", "instructions": "",
                                  "use_llm": False, "skill": "agenda"}, "agenda"),
    "news": ("Morning headlines", {"type": "skill", "schedule": "daily 08:30", "instructions": "",
                                   "use_llm": False, "skill": "news"}, "news"),
    "plan": ("Plan the day (weekdays)", {"type": "reminder", "schedule": "weekdays 09:00",
             "instructions": "Pick the three things that matter today.", "use_llm": False,
             "skill": None}, None),
    "review": ("Weekly review (Friday)", {"type": "reminder", "schedule": "weekly fri 17:00",
               "instructions": "Weekly review: what went well, and what moves to next week?",
               "use_llm": False, "skill": None}, None),
}
QUIET = ["22:00-07:00", "23:00-08:00", "00:00-08:00"]
BUDGETS = [5, 20, 50, 100]
ORDER = ["name", "job", "pack", "watch", "quiet", "tz", "budget", "confirm"]


def clean(text, limit):
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", text)).strip()[:limit]


def valid_quiet(text):
    return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d", text))


def valid_zone(name):
    try:
        ZoneInfo(name)
        return bool(re.fullmatch(r"[A-Za-z_]+(/[A-Za-z_+\-0-9]+)*", name))
    except Exception:
        return False


def profile_markdown(p):
    lines = ["# Profile", "", f"- Name: {p['name']}", f"- Work: {p['job']}",
             f"- Time zone: {p['timezone']}", f"- Quiet hours: {p['quiet_hours'] or 'none'}",
             f"- Daily model budget: {p['budget_calls']} answers", "", "## Watching", ""]
    found = [f"- {RECIPES[k][0]}" for k in p["recipes"] if k in RECIPES]
    if p.get("profession") in PROFESSIONS:
        found.append(f"- Recipe: {PROFESSIONS[p['profession']]['label']}")
    lines += found or ["- nothing yet"]
    return "\n".join(lines) + "\n"


def write_profile(directory, p):
    os.makedirs(directory, mode=0o700, exist_ok=True)
    path = os.path.join(directory, "profile.md")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(profile_markdown(p))
    return path


def planned(p, jobs):
    """(recipe tag, spec) for everything the profile asks for. Skips tasks whose job is not
    installed and exact duplicates, so a profession never doubles a generic recipe."""
    out, seen = [], set()
    items = [(k, RECIPES[k][1]) for k in p["recipes"] if k in RECIPES]
    prof = p.get("profession")
    items += [("pack:" + prof, spec) for spec in PROFESSIONS.get(prof, {}).get("tasks", [])]
    for tag, spec in items:
        key = (spec["schedule"], spec["instructions"], spec["skill"])
        if key not in seen and validate(spec, jobs)[0] is not None:
            seen.add(key)
            out.append((tag, spec))
    return out


class Setup:
    def __init__(self, cfg, jobs, save):
        """jobs: names of available read-only jobs; save(profile) -> confirmation text."""
        self.cfg, self.jobs, self.save = cfg, set(jobs), save
        self.state = {}  # chat_id -> {"step": ..., "data": {...}}

    def active(self, chat):
        return chat in self.state

    def start(self, chat):
        self.state[chat] = {"step": "name", "data": {"recipes": []}}
        return ("Hi, I am Homebird. A few short questions and I will be set up (about a minute; "
                "redo it any time with /setup). What should I call you?", [("Not now", "su:skip")])

    def available(self, data):
        return [k for k, (_, _, job) in RECIPES.items()
                if k not in data["recipes"] and (job is None or job in self.jobs)]

    def ask(self, chat):
        st = self.state[chat]
        d = st["data"]
        step = st["step"]
        if step == "name":
            return "What should I call you?", [("Not now", "su:skip")]
        if step == "job":
            return f"Nice to meet you, {d['name']}. What do you do? A few words is enough.", None
        if step == "pack":
            return ("Want a ready-made set of tasks for your kind of work? You will see every task "
                    "in plain words before anything is saved.",
                    [(v["label"], f"su:pack:{k}") for k, v in PROFESSIONS.items()] + [("No thanks", "su:pack:none")])
        if step == "watch":
            left = self.available(d)
            if not left:
                return self.advance(chat)
            return ("What should I keep an eye on? Tap one at a time; each becomes a task you can "
                    "pause or delete later.",
                    [(RECIPES[k][0], f"su:watch:{k}") for k in left] + [("Done", "su:watch:done")])
        if step == "quiet":
            return ("When should I stay quiet? Notices wait and arrive together as one summary "
                    "afterwards. Tap one or type it as 22:30-07:00.",
                    [(q.replace("-", " to "), f"su:quiet:{q}") for q in QUIET] + [("Never", "su:quiet:none")])
        if step == "tz":
            return (f"Which time zone are you in? Type it like Europe/Madrid, or keep "
                    f"{self.cfg.timezone}.", [(f"Keep {self.cfg.timezone}", "su:tz:keep")])
        if step == "budget":
            return ("How many model answers may I use per day? Routine tasks use none; this caps "
                    "chat plus any task that does. At the cap, model tasks pause and I tell you once.",
                    [(str(b), f"su:budget:{b}") for b in BUDGETS])
        return self.summary(d), [("Save", "su:save"), ("Start over", "su:restart"), ("Cancel", "su:skip")]

    def summary(self, d):
        recipes = ", ".join(RECIPES[k][0] for k in d["recipes"]) or "nothing"
        prof = PROFESSIONS.get(d.get("profession"))
        pack = ""
        if prof:
            lines = [describe(spec) for tag, spec in planned(d, self.jobs) if tag.startswith("pack:")]
            pack = f"Recipe: {prof['label']}\n" + "\n".join("- " + x for x in lines) + "\n"
        return (f"Here is what I understood:\nName: {d['name']}\nWork: {d['job']}\nWatching: {recipes}\n{pack}"
                f"Quiet hours: {d['quiet_hours'] or 'none'}\nTime zone: {d['timezone']}\n"
                f"Daily model budget: {d['budget_calls']} answers\nSave this?")

    def advance(self, chat):
        st = self.state[chat]
        st["step"] = ORDER[ORDER.index(st["step"]) + 1]
        if st["step"] == "quiet":
            st["data"].update(quiet_hours=self.cfg.quiet_hours, timezone=self.cfg.timezone,
                              budget_calls=self.cfg.budget_calls)
        return self.ask(chat)

    def answer(self, chat, text="", button=""):
        """Handle a typed answer or a button ('su:...'). Returns (text, buttons)."""
        if button == "su:skip" or button == "su:restart":
            if button == "su:skip":
                self.state.pop(chat, None)
                return "Okay, nothing changed. Run /setup whenever you like.", None
            return self.start(chat)
        st = self.state.get(chat)
        if st is None:
            return "That setup is over. Run /setup to start again.", None
        step, d = st["step"], st["data"]
        _, _, field = button.partition(":")
        field, _, value = field.partition(":")
        if button and field != ("save" if step == "confirm" else step):
            return self.ask(chat)
        if step == "name" or step == "job":
            value = clean(text, 60 if step == "name" else 120)
            if not value or button:
                return self.ask(chat)
            d[step] = value
        elif step == "pack":
            if value not in PROFESSIONS and value != "none":
                return self.ask(chat)
            d["profession"] = value if value in PROFESSIONS else None
        elif step == "watch":
            if value in self.available(d):
                d["recipes"].append(value)
                return self.ask(chat)
            if value != "done":
                return self.ask(chat)
        elif step == "quiet":
            value = value or text.strip()
            if not value:
                return self.ask(chat)
            value = "" if value.lower() in ("none", "never") else value
            if value and not valid_quiet(value):
                return "Please use the form 22:30-07:00, or tap a button.", self.ask(chat)[1]
            d["quiet_hours"] = value
        elif step == "tz":
            value = self.cfg.timezone if value == "keep" else (value or text.strip())
            if not valid_zone(value):
                return "I do not know that time zone. Try something like Europe/Madrid.", self.ask(chat)[1]
            d["timezone"] = value
        elif step == "budget":
            value = value or text.strip()
            if not (value.isdigit() and 1 <= int(value) <= 1000):
                return "Please give a number between 1 and 1000, or tap a button.", self.ask(chat)[1]
            d["budget_calls"] = int(value)
        else:  # confirm
            if button != "su:save":
                return self.ask(chat)
            self.state.pop(chat)
            return self.save(d), None
        return self.advance(chat)
