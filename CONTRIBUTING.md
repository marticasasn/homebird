# Contributing

Thanks for helping. The project's value is being small and readable, so changes that remove
code or make it clearer are as welcome as new features.

## Rules

1. Tests: `python -m unittest` must pass (no install needed), with no network.
2. Standard library only in the core. A new dependency needs a strong reason.
3. Anything that leaves the machine (send, pay, publish, write to an external account) must
   go through `ctx.propose(...)` and get a button. Only actions that touch Homebird's own
   database may be declared in `Skill.local_actions`. No flags that skip approval.
4. Keep the core near 2,000 lines. If your change grows it, say why in the pull request.
5. Never commit secrets, personal ids or real calendar/feed URLs. CI runs gitleaks.
6. English for code, comments and docs.

## Workflow

Open an issue first for anything bigger than a small fix. Keep pull requests focused, with a
test for the behaviour you change. To add a skill, read [docs/add-a-skill.md](docs/add-a-skill.md).

Security problems: see [SECURITY.md](SECURITY.md), not a public issue.
