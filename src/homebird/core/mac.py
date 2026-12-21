"""Mac integration: private config, login service and an app to double-click. Called by mac/install.sh."""
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from . import paths

LABEL = "app.homebird"
WEB = Path(__file__).resolve().parent.parent / "web"


def quote(text):
    """An AppleScript string literal."""
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def applet(root, text):
    cmd = " & \" \" & ".join(f"quoted form of {quote(p)}" for p in (
        root / "runtime/python/bin/python3", "-m", "homebird", "mac-open"))
    return f'''try
	do shell script "HOMEBIRD_HOME=" & quoted form of {quote(root)} & " PYTHONPATH=" & quoted form of {quote(root / "app")} & " " & {cmd}
on error
	display dialog {quote(text)} with title "Homebird" buttons {{"OK"}} default button 1 with icon caution
end try
'''


def message(lang=None):
    if lang is None:
        done = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], capture_output=True, text=True)
        lang = done.stdout.replace("(", "").strip().strip('"')[:2]
    return {"ca": "Homebird no s'ha pogut obrir. Reinicia l'ordinador i torna-ho a provar.",
            "es": "Homebird no se ha podido abrir. Reinicia el ordenador y vuelve a probar."}.get(
                lang, "Homebird could not open. Restart the computer and try again.")


def toml(home):
    """Escaping matches TOML basic strings for any valid macOS home path."""
    def text(path):
        return '"' + str(path).replace("\\", "\\\\").replace('"', '\\"') + '"'
    media, ready = home / "Homebird/Media", home / "Homebird/Ready"
    return f'''# Homebird settings. No secrets here.
timezone = "system"
quiet_hours = "23:00-08:00"
skills = ["reminders", "studio", "invoices"]

[web]
enabled = true

# Uses your own ChatGPT plan; sign in from Settings. The model is the first one your account offers.
[[routes]]
provider = "chatgpt"

[skill.studio]
media_dir = {text(media)}
export_dir = {text(ready)}

[skill.invoices]
export_dir = {text(ready)}
'''


def write_config(root, home):
    for name in ("Media", "Ready"):
        (home / "Homebird" / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "config.toml"
    if not path.exists():
        path.write_text(toml(home), encoding="utf-8")
        path.chmod(0o600)


def service(root):
    return dict(Label=LABEL, ProgramArguments=[str(root / "runtime/python/bin/python3"), "-m", "homebird"],
                EnvironmentVariables=dict(PYTHONPATH=str(root / "app"), HOMEBIRD_HOME=str(root), PYTHONUTF8="1",
                                          PATH=f"{root / 'runtime/bin'}:/usr/bin:/bin:/usr/sbin:/sbin"),
                WorkingDirectory=str(root), RunAtLoad=True, KeepAlive=True, ThrottleInterval=10,
                ProcessType="Interactive", Umask=0o077, StandardOutPath="/dev/null",
                StandardErrorPath=str(root / "homebird.log"))


def agent(home):
    return home / "Library/LaunchAgents" / (LABEL + ".plist")


def write_service(root, home):
    path = agent(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(service(root)))


def run(*args, **kw):
    subprocess.run([str(a) for a in args], check=True, capture_output=True, **kw)


def icon(target):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "h.iconset"
        folder.mkdir()
        for size in (16, 32, 128, 256):
            for scale in (1, 2):
                name = f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png"
                run("sips", "-z", size * scale, size * scale, WEB / "icons/icon-512.png", "--out", folder / name)
        run("iconutil", "-c", "icns", folder, "-o", target)


def build_app(root, home):
    """Compiled on this Mac, so it carries no download quarantine and needs no Apple certificate."""
    folder = home / "Applications"
    folder.mkdir(exist_ok=True)
    app, new = folder / "Homebird.app", root / "Homebird.app"
    shutil.rmtree(new, ignore_errors=True)
    run("osacompile", "-o", new, "-e", applet(root, message()))
    resources = new / "Contents/Resources"
    icon(resources / "applet.icns")
    (resources / "Assets.car").unlink(missing_ok=True)
    info = new / "Contents/Info.plist"
    data = plistlib.loads(info.read_bytes())
    data.pop("CFBundleIconName", None)
    data.update(CFBundleIdentifier=LABEL + ".launcher", CFBundleName="Homebird", CFBundleIconFile="applet")
    info.write_bytes(plistlib.dumps(data))
    run("codesign", "--force", "--sign", "-", new)
    shutil.rmtree(app, ignore_errors=True)
    shutil.move(new, app)
    return app


def alive(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/manifest.webmanifest", timeout=2) as r:
            return b"Homebird" in r.read(4096)
    except (URLError, OSError):
        return False


def wait(port, seconds=30, up=True):
    end = time.monotonic() + seconds
    while alive(port) != up:
        if time.monotonic() > end:
            return False
        time.sleep(0.3)
    return True


def bootstrap(home, tries=10):
    """launchd needs a moment to forget a service that was just stopped."""
    for left in reversed(range(tries)):
        done = subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(agent(home))], capture_output=True)
        if not done.returncode:
            return
        if left:
            time.sleep(1)
    raise SystemExit("macOS did not accept the Homebird service")


def open_app(cfg):
    from .web_open import launch
    port = cfg.web.get("port", 8765)
    if not alive(port):
        target = f"gui/{os.getuid()}"
        started = subprocess.run(["launchctl", "kickstart", f"{target}/{LABEL}"], capture_output=True)
        if started.returncode:
            subprocess.run(["launchctl", "bootstrap", target, str(agent(Path.home()))], capture_output=True)
        if not wait(port):
            raise SystemExit("Homebird does not answer")
    launch(cfg)


def setup():
    from . import config
    root, home = paths.directories(os.environ)[1], Path.home()
    write_config(root, home)
    cfg = config.load()
    port = cfg.web.get("port", 8765)
    if not wait(port, 10, up=False):
        raise SystemExit("Another copy of Homebird is running. Close it and try again")
    write_service(root, home)
    app = build_app(root, home)
    bootstrap(home)
    if not wait(port):
        subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
        raise SystemExit("Homebird did not start. See homebird.log in " + str(root))
    subprocess.run(["open", str(app)])
    print(f"Done. Homebird is in {app.parent}: open it with a double click.")


def remove():
    root, home = paths.directories(os.environ)[1], Path.home()
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], capture_output=True)
    agent(home).unlink(missing_ok=True)
    for path in (home / "Applications/Homebird.app", root / "app", root / "runtime"):
        shutil.rmtree(path, ignore_errors=True)
    print(f"Removed. Your data is still in {root} and {home / 'Homebird'}.")


def cli(name):
    if sys.platform != "darwin":
        raise SystemExit("This command is for macOS")
    if name == "mac-open":
        from . import config
        return open_app(config.load())
    return setup() if name == "mac-setup" else remove()
