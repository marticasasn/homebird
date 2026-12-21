"""Ready-made recipes by profession. Pure data: add a profession by adding an entry below.

Each recipe is a small set of tasks. A task here is exactly a task spec (see tasks.py), so it
goes through the same validator as anything else, and it can only use what already exists:
fixed reminders and the read-only skill jobs `agenda` and `news`. No model is used.
Nothing is saved until the person sees the tasks in plain words and presses Save.

To add one: copy an entry, change the text and times (24-hour clock, local time zone). Keep the
reminder text short and neutral; tests check every recipe against the validator.
"""


def _remind(schedule, text):
    return {"type": "reminder", "schedule": schedule, "instructions": text,
            "use_llm": False, "skill": None}


def _job(schedule, job):
    return {"type": "skill", "schedule": schedule, "instructions": "", "use_llm": False, "skill": job}


PROFESSIONS = {
    "freelance": {
        "label": "Freelance / self-employed",
        "tasks": [
            _job("weekdays 08:00", "agenda"),
            _remind("weekdays 09:00", "Pick the one client task that must move forward today."),
            _remind("weekly fri 16:00", "Send the invoices that are ready and chase the late ones."),
            _remind("weekly fri 17:00", "Weekly review: hours worked, money in, what is next week?"),
        ],
    },
    "shop": {
        "label": "Small shop",
        "tasks": [
            _job("weekdays 08:00", "agenda"),
            _remind("weekdays 09:00", "Check the stock of what sold best yesterday."),
            _remind("weekly mon 10:00", "Plan this week's orders from suppliers."),
            _remind("weekly fri 18:00", "Count the week's takings and note what to improve."),
        ],
    },
    "teacher": {
        "label": "Teacher",
        "tasks": [
            _job("weekdays 07:30", "agenda"),
            _remind("weekdays 07:45", "Check today's classes and the material you need."),
            _remind("weekly wed 16:00", "Set aside an hour to mark and give feedback."),
            _remind("weekly sun 18:00", "Prepare next week's lessons."),
        ],
    },
    "student": {
        "label": "Student",
        "tasks": [
            _job("weekdays 08:00", "agenda"),
            _remind("weekdays 17:00", "Study block: pick one subject and work on it for an hour."),
            _remind("weekly sun 19:00", "Check deadlines and exams coming in the next two weeks."),
        ],
    },
    "health": {
        "label": "Health professional",
        "tasks": [
            _job("weekdays 07:00", "agenda"),
            _remind("weekdays 07:15", "Look at today's appointments and anything to prepare."),
            _remind("weekdays 20:00", "Finish pending notes and records for today."),
            _remind("weekly fri 15:00", "Review next week's rota and follow-ups."),
        ],
    },
    "sales": {
        "label": "Sales / account manager",
        "tasks": [
            _job("weekdays 08:00", "agenda"),
            _remind("weekdays 09:30", "Contact the three leads or clients that matter most today."),
            _remind("weekly mon 09:00", "Set this week's targets and check your pipeline."),
            _remind("weekly fri 16:30", "Update your records and plan next week's follow-ups."),
        ],
    },
    "developer": {
        "label": "Software developer",
        "tasks": [
            _job("weekdays 08:30", "agenda"),
            _job("weekdays 08:45", "news"),
            _remind("weekdays 09:15", "Choose the one task to finish today before anything else."),
            _remind("weekly fri 16:30", "Clean up open branches and write down where you stopped."),
        ],
    },
    "office": {
        "label": "Office / administration",
        "tasks": [
            _job("weekdays 08:30", "agenda"),
            _remind("weekdays 09:00", "Go through your pending emails and requests."),
            _remind("weekly mon 09:30", "List this week's deadlines and meetings."),
            _remind("weekly fri 17:00", "Close what you can and note what moves to next week."),
        ],
    },
}


def modules(profession, available):
    defaults = {
        "freelance": {"studio", "invoices", "video"},
        "shop": {"studio", "invoices"},
        "teacher": {"video"},
        "student": {"video"},
        "health": {"invoices"},
        "sales": {"studio", "invoices"},
        "developer": set(),
        "office": {"invoices"},
    }
    enabled = defaults.get(profession, available) | (available - {"studio", "invoices", "video"})
    return {name: name in enabled for name in sorted(available)}


def selected(app, changes=None):
    from .db import get_setting, set_setting
    profession = (get_setting(app.db, "profile") or {}).get("profession")
    key = "modules:"+str(profession)
    values = modules(profession, {"video"} | set(app.ctx))
    saved = get_setting(app.db, key, {})
    values.update({k: saved[k] for k in values if k in saved})
    if changes is not None:
        if changes.keys()-values.keys() or any(type(v) is not bool for v in changes.values()):
            raise ValueError
        values.update(changes)
        set_setting(app.db, key, values)
    return values
