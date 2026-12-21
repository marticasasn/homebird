"""Acceso local de un solo uso para el navegador del propietario."""
import secrets
import sqlite3
import time
import webbrowser
from contextlib import closing

from .web import digest


def launch(cfg):
    if not cfg.web.get("enabled"):
        raise SystemExit("Activa el canal web")
    secret = secrets.token_urlsafe(32)
    try:
        with closing(sqlite3.connect(cfg.db_path)) as db, db:
            db.execute("DELETE FROM web_open")
            db.execute("INSERT INTO web_open VALUES(?,?)", (digest(secret), int(time.time()) + 90))
    except sqlite3.Error:
        raise SystemExit("Inicia Homebird antes de abrir el navegador") from None
    port = cfg.web.get("port", 8765)
    if not webbrowser.open(f"http://127.0.0.1:{port}/#{secret}"):
        raise SystemExit("No se pudo abrir el navegador")
