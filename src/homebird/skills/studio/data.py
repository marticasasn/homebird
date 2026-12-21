"""Fechas locales ISO con hora. En horas ambiguas se requiere un desfase explícito."""
import json
from datetime import date, datetime, timedelta
from ...core.zones import zone as ZoneInfo

STATES = ("idea", "draft", "ready", "client_ok", "published")
CLIENT = dict(name="", handle="", activity="", tone="", language="", avoid=[],
              hashtags=[], notes="", examples=[])
POST = dict(type="", idea="", script="", hook="", caption="", hashtags=[], media=[])


def setup(ctx):
    ctx.db.executescript("""
    CREATE TABLE IF NOT EXISTS studio_clients(id INTEGER PRIMARY KEY, profile TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS studio_posts(
        id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES studio_clients(id),
        content TEXT NOT NULL, planned REAL, status TEXT NOT NULL DEFAULT 'idea');
    CREATE INDEX IF NOT EXISTS studio_dates ON studio_posts(planned);
    CREATE TABLE IF NOT EXISTS studio_history(
        id INTEGER PRIMARY KEY, post_id INTEGER REFERENCES studio_posts(id),
        status TEXT NOT NULL, changed REAL NOT NULL);
    """)
    if "reason" not in {r[1] for r in ctx.db.execute("PRAGMA table_info(studio_history)")}:
        ctx.db.execute("ALTER TABLE studio_history ADD COLUMN reason TEXT")


def fields(schema, values):
    if not isinstance(values, dict) or values.keys() - schema.keys():
        raise ValueError("Campos desconocidos")
    for key, value in values.items():
        if type(value) is not type(schema[key]):
            raise ValueError(key)
        for item in value if isinstance(value, list) else [value]:
            if not isinstance(item, str) or "\0" in item or len(item) > 10000:
                raise ValueError(key)
    return schema | values


def positive(value):
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError("Identificador inválido")
    return value


def client(ctx, cid):
    row = ctx.db.execute("SELECT profile FROM studio_clients WHERE id=?", (positive(cid),)).fetchone()
    if not row:
        raise ValueError("Cliente desconocido")
    return dict(id=cid, **json.loads(row[0]))


def save_client(ctx, values, cid=None):
    base = CLIENT if cid is None else client(ctx, cid)
    profile = fields({k: base[k] for k in CLIENT}, values)
    if not profile["name"].strip():
        raise ValueError("Falta nombre")
    raw = json.dumps(profile)
    with ctx.db:
        if cid is None:
            return ctx.db.execute("INSERT INTO studio_clients(profile) VALUES(?)", (raw,)).lastrowid
        ctx.db.execute("UPDATE studio_clients SET profile=? WHERE id=?", (raw, cid))
    return cid



def instant(value, tz):
    if value is None:
        return None
    if not isinstance(value, str) or len(value) < 16 or value[10] not in " T":
        raise ValueError("Falta fecha y hora")
    dt = datetime.fromisoformat(value)
    if dt.tzinfo:
        return dt.timestamp()
    zone = ZoneInfo(tz)
    candidates = {dt.replace(tzinfo=zone, fold=f).timestamp() for f in (0, 1)}
    if len(candidates) != 1 or datetime.fromtimestamp(min(candidates), zone).replace(tzinfo=None) != dt:
        raise ValueError("Hora inexistente o ambigua")
    return candidates.pop()


def unpack(row, tz):
    ts = row["planned"]
    planned = None if ts is None else datetime.fromtimestamp(ts, ZoneInfo(tz)).isoformat()
    return dict(id=row["id"], client_id=row["client_id"], status=row["status"],
                planned=planned, **json.loads(row["content"]))


def post(ctx, pid):
    row = ctx.db.execute("SELECT * FROM studio_posts WHERE id=?", (positive(pid),)).fetchone()
    if not row:
        raise ValueError("Publicación desconocida")
    return unpack(row, ctx.tz)


def record(ctx, pid, status, reason=None):
    ctx.db.execute("INSERT INTO studio_history(post_id,status,changed,reason) VALUES(?,?,?,?)",
                   (pid, status, ctx.clock(), reason))


def history(ctx, pid):
    return [dict(r) for r in ctx.db.execute(
        "SELECT status,changed,reason FROM studio_history WHERE post_id=? ORDER BY id", (positive(pid),))]


def save_post(ctx, values, pid=None):
    if not isinstance(values, dict):
        raise ValueError("Se esperaba un objeto")
    patch = values.copy()
    old = {} if pid is None else post(ctx, pid)
    if old and old["status"] not in STATES[:2]:
        raise ValueError("Contenido cerrado")
    cid = old["client_id"] if old else patch.pop("client_id", None)
    client(ctx, cid)
    ts = instant(patch.pop("planned", old.get("planned")), ctx.tz)
    content = fields({k: old.get(k, v) for k, v in POST.items()}, patch)
    if content["type"] not in ("reel", "photo", "carousel", "story"):
        raise ValueError("Tipo inválido")
    raw = json.dumps(content)
    with ctx.db:
        if pid is None:
            pid = ctx.db.execute("INSERT INTO studio_posts(client_id,content,planned) VALUES(?,?,?)",
                                 (cid, raw, ts)).lastrowid
            record(ctx, pid, STATES[0])
        else:
            result = ctx.db.execute("UPDATE studio_posts SET content=?,planned=? WHERE id=? "
                                    "AND status IN ('idea','draft')", (raw, ts, pid))
            if not result.rowcount:
                raise ValueError("Contenido cerrado")
    return pid


def transition(ctx, pid, status, reason=None):
    if status not in STATES[1:]:
        raise ValueError("Estado inválido")
    previous = STATES[STATES.index(status)-1]
    current = post(ctx, pid)["status"]
    if status == "draft" and current in ("ready", "client_ok"):
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 1000:
            raise ValueError("Falta motivo")
        previous = current
    else:
        reason = None
    with ctx.db:
        result = ctx.db.execute("UPDATE studio_posts SET status=? WHERE id=? AND status=?",
                                (status, positive(pid), previous))
        if not result.rowcount:
            raise ValueError("Transición inválida")
        record(ctx, pid, status, reason)


def today(ctx):
    return datetime.fromtimestamp(ctx.clock(), ZoneInfo(ctx.tz)).date()


def calendar(ctx, start, days=1, cid=None):
    if not 1 <= positive(days) <= 366:
        raise ValueError("Plazo inválido")
    zone = ZoneInfo(ctx.tz)
    bounds = [datetime.combine(d, datetime.min.time(), zone).timestamp()
              for d in (start, start + timedelta(days=days))]
    sql = "SELECT * FROM studio_posts WHERE planned>=? AND planned<?"
    if cid is not None:
        sql += " AND client_id=?"
        bounds.append(positive(cid))
    return [unpack(r, ctx.tz) for r in ctx.db.execute(sql + " ORDER BY planned,id", bounds)]


def week(ctx, day, cid=None):
    d = date.fromisoformat(day)
    return calendar(ctx, d - timedelta(days=d.weekday()), 7, cid)


def gaps(ctx, days=7):
    covered = {p["client_id"] for p in calendar(ctx, today(ctx), days)}
    return [client(ctx, r[0]) for r in ctx.db.execute("SELECT id FROM studio_clients ORDER BY id")
            if r[0] not in covered]
