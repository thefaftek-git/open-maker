"""Try the door on this computer before anything is online: a stand-in for Cloudflare Access, which signs whoever is named here.

    python3 try_it.py HOME PROGRAM EMAIL [--port 8790]

It makes a key of its own, writes HOME/friends.json for this address only, starts the door, and says which address to open. Nobody outside this
computer can reach it. Don't use a HOME that is online: this one lets in whoever is named, without asking.
"""

from __future__ import annotations

import argparse
import http.client
import json
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

HERE = Path(__file__).resolve().parent
HOP = {"connection", "transfer-encoding", "keep-alive", "server", "date"}


class Access(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int, to: int, email: str) -> None:
        super().__init__(("127.0.0.1", port), Signs)
        self.to, self.email, self.aud = to, email, secrets.token_hex(32)
        self.key = rsa.generate_private_key(65537, 2048)
        self.team = f"http://127.0.0.1:{self.server_port}"

    def token(self, **other: Any) -> str:
        now = int(time.time())
        said = {"aud": [self.aud], "email": self.email, "exp": now + 3600, "iat": now, "nbf": now, "iss": self.team, "type": "app", "sub": "someone"}
        return jwt.encode({**said, **other}, self.key, algorithm="RS256", headers={"kid": "one"})

    def certs(self) -> bytes:
        return json.dumps({"keys": [{**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key())), "kid": "one", "alg": "RS256", "use": "sig"}]}).encode()


class Signs(BaseHTTPRequestHandler):
    server: Access
    protocol_version = "HTTP/1.1"

    def log_message(self, *_: Any) -> None: ...

    def _say(self, content: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/cdn-cgi/access/certs":
            return self._say(self.server.certs(), "application/json")
        if self.path == "/cdn-cgi/access/logout":
            return self._say(b"<p>Here Cloudflare would log you out.</p>", "text/html")
        self._passes(b"")

    def do_POST(self) -> None:  # noqa: N802
        self._passes(self.rfile.read(int(self.headers.get("Content-Length") or 0)))

    def _passes(self, body: bytes) -> None:
        line = http.client.HTTPConnection("127.0.0.1", self.server.to, timeout=900)
        self.close_connection = True
        try:
            headers = {name: value for name, value in self.headers.items() if name.lower() not in {*HOP, "cf-access-jwt-assertion", "content-length"}}
            line.request(self.command, self.path, body or None if self.command == "GET" else body, {**headers, "Cf-Access-Jwt-Assertion": self.server.token()})
            answer = line.getresponse()
            self.send_response(answer.status)
            for name, value in answer.headers.items():
                if name.lower() not in HOP:
                    self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            while piece := answer.read1(65536):
                self.wfile.write(piece)
                self.wfile.flush()
        except (OSError, http.client.HTTPException):
            pass
        finally:
            line.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("home", type=Path)
    parser.add_argument("program", type=Path)
    parser.add_argument("email")
    parser.add_argument("--port", type=int, default=8790)
    given = parser.parse_args()
    file = given.home / "friends.json"
    said = json.loads(file.read_text("utf-8")) if file.exists() else {}
    if said.get("origin", "http://127.0.0.1").startswith("https://"):
        raise SystemExit("This HOME is one for friends. Take another folder to try it.")
    access = Access(given.port, given.port + 1, given.email)
    file.write_text(json.dumps({"units": "open-maker-try", **said, "origin": access.team, "team": access.team, "aud": access.aud, "port": given.port + 1}, indent=1), "utf-8")
    threading.Thread(target=access.serve_forever, daemon=True).start()
    print(f"Open {access.team}/ as {given.email}", flush=True)
    door = subprocess.Popen([sys.executable, "-I", str(HERE / "door.py"), str(given.home), str(given.program)])
    try:
        return door.wait()
    except KeyboardInterrupt:
        door.terminate()
        return door.wait()


if __name__ == "__main__":
    raise SystemExit(main())
