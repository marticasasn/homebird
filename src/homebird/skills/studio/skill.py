import json

from homebird.core.skills import Skill
from . import data
from .export import export_post, roots

HELP = ("/studio today | week AAAA-MM-DD [cliente] | gaps [días] | "
        "client [id] JSON | post [id] JSON | status id estado | export id")


def listing(ctx, posts):
    return "\n".join(f"#{p['id']} {p['planned']} {data.client(ctx, p['client_id'])['name']} "
                     f"{p['type']} ({p['status']}) {p['idea']}" for p in posts) or "Sin publicaciones"


def missing(ctx, days):
    names = ", ".join(c["name"] for c in data.gaps(ctx, days))
    return f"Sin publicación en {days} días: {names or 'ninguno'}"


def morning(ctx, msg, args):
    return "Hoy\n" + listing(ctx, data.calendar(ctx, data.today(ctx))) + "\n" + missing(ctx, 7)


def save(ctx, payload):
    fn = data.save_client if payload["kind"] == "client" else data.save_post
    key = fn(ctx, payload["values"], payload["id"])
    return key if payload.get("return_id") else f"Guardado #{key}"


def change(ctx, payload):
    data.transition(ctx, payload["id"], payload["status"], payload.get("reason"))
    return "Estado actualizado"


def propose_export(ctx, pid, owner):
    payload = dict(post=data.post(ctx, pid), roots=list(map(str, roots(ctx))))
    preview = "Copiar medios y crear carpeta con texto, etiquetas y lista de control\n"
    preview += json.dumps(payload, ensure_ascii=False)
    if len(preview) > 3600:
        raise ValueError("Vista previa demasiado larga")
    return ctx.propose("studio", "export", payload, preview, owner)


def command(ctx, msg, args):
    op, _, rest = args.strip().partition(" ")
    parts = rest.split()
    try:
        if op in ("", "today"):
            return morning(ctx, msg, "")
        if op == "week" and len(parts) in (1, 2):
            cid = int(parts[1]) if len(parts) == 2 else None
            return listing(ctx, data.week(ctx, parts[0], cid))
        if op == "gaps" and len(parts) <= 1:
            return missing(ctx, int(rest or 7))
        if op in ("client", "post"):
            key, _, body = rest.partition("{")
            payload = dict(kind=op, id=int(key) if key.strip() else None,
                           values=json.loads("{" + body))
            return ctx.propose("studio", "save", payload, "Guardar", msg.chat_id)
        if op == "status" and len(parts) == 2:
            payload = dict(id=int(parts[0]), status=parts[1])
            return ctx.propose("studio", "change", payload, "Estado", msg.chat_id)
        if op == "export":
            return propose_export(ctx, int(rest), msg.chat_id)
    except (ValueError, OverflowError, OSError, RecursionError):
        return "Revisa los datos y la configuración. " + HELP
    return HELP


SKILL = Skill("studio", setup=data.setup, commands={"studio": command},
              jobs={"studio": morning}, help=HELP,
              executors={"save": save, "change": change, "export": export_post},
              local_actions=frozenset({"save", "change"}))
