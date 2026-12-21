"""HTTP local. El proxy HTTPS debe conservar Host y Origin."""
import os
import json
import re
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty, Full, Queue

from .base import Channel
from .video_http import CHUNK, Media, Upload, check_chunk
from ..core.web import API, Error, YEAR

WEB = Path(__file__).resolve().parent.parent / "web"
HTML, JS, CSS = "text/html; charset=utf-8", "text/javascript; charset=utf-8", "text/css; charset=utf-8"
# Lista cerrada: la ruta pedida es una clave, nunca parte de un camino de archivo.
FILES = {
    "/": ("index.html", HTML),
    "/tokens.css": ("tokens.css", CSS),
    "/app.css": ("app.css", CSS),
    "/logo.svg": ("logo.svg", "image/svg+xml"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icons/icon-192.png": ("icons/icon-192.png", "image/png"),
    "/icons/icon-512.png": ("icons/icon-512.png", "image/png"),
    "/icons/apple-touch-icon.png": ("icons/apple-touch-icon.png", "image/png"),
    "/fonts/Nunito-var.ttf": ("fonts/Nunito-var.ttf", "font/ttf"),
    "/fonts/Nunito-OFL.txt": ("fonts/Nunito-OFL.txt", "text/plain; charset=utf-8"),
    **{f"/js/{n}.js": (f"js/{n}.js", JS) for n in (
        "theme", "main", "api", "dom", "texts", "md", "image", "format", "sheets",
        "chatgpt", "approvals", "caps", "usage", "money")},
    **{f"/js/screens/{n}.js": (f"js/screens/{n}.js", JS) for n in (
        "index", "entry", "today", "chat", "clients", "posts", "settings", "errors", "welcome",
        "video", "invoices", "invoices-shared", "invoices-income", "invoices-expenses", "more")},
}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
       "manifest-src 'self'; connect-src 'self'; img-src 'self' blob:; media-src 'self'; frame-ancestors 'none'; "
       "base-uri 'none'; form-action 'none'")


def asset(path):
    name, mime = FILES[path]
    return mime, (WEB / name).read_bytes()


def origins(port, remote):
    local = f"127.0.0.1:{port}" if port != 80 else "127.0.0.1"
    result = {local: "http://" + local}
    if remote:
        if not re.fullmatch(r"https://[a-z0-9][a-z0-9.-]*(?::[0-9]+)?", remote):
            raise ValueError("web.origin requiere un origen HTTPS sin ruta")
        if remote[8:] in result:
            raise ValueError("Host duplicado")
        result[remote[8:]] = remote
    return result


def display(code):
    try:
        with open("CONOUT$" if os.name == "nt" else "/dev/tty", "w") as tty:
            print("Homebird · código de vinculación (10 min)", code, file=tty)
    except OSError:
        pass  # Nunca enviar el código a stdout, stderr ni al registro.


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, *args):
        pass

    def headers_for(self, status, mime, cookie=None, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        if cookie:
            secure = "; Secure" if self.secure else ""
            self.send_header("Set-Cookie", f"{self.key}={cookie}; Path=/; Max-Age={YEAR}; "
                             f"HttpOnly; SameSite=Strict{secure}")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def check(self):
        hosts = self.headers.get_all("Host", [])
        if len(hosts) != 1 or hosts[0] not in self.server.origins:
            raise Error(403)
        origin = self.server.origins[hosts[0]]
        self.secure = origin.startswith("https:")
        self.key = "__Host-homebird" if self.secure else "homebird"
        if self.command != "GET":
            if (self.headers.get_all("Origin") != [origin] or
                    self.headers.get_all("X-Homebird") != ["1"]):
                raise Error(403)
        lengths = self.headers.get_all("Content-Length", ["0"])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not lengths[0].isdigit():
            raise Error(400)
        size = int(lengths[0])
        if self.command == "POST" and CHUNK.fullmatch(self.path):
            return check_chunk(self, size)
        upload = re.fullmatch(r"/api/invoices/(extract|expenses(?:/[0-9]+)?)", self.path)
        if size > (12 << 20 if upload or self.path.endswith("/messages") else 65536):
            raise Error(413)
        if not size:
            return {}
        if self.headers.get_content_type() != "application/json":
            raise Error(415)
        data = json.loads(self.rfile.read(size))
        if not isinstance(data, dict):
            raise Error(400)
        return data

    def handle_api(self):
        data = self.check()
        if self.command == "GET" and self.path in FILES:
            return asset(self.path)
        jar = SimpleCookie(self.headers.get("Cookie", ""))
        if self.secure and self.path in ("/api/open", "/api/chatgpt/login"):
            raise Error(403)
        token = jar[self.key].value if self.key in jar else ""
        replies = Queue()
        self.server.channel.submit((self.command, self.path, data, token), replies)
        while True:
            kind, value = replies.get()
            if kind == "result":
                return value
            if kind == "failure":
                if self.streaming:
                    self.wfile.write(b'event: error\ndata: {"code":"other"}\n\n')
                    return
                raise Error(value)
            if kind == "cookie":
                self.cookie = value
                continue
            if not self.streaming:
                self.streaming = True
                self.headers_for(200, "text/event-stream")
            self.wfile.write(f"event: {kind}\ndata: {json.dumps(value)}\n\n".encode())
            self.wfile.flush()

    def respond(self):
        self.streaming, self.cookie = False, None
        status = 200
        try:
            result = self.handle_api()
            if isinstance(result, Upload):
                result = result.receive(self.rfile)
            if isinstance(result, Media):
                return result.send(self)
        except (ConnectionError, TimeoutError):
            return  # El trabajador conserva la generación aunque se cierre el navegador.
        except Error as exc:
            status = exc.args[0]
            result = {"error": status}
        except (CookieError, ValueError, OverflowError, RecursionError):
            status, result = 400, {"error": 400}
        if self.streaming:
            return
        extra = None
        if isinstance(result, tuple):
            mime, body = result[:2]
            if len(result) == 3:
                extra = result[2]
        else:
            mime, body = "application/json", json.dumps(result).encode()
        try:
            self.headers_for(status, mime, self.cookie, extra)
            self.wfile.write(body)
        except (ConnectionError, TimeoutError):
            return

    do_GET = do_POST = do_DELETE = do_PATCH = respond


class Web(Channel):
    def __init__(self, cfg, telegram=None):
        self.telegram, self.cfg = telegram, cfg
        self.requests, self.inbox = Queue(64), Queue(1)
        self.server = None

    def start(self, app):
        port = self.cfg.web.get("port", 8765)
        allowed = origins(port, self.cfg.web.get("origin"))
        self.api = API(app, display)
        self.api.video.dispatch = lambda callback: self.requests.put((callback, Queue()))
        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        if port == 0:
            allowed = origins(self.server.server_port, self.cfg.web.get("origin"))
        self.server.origins, self.server.channel = allowed, self
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        if self.telegram:
            threading.Thread(target=self.listen, daemon=True).start()

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def listen(self):
        while self.server:
            batch = self.telegram.poll()
            if batch:
                self.inbox.put(batch)
            else:
                time.sleep(0.5)

    def send(self, chat_id, text, buttons=None):
        if self.telegram:
            self.telegram.send(chat_id, text, buttons)
        else:
            self.api.notice(text, buttons)

    def submit(self, args, replies):
        try:
            self.requests.put_nowait((args, replies))
        except Full:
            raise Error(503)

    def process(self, args, replies):
        def emit(kind, value):
            replies.put((kind, value))
        try:
            if callable(args):
                result = args()
            else:
                result = self.api.request(*args, lambda token: emit("cookie", token), emit)
            if callable(result):
                dispatch = lambda callback: self.requests.put((callback, replies))
                threading.Thread(target=result, args=(dispatch,), daemon=True).start()
                return
            emit("result", result)
        except Error as exc:
            emit("failure", exc.args[0])
        except (CookieError, ValueError, OverflowError, RecursionError):
            emit("failure", 400)
        except Exception:
            self.api.db.rollback()
            emit("failure", 500)

    def poll(self):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.api.now() >= self.api.until:
                self.api.issue()
            try:
                return self.inbox.get_nowait()
            except Empty:
                pass
            try:
                self.process(*self.requests.get(timeout=0.25))
            except Empty:
                if not self.api.pending:
                    self.process(self.api.recover, Queue())
        return []
