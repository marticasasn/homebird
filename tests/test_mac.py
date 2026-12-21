import plistlib
import re
import tempfile
import threading
import tomllib
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path, PurePosixPath
from unittest import mock

from homebird.core import config, mac, skills

REPO = Path(__file__).resolve().parent.parent
ODD = PurePosixPath('/Users/a "b" \\c')


class MacTest(unittest.TestCase):
    def test_config_loads_and_a_second_setup_keeps_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            root = home / "root"
            root.mkdir()
            mac.write_config(root, home)
            cfg = config.load(env={"HOMEBIRD_HOME": str(root)})
            self.assertTrue(cfg.web["enabled"])
            self.assertEqual(cfg.routes[0]["provider"], "chatgpt")
            self.assertEqual(set(skills.load(cfg.skills)), {"reminders", "studio", "invoices"})
            for options in cfg.skill_options.values():
                for folder in options.values():
                    self.assertTrue(Path(folder).is_dir())
            path = root / "config.toml"
            path.write_text("# mine")
            mac.write_config(root, home)
            self.assertEqual(path.read_text(), "# mine")

    def test_odd_home_names_survive(self):
        data = tomllib.loads(mac.toml(ODD))
        self.assertEqual(data["skill"]["studio"]["media_dir"], str(ODD / "Homebird/Media"))
        self.assertIn('/Users/a \\"b\\" \\\\c/app', mac.applet(ODD, "x"))

    def test_service_restarts_stays_private_and_finds_ffmpeg(self):
        data = plistlib.loads(plistlib.dumps(mac.service(PurePosixPath("/r"))))
        self.assertTrue(data["RunAtLoad"] and data["KeepAlive"])
        self.assertEqual(data["Umask"], 0o077)
        self.assertEqual(data["EnvironmentVariables"]["PATH"].split(":")[0], "/r/runtime/bin")
        self.assertEqual(data["EnvironmentVariables"]["HOMEBIRD_HOME"], "/r")

    def test_alive_only_accepts_homebird(self):
        class Other(BaseHTTPRequestHandler):
            body = b"something else"

            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(self.body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Other)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            self.assertFalse(mac.alive(server.server_port))
            Other.body = b'{"name": "Homebird"}'
            self.assertTrue(mac.alive(server.server_port))
        finally:
            server.shutdown()
            server.server_close()
        self.assertFalse(mac.alive(server.server_port))

    def test_refuses_other_systems(self):
        with mock.patch("sys.platform", "linux"), self.assertRaises(SystemExit):
            mac.cli("mac-setup")

    def test_installer_pins_every_download(self):
        text = (REPO / "mac/install.sh").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"_SUM=[0-9a-f]{64}\n", text)), 6)
        downloads = [line for line in text.splitlines() if line.strip().startswith("fetch ")]
        self.assertEqual(len(downloads), 3)
        for line in downloads:
            self.assertRegex(line, r'"\$(PY|FFMPEG|FFPROBE)_SUM"')


if __name__ == "__main__":
    unittest.main()
