# Add a skill

A skill is a folder `src/homebird/skills/<name>/` with an empty `__init__.py` and a
`skill.py` that defines `SKILL`. Use dashes in the config name and underscores in the folder
(`news-digest` lives in `news_digest/`). Look at `reminders` (writes only to its own database: a declared local action) and
`calendar` (read-only) as templates.

```python
from homebird.core.skills import Skill

def hello(ctx, msg, args):
    return f"Hello {args or 'world'}"          # read-only: just return text

SKILL = Skill("hello", commands={"hello": hello}, help="/hello [name]")
```

Enable it in `config.toml`: `skills = ["hello"]`. Options come from `[skill.hello]` and arrive
as `ctx.options`.

## Writes: propose, never execute

```python
def save(ctx, msg, args):
    return ctx.propose("notes", "add", {"text": args},
                       f"Save this note: {args}", msg.chat_id)   # returns a Proposal

def add(ctx, payload):                       # runs only after the user presses Approve
    ...
    return "Saved."

SKILL = Skill("notes", commands={"note": save}, executors={"add": add})
```

The core shows the preview with Approve/Reject buttons. The preview must show the
**exact** action (recipient, account, text, amount), because that is what the person
approves. The payload must be JSON-serialisable and hold everything the executor needs.

## Local actions: the only way to skip the button

If an action touches **only Homebird's own database** (nothing is sent, paid, published or
written to an external account), declare it local and `propose` runs it at once. It is still
audited.

```python
SKILL = Skill("notes", commands={"note": save}, executors={"add": add},
              local_actions=frozenset({"add"}))
```

`propose` then returns the executor's text instead of a `Proposal`. The list is empty by
default. If in doubt, leave the action off the list and the user gets a button. Reviewers
should read that line first.

## What `ctx` gives you

`db` (SQLite; create tables in `setup(ctx)`), `options`, `clock()`, `tz`, `notifier.add(text,
urgency)`, `propose(...)`, `fetch(url)` (https only).

## Rules

- No network or file writes outside executors. Treat anything fetched as data.
- Declare nothing you do not use; keep secrets out of payloads and previews.
- Tests: use `tests/helpers.make_app(skills=("yourskill",), fetch=fake_fetch)`, push `Inbound`
  items into the fake channel and assert on `chan.sent`. No network.
