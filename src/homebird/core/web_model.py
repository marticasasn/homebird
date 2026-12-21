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
        self.error = self.tokens = self.limits = None
        self.stopped = threading.Event()
        self.lock = threading.Lock()

    def chunks(self):
        args = (self.messages, self.route.get("model", ""))
        kwargs = {"images": self.images} if self.images else {}
        try:
            chunks = iter(self.provider.stream(*args, **kwargs))
            while True:
                chunk = next(chunks)
                self.tokens = getattr(chunk, "tokens", self.tokens)
                self.limits = getattr(chunk, "limits", self.limits)
                yield chunk
        except StopIteration as end:
            if type(end.value) is int and 0 <= end.value < 2**40:
                self.tokens = end.value
        except Exception as exc:
            self.error = exc
            raise

    def run(self, dispatch, finish):
        code = items = None
        try:
            for chunk in self.chunks():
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
            self.error = exc
            code = error_code(exc)
        dispatch(lambda: finish(code, items))

    def stop(self):
        with self.lock:
            self.stopped.set()


def scaled_image(mime, raw):
    """Conservar el original local. Usar FFmpeg si ya está disponible para vídeo."""
    import shutil
    import subprocess
    formats = {"image/png": "png_pipe", "image/jpeg": "jpeg_pipe", "image/webp": "webp_pipe"}
    if mime not in formats or len(raw) < 128 or not shutil.which("ffmpeg"):
        return mime, raw
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "pipe",
           "-max_alloc", "134217728", "-f", formats[mime], "-i", "pipe:0",
           "-frames:v", "1", "-vf", "scale=w='min(1280,iw)':h='min(1280,ih)':force_original_aspect_ratio=decrease",
           "-f", "image2pipe", "-vcodec", "mjpeg", "-q:v", "3", "pipe:1"]
    try:
        result = subprocess.run(cmd, input=raw, capture_output=True, timeout=5, check=True)
        if result.stdout.startswith(b"\xff\xd8"):
            return "image/jpeg", result.stdout
    except (OSError, subprocess.SubprocessError):
        pass
    return mime, raw
