"""Chat Completions without tools. The key only travels in the Authorization header."""
import json
import os
import time
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .base import Provider, ProviderError

PROFILES = {
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini"),
    "groq": ("https://api.groq.com/openai/v1", "llama-3.1-8b-instant"),
    "openrouter": ("https://openrouter.ai/api/v1", "openai/gpt-4o-mini"),
}
MAX_WAIT = 10


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # Never forward Authorization to another host.


def _delay(value):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        try:
            return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError, OSError):
            return None


class Answer(str):
    """A str that carries its own token usage, so concurrent calls never mix them up."""


def _answer(data):
    content = data["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        raise ValueError
    answer = Answer(content.strip())
    usage = data.get("usage")
    if isinstance(usage, dict):
        tokens = usage.get("total_tokens")
        parts = [usage.get(k) for k in ("prompt_tokens", "completion_tokens")]
        if tokens is None and all(type(n) is int and n >= 0 for n in parts):
            tokens = sum(parts)
        if type(tokens) is int and 0 <= tokens < 2**63:
            answer.tokens = tokens
    return answer


class OpenAI(Provider):
    def __init__(self, options=None, name="openai", keys=None):
        opts = options or {}
        self.keys = keys or {}
        base, model = PROFILES[name]
        self.name = name
        self.url = opts.get("base_url", base).rstrip("/") + "/chat/completions"
        self.model = opts.get("model", model)
        self.key_env = opts.get("api_key_env", name.upper() + "_API_KEY")
        self.timeout = opts.get("timeout", 30)

    def run(self, prompt, model=""):
        key = os.getenv(self.key_env) or self.keys.get(self.key_env, "")
        if not key:
            raise ProviderError(f"{self.name}: API key missing (environment or keys.json)")
        body = {"model": model or self.model, "messages": [{"role": "user", "content": prompt}]}
        try:
            url = urlsplit(self.url)
            if url.scheme != "https" and not (url.scheme == "http" and url.hostname == "localhost"):
                raise ProviderError("The API needs HTTPS except on localhost")
            req = Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
            req.add_unredirected_header("Authorization", "Bearer " + key)
            return self._send(req)
        except TimeoutError:
            raise ProviderError(f"{self.name}: timed out") from None
        except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, OverflowError):
            raise ProviderError(f"{self.name}: connection failed or invalid answer") from None

    def _send(self, req):
        opener = build_opener(_NoRedirect)
        for attempt in range(2):
            try:
                with opener.open(req, timeout=self.timeout) as response:
                    answer = _answer(json.load(response))
                    answer.limits = limits(getattr(response, "headers", {}))
                    return answer
            except HTTPError as exc:
                exc.close()
                if exc.code != 429:
                    raise ProviderError(f"{self.name}: HTTP {exc.code}") from None
                error = limited(ProviderError(f"{self.name}: rate limited (429), try again later",
                                              "plan_limit"), exc.headers)
                delay = error.retry_after
                if attempt or delay is None or delay > MAX_WAIT:
                    raise error from None
                time.sleep(delay)


def limits(headers):
    """Descarta dimensiones incompletas o sin caducidad."""
    import math
    import re
    result = []
    for unit in ("tokens", "requests"):
        try:
            cap = int(headers["x-ratelimit-limit-"+unit])
            left = int(headers["x-ratelimit-remaining-"+unit])
            value = headers["x-ratelimit-reset-"+unit]
            if not re.fullmatch(r"(?:\d+(?:\.\d+)?(?:ms|s|m|h|d))+", value):
                continue
            scale = {"ms": .001, "s": 1, "m": 60, "h": 3600, "d": 86400}
            delay = sum(float(n)*scale[u] for n, u in re.findall(r"([\d.]+)(ms|s|m|h|d)", value))
            if 0 <= left <= cap and cap and delay > 0:
                result.append((unit, cap-left, cap, math.ceil(delay)))
        except (ValueError, KeyError, TypeError, OverflowError):
            continue
    return result


def limited(error, headers):
    error.limits = limits(headers or {})
    error.retry_after = _delay(headers.get("Retry-After")) if headers and headers.get("Retry-After") else None
    if error.retry_after is None:
        error.retry_after = max((d for _, n, cap, d in error.limits if n == cap), default=None)
    return error
