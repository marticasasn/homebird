"""python -m homebird: wire the pieces and run."""
import logging
import sys
from pathlib import Path

from . import providers
from .channels.telegram import Telegram
from .channels.web import Web
from .core import config, db, skills
from .core.app import App


def main():
    if sys.argv[1:2] == ["phone"]:
        from .core.phone import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["video"]:
        from .core.video import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] == ["chatgpt"]:
        from .core.chatgpt_auth import cli
        return cli(sys.argv[2:])
    if sys.argv[1:2] in (["mac-setup"], ["mac-open"], ["mac-remove"]):
        from .core.mac import cli
        return cli(sys.argv[1])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    cfg = config.load()
    if sys.argv[1:2] == ["open"]:
        from .core.web_open import launch
        return launch(cfg)
    web = Web(cfg, Telegram(cfg.token) if cfg.token else None) if cfg.web.get("enabled") else None
    if not cfg.token and not web:
        sys.exit("HOMEBIRD_TELEGRAM_TOKEN is not set (see .env.example).")
    Path(cfg.db_path).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    app = App(cfg, web or Telegram(cfg.token), providers.build(cfg),
              skills.load(cfg.skills), db.connect(cfg.db_path), fetch=skills.http_fetch)
    try:
        if web:
            web.start(app)
        app.run()
    except KeyboardInterrupt:
        pass
    finally:
        if web:
            web.close()


if __name__ == "__main__":
    main()
