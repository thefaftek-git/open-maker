"""The door: friends come in here through Cloudflare, and each of them gets to their own Open Maker.

    browser -> Cloudflare Access (who is it?) -> cloudflared -> this door, on 127.0.0.1 -> the socket file in that person's box

Cloudflare Access asks who somebody is and signs its answer. This door believes nothing but that signature: whoever comes without one, with an old
one or with one for another application is refused, also when they reach this port in another way. Then the person has to be on the list here too.

Start it with  python3 -I door.py HOME PROGRAM  (friends.sh does). HOME holds the settings and the rooms, PROGRAM an installed Open Maker.
"""

from __future__ import annotations

import hashlib
import html
import http.client
import json
import os
import queue
import re
import secrets
import shutil
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import IO, Any
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

sys.path.insert(0, str(Path(__file__).resolve().parent))

import jwt  # noqa: E402 - PyJWT with cryptography, both from the system
from people import People, Person, Wrong, settings  # noqa: E402
from rooms import NotYet, Room, Rooms  # noqa: E402

KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".webp": "image/webp", ".png": "image/png", ".txt": "text/plain; charset=utf-8"}
SAFE = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "X-Robots-Tag": "noindex, nofollow",
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}
MOST_JSON, MOST_FILE = 8_000_000, 1_000_000_000
PIECE = 50_000_000  # Cloudflare takes 100 MB at once, so the page sends a larger file in pieces
PIECE_ID = re.compile(r"[0-9a-f]{32}\Z")
STILL_THERE = 20.0  # seconds without a word before one is said. Cloudflare hangs up after 125
GOES_TO_ROOM = ("content-type", "x-file-name", "accept", "range", "if-none-match", "if-modified-since")
STAYS_HERE = {"connection", "keep-alive", "transfer-encoding", "content-length", "server", "date", "set-cookie", "x-door-version", *(name.lower() for name in SAFE)}
OUT = "/cdn-cgi/access/logout"  # Cloudflare answers there, before anything comes here
SPACE_FOR = {"/api/say", "/api/files", "/-/pieces", "/api/designs/duplicate"}


class Refused(Exception):
    def __init__(self, status: int, code: str, says: str) -> None:
        super().__init__(says)
        self.status, self.code = status, code


class Signatures:
    """Whether Cloudflare Access signed this, for this application and for now. https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/authorization-cookie/validating-json/"""

    def __init__(self, team: str, aud: str) -> None:
        self.team, self.aud = team, aud
        self._keys: dict[str, Any] = {}
        self._asked = -1e9
        self._lock = threading.Lock()

    def _key(self, id_: str) -> Any:
        with self._lock:
            since = time.monotonic() - self._asked
            if since > 3600 or (id_ not in self._keys and since > 30):  # they change every six weeks. An unknown name asks at most twice a minute
                self._asked = time.monotonic()
                try:
                    with build_opener(ProxyHandler({})).open(f"{self.team}/cdn-cgi/access/certs", timeout=10) as answer:
                        said = json.loads(answer.read(1_000_000))
                    self._keys = {one["kid"]: jwt.PyJWK(one, algorithm="RS256").key for one in said["keys"] if one.get("kty") == "RSA"}
                except (OSError, ValueError, KeyError, TypeError, jwt.PyJWTError) as exc:
                    print(f"[door] the keys of Cloudflare Access did not come: {type(exc).__name__}", file=sys.stderr, flush=True)
            return self._keys.get(id_)

    def email(self, token: str) -> str | None:
        try:
            key = self._key(str(jwt.get_unverified_header(token).get("kid")))
            if key is None:
                return None
            said = jwt.decode(token, key, algorithms=["RS256"], audience=self.aud, issuer=self.team, leeway=30, options={"require": ["exp", "iat", "iss", "aud"]})
        except (jwt.PyJWTError, ValueError):
            return None
        email = said.get("email")
        return email if isinstance(email, str) and "@" in email else None


class Page:
    """What the browser loads. It is the same for everybody, so it comes from here, also while somebody's Open Maker is still asleep."""

    def __init__(self, folder: Path) -> None:
        self.files = {file.relative_to(folder).as_posix(): file for file in folder.rglob("*") if file.is_file()}
        self.index = self.files.pop("index.html").read_text("utf-8").replace("Your designs are safe in their folder.", "Your designs are safe.")
        self.name = html.unescape(re.search(r"<title>(.*?)</title>", self.index)[1])  # it was built with it (build.sh)
        self.version = hashlib.sha256(self.index.encode()).hexdigest()[:12]

    def html(self, person: Person) -> bytes:
        who = json.dumps({"address": person.email, "called": person.name, "plan": "Guest"})
        told = {"hosted": "", "version": self.version, "account": "/-/you", "who": who, "pieces": str(PIECE), "out": OUT}
        marks = " ".join(f'data-{name}="{html.escape(value, quote=True)}"' for name, value in told.items())
        return self.index.replace("<html ", f"<html {marks} ", 1).encode()


class Pieces:
    """Large files on their way. They lie here until they are whole, and only then go into the person's box."""

    def __init__(self, folder: Path) -> None:
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(mode=0o700)
        self.folder, self._lock, self._all = folder, threading.Lock(), dict[tuple[str, str], tuple[Path, float]]()

    def take(self, who: str, id_: str, at: int, body: IO[bytes], length: int) -> Path:
        with self._lock:
            for one, (file, since) in list(self._all.items()):
                if time.monotonic() - since > 3600 or (one[0] == who and one[1] != id_ and at == 0 and sum(other[0] == who for other in self._all) > 3):
                    file.unlink(missing_ok=True)
                    del self._all[one]
            file, _ = self._all.get((who, id_), (self.folder / secrets.token_hex(12), 0.0))
            self._all[who, id_] = (file, time.monotonic())
        there = file.stat().st_size if file.exists() else 0
        if at != there:
            raise Refused(409, "broken_off", "This file did not arrive whole. Add it again.")
        with file.open("ab") as kept:
            left = length
            while left and (piece := body.read(min(left, 1 << 20))):
                kept.write(piece)
                left -= len(piece)
        if left:
            self.forget(who, id_)
            raise Refused(400, "broken_off", "This file did not arrive whole. Add it again.")
        return file

    def forget(self, who: str, id_: str) -> None:
        with self._lock:
            if found := self._all.pop((who, id_), None):
                found[0].unlink(missing_ok=True)


class Comes:
    """A body as it comes from the browser, and no further than its end."""

    def __init__(self, line: IO[bytes], length: int) -> None:
        self._line, self.left = line, length

    def read(self, most: int = 65536) -> bytes:
        piece = self._line.read(min(most, self.left)) if self.left else b""
        if self.left and not piece:
            raise ConnectionError("the browser went away")
        self.left -= len(piece)
        return piece


class Door(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, home: Path, said: dict[str, Any], program: Path, upstream: str = "https://api.anthropic.com") -> None:
        self.said, self.home = said, home
        self.host = urlsplit(said["origin"]).netloc
        self.people = People(home)
        self.signatures = Signatures(said["team"], said["aud"])
        self.page = Page(Path(__file__).resolve().parent / "page")
        said["name"] = self.page.name
        self.pieces = Pieces(home / "coming")
        super().__init__(("127.0.0.1", said["port"]), Guest)  # before the rooms: whoever finds the port taken stops nobody's room
        self.rooms = Rooms(home, said, self.people, program, upstream)
        threading.Thread(target=self.rooms.watch, name="watch", daemon=True).start()

    def server_close(self) -> None:
        super().server_close()
        if hasattr(self, "rooms"):
            self.rooms.close()

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exception()
        if not isinstance(exc, OSError):
            print(f"[door] {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)


class Guest(BaseHTTPRequestHandler):
    server: Door
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "door", ""
    timeout = 120

    def log_message(self, *_: Any) -> None: ...

    # Saying something

    def _send(self, status: int, kind: str, content: bytes, **more: str) -> None:
        self.send_response(status)
        for name, value in {**SAFE, "Content-Type": kind, "Content-Length": str(len(content)), **{name.replace("_", "-"): value for name, value in more.items()}}.items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(content)

    def _no(self, status: int, code: str, says: str, **more: Any) -> None:
        """As the page expects it. What was not read may still be on the line, so nothing may follow it."""

        self.close_connection = True
        if self.path.startswith(("/api/", "/-/pieces")):
            self._send(status, "application/json; charset=utf-8", json.dumps({"ok": False, "error": {"code": code, "message": says, **more}}).encode(), Cache_Control="no-store")
        else:
            self._send(status, "text/html; charset=utf-8", plain(self.server.said["name"], f"<p>{html.escape(says)}</p>"), Cache_Control="no-store")

    # Who is it

    def _who(self) -> Person:
        if (self.headers.get("Host") or "").lower() != self.server.host:
            raise Refused(421, "not_here", "There is nothing at this address.")
        shown = self.headers.get_all("Cf-Access-Jwt-Assertion") or []
        email = self.server.signatures.email(shown[0]) if len(shown) == 1 else None
        if email is None:
            raise Refused(403, "not_known", "Your session has expired. Reload the page, and sign in again if that doesn't help.")
        person = self.server.people.by_email(email, float(self.server.said["limit"]))
        if person is None:
            raise Refused(403, "not_on_the_list", "You are signed in, but nobody has put you on the list here yet. Ask whoever invited you.")
        return person

    def _from_our_page(self) -> None:
        """Another website must not be able to do anything in somebody's name. A link that leads here is fine: it opens the page and does nothing."""

        origin, site = self.headers.get("Origin"), self.headers.get("Sec-Fetch-Site")
        opens = self.command == "GET" and self.headers.get("Sec-Fetch-Mode") == "navigate" and self.headers.get("Sec-Fetch-Dest") == "document" and not self.path.startswith("/api/")
        if (origin is not None and origin != self.server.said["origin"]) or (site in ("cross-site", "same-site") and not opens) or (self.command == "POST" and origin is None):
            raise Refused(403, "not_from_here", "Only the page itself may ask for this.")

    # Requests

    def do_GET(self) -> None:  # noqa: N802
        self._answer()

    def do_POST(self) -> None:  # noqa: N802
        self._answer()

    def _answer(self) -> None:
        try:
            person = self._who()
            self._from_our_page()
            path = self.path.partition("?")[0]
            if self.command == "GET" and not path.startswith("/api/"):
                return self._page(person, path)
            length = self._length(path)
            if path in SPACE_FOR:
                self._has_space(person)
            if path == "/-/pieces":
                return self._piece(person, length)
            if not path.startswith("/api/"):
                raise Refused(404, "not_found", "There is nothing here.")
            self._goes_in(person, self.path, Comes(self.rfile, length) if length is not None else None, length)
        except Refused as no:
            self._no(no.status, no.code, str(no))
        except NotYet as no:
            self._no(503, no.code, str(no), **({"place": no.place} if no.place else {}))
        except OSError:
            self.close_connection = True

    def _length(self, path: str) -> int | None:
        if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length") or []) > 1:
            raise Refused(411, "no_length", "It has to say how long it is.")
        if self.command == "GET":
            if self.headers.get("Content-Length", "0") != "0":
                raise Refused(400, "too_much", "A question like this brings nothing along.")
            return None
        said = self.headers.get("Content-Length") or ""
        if not said.isascii() or not said.isdigit():
            raise Refused(411, "no_length", "It has to say how long it is.")
        most = PIECE if path == "/-/pieces" else MOST_FILE if path == "/api/files" else MOST_JSON
        if int(said) > most:
            raise Refused(413, "too_large", f"That is more than {most // 1_000_000} MB.")
        return int(said)

    def _has_space(self, person: Person) -> None:
        said = self.server.said
        if shutil.disk_usage(self.server.home).free < 1e9 * float(said["keep_free_gb"]):
            raise Refused(507, "not_saved", "There is no space left on the computer that this runs on. Tell whoever invited you.")
        if self.server.rooms.of(person.id).space() > 1e9 * float(said["space_gb"]):
            raise Refused(507, "not_saved", "Your space is full. Remove some deleted designs for good, and try it again.")

    def _page(self, person: Person, path: str) -> None:
        page, name = self.server.page, path.lstrip("/")
        if path == "/-/you":
            return self._send(200, KINDS[".html"], self._about(person), Cache_Control="no-store")
        if file := page.files.get(name):
            lasts = "private, max-age=31536000, immutable" if name.startswith("assets/") else "no-cache"
            return self._send(200, KINDS.get(file.suffix, "application/octet-stream"), file.read_bytes(), Cache_Control=lasts)
        if name.startswith(("assets/", "-/")):
            raise Refused(404, "not_found", "There is nothing here.")
        self._send(200, KINDS[".html"], page.html(person), Cache_Control="no-store")

    def _about(self, person: Person) -> bytes:
        room, said = self.server.rooms.of(person.id), self.server.said
        spent, source = self.server.rooms.ledger.of(person.id) / 100, html.escape(said["source"], quote=True)
        return plain(said["name"], f"""<p>You are signed in as <b>{html.escape(person.email)}</b>.</p>
<p>This month you have used ${spent:.2f} of ${person.limit:.2f}. Your designs take {room.space() / 1e6:.0f} MB of {float(said["space_gb"]) * 1000:.0f} MB.</p>
<p>Your designs lie on the computer of whoever invited you, and that person could look at them. What you write, and what you add, goes to Claude, the AI of Anthropic. To have everything of yours deleted, ask whoever invited you.</p>
<p><a href="/">Back to your designs</a> &nbsp; <a href="{OUT}">Log out</a></p>
<p><small>{html.escape(said["name"])} is based on Open Maker by Afterlight Engineering, and was changed. It is free software under the GNU AGPL, version 3, and comes without any warranty.{f' <a href="{source}">Source code of this version</a>.' if source else ""}</small></p>""")

    def _piece(self, person: Person, length: int | None) -> None:
        id_, at, whole = self.headers.get("X-Piece-Of") or "", self.headers.get("X-Piece-At") or "", self.headers.get("X-Whole-Length") or ""
        if not PIECE_ID.match(id_) or not re.fullmatch(r"\d{1,12}", at, re.ASCII) or not re.fullmatch(r"\d{1,12}", whole, re.ASCII) or not length:
            raise Refused(400, "bad_piece", "This is no piece of a file.")
        if int(whole) > MOST_FILE:
            raise Refused(413, "too_large", f"This file is larger than {MOST_FILE // 1_000_000} MB.")
        if int(at) + length > int(whole):
            raise Refused(400, "bad_piece", "This is no piece of a file.")
        self.server.rooms.awake(person.id)  # rather now than when all of it is here
        file, pieces = self.server.pieces.take(person.id, id_, int(at), self.rfile, length), self.server.pieces
        if int(at) + length < int(whole):
            return self._send(200, "application/json", b'{"ok":true,"data":{"goes_on":true}}', Cache_Control="no-store")
        try:
            with file.open("rb") as body:
                self._goes_in(person, "/api/files", body, int(whole))
        finally:
            pieces.forget(person.id, id_)

    # Into the room and back

    def _goes_in(self, person: Person, path: str, body: Any, length: int | None) -> None:
        room = self.server.rooms.awake(person.id)
        with room.lock:
            room.open += 1
        line = room.line()
        try:
            self._through(room, line, path, body, length)
        finally:
            line.close()
            with room.lock:
                room.open -= 1
            room.last = time.monotonic()

    def _through(self, room: Room, line: http.client.HTTPConnection, path: str, body: Any, length: int | None) -> None:
        passes = {name: value for name in GOES_TO_ROOM if (value := self.headers.get(name))}
        try:
            line.connect()
        except OSError:
            self.server.rooms.fell(room)
            raise NotYet("waking", "It is getting ready.") from None
        try:
            try:
                line.request(self.command, path, body, {**passes, **room.headers(), **({"Content-Length": str(length)} if length is not None else {})})
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True  # it was refused before all of it came, and the answer says why
            answer = line.getresponse()
        except (OSError, http.client.HTTPException):
            raise Refused(502, "went_wrong", "It stopped in the middle of this. Try it again in a moment.") from None
        if getattr(body, "left", 0):
            self.close_connection = True
        known = answer.headers.get("Content-Length")
        self.send_response(answer.status)
        for name, value in [*((name, value) for name, value in answer.headers.items() if name.lower() not in STAYS_HERE), *SAFE.items()]:
            self.send_header(name, " ".join(value.split()))
        if path.partition("?")[0] == "/api/health":
            self.send_header("X-Door-Version", self.server.page.version)
        self.send_header("Content-Length", known) if known is not None else self.send_header("Transfer-Encoding", "chunked")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        try:
            for piece in self._pieces_of(answer, "event-stream" in (answer.headers.get("Content-Type") or "")):
                self.wfile.write(piece if known is not None else b"%x\r\n%b\r\n" % (len(piece), piece))
                self.wfile.flush()
            if known is None:
                self.wfile.write(b"0\r\n\r\n")
        except (OSError, http.client.HTTPException):
            self.close_connection = True  # the answer has begun, so nothing can be said any more: a line that ends too early says it

    @staticmethod
    def _pieces_of(answer: http.client.HTTPResponse, talks: bool) -> Any:
        """``talks``: a talk may be quiet for minutes while something is drawn. Then a line is said that means nothing, but only between two events."""

        if not talks:
            while piece := answer.read1(65536):
                yield piece
            return
        came: queue.Queue[bytes | Exception] = queue.Queue(64)

        def listen() -> None:
            try:
                while piece := answer.read1(65536):
                    came.put(piece)
                came.put(b"")
            except (OSError, ValueError, AttributeError, http.client.HTTPException) as exc:  # also when it was closed meanwhile
                came.put(OSError(str(exc)))

        threading.Thread(target=listen, name="listens", daemon=True).start()
        ends = b"\n\n"
        while True:
            try:
                piece = came.get(timeout=STILL_THERE)
            except queue.Empty:
                if ends == b"\n\n":
                    yield b": still here\n\n"
                continue
            if isinstance(piece, Exception):
                raise piece
            if not piece:
                return
            ends = (ends + piece)[-2:]
            yield piece


def plain(name: str, says: str) -> bytes:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{html.escape(name)}</title>
<style>body{{max-width:34em;margin:12vh auto;padding:0 24px;font:16px/1.6 system-ui,sans-serif;color:#1b1b19;background:#f3f1ea}}a{{color:inherit}}small{{color:#5d5b52}}</style></head>
<body><h1>{html.escape(name)}</h1>{says}</body></html>""".encode()


def main() -> int:
    os.umask(0o077)
    home, program = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    try:
        server = Door(home, settings(home), program)
    except (Wrong, OSError, ValueError) as exc:
        print(f"The door did not open: {exc}", file=sys.stderr)
        return 1
    for ends in (signal.SIGTERM, signal.SIGINT):
        signal.signal(ends, lambda *_: threading.Thread(target=server.shutdown).start())
    print(f"The door is open at http://127.0.0.1:{server.server_port} for {server.said['origin']}", flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
