# Security policy

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting on the
repository ("Security" tab, "Report a vulnerability"). We aim to answer within 7 days and to
fix confirmed issues in the supported version quickly.

## Supported versions

Only the latest release (currently 0.1.x).

## Threat model

Protected:
- Only allowlisted Telegram user ids are served; an empty allowlist serves nobody.
- Nothing with side effects runs without a button press. The button is bound to a hash of the
  exact action, expires after 24 hours, works once and is audited.
- The model process gets only the environment variables you list, an empty directory and no tools.
- Secrets live in the environment (a private file), never in config, logs or the database.

Not protected:
- A skill you install is arbitrary code running with your user's permissions. Read it first.
- Someone with access to your machine, your Telegram account or the bot token.
- The model's answers can be wrong or manipulated by text it reads. v0.1 never gives it tools.
- Provider terms of service: your responsibility.

More: [docs/security.md](docs/security.md).
