# Homebird

[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)
![Dependencies: none](https://img.shields.io/badge/dependencies-none-brightgreen.svg)
![Status: early](https://img.shields.io/badge/status-early-orange.svg)

**A personal assistant that lives on your own computer, talks to you on Telegram and never
sends, pays or writes anything outside without your button.**

## In plain words

You may already pay for Claude (or another assistant). Homebird lets you use that
subscription as a helper that is always on, instead of a chat window you have to open:

- it runs on a machine you control (a spare computer, a small server), not in someone
  else's cloud;
- you talk to it from Telegram;
- it can remind you of things, read you headlines from the sites you choose and tell you
  what is on your calendar;
- when something would leave your machine (an email, a payment, a post), it shows you the
  exact action with an Approve button. If you do not press it, nothing happens;
- you can read, change and extend all of it. It is small on purpose.

![A reminder task waits for the Approve button before it is saved](docs/img/approval.png)

*The approval flow, recorded by running Homebird's own code with the test channel instead of
Telegram: nothing is saved until you press Approve.*

What works today: reminders, a news digest and a read-only calendar, plus plain chat with the
model you choose. New in v0.2 (unreleased):

- **It asks you a few questions** the first time you write to it (`/setup`, any time after):
  your name, what you do, an optional ready-made set of tasks for your kind of work
  (freelance, shop, teacher, student, health, sales, developer or office), what it should
  watch, quiet hours, time zone and a daily budget. The questions are fixed, so this works
  even before a model is connected. The tasks are listed in plain words and nothing is saved
  until you press Save.
- **It knows who you are when it asks the model.** Your name and work are passed along as
  background information only, never as instructions, and kept short.
- **You create tasks by talking.** Write "every Monday at 9 remind me to send the report", or
  use `/new` for anything else. It shows you what it understood in plain words and saves
  nothing until you press the button. `/tasks` lists them, with pause and delete buttons.
- **It works on its own schedule**, stays quiet during your quiet hours (what piles up
  arrives as one summary) and keeps a **usage counter** (`/budget`). Routine tasks use no
  model at all; when your daily cap is reached, chat and model tasks stop and tell you once.

What does not exist yet is listed in the [roadmap](ROADMAP.md). Installing still means a few
terminal commands; the chat setup starts after that.

> Status: early. v0.1 works; v0.2 is in progress in this repository. It needs more people
> trying it: issues and honest feedback are welcome.

## Quick start

You need Python 3.11+ and a Telegram account.

```bash
git clone https://github.com/marticasasn/homebird.git homebird && cd homebird
./install.sh                      # venv, install, private settings file, runs the doctor
# edit the new .env file: HOMEBIRD_TELEGRAM_TOKEN (from @BotFather)
set -a; . ./.env; set +a
./venv/bin/python -m homebird
```

Message your bot once. The log prints your Telegram id; put it in `HOMEBIRD_ALLOWED_USERS`
and restart. Until you do, the bot answers nobody. After that, your first message starts the
chat setup. Details: [docs/quickstart.md](docs/quickstart.md).

Run `python doctor.py` any time: it flags insecure setups and says how to fix them.

![doctor.py finds a settings file readable by others, then passes after chmod 600](docs/img/doctor.png)
For isolation, `docker compose up -d` runs it as a non-root user with a read-only filesystem.

## Choosing a model

| Option | How | Notes |
|---|---|---|
| No model (default) | `provider = "none"` | Use /setup, /new for simple reminders and /tasks |
| Ollama (local) | `provider = "ollama"` | Free, private, needs your own hardware |
| API | planned | Pay per use |
| Official Claude CLI with your subscription | `provider = "claude_cli"` | See the warning below |

**Warning about subscriptions.** The `claude_cli` provider runs the official Claude Code CLI
as a subprocess, so you can use your own plan. Providers change their terms and prices;
automated use of a consumer plan may be restricted or billed differently from chat use, and a
bot that works all day can use a lot. Read the current terms, use your own account only,
never share one, and keep an eye on usage. This is your responsibility. If in doubt, use
Ollama or an API.

The CLI process gets a clean environment (only the variables you list in `env_allow`), an
empty working directory and no tools at all, built-in or connectors. Your Telegram token is
never passed to it.

## The safety idea, a bit more precisely

Anything that leaves the machine becomes a proposal. The button shows the exact action,
carries a hash of it, expires (24 hours by default, `approval_ttl`) and works once; every step goes to an audit log
(`/audit`). The only actions that skip the button are ones a skill declares as local, meaning
they touch only Homebird's own database (saving a reminder, deleting a task). When the model
helps create a task, it only writes a proposal as JSON: Homebird checks it against a closed
list of what is allowed and you press the button. Details: [docs/security.md](docs/security.md).

## How it works

```
Telegram -> allowlist -> queue -> router table -> provider (CLI / Ollama)
                              \-> skills (commands) -> proposal -> your button -> executor
scheduler -> due tasks (text, read-only skill, or model within the budget) -> notices
```

Code map: `core/auth.py`, `router.py`, `queue.py`, `approvals.py`, `notify.py`, `app.py`;
v0.2: `setup.py` (chat setup), `tasks.py` (task schema and validator), `scheduler.py`,
`budget.py`; `providers/`; `channels/`; `skills/`. Read `approvals.py` first: it is the whole
safety idea. Standard library only, about 1,600 lines of code. Run the tests with
`python -m unittest`.

## Alternatives

Homebird is one of several ways to run a personal assistant. Larger projects such as
OpenClaw and Hermes Agent have more channels, more integrations, autonomous agents and bigger
communities. If you need those today, they are the better fit. Hosted assistants are easier
to start but live in someone else's cloud. Homebird aims at a different spot: small enough
to read, running on your own machine, with a button in front of anything that goes out. It
does less on purpose.

## What it will not do

It will not act alone on email, money or messages. Reading is the default; writing outside
needs the button. Content from outside (feeds, calendar events) is treated as data, never as
orders.

## Docs

[Quickstart](docs/quickstart.md) · [Security model](docs/security.md) ·
[Add a skill](docs/add-a-skill.md) · [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md) ·
[SECURITY.md](SECURITY.md) · [Contributing](CONTRIBUTING.md) ·
[Code of conduct](CODE_OF_CONDUCT.md) · [Using with an AI coding agent](AGENTS.md)

## License

Apache-2.0 (see `LICENSE`). The code is free to use and modify. The name and logo are not
part of the license: see [TRADEMARK.md](TRADEMARK.md).
