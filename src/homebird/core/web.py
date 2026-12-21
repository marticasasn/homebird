"""API de un único propietario. Todas las operaciones se ejecutan en el hilo de App."""
import base64
import hashlib
import re
import secrets
from pathlib import Path

from . import router
from .db import get_setting
from .profile_context import with_profile

YEAR = 365 * 86400
MAX_IMAGE = 8 * 1024 * 1024


class Error(Exception):
    pass


def field(data, key, limit, default=""):
    value = data.get(key, default)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Error(400)
    value.encode()
    return value.strip()


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def image_type(raw):
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "webp"
    if raw[4:8] == b"ftyp" and raw[8:12] in (b"heic", b"heix"):
        return "heic"
    raise Error(415)


class API:
    def __init__(self, app, display):
        self.app, self.db, self.now = app, app.db, app.clock
        self.owner = app.auth.owner if app.auth.owner is not None else 0
        self.folder = Path(app.cfg.db_path).parent / "attachments"
        self.display, self.attempts = display, []
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS devices(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, digest TEXT UNIQUE, expires INTEGER, owner INTEGER);
        CREATE TABLE IF NOT EXISTS threads(
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, created INTEGER);
        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY, thread INTEGER, role TEXT, text TEXT, image TEXT, created INTEGER);
        CREATE INDEX IF NOT EXISTS by_thread ON messages(thread,id);
        """)
        self.issue()

    def issue(self):
        code = secrets.token_hex(5)
        self.code, self.until = digest(code), self.now() + 600
        self.display(code)

    def pair(self, data, cookie):
        now = self.now()
        self.attempts = [t for t in self.attempts if t > now - 60]
        if len(self.attempts) >= 5:
            raise Error(429)
        self.attempts.append(now)
        name = field(data, "name", 80, "Dispositivo")
        if now >= self.until or not secrets.compare_digest(self.code, digest(field(data, "code", 32))):
            raise Error(403)
        token = secrets.token_urlsafe(32)
        with self.db:
            device = self.db.execute("INSERT INTO devices(name,digest,expires,owner) VALUES(?,?,?,?)",
                                     (name, digest(token), now + YEAR, self.owner)).lastrowid
        self.issue()
        cookie(token)
        return {"id": device}

    def rows(self, sql, *args):
        return [dict(row) for row in self.db.execute(sql, args)]

    def request(self, method, path, data, token, cookie, event):
        if (method, path) == ("POST", "/api/pair"):
            return self.pair(data, cookie)
        if not self.rows("SELECT id FROM devices WHERE digest=? AND expires>? AND owner=?",
                         digest(token), self.now(), self.owner):
            raise Error(401)
        if path == "/api/devices" and method == "GET":
            return self.rows("SELECT id,name,expires FROM devices WHERE expires>? AND owner=?",
                             self.now(), self.owner)
        if method == "DELETE" and (m := re.fullmatch("/api/devices/([0-9]+)", path)):
            with self.db:
                self.db.execute("DELETE FROM devices WHERE id=? AND owner=?", (m[1], self.owner))
            return {}
        if path == "/api/tasks" and method == "GET":
            return [dict(r) for r in self.app.tasks.all()]
        if path.startswith("/api/approvals"):
            return self.approvals(method, path, data)
        if path == "/api/threads":
            return self.threads(method, data)
        if method == "GET" and (m := re.fullmatch(r"/api/images/([a-f0-9]{32}\.(?:jpeg|png|webp|heic))", path)):
            return self.image(m[1])
        m = re.fullmatch("/api/threads/([0-9]+)(/messages)?", path)
        if not m or not self.rows("SELECT id FROM threads WHERE id=?", m[1]):
            raise Error(404)
        if m[2]:
            if method == "GET":
                return self.rows("SELECT * FROM messages WHERE thread=? ORDER BY id", m[1])
            if method == "POST":
                return self.send(m[1], data, event)
            raise Error(405)
        return self.edit(method, m[1], data)

    def approvals(self, method, path, data):
        ap = self.app.approvals
        if method == "GET" and path == "/api/approvals":
            return [dict(r) for r in ap.pending(self.owner)]
        m = re.fullmatch("/api/approvals/([0-9a-f]{8})/(approve|reject)", path)
        if not m or method != "POST":
            raise Error(404)
        if m[2] == "reject":
            return {"message": ap.reject(m[1], self.owner)}
        ok, message = ap.approve(m[1], field(data, "hash", 12), self.owner, self.app.execute)
        return {"ok": ok, "message": message}

    def threads(self, method, data):
        if method == "GET":
            return self.rows("SELECT * FROM threads ORDER BY id DESC")
        if method != "POST":
            raise Error(405)
        with self.db:
            cur = self.db.execute("INSERT INTO threads(title,created) VALUES(?,?)",
                                  (field(data, "title", 200, "Chat"), self.now()))
        return {"id": cur.lastrowid}

    def edit(self, method, tid, data):
        with self.db:
            if method == "PATCH":
                self.db.execute("UPDATE threads SET title=? WHERE id=?", (field(data, "title", 200), tid))
                return {}
            if method != "DELETE":
                raise Error(405)
            images = self.rows("SELECT image FROM messages WHERE thread=? AND image IS NOT NULL", tid)
            self.db.execute("DELETE FROM messages WHERE thread=?", (tid,))
            self.db.execute("DELETE FROM threads WHERE id=?", (tid,))
        for row in images:
            (self.folder / row["image"]).unlink(missing_ok=True)
        return {}

    def image(self, name):
        path = self.folder / name
        if not self.rows("SELECT id FROM messages WHERE image=?", name) or path.is_symlink() or not path.is_file():
            raise Error(404)
        return "image/" + path.suffix[1:], path.read_bytes()

    def save_image(self, data):
        raw = base64.b64decode(field(data, "image", 12 << 20), validate=True)
        if len(raw) > MAX_IMAGE:
            raise Error(413)
        name = secrets.token_hex(16) + "." + image_type(raw)
        self.folder.mkdir(mode=0o700, exist_ok=True)
        with (self.folder / name).open("xb") as file:
            file.write(raw)
        return name

    def add(self, tid, role, text, image=None):
        with self.db:
            self.db.execute("INSERT INTO messages(thread,role,text,image,created) VALUES(?,?,?,?,?)",
                            (tid, role, text, image, self.now()))

    def send(self, tid, data, event):
        prompt = field(data, "text", 32000)
        if self.app.budget.exhausted() or self.app.over_limit(incoming=1):
            raise Error(429)
        image = self.save_image(data) if "image" in data else None
        # Contabilizar la entrada sin encolarla para un segundo procesamiento.
        with self.db:
            self.db.execute("INSERT INTO jobs(ts,payload,status) VALUES(?, '{}', 'done')", (self.now(),))
        self.add(tid, "user", prompt, image)
        event("start", {})
        answer = ""
        try:
            for chunk in self.generate(prompt):
                answer += chunk
                event("delta", {"text": chunk})
        except Exception:
            event("error", {"message": "No se pudo completar la respuesta"})
            return
        self.add(tid, "assistant", answer)
        event("done", {})

    def generate(self, prompt):
        app = self.app
        route = router.pick(app.cfg.routes, prompt)
        name = route["provider"]
        stream = getattr(app.providers.get(name), "stream", None)
        if not callable(stream):
            yield app.model_answer(prompt, route)
            return
        prompt = with_profile(prompt, get_setting(self.db, "profile"))
        parts = []
        try:
            for chunk in stream(prompt, route.get("model", "")):
                parts.append(chunk)
                yield chunk
        finally:
            app.budget.record(name, prompt, "".join(parts))
