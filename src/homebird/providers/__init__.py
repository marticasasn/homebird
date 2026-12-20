from .openai import OpenAI, PROFILES
from .claude_cli import ClaudeCli
from .fake import FakeProvider
from .ollama import Ollama


def build(cfg):
    """Providers by name, from config. Only construction; nothing runs yet."""
    opts = cfg.providers
    return {"claude_cli": ClaudeCli(cfg.workdir, opts.get("claude_cli")),
            "ollama": Ollama(opts.get("ollama")),
            **{name: OpenAI(opts.get(name), name) for name in PROFILES}}


__all__ = ["build", "FakeProvider", "ClaudeCli", "Ollama", "OpenAI"]
