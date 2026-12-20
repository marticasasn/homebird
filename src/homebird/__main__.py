"""python -m homebird: wire the pieces and run."""
import logging
import sys

from . import providers
from .channels.telegram import Telegram
from .core import config, db, skills
from .core.app import App


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    cfg = config.load()
    if not cfg.token:
        sys.exit("HOMEBIRD_TELEGRAM_TOKEN is not set (see .env.example).")
    app = App(cfg, Telegram(cfg.token), providers.build(cfg),
              skills.load(cfg.skills), db.connect(cfg.db_path), fetch=skills.http_fetch)
    try:
        app.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
