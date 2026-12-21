"""Selección explícita de proveedor y recuperación de solicitudes web."""
import json
import hashlib

from .recipes import selected


class WebQuota:
    @property
    def pending(self):
        return self.app.budget.pending

    @pending.setter
    def pending(self, n):
        self.app.budget.pending = n

    def modules(self, changes=None):
        return selected(self.app, changes)

    def choices(self, current, image=False):
        return self.app.budget.choices(self.app, current, image)

    def queued(self, tid, route, image, event):
        name = route["provider"]
        self.app.budget.defer("web", tid, name, json.dumps([route, image]))
        state = self.app.budget.usage(name)
        event("queued", dict(state, code="plan_limit", choices=list(self.choices(name, image))))
        event("done", {"queued": True})

    def parked(self, tid):
        """Is this thread's request waiting for the quota? Lets a reloaded page show the same choices as the live stream."""
        rows = self.rows("SELECT provider, payload FROM deferred WHERE kind='web' AND id=?", tid)
        if not rows:
            return dict(parked=False)
        name, (route, image) = rows[0]["provider"], json.loads(rows[0]["payload"])
        return dict(self.app.budget.usage(name), parked=True, choices=list(self.choices(name, image)))

    def resume(self, tid, event, selected=None):
        from .web import Error
        rows = self.rows("SELECT * FROM deferred WHERE kind='web' AND id=?", tid)
        if not rows or tid in self.active:
            raise Error(409)
        route, image = json.loads(rows[0]["payload"])
        if selected is not None:
            route = self.choices(route["provider"], image).get(selected)
            if not route:
                raise Error(403)
        if self.app.budget.usage(route["provider"])["level"] == "out":
            raise Error(429)
        work = self.generate(self.context(tid), event, tid, image, route=route)
        self.app.budget.drop("web", tid)
        return work

    def recover(self):
        if self.pending:
            return
        for row in self.rows("SELECT * FROM deferred WHERE kind IN ('web','ideas') "
                             "ORDER BY kind DESC,rowid"):
            name, key = row["provider"], row["id"]
            level = self.app.budget.usage(name)["level"]
            if name != self.app.cfg.routes[0]["provider"] and name not in self.choices(""):
                continue
            if level == "out" or name not in self.app.providers:
                continue
            if row["kind"] == "web":
                from .web import Error
                try:
                    return self.resume(key, lambda *_: None)
                except (Error, ValueError):
                    continue
            if level == "ok" and self.modules().get("studio"):
                route, messages = json.loads(row["payload"])
                work = self.generate(messages, lambda *_: None, task="ideas", route=route, batch=key)
                self.app.budget.drop("ideas", key)
                return work

    def batch_wait(self, route, messages, key=None):
        payload = json.dumps([route, messages], sort_keys=True)
        key = key or hashlib.sha256(payload.encode()).hexdigest()
        self.app.budget.defer("ideas", key, route["provider"], payload)
        return dict(code="queued", id=key)
