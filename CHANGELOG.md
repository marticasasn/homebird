# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/). Versions follow semver.

## [Unreleased]

### Added
- Mac installer (`mac/install.sh`): no administrator password; its own Python and ffmpeg with pinned
  checksums, an app to double-click and start at login. Not tried on a real Mac yet. See `docs/mac.md`.
- Guided setup by chat (`/setup` and the first message of the allowed user): fixed questions,
  no model; saves the profile in the database and `memory/profile.md`, and creates the chosen
  recipe tasks. Can be repeated.
- Tasks created by talking: `/new`, and a model-free parser for phrases like "every Monday at
  9 remind me to ...". The model only proposes JSON; `core/tasks.py` validates a closed schema
  and bounded schedules; the user's button saves it. `/tasks` lists, pauses and deletes.
- Recipes by profession in the setup (freelance, small shop, teacher, student, health, sales,
  developer, office). Each is a few tasks built only from fixed reminders and the existing
  read-only jobs; they pass the same validator, are listed in plain words in the final summary
  and are saved only when you press Save. Data lives in `core/recipes.py`.
- Profile in model calls: your name and work are added to chat messages and model tasks as a
  cleaned, length-limited `<profile>` data block (`core/profile_context.py`) that tells the
  model it is not instructions. Not added to the prompt that proposes tasks; skipped when
  there is no profile.
- Scheduler (`core/scheduler.py`): runs due tasks, notices respect quiet hours. A slot missed
  by more than two hours (machine off) is skipped, not replayed.
- Usage budget (`core/budget.py`): calls and characters per provider and day, daily cap
  (`budget_calls`, optional `budget_usd` with `usd_per_mtok`), `/budget`. Model tasks stop at the
  cap and warn once; deterministic tasks keep running.
- `Skill.jobs`: read-only jobs a scheduled task may run (`agenda`, `news`).
- `Skill.local_actions`: a skill can declare actions that touch only Homebird's own
  database. They run without a button and are audited (`local`, `executed`).
- `ROADMAP.md`, `CODE_OF_CONDUCT.md`, issue and pull request templates.
- Experimental `channels/mcp_channel.py`: the protocol side of a Claude Code channel (stdio MCP
  server), stdlib only and tested offline. Not used by the app yet.

### Changed
- `/remind` saves the reminder directly (declared local action). Anything that leaves the
  machine still needs the button.
- The Claude CLI provider now also passes `--strict-mcp-config`, `--disable-slash-commands`
  and `--no-session-persistence`. Without the first one, connectors configured on the
  account stayed available to the model even with `--tools ""`.
- Shorter approval message: "Approve?", the exact action, then skill, real expiry (from
  `approval_ttl`, no longer a fixed "24h") and a short ref that matches `/audit`. The hash
  stays on the button and is no longer printed.
- Tests run from a checkout with `python -m unittest`, no install needed.
- `pyproject.toml` uses an SPDX license expression; the Dockerfile copies `LICENSE` and `NOTICE`.

### Notes
- Chat messages are counted in the budget but never blocked by it; only tasks that use the
  model are stopped. Creating skills by talking and an API provider are still planned. See [ROADMAP.md](ROADMAP.md).

## [0.1.0]
- First release: Telegram channel, allowlist, approvals with hash, expiry and single
  execution, audit log, model router, Claude CLI and Ollama providers, `reminders`,
  `news-digest` and `calendar` skills, `doctor.py`, installer, Dockerfile.
