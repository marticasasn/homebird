import base64
import hashlib
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

import doctor
from homebird.core import chatgpt_auth as auth
from homebird.providers import ChatGPT
from homebird.providers.base import ProviderError


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.calls.append((self.path, body))
        self.send_response(self.server.code)
        if self.server.code == 302:
            self.send_header("Location", "/unexpected")
        self.end_headers()
        if self.server.code != 200:
            if self.server.code == 400:
                self.wfile.write(b'{"error":"invalid_grant"}')
            return
        if self.path.endswith("/token"):
            self.wfile.write(json.dumps(dict(access_token="next", refresh_token="replacement",
                                            expires_in=600, token_type="Bearer",
                                            id_token="fake", scope=auth.DIRECT)).encode())
        elif self.path.endswith("/models"):
            self.wfile.write(b'{"models":[{"slug":"demo","visibility":"list"}]}')
        elif self.path.endswith("/responses"):
            self.wfile.write(b'data: {"type":"response.output_text.delta","delta":"hola"}\n\n')
            if not self.server.broken:
                self.wfile.write(b'data: {"type":"response.completed","response":'
                                 b'{"usage":{"input_tokens":2,"output_tokens":3}}}\n\n')

    do_GET = do_POST


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.dict(os.environ, HOMEBIRD_HOME=tmp.name))
        s = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Fake))
        self.server = s
        s.calls, s.code, s.broken = [], 200, False
        threading.Thread(target=s.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(s.shutdown)
        url = f"http://127.0.0.1:{s.server_port}"
        self.enterContext(patch.multiple(auth, ISSUER=url, RESOURCE=url + "/v1"))
        self.save(9999999999)

    def test_renewable_session(self):
        self.save(0)
        self.assertEqual(auth.session_code(), "authorized")
        auth.paths.write_private(auth._path(), {})
        self.assertEqual(auth.session_code(), "login_needed")

    def save(self, expires):
        data = dict(scope=auth.DIRECT, access_token="first", refresh_token="old",
                    client_id="demo", sub="test", expires=expires)
        auth.paths.write_private(auth._path(), {"active": "1", "1": json.dumps(data)})

    def test_state(self):
        def browser(url):
            params = parse_qs(urlsplit(url).query)
            self.assertEqual(params["code_challenge_method"], ["S256"])
            target = params["redirect_uri"][0] + "?state=wrong&code=test"
            threading.Thread(target=lambda: urlopen(target, timeout=2).close()).start()
            return True

        with patch.object(auth.webbrowser, "open", browser), self.assertRaisesRegex(ProviderError, "Estado"):
            auth.login(timeout=2)
        self.assertEqual(self.server.calls, [])

    def test_register(self):
        params = {}

        def browser(url):
            params.update(parse_qs(urlsplit(url).query))
            target = params["redirect_uri"][0] + "?client_id=issued&code=test&state=" + params["state"][0]
            threading.Thread(target=lambda: urlopen(target, timeout=2).close()).start()
            return True

        with patch.object(auth.webbrowser, "open", browser), patch.object(
                auth, "_verify", return_value="test") as verify:
            auth.login("new", timeout=2)
        verify.assert_called_once_with("fake", "issued", params["nonce"][0])
        self.assertEqual(params["client_id"], [auth.DYNAMIC])
        form = parse_qs(self.server.calls[0][1].decode())
        self.assertEqual(form["client_id"], ["issued"])
        digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
        self.assertEqual(params["code_challenge"], [base64.urlsafe_b64encode(digest).decode().rstrip("=")])
        self.assertIn("* Cuenta 2", auth.status())
        self.assertEqual(auth.access_token(), "next")

    def test_revoke_unconfirmed(self):
        self.server.code = 503
        with patch.object(auth.time, "sleep"), self.assertRaisesRegex(ProviderError, "sin confirmar"):
            auth.logout()
        self.assertEqual(len(self.server.calls), 2)
        self.assertIn("sin sesión", auth.status())

    def test_timeout(self):
        with patch.object(auth.webbrowser, "open", return_value=True), self.assertRaises(ProviderError):
            auth.login(timeout=.01)

    def test_refresh(self):
        self.save(0)
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(list(pool.map(lambda _: auth.access_token(), range(8))), ["next"] * 8)
        self.assertEqual(len(self.server.calls), 1)
        self.assertIn("replacement", auth._path().read_text())
        auth.logout()
        self.assertIn(b"token=replacement", self.server.calls[-1][1])
        self.assertNotIn("replacement", auth._path().read_text())
        self.assertIn("sin sesión", auth.status())

    def test_invalid_grant(self):
        self.save(0)
        self.server.code = 400
        with self.assertRaisesRegex(ProviderError, "login"):
            auth.access_token()
        self.assertNotIn("access_token", auth._path().read_text())
        self.assertIn("demo", auth._path().read_text())

    def test_nonce(self):
        def encode(data):
            return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

        head = encode(dict(alg="RS256", kid="test"))
        body = encode(dict(iss=auth.ISSUER, sub="test", aud="demo", exp=9999999999, nonce="ok"))
        token = f"{head}.{body}.AA"
        keys = {"keys": [dict(kid="test", kty="RSA")]}
        with patch.object(auth, "_request", return_value=keys), patch.object(auth, "_signature"):
            self.assertEqual(auth._verify(token, "demo", "ok"), "test")
            with self.assertRaises(ValueError):
                auth._verify(token, "demo", "wrong")

    def test_errors(self):
        for code in (401, 403, 429, 302):
            self.server.code = code
            with self.assertRaisesRegex(ProviderError, str(code)):
                ChatGPT().run("hola", "demo")
        self.assertEqual(len(self.server.calls), 4)

    def test_response(self):
        result = ChatGPT().run("test")
        self.assertEqual((result, result.tokens), ("hola", 5))
        body = json.loads(self.server.calls[-1][1])
        self.assertEqual((body["stream"], body["store"], body["model"]), (True, False, "demo"))
        self.server.broken = True
        stream = ChatGPT().stream([dict(role="user", content="test")], "demo", [b"jpeg"])
        self.assertEqual(next(stream), "hola")
        with self.assertRaises(ProviderError):
            next(stream)

    @unittest.skipIf(os.name == "nt", "POSIX")
    def test_permissions(self):
        self.assertEqual(auth._path().stat().st_mode & 0o777, 0o600)
        auth._path().chmod(0o644)
        with self.assertRaises(ValueError):
            auth.access_token()
        self.assertTrue(any(level == "FAIL" and "chatgpt.json" in msg
                            for level, msg in doctor.check()))
