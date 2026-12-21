"""One SQLite file for everything. Skills create their own tables."""
import json
import os
import sqlite3


def connect(path):
    new = path != ":memory:" and not os.path.exists(path)
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    if new and os.name == "nt":
        from .paths import _windows_acl
        _windows_acl(path, create=True)
    elif new:
        os.chmod(path, 0o600)
    return db


def get_setting(db, key, default=None):
    """Small JSON key/value store for what the user chose by chat (profile, flags)."""
    db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
    row = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_setting(db, key, value):
    db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT)")
    db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key, json.dumps(value)))
    db.commit()
