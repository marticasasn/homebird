"""Responses con el plan personal de ChatGPT."""
import base64
import json
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from ..core import chatgpt_auth as auth
from .base import Provider, ProviderError
from .openai import _NoRedirect, _answer, limited


def _failure(status, code=None):
    if status == 401:
        return ProviderError("401 · " + auth.LOGIN, "login_needed")
    if status == 429 or code == "subscription_sharing_usage_limit_exceeded":
        return ProviderError("429 · Límite del plan o de la aplicación alcanzado. "
                             "Consulta https://chatgpt.com/settings/usage", "plan_limit")
    if status == 403 or code == "subscription_sharing_user_not_eligible":
        return ProviderError("403 · Plan o espacio de trabajo no apto o sin permiso", "plan_not_eligible")
    return ProviderError(f"ChatGPT · Error {status}")


def _events(response, usage):
    for line in response:
        if not line.startswith(b"data:"):
            continue
        event = json.loads(line[5:])
        kind = event["type"]
        if kind == "response.output_text.delta":
            if not isinstance(event["delta"], str):
                raise ValueError
            yield event["delta"]
        elif kind == "response.completed":
            result = event["response"]
            if result.get("status", "completed") != "completed" or result.get("error"):
                raise ValueError
            usage.update(result.get("usage") or {})
            return
        elif kind in ("error", "response.failed", "response.incomplete"):
            error = event.get("response", event).get("error") or event
            raise _failure("en la respuesta", error.get("code"))
    raise ProviderError("ChatGPT · Flujo interrumpido")


def _inputs(messages, images):
    items = []
    for msg in messages:
        role = msg["role"]
        if role not in ("system", "developer", "user", "assistant"):
            raise ValueError
        content = msg["content"]
        if not isinstance(content, str):
            if not isinstance(content, list) or any(
                    part["type"] not in ("input_text", "input_file", "input_image", "output_text")
                    for part in content):
                raise ValueError
        items.append(dict(role="developer" if role == "system" else role, content=content))
    if images:
        parts = []
        for image in images:
            if isinstance(image, bytes):
                mime = "png" if image.startswith(b"\x89PNG") else "jpeg"
                image = f"data:image/{mime};base64," + base64.b64encode(image).decode()
            if not image.startswith(("data:image/", "https://")):
                raise ValueError
            parts.append(dict(type="input_image", image_url=image))
        items.append(dict(role="user", content=parts))
    return items


class ChatGPT(Provider):
    accepts_images = True
    name = "chatgpt"

    def __init__(self, options=None):
        self.model = (options or {}).get("model", "")
        self.timeout = (options or {}).get("timeout", 60)

    def _open(self, path, token, body=None):
        req = Request(auth.RESOURCE + path, json.dumps(body).encode() if body else None,
                      {"Content-Type": "application/json"})
        req.add_unredirected_header("Authorization", "Bearer " + token)
        try:
            return build_opener(_NoRedirect).open(req, timeout=self.timeout)
        except HTTPError as exc:
            exc.close()
            raise limited(_failure(exc.code), exc.headers) from None

    def models(self, token=None):
        try:
            with self._open("/models", token or auth.access_token()) as response:
                return [m for m in json.load(response)["models"] if m["visibility"] == "list"]
        except OSError:
            raise ProviderError("Sin conexión", code="offline") from None
        except auth.INVALID:
            raise ProviderError("ChatGPT · No se pudo obtener el catálogo") from None

    def _stream(self, messages, model, images, usage):
        try:
            token = auth.access_token()
            model = model or self.model or self.models(token)[0]["slug"]
            body = dict(model=model, input=_inputs(messages, images), stream=True, store=False)
            with self._open("/responses", token, body) as response:
                yield from _events(response, usage)
        except OSError:
            raise ProviderError("Sin conexión", code="offline") from None
        except auth.INVALID:
            raise ProviderError("ChatGPT · Fallo de conexión, credenciales o flujo inválido") from None

    def stream(self, messages, model="", images=()):
        usage = {}
        yield from self._stream(messages, model, images, usage)
        parts = [usage.get(k) for k in ("input_tokens", "output_tokens")]
        if usage.get("total_tokens") is None and all(type(n) is int and n >= 0 for n in parts):
            return sum(parts)
        return usage.get("total_tokens")

    def run(self, prompt, model=""):
        usage = {}
        messages = [dict(role="user", content=prompt)]
        content = "".join(self._stream(messages, model, (), usage))
        return _answer({"choices": [{"message": {"content": content}}],
                        "usage": dict(total_tokens=usage.get("total_tokens"),
                                      prompt_tokens=usage.get("input_tokens"),
                                      completion_tokens=usage.get("output_tokens"))})
