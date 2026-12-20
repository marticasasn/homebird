import os
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

import doctor
from homebird import providers
from homebird.core import config, paths


class PathsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = {"HOMEBIRD_HOME": str(self.root)}
        self.file = self.root / "keys.json"

    def check(self):
        return doctor.check(self.root / ".env", environ=self.env, is_root=False)

    def test_platforms(self):
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        with patch("sys.platform", "linux"):
            self.assertEqual(paths.directories({"XDG_DATA_HOME": "relative"}),
                             (self.root / ".config/homebird", self.root / ".local/share/homebird"))
            env = {"XDG_DATA_HOME": str(self.root / "d"), "XDG_CONFIG_HOME": str(self.root)}
            self.assertEqual(paths.directories(env), (self.root / "homebird", self.root / "d/homebird"))
        with patch("sys.platform", "darwin"):
            self.assertEqual(paths.directories({}), (self.root / "Library/Application Support/Homebird",) * 2)
        with patch("sys.platform", "win32"):
            self.assertEqual(paths.directories({"APPDATA": str(self.root)}), (self.root / "Homebird",) * 2)
            self.assertEqual(paths.directories(self.env), (self.root,) * 2)

    def test_legacy_and_override(self):
        with chdir(self.root), patch.object(Path, "home", return_value=self.root):
            Path("homebird.db").touch()
            Path("config.toml").write_text("daily_limit = 3")
            cfg = config.load({})
            self.assertEqual((cfg.daily_limit, cfg.db_path, cfg.workdir), (3, "homebird.db", "workdir"))
            cfg = config.load({"HOMEBIRD_HOME": "new", "HOMEBIRD_DB": "custom"})
            self.assertEqual((cfg.daily_limit, cfg.db_path), (200, "custom"))
            self.assertEqual(Path(cfg.workdir), Path("new/workdir"))

    def test_credentials(self):
        token, key = "HOMEBIRD_TELEGRAM_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"
        paths.write_keys({token: "private", key: "provider-value", "PATH": "ignored"}, self.env)
        if os.name != "nt":
            self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        cfg = config.load(self.env)
        self.assertEqual(cfg.token, "private")
        self.assertNotIn("private", repr(cfg))
        self.assertNotIn("provider-value", repr(cfg))
        cli = providers.build(cfg)["claude_cli"]
        self.assertEqual(cli.environ[key], "provider-value")
        self.assertNotEqual(cli.environ.get("PATH"), "ignored")
        self.assertFalse(any(token in msg for _, msg in self.check()))
        cfg = config.load(dict(self.env, **{token: "override", key: "env-key"}))
        self.assertEqual((cfg.token, cfg.provider_keys[key]), ("override", "env-key"))
        paths.write_keys({}, self.env)
        self.assertEqual(paths.read_keys(self.env), {})

    @unittest.skipIf(os.name == "nt", "POSIX modes and links")
    def test_insecure_file_and_link(self):
        paths.write_keys({}, self.env)
        self.file.chmod(0o644)
        self.assertTrue(any(l == "FAIL" and "chmod 600" in m for l, m in self.check()))
        self.file.rename(self.root / "other")
        self.file.symlink_to(self.root / "other")
        with self.assertRaises(ValueError):
            config.load(self.env)

    def test_repo_and_invalid_json(self):
        (self.root / ".git").mkdir()
        paths.write_keys({}, self.env)
        self.file.write_text("invalid-private-value")
        results = self.check()
        self.assertNotIn("invalid-private-value", str(results))
        for reason in ("repository", "Invalid keys"):
            self.assertTrue(any(l == "FAIL" and reason in m for l, m in results))
