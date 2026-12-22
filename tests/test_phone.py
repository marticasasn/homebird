import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

from homebird.channels.video_http import Upload
from homebird.core import phone

HOST = "mac.example.ts.net"
ORIGIN = "https://" + HOST
TARGET = "http://127.0.0.1:8123"
RAW = "# keep\n[web] # settings\nenabled = true\nport = 8123\n[video]\nfont = 'Sans'\n"


class Phone(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.toml"
        self.path.write_text(RAW)
        self.enterContext(patch.dict(os.environ, HOMEBIRD_CONFIG=str(self.path)))
        self.which = self.enterContext(patch.object(phone.shutil, "which", return_value="tailscale"))
        self.proc = self.enterContext(patch.object(phone.subprocess, "run", side_effect=self.fake))
        self.probe = self.enterContext(patch.object(phone, "probe", side_effect=lambda port, origin=None: not origin))
        self.node = {"BackendState": "Running", "Self": {"DNSName": HOST + "."}}
        self.serve = {}
        self.changes = []
        self.fail = False

    def fake(self, cmd, **kwargs):
        args = cmd[1:]
        if args == ["status", "--json"]:
            data = self.node
        elif args == ["serve", "status", "--json"]:
            data = self.serve
        else:
            self.changes.append(args)
            if args == ["serve", "--bg", "--https=443", TARGET]:
                self.serve = {"TCP": {"443": {"HTTPS": True}},
                              "Web": {HOST + ":443": {"Handlers": {"/": {"Proxy": TARGET}}}}}
            else:
                self.assertEqual(args, ["serve", "--bg", "--https=443", "off"])
                self.serve = {}
            if self.fail:
                self.fail = False
                return CompletedProcess(cmd, 1, b"", b"private details")
            data = None
        return CompletedProcess(cmd, 0, json.dumps(data).encode(), b"")

    def invoke(self, action):
        with redirect_stdout(io.StringIO()) as out:
            phone.cli([action])
        return out.getvalue()

    def test_round_trip(self):
        self.assertIn("off", self.invoke("status"))
        output = self.invoke("on")
        for word in (ORIGIN, "Safari", "current code", "Home Screen", "Restart"):
            self.assertIn(word, output)
        self.assertEqual(phone.status({}), dict(state="on", origin=ORIGIN, restart=True))
        self.assertFalse(phone.status({"origin": ORIGIN})["restart"])
        self.probe.side_effect = None
        self.probe.return_value = True
        self.assertNotIn("Restart", self.invoke("status"))
        self.invoke("on")
        self.assertEqual(len(self.changes), 1)
        self.assertIn("Restart", self.invoke("off"))
        self.assertEqual(phone.status({"origin": ORIGIN}), dict(state="off", restart=True))
        self.invoke("off")
        self.assertEqual(len(self.changes), 2)
        self.assertEqual(self.path.read_text(), RAW)

    def test_mac_binary_and_missing(self):
        self.which.side_effect = [None, phone.MAC, None, phone.MAC]
        self.invoke("status")
        self.assertEqual(self.proc.call_args.args[0][0], phone.MAC)
        self.which.side_effect = None
        self.which.return_value = None
        with self.assertRaisesRegex(SystemExit, "Install Tailscale"):
            self.invoke("on")

    def test_preconditions(self):
        self.node["BackendState"] = "NeedsLogin"
        with self.assertRaisesRegex(SystemExit, "sign in"):
            self.invoke("on")
        self.node["BackendState"] = "Running"
        self.node["Self"] = {}
        with self.assertRaisesRegex(SystemExit, "MagicDNS"):
            self.invoke("on")
        self.node["Self"]["DNSName"] = HOST
        self.probe.side_effect = None
        self.probe.return_value = False
        with self.assertRaisesRegex(SystemExit, "Open Homebird"):
            self.invoke("on")
        self.assertFalse(self.changes)

    def test_disconnected_or_https_disabled(self):
        self.node["Self"]["Online"] = False
        with self.assertRaisesRegex(SystemExit, "connect"):
            self.invoke("on")
        self.node["Self"]["Online"] = True
        self.node["CertDomains"] = []
        with self.assertRaisesRegex(SystemExit, "HTTPS"):
            self.invoke("on")
        self.assertFalse(self.changes)
        self.node["CertDomains"] = [HOST]
        self.invoke("on")
        self.node["CertDomains"] = None
        self.invoke("off")
        self.assertFalse(self.serve)

    def test_bad_json_stops_before_changes(self):
        self.proc.side_effect = None
        self.proc.return_value = CompletedProcess([], 0, b"invalid json", b"")
        with self.assertRaisesRegex(SystemExit, "Update"):
            self.invoke("on")
        self.assertEqual(self.path.read_text(), RAW)

    def test_foreign(self):
        self.serve = {"TCP": {"80": {"HTTP": True}}}
        for action in ("on", "off"):
            with self.assertRaisesRegex(SystemExit, "Serve"):
                self.invoke(action)
        self.serve = {}
        self.path.write_text(RAW.replace("enabled", 'origin = "https://other.example"\nenabled'))
        with self.assertRaisesRegex(SystemExit, "origin"):
            self.invoke("on")
        self.invoke("off")
        self.assertIn("other.example", self.path.read_text())
        self.assertFalse(self.changes)

    def test_changed_or_unmarked(self):
        self.invoke("on")
        self.serve["AllowFunnel"] = {HOST + ":443": True}
        self.assertEqual(phone.status({})["state"], "check")
        with self.assertRaisesRegex(SystemExit, "Serve"):
            self.invoke("off")
        del self.serve["AllowFunnel"]
        self.path.write_text(RAW)
        with self.assertRaisesRegex(SystemExit, "Serve"):
            self.invoke("off")
        self.assertEqual(len(self.changes), 1)

    def test_failed_serve_after_change(self):
        self.fail = True
        with self.assertRaisesRegex(SystemExit, "HTTPS"):
            self.invoke("on")
        self.assertFalse(self.serve)
        self.assertEqual(self.path.read_text(), RAW)
        self.invoke("on")
        self.fail = True
        with self.assertRaises(SystemExit):
            self.invoke("off")
        self.assertTrue(self.serve)
        self.assertIn(ORIGIN, self.path.read_text())

    def test_save_rollback(self):
        for action in ("on", "off"):
            before = self.path.read_text(), self.serve
            with patch.object(phone, "save", side_effect=OSError), self.assertRaises(SystemExit):
                self.invoke(action)
            self.assertEqual(before, (self.path.read_text(), self.serve))
            self.invoke(action)


class Mobile(unittest.TestCase):
    def test_large_upload_reads_in_small_blocks(self):
        sizes = []

        class Stream:
            def read(self, size):
                sizes.append(size)
                return bytes(size)

        with tempfile.TemporaryDirectory() as folder:
            upload = Upload(Path(folder) / "original", 0, 8 << 20, 4 << 30, False, threading.Lock())
            with patch("shutil.disk_usage") as disk:
                disk.return_value.free = 5 << 30
                self.assertEqual(upload.receive(Stream()), dict(offset=8 << 20, ready=False))
            self.assertEqual(max(sizes), 65536)

    def test_mobile_styles_and_upload(self):
        web = Path(phone.__file__).parents[1] / "web"
        css = (web / "app.css").read_text()
        self.assertIn("calc(100dvh - var(--safe-t))", css)
        self.assertIn("max(16px, 1rem)", css)
        self.assertIn("min-height: var(--area-tactil)", css.split(".seg button {")[1].split("}")[0])
        js = (web / "js/screens/video.js").read_text()
        self.assertIn("file.slice(offset, Math.min(file.size, offset + chunk))", js)
        self.assertNotIn("file.arrayBuffer(", js)
