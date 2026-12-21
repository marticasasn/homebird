"""Per-user storage and private credentials."""
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


def directories(env):
    """Return config and data roots without creating them."""
    if env.get("HOMEBIRD_HOME"):
        root = Path(env["HOMEBIRD_HOME"]).expanduser()
    elif sys.platform == "win32":
        root = Path(env.get("APPDATA") or Path.home() / "AppData/Roaming") / "Homebird"
    elif sys.platform == "darwin":
        root = Path.home() / "Library/Application Support/Homebird"
    else:
        def xdg(name, default):
            base = Path(env.get(name) or "")
            return (base if base.is_absolute() else Path.home() / default) / "homebird"
        return xdg("XDG_CONFIG_HOME", ".config"), xdg("XDG_DATA_HOME", ".local/share")
    return root, root


def defaults(env):
    config, data = directories(env)
    toml = config / "config.toml"
    if not env.get("HOMEBIRD_HOME"):
        if Path("homebird.db").is_file():
            data = Path(".")
        if Path("config.toml").is_file() and (data == Path(".") or not toml.exists()):
            toml = Path("config.toml")
    return Path(env.get("HOMEBIRD_CONFIG") or toml), data


def keys_path(env):
    return directories(env)[0] / "keys.json"


def validate(values):
    if not isinstance(values, dict) or not all(isinstance(v, str) for v in values.values()):
        raise ValueError("keys.json must map variable names to strings")
    return values


def read_keys(env):
    return read_private(keys_path(env))


def read_private(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("keys.json must be a regular file")
    if os.name != "nt" and (stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.getuid()):
        raise ValueError("keys.json must belong to you and have mode 0600 (chmod 600)")
    if os.name == "nt":
        _windows_acl(path)
    try:
        return validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, RecursionError):
        raise ValueError("Invalid keys.json: expected a JSON object of strings") from None


def write_keys(values, env=None):
    """Atomically replace all keys. Restrict access before writing any bytes."""
    path = keys_path(os.environ if env is None else env)
    write_private(path, values)


def write_private(path, values):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        if os.name == "nt":
            _windows_acl(f.name, create=True)
        else:
            os.fchmod(f.fileno(), 0o600)
        json.dump(validate(values), f)
    os.replace(f.name, path)


def _windows_acl(path, create=False):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = """
    $ErrorActionPreference = 'Stop'
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    if ($env:HB_CREATE -eq '1') {
        $acl = New-Object System.Security.AccessControl.FileSecurity
        $acl.SetAccessRuleProtection($true, $false)
        $rule = [Security.AccessControl.FileSystemAccessRule]::new($sid, 'FullControl', 'Allow')
        $acl.AddAccessRule($rule)
        Set-Acl -LiteralPath $env:HB_KEYS -AclObject $acl
    }
    $acl = Get-Acl -LiteralPath $env:HB_KEYS
    $rules = $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])
    if (!$acl.AreAccessRulesProtected -or $rules.Count -ne 1 -or
        $rules[0].IdentityReference -ne $sid -or $rules[0].AccessControlType -ne 'Allow') {exit 1}
    """
    env = dict(os.environ, HB_KEYS=str(path), HB_CREATE="1" if create else "0")
    result = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script],
                            env=env, capture_output=True)
    if result.returncode:
        raise ValueError("Check keys.json ACL: grant only your account access")
