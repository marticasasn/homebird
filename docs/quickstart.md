# Quickstart

On a Mac, for the app without Telegram, see [mac.md](mac.md).

Goal: a working bot in about 15 minutes. You need Python 3.11+ and a Telegram account.

## 1. Create the bot

Talk to `@BotFather` on Telegram, send `/newbot`, and keep the token it gives you private.

## 2. Install

```bash
git clone https://github.com/marticasasn/homebird.git homebird && cd homebird
./install.sh
```

The script creates a virtualenv, installs the package, creates a private environment file
(mode 600) and `config.toml`, and runs `doctor.py`.

## 3. Configure

Edit the environment file and set `HOMEBIRD_TELEGRAM_TOKEN`. Then edit `config.toml`:

- `timezone`, `quiet_hours`;
- `routes`: which provider and model answers which message (first route that fits wins; `!`
  at the start of a message uses the last one);
- `skills`: which skills are on;
- feeds for `news-digest`, a secret iCal URL (or file) for `calendar`.

### Choose a provider

The default is `provider = "none"`. Simple reminders, /tasks and /setup work without
a model. For chat, edit `[[routes]]` in config.toml, set `provider` and `model`
(e.g. `"ollama"` and `"llama3.2"`), then restart Homebird.

- **Ollama**: install it, `ollama pull llama3.2`, keep `host` on localhost.
- **Claude CLI**: install the official CLI, log in with your own account, and read the
  warning about provider terms in the README. In Docker, build with `--build-arg INSTALL_CLAUDE=1`.

## 4. Run

```bash
set -a; . ./.env; set +a
./venv/bin/python -m homebird
```

Send the bot any message. It will not answer yet: the allowlist is empty. The log shows
`ignored message from user id <number>`. Put that number in `HOMEBIRD_ALLOWED_USERS`
(comma-separated for several people) and restart.

## 5. Set up by chat

Your first message starts a short set of questions (one per message, with buttons): name,
what you do, an optional ready-made recipe for your profession (every task is listed first),
what to watch, quiet hours, time zone and a daily budget. At the end you see a
summary; nothing is saved until you press Save. It needs no model. Run `/setup` any time to
change something; it asks everything again and replaces the tasks that came from its
suggestions. Press "Not now" to skip it. If Homebird restarts halfway, start again with `/setup`.

It saves your choices in the database and writes `memory/profile.md` (next to the database,
or at `memory_dir` in `config.toml`), a plain file you can read and edit.

## 6. Create tasks by talking

- Write: `every Monday at 9 remind me to send the report` (also `every day`, `every weekday`,
  `every 3 hours`; 24-hour clock). No model is used. Spanish and Catalan day names work too.
- Or `/new` and describe it: `/new every weekday at 7:30 give me the headlines`. This asks
  your model once to draft the task (it counts in the budget). Homebird checks the draft and
  shows it in plain words; if it is not something it can run safely, it says so and saves nothing.
- Press Approve to save. `/tasks` lists them, with Pause/Resume and Delete buttons.
- Tasks can be a fixed reminder, a read-only job (`agenda`, `news`, when those skills are on) or
  a question for the model. A task only ever sends text to you; it cannot send, pay or write anywhere.

Budget: `budget_calls` (default 20 model answers per day, chat included; with ChatGPT sign-in or
Ollama as the main route it defaults to `daily_limit`, 200) and optionally
`budget_usd` with `[usd_per_mtok]` prices per provider for a rough cost estimate. `/budget` shows
today and this month. At the cap, chat and model tasks pause and you are told once; routine
tasks keep running. Counting is by Homebird, not by your provider: check your plan's usage too.

## 7. Try the rest

- `/remind 30m stretch`: saves a reminder on your own machine and confirms it. No button, because nothing leaves your machine; it is still written to the audit log.
- `/news`, `/agenda 7`: read-only.
- `/pending`, `/audit`: waiting approvals and the audit trail.
- Any other text goes to the model chosen by the router.

## 8. Keep it running

Docker: `mkdir data && cp config.toml data/ && docker compose up -d` (the data folder must
be writable by uid 10001). Or a systemd user service running the command above. Do not open
any port: Homebird only makes outgoing connections.

Run `python doctor.py` after every configuration change.
