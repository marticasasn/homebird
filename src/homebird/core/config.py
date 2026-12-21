"""Configuration: an optional TOML file plus environment variables.

Secrets live in the environment or keys.json. The TOML file holds
everything else: the model router table, quiet hours, feeds, calendars.
"""
import os
import tomllib
from dataclasses import dataclass, field

from . import paths


@dataclass
class Config:
    token: str = field(default="", repr=False)
    allowed_users: list = field(default_factory=list)
    db_path: str = "homebird.db"
    workdir: str = "workdir"
    timezone: str = "system"
    quiet_hours: str = "23:00-08:00"
    daily_limit: int = 200
    budget_calls: int = 20       # model answers per day (chat + tasks)
    budget_usd: float = 0.0      # optional cap on the estimated cost; 0 = off
    usd_per_mtok: dict = field(default_factory=dict)  # provider -> blended USD per million tokens
    memory_dir: str = ""         # default: "memory" next to the database
    approval_ttl: int = 24 * 3600
    routes: list = field(default_factory=lambda: [{"provider": "none"}])
    providers: dict = field(default_factory=dict)  # per-provider options
    skills: list = field(default_factory=lambda: ["reminders"])
    skill_options: dict = field(default_factory=dict)
    provider_keys: dict = field(default_factory=dict, repr=False)
    quota: dict = field(default_factory=dict)
    web: dict = field(default_factory=dict)
    video: dict = field(default_factory=dict)


# Sin precio por llamada: manda el límite del plan o del equipo, no un tope de coste.
FLAT = ("chatgpt", "ollama")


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
    default_path, root = paths.defaults(env)
    path = path or default_path
    data = {}
    if os.path.exists(path):
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    cfg = Config()
    keys = paths.read_keys(env)
    token = "HOMEBIRD_TELEGRAM_TOKEN"
    cfg.token = env.get(token) or keys.get(token, "")
    names = keys.keys() | env.keys()
    cfg.provider_keys = {k: env.get(k) or keys.get(k, "") for k in names
                         if k.endswith("_API_KEY") or k == "CLAUDE_CODE_OAUTH_TOKEN"}
    cfg.allowed_users = parse_users(env.get("HOMEBIRD_ALLOWED_USERS", ""))
    cfg.db_path = env.get("HOMEBIRD_DB") or data.get("db_path", str(root / cfg.db_path))
    cfg.workdir = env.get("HOMEBIRD_WORKDIR") or data.get("workdir", str(root / cfg.workdir))
    for key in ("timezone", "quiet_hours", "daily_limit", "approval_ttl", "skills",
                "budget_calls", "budget_usd", "usd_per_mtok", "memory_dir"):
        if key in data:
            setattr(cfg, key, data[key])
    if "routes" in data:
        cfg.routes = data["routes"]
    if "budget_calls" not in data and cfg.routes and cfg.routes[0].get("provider") in FLAT:
        cfg.budget_calls = cfg.daily_limit
    cfg.providers = data.get("providers", {})
    cfg.quota = data.get("quota", {})
    reserve = cfg.quota.get("reserve", 20)
    if type(reserve) is not int or not 0 <= reserve <= 100:
        raise ValueError("quota.reserve")
    for key in ("consent", "fallback_order"):
        values = cfg.quota.get(key, [])
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise ValueError("quota."+key)
    cfg.web = data.get("web", {})
    cfg.video = data.get("video", {})
    cfg.skill_options = data.get("skill", {})
    return cfg
