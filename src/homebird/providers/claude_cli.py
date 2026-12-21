"""Official Claude Code CLI as a subprocess, with a clean environment.

The child gets: an allowlist of variables (never the Telegram token or other
secrets), an empty working directory, and no tools (built-in or MCP). Check the provider's
current terms before using a consumer subscription this way (see README).
"""
import json
import os
import subprocess

from .base import Provider, ProviderError
from .openai import Answer

DEFAULT_ENV_ALLOW = ["PATH", "HOME", "LANG", "LC_ALL", "TMPDIR",
                     "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN"]


# --tools "" disables the built-in tools; --strict-mcp-config stops connectors
# (MCP servers) configured on the account from being loaded, which --tools "" alone
# does NOT do (verified against Claude Code 2.1.x).
DEFAULT_ARGS = ["--tools", "", "--strict-mcp-config", "--disable-slash-commands",
                "--no-session-persistence", "--output-format", "json"]


def clean_env(allow, environ=None):
    environ = os.environ if environ is None else environ
    return {k: environ[k] for k in allow if k in environ}


class ClaudeCli(Provider):
    name = "claude_cli"

    def __init__(self, workdir, options=None, runner=subprocess.run, environ=None):
        opts = options or {}
        self.binary = opts.get("binary", "claude")
        self.allow = opts.get("env_allow", DEFAULT_ENV_ALLOW)
        self.timeout = opts.get("timeout", 180)
        # Flags are configurable because the CLI evolves; the default disables all tools.
        self.extra = opts.get("args", DEFAULT_ARGS)
        self.workdir, self.runner, self.environ = workdir, runner, environ

    def run(self, prompt, model):
        os.makedirs(self.workdir, mode=0o700, exist_ok=True)
        cmd = [self.binary, "--print", "--model", model, *self.extra]
        try:
            done = self.runner(cmd, input=prompt, capture_output=True, text=True,
                               timeout=self.timeout, cwd=self.workdir,
                               env=clean_env(self.allow, self.environ))
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ProviderError(f"claude cli failed: {type(exc).__name__}") from None
        try:
            data = json.loads(done.stdout)
        except (ValueError, TypeError):
            data = None
        if isinstance(data, dict) and data.get("type") == "result":
            error = data.get("error")
            if isinstance(error, dict):
                error = error.get("type")
            if error in ("rate_limit", "rate_limit_error"):
                raise ProviderError("Claude 429", "plan_limit")
            if done.returncode or data.get("is_error") or not isinstance(data.get("result"), str):
                raise ProviderError("Claude CLI error")
            answer = Answer(data["result"].strip())
            usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            counts = [usage.get(k) for k in ("input_tokens", "output_tokens")]
            if all(type(n) is int and 0 <= n < 2**40 for n in counts):
                extra = [usage.get(k, 0) for k in ("cache_creation_input_tokens", "cache_read_input_tokens")]
                answer.tokens = sum(counts) + sum(n for n in extra if type(n) is int and 0 <= n < 2**40)
            return answer
        if done.returncode != 0:
            raise ProviderError(f"claude cli exited with {done.returncode}")
        return done.stdout.strip()
