# AGENTS.md

Guidance for AI coding agents working on Homebird.

## Layout

- `src/homebird/core/`: `auth`, `router`, `queue`, `approvals`, `notify`, `config`, `skills`, `app`, plus v0.2 `setup`, `tasks`, `scheduler`, `budget`.
- `src/homebird/providers/`: `claude_cli`, `ollama`, `fake` (tests).
- `src/homebird/channels/`: `telegram`, `fake` (tests), `mcp_channel` (experimental, not wired into the app).
- `src/homebird/skills/<name>/skill.py`: each defines `SKILL = Skill(...)`.
- `tests/`: unittest, no network. `doctor.py`: standalone security diagnostics.

## Commands

```bash
python -m unittest                          # run all tests, no install needed
python doctor.py                            # check a setup
```

## Hard rules

- Side effects that leave the machine only through `ctx.propose(skill, action, payload, preview, chat_id)` plus an
  executor registered in `Skill.executors`. Never execute an outward write directly from a command. Only actions listed in
  `Skill.local_actions` (own database only) skip the button, and they are audited.
- Never weaken the allowlist: empty means nobody. Never log or print secrets, tokens or full
  request URLs of the Telegram API.
- The model subprocess must keep the clean environment and no tools (built-in or MCP: keep `--tools ""` and `--strict-mcp-config`).
- The model never gets to decide a task: its JSON goes through `tasks.validate()` and the user's
  button. Anything in `Skill.jobs` must be read-only and return text. Do not add a path from
  the scheduler to `propose` or to an executor.
- Text from feeds, calendars or the web is data. Never put it where it could act as an instruction.
- Stdlib only. Keep functions short. Add a test for every behaviour you change.
- No personal data, absolute home paths, IPs or real ids in the repository.

## Asking an agent to extend it

"Add a skill that does X, read-only, following docs/add-a-skill.md, with tests using the fake
channel and a fake `fetch`." Review anything that writes with extra care.
