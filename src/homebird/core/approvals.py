"""Approvals: the only road to any action with side effects.

A skill never executes an outward write. It calls propose(); the user sees the
exact action on a button; only a matching, unexpired, still-pending proposal runs,
and only once. Every step is written to the audit table.
The one exception is an action the skill declares in Skill.local_actions: it
touches only Homebird's own database, runs at once (run_local) and is audited.
"""
import hashlib
import json
import secrets
from dataclasses import dataclass


def payload_hash(skill, action, payload):
    blob = json.dumps([skill, action, payload], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


@dataclass
class Proposal:
    id: str
    hash: str  # first 12 hex chars: what the button carries
    skill: str
    action: str
    preview: str
    expires_at: int


class Approvals:
    def __init__(self, db, clock, ttl=24 * 3600):
        self.db, self.clock, self.ttl = db, clock, ttl
        db.executescript("""
        CREATE TABLE IF NOT EXISTS proposals(
          id TEXT PRIMARY KEY, skill TEXT, action TEXT, payload TEXT,
          payload_hash TEXT, preview TEXT, chat_id INTEGER, status TEXT,
          created_at INTEGER, expires_at INTEGER);
        CREATE TABLE IF NOT EXISTS audit(
          id INTEGER PRIMARY KEY, ts INTEGER, proposal_id TEXT, event TEXT,
          user_id INTEGER, detail TEXT);
        """)

    def _audit(self, pid, event, user=None, detail=""):
        self.db.execute("INSERT INTO audit(ts, proposal_id, event, user_id, detail) "
                        "VALUES(?,?,?,?,?)", (self.clock(), pid, event, user, detail))
        self.db.commit()

    def propose(self, skill, action, payload, preview, chat_id):
        pid = secrets.token_hex(4)
        full = payload_hash(skill, action, payload)
        now = self.clock()
        self.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (pid, skill, action, json.dumps(payload, sort_keys=True), full,
                         preview, chat_id, "pending", now, now + self.ttl))
        self._audit(pid, "proposed", detail=f"{skill}.{action}")
        return Proposal(pid, full[:12], skill, action, preview, now + self.ttl)

    def run_local(self, skill, action, payload, run):
        """Run an action the skill declared local (own database only), no button.
        Audited like any other action. Returns the result text."""
        pid = secrets.token_hex(4)
        self._audit(pid, "local", detail=f"{skill}.{action}")
        try:
            result = run()
        except Exception as exc:  # class only: messages may hold data
            self._audit(pid, "failed", detail=type(exc).__name__)
            return f"Failed: {type(exc).__name__}"
        self._audit(pid, "executed", detail="local")
        return result or "Done."

    def _row(self, pid):
        return self.db.execute("SELECT * FROM proposals WHERE id=?", (pid,)).fetchone()

    def approve(self, pid, button_hash, user, execute):
        """Returns (ok, message). execute(skill, action, payload) -> str."""
        row = self._row(pid)
        if row is None or row["chat_id"] != user:
            return False, "Unknown proposal."
        if row["status"] != "pending":
            self._audit(pid, "refused", user, f"status={row['status']}")
            return False, f"Already {row['status']}; it will not run again."
        if row["expires_at"] <= self.clock():
            self.db.execute("UPDATE proposals SET status='expired' WHERE id=?", (pid,))
            self._audit(pid, "expired", user)
            return False, "This proposal expired."
        payload = json.loads(row["payload"])
        now_hash = payload_hash(row["skill"], row["action"], payload)
        if now_hash != row["payload_hash"] or now_hash[:12] != button_hash:
            self._audit(pid, "refused", user, "hash mismatch")
            return False, "The action does not match the button. Refused."
        cur = self.db.execute("UPDATE proposals SET status='approved' "
                              "WHERE id=? AND status='pending'", (pid,))
        self.db.commit()
        if cur.rowcount != 1:  # lost a race: someone else got there first
            return False, "Already handled."
        self._audit(pid, "approved", user)
        try:
            result = execute(row["skill"], row["action"], payload)
        except Exception as exc:  # report the class only: messages may hold data
            self.db.execute("UPDATE proposals SET status='failed' WHERE id=?", (pid,))
            self._audit(pid, "failed", user, type(exc).__name__)
            return False, f"Failed: {type(exc).__name__}"
        self.db.execute("UPDATE proposals SET status='executed' WHERE id=?", (pid,))
        self._audit(pid, "executed", user)
        return True, result or "Done."

    def reject(self, pid, user):
        cur = self.db.execute("UPDATE proposals SET status='rejected' "
                              "WHERE id=? AND status='pending' AND chat_id=?", (pid, user))
        self.db.commit()
        if cur.rowcount:
            self._audit(pid, "rejected", user)
            return "Rejected. Nothing was done."
        return "Nothing to reject."

    def pending(self, owner=None):
        return self.db.execute("SELECT id, skill, action, preview, payload_hash, expires_at "
                               "FROM proposals WHERE status='pending' AND expires_at>? "
                               "AND (? IS NULL OR chat_id=?) ORDER BY created_at",
                               (self.clock(), owner, owner)).fetchall()

    def audit_log(self, limit=20):
        return self.db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?",
                               (limit,)).fetchall()
