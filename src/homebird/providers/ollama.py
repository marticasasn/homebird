"""Ollama over its local HTTP API (stdlib only)."""
import json
import urllib.request

from .base import Provider, ProviderError
from .openai import Answer, limited


def _post(url, body, timeout):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return json.loads(resp.read())


class Ollama(Provider):
    name = "ollama"

    def __init__(self, options=None, post=_post):
        opts = options or {}
        self.host = opts.get("host", "http://localhost:11434").rstrip("/")
        self.timeout = opts.get("timeout", 120)
        self.post = post

    def run(self, prompt, model):
        body = {"model": model, "stream": False,
                "messages": [{"role": "user", "content": prompt}]}
        try:
            data = self.post(self.host + "/api/chat", body, self.timeout)
            answer = Answer(data["message"]["content"].strip())
            counts = [data.get(k) for k in ("prompt_eval_count", "eval_count")]
            if all(type(n) is int and 0 <= n < 2**40 for n in counts):
                answer.tokens = sum(counts)
            return answer
        except (OSError, KeyError, ValueError) as exc:
            if getattr(exc, "code", None) == 429:
                raise limited(ProviderError("Ollama 429", "plan_limit"), exc.headers) from None
            raise ProviderError(f"ollama failed: {type(exc).__name__}") from None
