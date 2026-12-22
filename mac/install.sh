#!/bin/bash
# Homebird for Mac. Run it from a copy of the project:  bash mac/install.sh
# Everything stays in your user account: no administrator password, no Homebrew.
# Run it again to update. Your data is never touched. To remove it: bash mac/install.sh --remove
set -euo pipefail

SRC="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$HOME/Library/Application Support/Homebird"
export HOMEBIRD_HOME="$ROOT"  # never pick up a config.toml from the current folder
PY_TAG=20261215
PY_VERSION=3.12.16
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PY_TAG"
FF_URL="https://ffmpeg.martin-riedl.de/download/macos"

die() { echo "Homebird: $*" >&2; exit 1; }

[ "$(uname -s)" = Darwin ] || die "this installer is for macOS"
[ "$(id -u)" -ne 0 ] || die "run it as your normal user, without sudo"

if [ "${1:-}" = --remove ]; then
  [ -x "$ROOT/runtime/python/bin/python3" ] || die "it is not installed"
  PYTHONPATH="$ROOT/app" "$ROOT/runtime/python/bin/python3" -m homebird mac-remove
  exit 0
fi
[ -f "$SRC/src/homebird/__main__.py" ] || die "run it from a complete copy of the project"
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 12 ] || die "macOS 12 or newer is required"

# hw.optional.arm64 is right even when this shell runs under Rosetta.
if [ "$(sysctl -n hw.optional.arm64 2>/dev/null || echo 0)" = 1 ]; then
  PY_ARCH=aarch64 FF_BUILD=arm64/1795207104_9.1
  PY_SUM=608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255
  FFMPEG_SUM=1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1
  FFPROBE_SUM=6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd
else
  PY_ARCH=x86_64 FF_BUILD=amd64/1795212433_9.1
  PY_SUM=c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995
  FFMPEG_SUM=35b3d82cccc2c1d644d49d15f5e57eb913a08ef68f798042c90eecec62c51f1e
  FFPROBE_SUM=41ca7b7cba7992e33f1da3f1bf54db8ec103a4d387b1bfac3162062e8b1074ad
fi
STAMP="$PY_ARCH $PY_SUM $FFMPEG_SUM $FFPROBE_SUM"

mkdir -p "$ROOT"
chmod 700 "$ROOT"
TMP="$(mktemp -d "$ROOT/.install.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

fetch() { # url sha256 file
  curl -fL --proto '=https' --proto-redir '=https' --retry 3 --progress-bar -o "$3" "$1" \
    || die "download failed. Check the connection and run it again"
  echo "$2  $3" | shasum -a 256 -c - >/dev/null || die "a download does not match its checksum; nothing was installed"
}

if [ "$(cat "$ROOT/runtime/stamp" 2>/dev/null || true)" != "$STAMP" ]; then
  echo "Downloading Python and the video tools (about 90 MB)..."
  fetch "$PY_URL/cpython-$PY_VERSION%2B$PY_TAG-$PY_ARCH-apple-darwin-install_only_stripped.tar.gz" "$PY_SUM" "$TMP/python.tgz"
  fetch "$FF_URL/$FF_BUILD/ffmpeg.zip" "$FFMPEG_SUM" "$TMP/ffmpeg.zip"
  fetch "$FF_URL/$FF_BUILD/ffprobe.zip" "$FFPROBE_SUM" "$TMP/ffprobe.zip"
  mkdir -p "$TMP/runtime/bin"
  tar -xzf "$TMP/python.tgz" -C "$TMP/runtime"
  unzip -q "$TMP/ffmpeg.zip" ffmpeg -d "$TMP/runtime/bin"
  unzip -q "$TMP/ffprobe.zip" ffprobe -d "$TMP/runtime/bin"
  chmod 755 "$TMP/runtime/bin/ffmpeg" "$TMP/runtime/bin/ffprobe"
  echo "$STAMP" > "$TMP/runtime/stamp"
fi

mkdir -p "$TMP/app/bin"
cat > "$TMP/app/bin/homebird" <<'EOF'
#!/bin/bash
set -eu
export HOMEBIRD_HOME="$(cd "$(dirname "$0")/../.." && pwd)"
export PYTHONPATH="$HOMEBIRD_HOME/app"
exec "$HOMEBIRD_HOME/runtime/python/bin/python3" -P -m homebird "$@"
EOF
chmod 755 "$TMP/app/bin/homebird"
cp -R "$SRC/src/homebird" "$TMP/app/homebird"
cp "$SRC/LICENSE" "$SRC/NOTICE" "$TMP/app/"
NEW="$ROOT/runtime"
[ ! -d "$TMP/runtime" ] || NEW="$TMP/runtime"
PYTHONPATH="$TMP/app" "$NEW/python/bin/python3" -c 'import homebird.__main__, sqlite3, ssl' \
  || die "the new version does not start; the installed one was left as it was"

# Only now stop the running copy and swap. The previous copy is kept in *.old until the new one answers.
launchctl bootout "gui/$(id -u)/app.homebird" 2>/dev/null || true
for part in runtime app; do
  [ -d "$TMP/$part" ] || continue
  rm -rf "${ROOT:?}/$part.old"
  [ ! -d "$ROOT/$part" ] || mv "$ROOT/$part" "$ROOT/$part.old"
  mv "$TMP/$part" "$ROOT/$part"
done

if ! PYTHONPATH="$ROOT/app" "$ROOT/runtime/python/bin/python3" -m homebird mac-setup; then
  if [ ! -d "$ROOT/app.old" ]; then
    PYTHONPATH="$ROOT/app" "$ROOT/runtime/python/bin/python3" -m homebird mac-remove >/dev/null || true
    die "it did not start and was removed. Details: $ROOT/homebird.log"
  fi
  for part in runtime app; do
    [ -d "$ROOT/$part.old" ] || continue
    rm -rf "${ROOT:?}/$part"
    mv "$ROOT/$part.old" "$ROOT/$part"
  done
  launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/app.homebird.plist" 2>/dev/null || true
  die "the new version did not start; the previous one is back. Details: $ROOT/homebird.log"
fi
rm -rf "$ROOT/runtime.old" "$ROOT/app.old"
