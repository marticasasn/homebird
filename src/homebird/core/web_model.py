"""El trabajador solo recibe datos y un proveedor. La cola devuelve el control a App."""
import threading

from ..providers.base import ProviderError
from ..skills.studio import model


def error_code(exc):
    if isinstance(exc, OSError):
        return "offline"
    if isinstance(exc, ProviderError) and exc.code in (
            "login_needed", "plan_limit", "plan_not_eligible", "offline"):
        return exc.code
    return "other"


class Generation:
    def __init__(self, provider, route, messages, images, event, task=None):
        self.provider, self.route = provider, route
        self.messages, self.images = messages, images
        self.event, self.task = event, task
        self.parts = []
        self.stopped = threading.Event()
        self.lock = threading.Lock()

    def run(self, dispatch, finish):
        code = items = None
        try:
            args = (self.messages, self.route.get("model", ""))
            stream = self.provider.stream
            for chunk in stream(*args, images=self.images) if self.images else stream(*args):
                with self.lock:
                    if self.stopped.is_set():
                        return
                    self.parts.append(chunk)
                    if not self.task:
                        self.event("delta", {"text": chunk})
            if self.task:
                try:
                    answer = "".join(self.parts)
                    items = self.task(answer) if callable(self.task) else model.validate(self.task, answer)
                except ValueError:
                    code = "invalid"
        except Exception as exc:
            code = error_code(exc)
        dispatch(lambda: finish(code, items))

    def stop(self):
        with self.lock:
            self.stopped.set()
