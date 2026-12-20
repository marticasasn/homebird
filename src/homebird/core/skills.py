"""Skill loading. A skill is a package under homebird/skills/<name>/ whose
skill.py defines SKILL = Skill(...). Skills never run writes: they call
ctx.propose(), and the core runs the registered executor after the user's OK.
"""
import importlib
import urllib.request
from dataclasses import dataclass, field


@dataclass
class Skill:
    name: str
    commands: dict = field(default_factory=dict)    # "remind" -> fn(ctx, inbound, args) -> str
    executors: dict = field(default_factory=dict)   # "add" -> fn(ctx, payload) -> str
    # Read-only jobs a scheduled task may run: "name" -> fn(ctx, None, "") -> str. They return
    # text for the user and can never propose or execute an action.
    jobs: dict = field(default_factory=dict)
    setup: object = None                            # fn(ctx), creates tables
    tick: object = None                             # fn(ctx), called every loop
    help: str = ""
    # Actions that only touch Homebird's own database (nothing leaves the machine).
    # They run without a button but are still audited. Empty by default: anything
    # not listed here, such as sending, paying or writing to an external account,
    # needs the user's button.
    local_actions: frozenset = frozenset()


@dataclass
class Context:
    """What a skill may touch. Deliberately small."""
    db: object
    options: dict
    clock: object
    tz: str
    notifier: object
    approvals: object
    fetch: object = None  # fetch(url) -> bytes, injectable for tests
    skill: object = None  # the owning Skill; decides which actions are local

    def propose(self, skill, action, payload, preview, chat_id):
        """Returns a Proposal (needs a button) or, for a declared local action, the
        executor's text result (already done and audited)."""
        own = self.skill
        if own is not None and skill == own.name and action in own.local_actions:
            return self.approvals.run_local(skill, action, payload,
                                            lambda: own.executors[action](self, payload))
        return self.approvals.propose(skill, action, payload, preview, chat_id)


def http_fetch(url, timeout=20, limit=2_000_000):
    if not url.startswith("https://"):
        raise ValueError("only https URLs are fetched")
    with urllib.request.urlopen(url, timeout=timeout) as resp:  # noqa: S310
        return resp.read(limit)


def load(names):
    skills = {}
    for name in names:
        mod = importlib.import_module(f"homebird.skills.{name.replace('-', '_')}.skill")
        skills[mod.SKILL.name] = mod.SKILL
    return skills
