#!/usr/bin/env python3
"""homebird doctor: finds insecure setups and says how to fix them.

Standalone (standard library only). Usage: python doctor.py [--env .env] [--config config.toml]
Exit code 1 if anything is marked FAIL. It never prints a secret value.
"""
import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from homebird.core import paths

SECRET_RE = re.compile(r"\d{8,10}:[A-Za-z0-9_-]{30,}|sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}")


def read_env(path):
    """Parse KEY=VALUE lines. Values stay in memory; findings never include them."""
    values = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                values[key.strip()] = val.strip().strip("\"'")
    return values


def loose_mode(path):
    return bool(os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO))


def tracked_by_git(path):
    git = shutil.which("git")
    cwd = os.path.dirname(os.path.abspath(path))
    if not git or not os.path.isdir(os.path.join(cwd, ".git")):
        return False
    done = subprocess.run([git, "ls-files", "--error-unmatch", os.path.basename(path)],
                          cwd=cwd, capture_output=True)
    return done.returncode == 0


def check(env_path=".env", config_path=None, environ=None, is_root=None):
    """Returns a list of (level, message); level is OK, WARN or FAIL."""
    environ = os.environ if environ is None else environ
    is_root = (hasattr(os, "geteuid") and os.geteuid() == 0) if is_root is None else is_root
    out = []
    if os.path.exists(env_path):
        env = read_env(env_path)
        if os.name == "nt":
            out.append(("WARN", "Check .env access in Windows Security properties"))
        elif loose_mode(env_path):
            out.append(("FAIL", f"{env_path} is readable by others. Fix: chmod 600 {env_path}"))
        else:
            out.append(("OK", f"{env_path} permissions are private"))
        if tracked_by_git(env_path):
            out.append(("FAIL", f"{env_path} is tracked by git. Fix: git rm --cached {env_path}; "
                                "rotate every secret in it"))
    else:
        env = {k: v for k, v in environ.items() if k.startswith("HOMEBIRD_")}
        out.append(("WARN", f"{env_path} not found; using the process environment"))

    env = {**env, **environ}
    default_config, data_dir = paths.defaults(env)
    config_path = config_path or default_config
    keyfile = paths.keys_path(env)
    session = keyfile.with_name("chatgpt.json")
    try:
        if session.exists() or session.is_symlink():
            paths.read_private(session)
            if any((p / ".git").exists() for p in session.resolve().parents):
                raise ValueError
            out.append(("OK", "chatgpt.json privado"))
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        out.append(("FAIL", "Revisa chatgpt.json, su ubicación, propietario y permisos 0600"))
    keys = {}
    try:
        if keyfile.exists() or keyfile.is_symlink():
            resolved = keyfile.resolve()
            if (resolved.is_relative_to(ROOT) or keyfile.absolute().is_relative_to(ROOT)
                    or any((p / ".git").exists() for p in resolved.parents)):
                out.append(("FAIL", "Move keys.json outside the repository"))
            keys = paths.read_keys(env)
            out.append(("OK", "keys.json permissions are private"))
    except (OSError, RuntimeError, subprocess.SubprocessError):
        out.append(("FAIL", "Cannot verify keys.json access"))
    except ValueError as exc:
        out.append(("FAIL", str(exc)))
    if not (env.get("HOMEBIRD_TELEGRAM_TOKEN") or keys.get("HOMEBIRD_TELEGRAM_TOKEN")):
        out.append(("WARN", "HOMEBIRD_TELEGRAM_TOKEN is not set"))
    if not [u for u in env.get("HOMEBIRD_ALLOWED_USERS", "").split(",") if u.strip()]:
        out.append(("WARN", "HOMEBIRD_ALLOWED_USERS is empty: the bot will answer nobody "
                            "(safe, but useless). Message it, read your id in the log, add it"))
    else:
        out.append(("OK", "allowlist is set"))

    data = {}
    if os.path.exists(config_path):
        with open(config_path, "rb") as fh:
            raw = fh.read().decode("utf-8", "replace")
        if SECRET_RE.search(raw):
            out.append(("FAIL", f"{config_path} contains something that looks like a secret. "
                                "Use the environment or keys.json"))
        data = tomllib.loads(raw)
        providers = data.get("providers", {})
        host = providers.get("ollama", {}).get("host", "")
        local = r"https?://(127\.0\.0\.1|localhost|\[::1\]|host\.docker\.internal)"
        if host and not re.match(local, host):
            out.append(("WARN", f"ollama host {host} is not local: prompts leave this "
                                "machine; use TLS and a private network"))
        allow = providers.get("claude_cli", {}).get("env_allow", [])
        risky = [k for k in allow if re.search(r"TOKEN|KEY|SECRET|PASSWORD", k)
                 and k not in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")]
        if risky:
            out.append(("FAIL", "claude_cli env_allow passes secret-looking variables to the "
                                f"child process: {', '.join(risky)}"))

    if is_root:
        out.append(("FAIL", "running as root. Use a dedicated unprivileged user or Docker"))
    else:
        out.append(("OK", "not running as root"))
    db = env.get("HOMEBIRD_DB") or data.get("db_path", data_dir / "homebird.db")
    if os.name != "nt" and os.path.exists(db) and loose_mode(db):
        out.append(("WARN", f"{db} is readable by others. Fix: chmod 600 {db}"))
    if not shutil.which("claude"):
        out.append(("WARN", "no 'claude' CLI on PATH; fine if you use ollama"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--env", default=".env")
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    results = check(args.env, args.config)
    for level, msg in results:
        print(f"[{level:4}] {msg}")
    bad = sum(1 for lvl, _ in results if lvl == "FAIL")
    print(f"\n{bad} problem(s) to fix." if bad else "\nNo blocking problems found.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
