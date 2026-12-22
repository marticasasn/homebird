"""Operaciones explícitas del propietario."""
import re
from dataclasses import asdict
from functools import partial
from pathlib import Path

from ..skills.studio import data, export, model, skill


def studio(api, method, path, body, event):
    from .web import Error, field
    ctx = api.app.ctx.get("studio")
    if not ctx:
        raise Error(404)
    if method == "POST" and path == "week":
        return data.week(ctx, field(body, "day", 10), body.get("client_id"))
    if method == "POST" and path == "gaps":
        return data.gaps(ctx, body.get("days", 7))
    if method == "POST" and path == "model":
        task = field(body, "task", 20)
        text = body.get("text", "")
        if task not in model.TASKS or not isinstance(text, str) or len(text) > 32000:
            raise Error(400)
        prompt = model.prompt(task, data.client(ctx, body.get("client_id")), text)
        messages = [dict(role=k, content=v) for k, v in prompt.items()]
        return api.generate(messages, event, task=task)
    if method == "GET" and (match := re.fullmatch("posts/([0-9]+)/media/([0-9]+)", path)):
        return media(ctx, int(match[1]), int(match[2]))
    match = re.fullmatch("(clients|posts)(?:/([0-9]+)(?:/(history|status|export))?)?", path)
    if not match:
        raise Error(404)
    kind, number, action = match.groups()
    key = int(number) if number else None
    if action and kind == "posts":
        if method == "GET" and action == "history":
            return data.history(ctx, key)
        if method == "POST" and action == "status":
            payload = dict(id=key, status=body.get("status"), reason=body.get("reason"))
            local(ctx, "change", payload, api.owner)
            return data.post(ctx, key)
        if method == "POST" and action == "export":
            try:
                proposal = skill.propose_export(ctx, key, api.owner)
            except OSError:
                raise Error(400) from None
            api.notice(proposal.preview, [("Aprobar", f"ok:{proposal.id}:{proposal.hash}"),
                                          ("Rechazar", f"no:{proposal.id}")])
            return asdict(proposal)
    if action:
        raise Error(405)
    read = data.client if kind == "clients" else data.post
    if method == "GET":
        if number:
            return read(ctx, key)
        return [read(ctx, r[0]) for r in ctx.db.execute(f"SELECT id FROM studio_{kind} ORDER BY id")]
    if method != ("PATCH" if number else "POST"):
        raise Error(405)
    payload = dict(kind=kind[:-1], id=key, values=body)
    saved_id = ctx.propose("studio", "save", payload | {"return_id": True}, "", api.owner)
    if type(saved_id) is not int:
        raise Error(400)
    return read(ctx, saved_id)


def media(ctx, key, index):
    from ..channels.video_http import MIMES, Media
    from .web import Error
    names = data.post(ctx, key)["media"]
    if index >= len(names) or Path(names[index]).suffix.lower() not in MIMES:
        raise Error(404)
    try:
        root, _ = export.roots(ctx)
    except (ValueError, OSError):
        raise Error(404) from None
    return Media(Path(names[index]), False, partial(export.source, root, names[index]))


def local(ctx, action, payload, owner):
    result = ctx.propose("studio", action, payload, "", owner)
    if result.startswith("Failed:"):
        raise ValueError
