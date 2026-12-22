"""Private iPhone access through a dedicated Tailscale Serve configuration."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import tomllib
from http.client import HTTPConnection, HTTPException

from . import paths

MAC = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
CONFLICT = "Serve is already configured or has changed. Check Tailscale Serve on the Mac before trying again."
HTTPS = "Ask your Tailscale administrator to enable HTTPS certificates and Serve, then try again."
CONFIG = "Check config.toml and its permissions. Keep a single [web] section and check web.origin."
STOPPED = "Open Homebird on the Mac and keep it awake, then try again."
RESTART = "Restart Homebird on the Mac. Run this command in Terminal.\nlaunchctl kickstart -k gui/$(id -u)/app.homebird"


class Problem(Exception):
    pass


def run(*args):
    binary = shutil.which("tailscale") or shutil.which(MAC)
    if not binary:
        raise Problem("Install Tailscale on the Mac and open it, then try again.")
    try:
        result = subprocess.run([binary, *args], capture_output=True, timeout=12,
                                stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        raise Problem("Open Tailscale and check your connection. " + HTTPS) from None
    if result.returncode:
        if "--https=443" in args:
            raise Problem(HTTPS + " Check that Tailscale is connected and up to date.")
        raise Problem("Open Tailscale, sign in and connect on the Mac. Update Tailscale if needed.")
    if "--json" in args:
        try:
            value = json.loads(result.stdout)
            if value is None and args[0] == "serve":
                return {}
            if isinstance(value, dict):
                return value
        except ValueError:
            pass
        raise Problem("Update Tailscale on the Mac and check its status.")


def address(require_https=True):
    status = run("status", "--json")
    node = status.get("Self")
    if (status.get("BackendState") != "Running" or not isinstance(node, dict)
            or node.get("Expired") or node.get("Online") is False):
        raise Problem("Open Tailscale on the Mac, sign in and connect.")
    host = str(node.get("DNSName", "")).removesuffix(".").lower()
    if not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]*\.)+ts\.net", host):
        raise Problem("Enable MagicDNS in Tailscale DNS settings, then reconnect the Mac.")
    if require_https and "CertDomains" in status and not status["CertDomains"]:
        raise Problem(HTTPS)
    return "https://" + host


def serving(origin, target):
    current = run("serve", "status", "--json")
    if not current:
        return False
    host = origin[8:] + ":443"
    expected = {"TCP": {"443": {"HTTPS": True}},
                "Web": {host: {"Handlers": {"/": {"Proxy": target}}}}}
    if current.get("AllowFunnel") in ({}, {host: False}):
        current.pop("AllowFunnel")
    if current != expected:
        raise Problem(CONFLICT)
    return True


def probe(port, origin=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        headers = {"Host": origin[8:]} if origin else {}
        conn.request("GET", "/manifest.webmanifest", headers=headers)
        response = conn.getresponse()
        return response.status == 200 and b"Homebird" in response.read(4096)
    except (OSError, HTTPException):
        return False
    finally:
        conn.close()


def block(origin, target):
    return f'origin = "{origin}"\nphone_target = "{target}"\n'


def edit(raw, web, origin, target, enable):
    updated = web.copy()
    if enable:
        if "origin" in web or "phone_target" in web:
            raise Problem(CONFIG)
        updated.update(origin=origin, phone_target=target)
        new = re.sub(r"(?m)^(\s*\[web\][ \t]*(?:#[^\n]*)?\n)",
                     lambda m: m[1] + block(origin, target), raw, count=1)
    else:
        updated.pop("origin")
        updated.pop("phone_target")
        new = raw.replace(block(origin, target), "", 1)
    expected = dict(tomllib.loads(raw), web=updated)
    if tomllib.loads(new) != expected:
        raise Problem(CONFIG)
    return new


def save(path, raw, new):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(new.encode())
    if path.read_text(encoding="utf-8") != raw:
        raise Problem(CONFIG)
    os.replace(tmp.name, path)


def change(path, raw, new, origin, target, active, enable):
    def apply(on):
        if on:
            run("serve", "--bg", "--https=443", target)
        else:
            run("serve", "--bg", "--https=443", "off")

    try:
        if active != enable:
            apply(enable)
            if serving(origin, target) != enable:
                raise Problem("Check Serve on the Mac and retry. " + HTTPS)
        if raw != new:
            save(path, raw, new)
    except (Exception, KeyboardInterrupt):
        if active != enable:
            try:
                if serving(origin, target) != active:
                    apply(active)
                    if serving(origin, target) != active:
                        raise Problem(CONFLICT)
            except Problem:
                raise Problem("Could not verify rollback. Check Tailscale Serve and config.toml.") from None
        raise


def settings():
    path = paths.defaults(os.environ)[0].resolve()
    raw = path.read_text(encoding="utf-8") if path.exists() else ""
    web = tomllib.loads(raw).get("web", {})
    if not isinstance(web, dict):
        raise Problem(CONFIG)
    return path, raw, web


def target_for(web):
    port = web.get("port", 8765)
    if type(port) is not int or not 1 <= port <= 65535:
        raise Problem(CONFIG)
    return port, f"http://127.0.0.1:{port}"


def status(live):
    restart = False
    try:
        _, _, web = settings()
        origin = web.get("origin")
        restart = live.get("origin") != origin
        if "phone_target" not in web:
            return dict(state="check" if origin else "off", restart=restart)
        port, target = target_for(web)
        restart = restart or port != live.get("port", port)
        active = (web["phone_target"] == target and origin == address()
                  and serving(origin, target))
        return dict(state="on" if active else "check", origin=origin if active else None,
                    restart=restart)
    except (OSError, ValueError, Problem):
        return dict(state="check", restart=restart)


def command(action):
    path, raw, web = settings()
    port, target = target_for(web)
    origin = address(require_https=action != "off")
    managed = "phone_target" in web
    if managed and (web["phone_target"] != target or web.get("origin") != origin):
        raise Problem(CONFIG)
    active = serving(origin, target)
    if active and not managed:
        raise Problem(CONFLICT)
    if action == "off":
        if managed:
            new = edit(raw, web, origin, target, False)
            change(path, raw, new, origin, target, active, False)
        print("iPhone access is off.")
        if probe(port, origin):
            print(RESTART)
        return
    if not web.get("enabled") or not probe(port):
        raise Problem(STOPPED)
    ready = probe(port, origin)
    if action == "on":
        new = raw if managed else edit(raw, web, origin, target, True)
        change(path, raw, new, origin, target, active, True)
    elif not active:
        print("iPhone access is off. Run homebird phone on.")
        if ready and not managed:
            print(RESTART)
        return
    print(origin)
    if not ready:
        print(RESTART)
    print("Connect the iPhone to the same Tailscale network. Open this address in Safari.\n"
          "In Homebird Settings on the Mac, add a phone and enter the current code on the iPhone.\n"
          "In Safari tap Share, then Add to Home Screen.")


def cli(args):
    if args not in (["on"], ["off"], ["status"]):
        raise SystemExit("Use homebird phone on, status or off.")
    try:
        if os.name == "posix":
            import fcntl
            # Serialize local changes across atomic replacements of config.toml.
            directory = paths.defaults(os.environ)[0].resolve().parent
            if not directory.is_dir():
                raise Problem(STOPPED)
            with (directory / ".phone.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                command(args[0])
        else:
            command(args[0])
    except Problem as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, ValueError):
        raise SystemExit(CONFIG) from None
