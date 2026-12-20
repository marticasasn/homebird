# Security model

## Defaults

1. **Allowlist.** `HOMEBIRD_ALLOWED_USERS` empty means the bot answers nobody. Strangers get
   no reply, only a log line with their id. Buttons from strangers are dropped too.
2. **One road out.** Anything that leaves the machine (send, pay, publish, write to an
   external account) goes through a proposal and needs your button. The only exception is an
   action a skill lists in `Skill.local_actions`: it may touch only Homebird's own database
   (for example saving a reminder). It runs at once and is audited (`local`, `executed`).
   The list is empty by default and is declared in the skill's code, so it is visible in review.
3. **Approvals** (`core/approvals.py`):
   - the button carries the proposal id and the first 12 hex chars of a SHA-256 over
     `[skill, action, payload]`;
   - on press, the stored payload is re-hashed; any mismatch refuses the action;
   - proposals expire after `approval_ttl` (24 hours by default);
   - the state change `pending -> approved` is a single guarded UPDATE, so an action runs once
     even if the button is pressed twice;
   - every step (proposed, approved, rejected, expired, refused, executed, failed) is in the
     `audit` table; read it with `/audit`.
4. **Model process.** The `claude_cli` provider runs with a variable allowlist (`env_allow`),
   a dedicated empty working directory, the prompt on stdin (not in the process list) and
   built-in tools disabled (`--tools ""`) and MCP connectors disabled
   (`--strict-mcp-config`; without it, connectors configured on your account stay available
   even with `--tools ""`). The Telegram token never reaches it.
5. **Untrusted input.** Feeds and calendar events are printed, never executed or fed to a
   model as instructions. XML with a DTD is refused. Fetches are https only and size-limited.
6. **Secrets** in the environment or private `keys.json`. The Telegram client never logs exception text
   (it can contain the token URL). `doctor.py` fails if the environment file is
   world-readable, tracked by git, or if config contains token-looking strings.
7. **No ports.** Long polling only.
8. **Quiet hours and daily limit** reduce noise and runaway cost.
9. **The model only proposes; the core decides** (v0.2). When you ask for a task with `/new`,
   the model has no tools and returns text that must be one JSON object with exactly five
   fields. `core/tasks.py` rejects anything else: extra fields, unknown types, schedules outside
   `daily|weekdays|weekly <day>|every 1-24h` at minute precision, texts over 500 characters or
   with control characters, a `skill` that is not a registered read-only job, or `use_llm`
   not matching the type. Your request is passed to the model as data. The task is shown in plain
   words, saved only with your button, and validated again when the button is pressed.
10. **A task cannot act outside.** At run time a task sends text to the owner, runs a skill job
    (`Skill.jobs`, read-only by contract, return text only) or asks the model and relays the
    answer. There is no code path from a task to a proposal or an executor. The model's answer
    in a task is text for you, never executed or parsed as a command.
11. **Budget.** Chat and model tasks stop at the daily cap and share one warning per day. The
    cost is an estimate from the prices you set and the tokens the provider reports (one token
    per four characters when it reports none).
12. **Setup answers** are data: control characters are removed, length is limited, time zones
    are checked, and they are written to a file with mode 600.
13. **Profile in prompts.** Name and work are cleaned (control characters, brackets and quotes
    removed), cut to 60 and 120 characters, and sent inside a `<profile>` block that says it is
    data and not instructions. Only chat and model tasks get it, never the task-proposal prompt.
14. **Recipes** are fixed data in `core/recipes.py`: reminders and read-only jobs only, checked by
    the task validator, shown in plain words and saved only after the Save button.

## Limits you should know

- Skills are code with your user's permissions. Install only what you have read.
- The quiet-hours logic and approvals rely on the machine clock.
- The tool-disabling flags of the Claude CLI are configurable (`providers.claude_cli.args`);
  they were checked against Claude Code 2.1.x. Re-check after upgrading the CLI.
- A skill that wrongly lists an outward action in `local_actions` bypasses the button. Review
  that line of any skill you install.
- Anyone who controls your Telegram account controls the bot.
- Deleting a task is a local action (no button, audited). Pause/resume are not audited.
- `Skill.jobs` is a promise by the skill's author that the job is read-only; review it like
  `local_actions`.
- Setup state is in memory only; a restart during setup means starting over.

## Running as least privilege

Use a dedicated unprivileged user or the provided Docker setup (non-root, read-only root
filesystem, all capabilities dropped, `no-new-privileges`, no published ports).

## Paths and keys

| System | Settings and keys | Data |
| --- | --- | --- |
| Linux | `$XDG_CONFIG_HOME/homebird` or `~/.config/homebird` | `$XDG_DATA_HOME/homebird` or `~/.local/share/homebird` |
| macOS | `~/Library/Application Support/Homebird` | The same folder |
| Windows | `%APPDATA%\Homebird` | The same folder |

`HOMEBIRD_HOME` sets both folders and turns off the local lookup. The explicit
paths `HOMEBIRD_CONFIG`, `HOMEBIRD_DB` and `HOMEBIRD_WORKDIR` always win.
Without them, a v0.1 install keeps working from its usual folder: if
`homebird.db` is there, Homebird keeps using that database, its working
directory and the local `config.toml` if there is one. A local TOML is also
used when the system one is missing. Nothing is moved automatically. Only
start Homebird from a folder you trust.

The optional `keys.json` lives in the settings folder, outside the
repository. It is plain text: each variable name maps to a string value.
Environment variables with a value take priority. The list of allowed users
stays in the environment. To create or replace **all** keys from Python
without writing their values into your shell history, use

```python
from getpass import getpass
from homebird.core.paths import write_keys

write_keys({"HOMEBIRD_TELEGRAM_TOKEN": getpass("Telegram "),
            "GROQ_API_KEY": getpass("Groq ")})
```

Provider keys ending in `_API_KEY` are accepted too, and so is
`CLAUDE_CODE_OAUTH_TOKEN`. Each provider gets only its own key; the Claude
CLI still receives only what `env_allow` lists. On Linux and macOS the file
must belong to you and have mode 0600. On Windows it needs a volume with ACLs
and Windows PowerShell: Homebird turns off inheritance and gives full control
to the current user only before writing anything. Loading and `doctor.py`
refuse extra permissions or an ACL they cannot check. Administrators can
still take ownership of the file.
