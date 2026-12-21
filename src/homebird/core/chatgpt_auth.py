"""Cliente público local de Homebird para Sign in with ChatGPT."""
import argparse
import base64
import hashlib
import json
import os
import secrets
import threading
import time
import uuid
import webbrowser
from contextlib import contextmanager
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, build_opener

from . import paths
from ..providers.base import ProviderError
from ..providers.openai import _NoRedirect

ISSUER = "https://auth.openai.com"
RESOURCE = "https://api.openai.com/v1"
DIRECT = "chatgpt.tokens.use.direct"
DYNAMIC = "dynamic_agent_client"
LOGIN = "Sesión de ChatGPT ausente o caducada. Ejecuta python -m homebird chatgpt login"
LOCK = threading.Lock()
INVALID = (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError,
           IndexError, OverflowError, RecursionError)


def _path():
    return paths.keys_path(os.environ).with_name("chatgpt.json")


@contextmanager
def _locked():
    path = _path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with LOCK, path.with_suffix(".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield paths.read_private(path)


class _Expired(ProviderError):
    pass


def _request(path, **form):
    body = urlencode(form).encode() if form else None
    try:
        with build_opener(_NoRedirect).open(Request(ISSUER + path, body), timeout=20) as r:
            if r.status != 200:
                raise ProviderError("Respuesta OAuth inesperada")
            return json.load(r) if not path.endswith("/revoke") else None
    except HTTPError as exc:
        with exc:
            if exc.code in (400, 401) and form.get("grant_type") == "refresh_token":
                error = json.load(exc).get("error")
                code = error.get("code") if isinstance(error, dict) else error
                if code in ("invalid_grant", "invalid_refresh_token", "token_expired",
                            "refresh_token_expired", "refresh_token_invalidated", "refresh_token_reused"):
                    raise _Expired(LOGIN, "login_needed") from None
        if exc.code >= 500 and path.endswith("/revoke"):
            raise OSError from None
        raise ProviderError(f"ChatGPT OAuth HTTP {exc.code}") from None


def _decode(value):
    return base64.b64decode(value + "=" * (-len(value) % 4), b"-_", validate=True)


def _verify(token, client, nonce):
    head, body, signature = token.split(".")
    header = json.loads(_decode(head))
    if header["alg"] != "RS256" or "crit" in header:
        raise ValueError
    keys = _request("/.well-known/jwks.json")["keys"]
    key = next((k for k in keys if k["kid"] == header["kid"] and k["kty"] == "RSA"
                and k.get("use", "sig") == "sig" and k.get("alg", "RS256") == "RS256"), None)
    if not key:
        raise ValueError
    _signature(key, f"{head}.{body}".encode(), _decode(signature))
    claims = json.loads(_decode(body))
    aud = claims["aud"]
    if (claims["iss"] != ISSUER or not (aud == client or aud == [client])
            or claims.get("azp", client) != client or not claims["exp"] > time.time()
            or claims["nonce"] != nonce or not claims["sub"]):
        raise ValueError
    return claims["sub"]


def _signature(key, message, signature):
    # RSASSA-PKCS1-v1_5, RFC 8017 §8.2 y §9.2, DigestInfo SHA-256.
    n = int.from_bytes(_decode(key["n"]), "big")
    e = int.from_bytes(_decode(key["e"]), "big")
    size = (n.bit_length() + 7) // 8
    s = int.from_bytes(signature, "big")
    if size < 256 or len(signature) != size or s >= n or e < 3:
        raise ValueError
    digest = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(message).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    if not secrets.compare_digest(pow(s, e, n).to_bytes(size, "big"), expected):
        raise ValueError


class Callback(BaseHTTPRequestHandler):
    timeout = 4

    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query, keep_blank_values=True)
        if url.path == "/auth/callback" and self.headers.get("Host") == self.server.host:
            self.server.query = query
        self.send_response(200)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b"Consulta el resultado en Homebird.")


def _callback(params, timeout):
    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        params["redirect_uri"] = f"http://{server.host}/auth/callback"
        server.query = None
        server.handle_error = lambda *_: None
        if not webbrowser.open(ISSUER + "/api/accounts/authorize?" + urlencode(params)):
            raise ProviderError("Abre Homebird en un equipo con navegador local")
        deadline = time.monotonic() + timeout
        while server.query is None:
            server.timeout = deadline - time.monotonic()
            if server.timeout <= 0:
                raise ProviderError("Tiempo de inicio de sesión agotado")
            server.handle_request()
        q = server.query
    if q.get("state") != [params["state"]] or q.get("iss", [ISSUER]) != [ISSUER]:
        raise ProviderError("Estado OAuth incorrecto")
    if "error" in q or len(q.get("code", [])) != 1 or not q["code"][0]:
        raise ProviderError("Autorización cancelada o denegada")
    client, = q.get("client_id", [params["client_id"]])
    if not client or client == DYNAMIC or params["client_id"] not in (client, DYNAMIC):
        raise ProviderError("Registro de ChatGPT incorrecto")
    return client, q["code"][0]


def _exchange(client_id, **grant):
    data = _request("/api/accounts/oauth/token", client_id=client_id, resource=RESOURCE, **grant)
    if not data["access_token"] or data["token_type"].lower() != "bearer":
        raise ValueError
    data["expires"] = time.time() + int(data["expires_in"])
    return data


def login(account=None, timeout=180):
    with _locked() as db:
        label = account or db.get("active", "1")
        if label == "new":
            label = str(1 + sum(k.isdecimal() for k in db))
        if not label.isdecimal() or (label not in db and account not in (None, "new")):
            raise ProviderError("Cuenta desconocida. Usa --account new para añadir una")
        old = json.loads(db.get(label, "{}"))
        host = db.setdefault("host", uuid.uuid4().urn)
        paths.write_private(_path(), db)
        record = _authorize(old, host, timeout)
        if any(json.loads(v)["client_id"] == record["client_id"]
               for k, v in db.items() if k.isdecimal() and k != label):
            raise ProviderError("Selecciona el registro existente")
        db[label] = json.dumps(record)
        db["active"] = label
        paths.write_private(_path(), db)


def _authorize(old, host, timeout):
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    params = dict(client_id=old.get("client_id", DYNAMIC), ext_agent_host_id=host,
                  resource=RESOURCE, response_type="code", state=secrets.token_urlsafe(),
                  nonce=secrets.token_urlsafe(), code_challenge_method="S256",
                  code_challenge=base64.urlsafe_b64encode(digest).decode().rstrip("="),
                  scope="openid profile email offline_access resource.invoke " + DIRECT)
    if not old:
        params["agent_name_hint"] = "Homebird"
    elif old.get("id_token"):
        params["id_token_hint"] = old["id_token"]
        if DIRECT not in old["scope"].split():
            params["prompt"] = "consent"
    client, code = _callback(params, timeout)
    data = _exchange(client, grant_type="authorization_code", code=code,
                     code_verifier=verifier, redirect_uri=params["redirect_uri"])
    sub = _verify(data["id_token"], client, params["nonce"])
    if old.get("sub", sub) != sub:
        raise ProviderError("La cuenta de ChatGPT ha cambiado")
    return dict(data, client_id=client, sub=sub, scope=data["scope"])


def access_token():
    with _locked() as db:
        label = db.get("active")
        data = json.loads(db.get(label, "{}"))
        if not data.get("access_token"):
            raise ProviderError(LOGIN, "login_needed")
        if DIRECT not in data["scope"].split():
            raise ProviderError("Uso del plan desactivado. Repite chatgpt login o elige otro proveedor", "plan_not_eligible")
        if data["expires"] <= time.time() + 30:
            if not data.get("refresh_token"):
                raise ProviderError(LOGIN, "login_needed")
            try:
                new = _exchange(data["client_id"], grant_type="refresh_token",
                                refresh_token=data["refresh_token"])
            except _Expired:
                _clear(db, label, data)
                raise
            if not new["refresh_token"]:
                raise ProviderError(LOGIN, "login_needed")
            data.update({k: new[k] for k in ("access_token", "refresh_token", "expires", "scope")
                         if k in new})
            db[label] = json.dumps(data)
            paths.write_private(_path(), db)
            if DIRECT not in data["scope"].split():
                raise ProviderError("Uso del plan desactivado", "plan_not_eligible")
        return data["access_token"]


def _clear(db, label, data):
    db[label] = json.dumps({k: data[k] for k in ("client_id", "sub")})
    paths.write_private(_path(), db)


def _revoke(data):
    for attempt in range(2):
        try:
            return _request("/api/accounts/oauth/revoke", token=data["refresh_token"],
                            token_type_hint="refresh_token", client_id=data["client_id"])
        except (OSError, HTTPException):
            if attempt:
                raise
            time.sleep(1)


def logout():
    with _locked() as db:
        if "active" not in db:
            return
        label = db["active"]
        data = json.loads(db[label])
        try:
            if data.get("refresh_token"):
                _revoke(data)
        except (ProviderError, *INVALID):
            raise ProviderError("Revocación sin confirmar. Desconecta Homebird en ChatGPT") from None
        finally:
            _clear(db, label, data)


def session_code():
    db = paths.read_private(_path())
    data = json.loads(db.get(db.get("active"), "{}"))
    if not data.get("access_token"):
        return "login_needed"
    if DIRECT not in data.get("scope", "").split():
        return "plan_not_eligible"
    # El token de acceso caduca a menudo; token() lo renueva solo si queda refresh_token.
    if not data.get("refresh_token") and data.get("expires", 0) <= time.time():
        return "login_needed"
    return "authorized"


def status():
    db = paths.read_private(_path())
    if not db:
        return "Sin sesión de ChatGPT"
    lines = []
    for label in sorted(k for k in db if k.isdecimal()):
        data = json.loads(db[label])
        state = "sin sesión"
        if data.get("access_token"):
            state = "plan autorizado" if DIRECT in data["scope"].split() else "plan desactivado"
            if data["expires"] <= time.time():
                state += ", acceso caducado"
        lines.append(f"{'*' if label == db.get('active') else '-'} Cuenta {label} · {state}")
    return "\n".join(lines) or "Sin sesión de ChatGPT"


def cli(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["login", "logout", "status"])
    parser.add_argument("--account", help="Número de cuenta o new")
    args = parser.parse_args(argv)
    try:
        if args.action == "login":
            print("Sign in with ChatGPT · Homebird enviará tus consultas a OpenAI y usará tu plan. "
                  "Consulta los límites en https://chatgpt.com/settings/usage")
            login(args.account)
        elif args.action == "logout":
            logout()
        print(status())
    except ProviderError as exc:
        parser.exit(1, str(exc) + "\n")
    except INVALID:
        parser.exit(1, "Error de conexión, identidad o archivo privado de ChatGPT\n")
