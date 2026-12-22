import errno
import os
import re
import shutil
from dataclasses import dataclass

from ..core.web import Error
from ..core.video import engine

MIMES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
         ".mp4": "video/mp4", ".mov": "video/quicktime"}
CHUNK = re.compile(r"/api/video/\d+/files/\d+/\d+")


def check_chunk(handler, size):
    if not 0 < size <= 8 << 20:
        raise Error(413)
    if handler.headers.get_content_type() != "application/octet-stream":
        raise Error(415)
    return dict(size=size)


@dataclass
class Upload:
    path: object
    offset: int
    size: int
    total: int
    audio: bool
    lock: object

    def receive(self, stream):
        if not self.lock.acquire(False):
            raise Error(409)
        try:
            return self.append(stream)
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                raise Error(507) from None
            raise
        finally:
            self.lock.release()

    def append(self, stream):
        part = self.path.with_suffix(".part")
        current = part.stat().st_size if part.exists() else 0
        # Reinicio durante ffprobe. Se vuelve a recibir el último byte.
        if current == self.total and self.offset == current-1 and self.size == 1:
            with part.open("r+b") as out:
                out.truncate(self.offset)
            current = self.offset
        if self.path.exists() or current != self.offset or current+self.size > self.total:
            raise Error(409)
        if shutil.disk_usage(part.parent).free < self.total-current:
            raise Error(507)
        remaining = self.size
        with part.open("ab") as out:
            while remaining:
                block = stream.read(min(65536, remaining))
                if not block:
                    raise Error(400)
                out.write(block)
                remaining -= len(block)
        if part.stat().st_size == self.total:
            self.verify(part)
        return dict(offset=current+self.size, ready=self.path.exists())

    def verify(self, part):
        token = engine.private.set(True)
        try:
            if self.audio:
                raw, _ = engine.run(["ffprobe", "-v", "error", "-select_streams", "a",
                                     "-show_entries", "stream=index", *engine.source(part)])
                if not raw:
                    raise ValueError
            elif not .1 <= engine.probe(part)["duration"] < float("inf"):
                raise ValueError
            part.rename(self.path)
        except (ValueError, KeyError, TypeError, OSError):
            part.write_bytes(b"")
            raise Error(422) from None
        finally:
            engine.private.reset(token)


@dataclass
class Media:
    path: object
    download: bool
    opener: object = None  # Abre el archivo sin seguir enlaces cuando la ruta viene de una publicación.

    def send(self, handler):
        try:
            file = self.opener() if self.opener else self.path.open("rb")
        except (OSError, ValueError):
            raise Error(404) from None
        with file as src:
            size = os.fstat(src.fileno()).st_size
            header = handler.headers.get("Range")
            bounds = interval(header, size)
            if not bounds:
                handler.headers_for(416, "video/mp4", extra={"Content-Range": f"bytes */{size}"})
                return
            start, end = bounds
            count = end-start+1
            extra = {"Accept-Ranges": "bytes", "Content-Length": str(count)}
            if header:
                extra["Content-Range"] = f"bytes {start}-{end}/{size}"
            if self.download:
                extra["Content-Disposition"] = 'attachment; filename="video.mp4"'
            mime = MIMES.get(self.path.suffix.lower(), "video/mp4")
            handler.headers_for(206 if header else 200, mime, extra=extra)
            src.seek(start)
            while count:
                block = src.read(min(count, 65536))
                if not block:
                    break
                handler.wfile.write(block)
                count -= len(block)


def interval(header, size):
    if not header:
        return 0, size-1
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", header)
    if match and any(match.groups()):
        a, b = match.groups()
        start = int(a) if a else max(0, size-int(b))
        end = min(size-1, int(b)) if a and b else size-1
        if start <= end:
            return start, end
