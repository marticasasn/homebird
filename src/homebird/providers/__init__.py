import os

from .claude_cli import ClaudeCli
from .chatgpt import ChatGPT
from .fake import FakeProvider
from .ollama import Ollama
from .openai import OpenAI, PROFILES


def build(cfg):
    """Providers by name, from config. Only construction; nothing runs yet."""
    opts = cfg.providers
    keys = getattr(cfg, "provider_keys", {})
    env = dict(os.environ)
    for name in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"):
        if keys.get(name):
            env[name] = keys[name]
    return {"claude_cli": ClaudeCli(cfg.workdir, opts.get("claude_cli"), environ=env),
            "ollama": Ollama(opts.get("ollama")),
            "chatgpt": ChatGPT(opts.get("chatgpt")),
            **{name: OpenAI(opts.get(name), name, keys) for name in PROFILES}}


__all__ = ["build", "FakeProvider", "ClaudeCli", "Ollama", "OpenAI"]
