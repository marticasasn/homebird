"""A tiny persistent job queue (SQLite). Jobs survive a restart."""
import json


class JobQueue:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock
        db.execute("CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, ts INTEGER, "
                   "payload TEXT, status TEXT DEFAULT 'new')")
        db.commit()

    def put(self, payload):
        cur = self.db.execute("INSERT INTO jobs(ts, payload) VALUES(?,?)",
                              (self.clock(), json.dumps(payload)))
        self.db.commit()
        return cur.lastrowid

    def take(self):
        """Next job as (id, payload), marked 'running'; None when empty."""
        row = self.db.execute("SELECT id, payload FROM jobs WHERE status='new' "
                              "ORDER BY id LIMIT 1").fetchone()
        if row is None:
            return None
        self.db.execute("UPDATE jobs SET status='running' WHERE id=?", (row["id"],))
        self.db.commit()
        return row["id"], json.loads(row["payload"])

    def finish(self, job_id, ok=True):
        self.db.execute("UPDATE jobs SET status=? WHERE id=?",
                        ("done" if ok else "failed", job_id))
        self.db.commit()

    def requeue_stale(self):
        """Jobs left 'running' by a crash go back to 'new'."""
        self.db.execute("UPDATE jobs SET status='new' WHERE status='running'")
        self.db.commit()

    def count_today(self, day_start):
        return self.db.execute("SELECT COUNT(*) FROM jobs WHERE ts>=? AND status!='new'",
                               (day_start,)).fetchone()[0]
