"""Configuration: an optional TOML file plus environment variables.

Secrets live only in the environment (see .env.example). The TOML file holds
everything else: the model router table, quiet hours, feeds, calendars.
"""
import os
import tomllib
from dataclasses import dataclass, field

DEFAULT_ROUTES = [
    {"tier": "small", "max_chars": 200, "provider": "ollama", "model": "llama3.2"},
    {"tier": "large", "max_chars": 100000, "provider": "ollama", "model": "llama3.1"},
]


@dataclass
class Config:
    token: str = ""
    allowed_users: list = field(default_factory=list)
    db_path: str = "homebird.db"
    workdir: str = "workdir"
    timezone: str = "UTC"
    quiet_hours: str = "23:00-08:00"
    daily_limit: int = 200
    budget_calls: int = 20       # model answers per day (chat + tasks)
    budget_usd: float = 0.0      # optional cap on the estimated cost; 0 = off
    usd_per_mtok: dict = field(default_factory=dict)  # provider -> blended USD per million tokens
    memory_dir: str = ""         # default: "memory" next to the database
    approval_ttl: int = 24 * 3600
    routes: list = field(default_factory=lambda: list(DEFAULT_ROUTES))
    providers: dict = field(default_factory=dict)  # per-provider options
    skills: list = field(default_factory=lambda: ["reminders"])
    skill_options: dict = field(default_factory=dict)


def parse_users(raw):
    """'12, 34' -> [12, 34]. Anything that is not an integer is ignored."""
    out = []
    for part in str(raw or "").replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out


def load(env=None, path=None):
    env = os.environ if env is None else env
    path = path or env.get("HOMEBIRD_CONFIG") or "config.toml"
    data = {}
    if os.path.exists(path):
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    cfg = Config()
    cfg.token = env.get("HOMEBIRD_TELEGRAM_TOKEN", "")
    cfg.allowed_users = parse_users(env.get("HOMEBIRD_ALLOWED_USERS", ""))
    cfg.db_path = env.get("HOMEBIRD_DB") or data.get("db_path", cfg.db_path)
    cfg.workdir = env.get("HOMEBIRD_WORKDIR") or data.get("workdir", cfg.workdir)
    for key in ("timezone", "quiet_hours", "daily_limit", "approval_ttl", "skills",
                "budget_calls", "budget_usd", "usd_per_mtok", "memory_dir"):
        if key in data:
            setattr(cfg, key, data[key])
    if "routes" in data:
        cfg.routes = data["routes"]
    cfg.providers = data.get("providers", {})
    cfg.skill_options = data.get("skill", {})
    return cfg
