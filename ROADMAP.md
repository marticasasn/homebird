# Roadmap

Nothing below exists yet unless it says so. Order may change.

## Available in v0.1
Telegram channel, allowlist, approvals with hash and expiry, audit log, router table,
Claude CLI and Ollama providers, skills `reminders`, `news-digest`, `calendar` (read-only).

## In v0.2 (unreleased): easier for non-technical people
Available now in the repository:
- Guided setup by chat (`/setup`, and the first message): fixed questions, no model needed;
  saves your choices and a readable `memory/profile.md`.
- Create tasks by talking (`/new`, or "every Monday at 9 remind me to ..."): the model may only
  propose a JSON task, the core validates it, you see it in plain words and press the button.
  `/tasks` to list, pause and delete.
- Proactive scheduler: tasks run at their time, respect quiet hours, routine tasks use no model.
- Usage budget: a counter per provider and day, a daily cap, `/budget`; model tasks stop at the cap.
- Ready-made recipes by profession (freelance, small shop, teacher, student, health, sales,
  developer, office): a few tasks each, shown in plain words before anything is saved. They are
  plain data in `core/recipes.py`, so adding one is a small contribution.
- The profile (name, work) is given to the model in chat and model tasks as a short, cleaned
  block of data, never as instructions. Without a profile nothing changes.

Still planned for v0.2:
- Creating new skills by talking (today only tasks, built from skills that already exist).
- A direct API provider.

## Later
- v0.3: a small web panel to see and edit tasks without a terminal.
- More channels, only after the above.
