#!/usr/bin/env bash
# One-line install. From a checkout:  ./install.sh
# From anywhere:  bash install.sh   (HOMEBIRD_REPO=<git url> to use a fork)
set -euo pipefail

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' \
  || { echo "Python 3.11 or newer is required" >&2; exit 1; }

if [ ! -f pyproject.toml ] || ! grep -q '^name = "homebird"' pyproject.toml; then
  : "${HOMEBIRD_REPO:=https://github.com/marticasasn/homebird.git}"
  git clone --depth 1 "$HOMEBIRD_REPO" homebird
  cd homebird
fi

python3 -m venv venv
./venv/bin/pip install --quiet --upgrade pip
./venv/bin/pip install --quiet -e .

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "Created .env (private). Fill in HOMEBIRD_TELEGRAM_TOKEN."
fi
[ -f config.toml ] || cp config.example.toml config.toml

./venv/bin/python doctor.py || true
echo
echo "Next: edit .env, then run:  set -a; . ./.env; set +a; ./venv/bin/python -m homebird"
echo "Message the bot once; your Telegram id appears in the log. Add it to HOMEBIRD_ALLOWED_USERS."
