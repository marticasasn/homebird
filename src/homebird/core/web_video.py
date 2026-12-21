"""SQLite pertenece a App. El trabajador recibe una copia del proyecto."""
import base64
import json
import os
import stat
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import threading
from copy import deepcopy
from uuid import uuid4

from . import router
from .video import engine, plan
from .video.capabilities import capabilities
from .web import Error, field
from .web_model import Generation
from .web_studio import studio
from ..channels.video_http import Media, Upload
from ..skills.studio import data, export


FRAMES = 16


def copy_error():
    raise Error(507)


def durations(p):
    return {k: v["duration"] for k, v in p["sources"].items()}


def translate(p, names):
    for clip in p["plan"]["clips"]:
        clip["file"] = names[clip["file"]]
    if music := p["plan"]["music"]:
        music["file"] = names[music["file"]]
    for key in ("sources", "transcripts"):
        p[key] = {names[k]: v for k, v in p[key].items()}
    return p


def edit(p, body):
    plan.require(not body.keys() - {"clips", "title", "style", "subtitles", "music", "cues"})
    changes = body.copy()
    cues = changes.pop("cues", [])
    plan.require(isinstance(cues, list))
    for item in cues:
        plan.fields(item, "file index text")
        key, index = item["file"], item["index"]
        plan.require(isinstance(key, str) and key in p["transcripts"])
        rows = p["transcripts"][key]
        plan.require(type(index) is int and 0 <= index < len(rows))
        rows[index][2] = field(item, "text", 1000)
    updated = plan.validate(p["plan"] | changes, durations(p))
    if updated["music"]:
        plan.require(any(f["audio"] and f["ready"] and f["id"] == updated["music"]["file"]
                         for f in p["files"]))
    p["plan"] = updated


def suggest(p, provider, route, wish, sheet, cancel, jobs):
    instruction, material, image = plan.prompt(p["plan"], p["transcripts"], sheet)
    messages = [dict(role="system", content=instruction+" Filas JPEG: "+json.dumps(list(p["sources"]))),
                dict(role="user", content=json.dumps(dict(wish=wish, material=material)))]
    images = []
    if getattr(provider, "accepts_images", False):
        images.append("data:image/jpeg;base64," + base64.b64encode(image).decode())
    job = Generation(provider, route, messages, images, None)
    jobs.append(job)
    for part in job.chunks():
        if cancel():
            raise InterruptedError
        job.parts.append(part)
    try:
        return plan.parse_reply("".join(job.parts), p["plan"], durations(p))
    except (ValueError, RecursionError):
        return None


# Windows no admite dir_fd: allí se usan rutas y se rechazan enlaces y junctions.
DIR_FD = os.open in os.supports_dir_fd and hasattr(os, "O_DIRECTORY")


def at(folder, name):
    return ((folder/name,), {}) if isinstance(folder, Path) else ((name,), {"dir_fd": folder})


@contextmanager
def directory(name, parent=None):
    if not DIR_FD:
        path = Path(name) if parent is None else parent/name
        info = path.lstat()
        if (not stat.S_ISDIR(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise NotADirectoryError(path.name)
        yield path
        return
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield fd
    finally:
        os.close(fd)


def project_bytes(root, p, clean=False):
    keep = {p["preview"], p["final"]} | {f["id"] for f in p["files"]}
    total = 0
    try:
        with directory(root) as base, directory(p["folder"], base) as folder:
            for name in os.listdir(folder):
                try:
                    args, kw = at(folder, name)
                    info = os.stat(*args, **kw, follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    if clean and name not in keep and re.fullmatch(r"[a-f0-9]{32}\.mp4", name):
                        os.unlink(*args, **kw)
                    else:
                        total += info.st_size
                except FileNotFoundError:
                    continue
    except FileNotFoundError:
        pass
    return total


class Videos:
    def __init__(self, api):
        self.api, self.db = api, api.db
        self.root = api.folder.parent.resolve() / "video"
        self.cfg = api.app.cfg.video
        self.caps = capabilities(self.cfg)
        self.lock = threading.Lock()
        self.attaching = set()
        self.active = None
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS video_projects(id INTEGER PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS video_versions(id INTEGER PRIMARY KEY, project INTEGER, body TEXT);
            UPDATE video_projects SET body=json_set(body,'$.state','failed','$.error','interrupted')
            WHERE json_extract(body,'$.state') IN ('analysing','rendering');
        """)

    def save(self, p, clean=False):
        with self.db:
            self.db.execute("UPDATE video_projects SET body=? WHERE id=?", (json.dumps(p), p["id"]))
        return self.view(p, clean)

    def view(self, p, clean=False):
        self.validate_folder(p)
        size = project_bytes(self.root, p, clean)
        for f in p["files"]:
            path = self.root/p["folder"]/f["id"]
            f["ready"] = path.exists()
            part = path.with_suffix(".part")
            try:
                f["offset"] = f["size"] if f["ready"] else min(part.stat().st_size, f["size"]-1)
            except FileNotFoundError:
                f["offset"] = 0
        if p["id"] == self.active:
            p["progress"] = self.progress
        return {k: v for k, v in p.items() if k not in ("folder", "sheet")} | {"bytes": size}

    def validate_folder(self, p):
        if (not re.fullmatch("[a-f0-9]{32}", p["folder"]) or self.root.is_symlink()
                or (self.root/p["folder"]).is_symlink()):
            raise Error(409)

    def delete(self, p):
        self.validate_folder(p)
        if self.active == p["id"] or p["id"] in self.attaching or not self.lock.acquire(False):
            raise Error(409)
        try:
            with directory(self.root) as base:
                if (self.root/p["folder"]).exists():
                    args, kw = at(base, p["folder"])
                    shutil.rmtree(*args, **kw)
        except OSError:
            raise Error(409) from None
        finally:
            self.lock.release()
        with self.db:
            self.db.execute("DELETE FROM video_versions WHERE project=?", (p["id"],))
            self.db.execute("DELETE FROM video_projects WHERE id=?", (p["id"],))
        return dict(ok=True)

    def create(self, body):
        if self.root.is_symlink():
            raise Error(409)
        cid, pid = body.get("client_id"), body.get("post_id")
        ctx = self.api.app.ctx.get("studio")
        if pid is not None or cid is not None:
            plan.require(ctx is not None)
            if pid is not None:
                actual = data.post(ctx, pid)["client_id"]
                plan.require(cid is None or data.positive(cid) == actual)
                cid = actual
            data.client(ctx, cid)
        language = field(body, "language", 4, "auto")
        plan.require(re.fullmatch("auto|[a-z]{2,3}", language))
        folder = uuid4().hex
        (self.root/folder).mkdir(mode=0o700, parents=True)
        with self.db:
            key = self.db.execute("INSERT INTO video_projects(body) VALUES(NULL)").lastrowid
            return self.save(dict(id=key, folder=folder, client_id=cid, post_id=pid,
                                  language=language, files=[], state="uploading", progress=0,
                                  error=None, plan=None, preview=None, final=None, poster=None))

    def request(self, method, path, body):
        if method == "GET" and path == "/api/video/capabilities":
            return self.caps
        if path == "/api/video":
            if method == "POST":
                return self.create(body)
            if method == "GET":
                return [self.view(json.loads(r[0])) for r in self.db.execute("SELECT body FROM video_projects")]
        match = re.fullmatch(r"/api/video/([0-9]+)(?:/(.+))?", path)
        if not match:
            raise Error(404)
        key, action = match.groups()
        row = self.db.execute("SELECT body FROM video_projects WHERE id=?", (key,)).fetchone()
        if not row:
            raise Error(404)
        p = json.loads(row[0])
        if method == "DELETE" and not action:
            return self.delete(p)
        view = self.view(p)
        root = self.root/p["folder"]
        if method == "GET":
            if not action:
                return view
            name = "final" if action == "download" else action
            if name in ("poster", "preview", "final") and p[name]:
                return Media(root/p[name], action == "download")
            m = re.fullmatch(r"frames/(\d+)/(\d+)", action or "")
            if m:
                return self.frame(p, root, m[1], int(m[2]))
            raise Error(404)
        if method == "POST" and action == "cancel" and self.active == p["id"]:
            self.stop.set()
            return view
        if self.active == p["id"] or p["id"] in self.attaching:
            raise Error(409)
        if method == "PATCH" and not action and p["plan"]:
            before = deepcopy(p)
            edit(p, body)
            return self.version(p, before)
        if method != "POST":
            raise Error(405)
        if action and action.startswith("files"):
            return self.upload(p, root, action, body)
        if action == "post":
            return self.link(p, body)
        if action == "attach" and p["final"] and p["post_id"]:
            return self.attach(p, root)
        if action == "undo":
            return self.undo(p)
        if action in ("analyse", "render", "preview", "model"):
            return self.start(p, root, action, body)
        raise Error(409)

    def frame(self, p, root, fid, index):
        """Fotograma número `index` (de FRAMES repartidos) de un original; cache en la carpeta del proyecto."""
        info = (p.get("sources") or {}).get(fid)
        if not info or index >= FRAMES or not (root/fid).is_file():
            raise Error(404)
        dest = root/f"frame-{fid}-{index}.jpg"
        if not dest.is_file():
            try:
                engine.frame(root/fid, info["duration"]*(index+.5)/FRAMES, dest)
            except (ValueError, OSError, InterruptedError):
                raise Error(404) from None
        return Media(dest, False)

    def link(self, p, body):
        """Vincula (o desvincula con null) el proyecto a un post después de crearlo."""
        pid = body.get("post_id")
        if pid is None:
            p["post_id"] = None
            return self.save(p)
        ctx = self.api.app.ctx.get("studio")
        plan.require(ctx is not None)
        post = data.post(ctx, pid)
        plan.require(p["client_id"] in (None, post["client_id"]))
        p.update(post_id=post["id"], client_id=post["client_id"])
        return self.save(p)

    def upload(self, p, root, action, body):
        size = body.get("size")
        plan.require(type(size) is int and size > 0)
        if action == "files":
            audio = body.get("audio", False)
            plan.require(type(audio) is bool and (audio or not p["plan"]))
            if size > self.caps["max_bytes"] or len(p["files"]) >= 20:
                raise Error(413)
            if shutil.disk_usage(root).free < size:
                raise Error(507)
            p["files"].append(dict(id=str(len(p["files"])+1), size=size, audio=audio))
            return self.save(p)
        m = re.fullmatch(r"files/(\d+)/(\d+)", action)
        if m:
            for f in p["files"]:
                if f["id"] == m[1]:
                    return Upload(root/f["id"], int(m[2]), size, f["size"], f["audio"], self.lock)
        raise Error(404)

    def version(self, p, before=None):
        with self.db:
            if before:
                saved = {k: before[k] for k in ("plan", "transcripts")}
                self.db.execute("INSERT INTO video_versions(project,body) VALUES(?,?)",
                                (p["id"], json.dumps(saved)))
            p.update(state="draft", error=None, final=None, preview=None, progress=1)
            return self.save(p)

    def undo(self, p):
        row = self.db.execute("SELECT id,body FROM video_versions WHERE project=? ORDER BY id DESC",
                              (p["id"],)).fetchone()
        if not row:
            raise Error(409)
        with self.db:
            self.db.execute("DELETE FROM video_versions WHERE id=?", (row[0],))
            p.update(json.loads(row[1]))
            return self.version(p)

    def attach(self, p, root):
        ctx = self.api.app.ctx["studio"]
        post = data.post(ctx, p["post_id"])
        plan.require(post["status"] in ("idea", "draft") and post["client_id"] == p["client_id"])
        media, _ = export.roots(ctx)
        name = "video-"+uuid4().hex+".mp4"

        self.attaching.add(p["id"])

        def finish(failed=False):
            self.attaching.discard(p["id"])
            if failed:
                copy_error()
            current = data.post(ctx, post["id"])
            plan.require(current["client_id"] == p["client_id"])
            return studio(self.api, "PATCH", f"posts/{post['id']}",
                          dict(media=current["media"]+[name]), None)

        def copy(dispatch):
            try:
                with (root/p["final"]).open("rb") as src, (media/name).open("xb") as dst:
                    shutil.copyfileobj(src, dst)
            except OSError:
                dispatch(lambda: finish(True))
                return
            dispatch(finish)

        return copy

    def start(self, p, root, action, body):
        if self.active or (action == "analyse") != (p["plan"] is None):
            raise Error(409)
        files = [f for f in p["files"] if not f["audio"]]
        if not files or not all(f["ready"] for f in files):
            raise Error(409)
        model = None
        if action == "model":
            wish = field(body, "wish", 4000)
            plan.require(wish)
            route = router.pick(self.api.app.cfg.routes, wish)
            if self.api.app.budget.usage(route["provider"])["level"] == "out":
                raise Error(429)
            model = (self.api.app.providers.get(route["provider"]), route, wish)
            if model[0] is None:
                raise Error(503)
            self.reserve()
        self.progress, self.stop = 0, threading.Event()
        p.update(state="analysing" if action in ("analyse", "model") else "rendering", error=None)
        p["progress"] = 0
        result = self.save(p)
        self.active = p["id"]
        threading.Thread(target=self.work, args=(deepcopy(p), root, action, model), daemon=True).start()
        return result

    def reserve(self):
        self.api.check_limit()
        with self.db:
            self.db.execute("INSERT INTO jobs(ts,payload,status) VALUES(?, '{}', 'done')",
                            (self.api.now(),))
        self.api.pending += 1

    def work(self, p, root, action, model, retry=True):
        jobs, result, error = [], {}, None
        engine.stop.set(self.stop.is_set)
        engine.private.set(True)
        try:
            result = self.compute(p, root, action, model, jobs)
            if model and not result["plan"]:
                error = "invalid_plan_kept"
        except Exception as exc:
            error = action+"_failed"
            if str(exc).startswith("Falta filtro "):
                error = "missing_"+str(exc).split()[-1]
        self.dispatch(lambda: self.finish(p, action, jobs, result, error, model if retry else None))

    def compute(self, p, root, action, model, jobs):
        def progress(value):
            self.progress = value
        names = {f["id"]: str(root/f["id"]) for f in p["files"] if f["ready"]}
        name = uuid4().hex
        if action == "analyse":
            files = [names[f["id"]] for f in p["files"] if not f["audio"]]
            sheet = name+".jpg"
            poster = name+"-poster.jpg"
            engine.poster(files[0], root/poster)
            result = engine.draft(files, root/sheet, model=self.cfg.get("model"),
                                  language=p["language"], progress=progress)
            return translate(result, {v: k for k, v in names.items()}) | dict(poster=poster, sheet=sheet)
        if model:
            return dict(plan=suggest(p, *model, root/p["sheet"], self.stop.is_set, jobs))
        project = translate(deepcopy(p), names)
        project["font"] = self.caps["font"]
        engine.render(project, root/(name+".mp4"), action == "preview", progress, self.stop.is_set)
        return {"preview" if action == "preview" else "final": name+".mp4"}

    def finish(self, p, action, jobs, result, error, retry):
        if action == "model":
            self.api.pending -= 1-len(jobs)
            for job in jobs:
                self.api.account(job)
        if self.stop.is_set():
            error = "cancelled"
        elif retry and error == "invalid_plan_kept":
            try:
                if self.api.app.budget.usage(retry[1]["provider"])["level"] == "out":
                    raise Error(429)
                self.reserve()
            except Error:
                pass
            else:
                args = (p, self.root/p["folder"], action, retry, False)
                threading.Thread(target=self.work, args=args, daemon=True).start()
                return
        self.active = None
        if error:
            p.update(state="failed", error=error)
        elif action in ("analyse", "model"):
            return self.version(p | result, p if p["plan"] else None)
        else:
            p.update(result)
            p.update(state="done" if p["final"] else "draft", progress=1)
        return self.save(p, clean=not error)
