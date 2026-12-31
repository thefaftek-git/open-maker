"""The AI desk: what stands between each person's Open Maker and Anthropic.

It holds the shared key, so no copy of Open Maker ever has it. Every copy reaches its own desk through a socket file of its own, and which file
it is says who is asking: nobody can ask in somebody else's name. The desk lets through only what Open Maker needs, counts what each answer
costs, and says no when a person's month, or the month of everybody together, is used up. A message that has begun may come to its end.

It answers what ``open_maker/hosted.py`` describes: ``/v1/left``, ``/v1/models`` and ``/v1/messages``. One credit is one US cent.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import math
import os
import re
import secrets
import socketserver
import ssl
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

MOST_ASKED = 40_000_000  # bytes. Anthropic takes 32 MB
OVER = 1.25  # so far may a message go that began while something was left, as a part of the limit
A_SECOND = 80  # so many tokens does a model write in a second, about
NAME = re.compile(r"[a-z][a-z0-9-]{0,30}\Z")


class Price:
    """US dollars for a million tokens, from https://platform.claude.com/docs/en/about-claude/pricing on 31 December 2026."""

    def __init__(self, name: str, about: str, into: float, cached: float, out: float, long: tuple[int, float] | None = None, takes: int = 0) -> None:
        self.name, self.about, self.into, self.cached, self.out, self.long = name, about, into, cached, out, long
        self.takes = takes  # credits for a usual design, about: a dish of two parts took 39 with Opus on 31 December 2026, and the others by their prices

    def cents(self, used: dict[str, Any]) -> float:
        def count(name: str, of: dict[str, Any] = used) -> int:
            value = of.get(name)
            return value if type(value) is int and value > 0 else 0

        kept = used.get("cache_creation") if isinstance(used.get("cache_creation"), dict) else {}
        hour = count("ephemeral_1h_input_tokens", kept)
        written = max(count("cache_creation_input_tokens") - hour, 0)
        plain, read = count("input_tokens"), count("cache_read_input_tokens")
        dollars = (plain + 1.25 * written + 2 * hour) * self.into + read * self.cached + count("output_tokens") * self.out
        if self.long and plain + written + hour + read > self.long[0]:
            dollars *= self.long[1]
        return dollars / 1_000_000 * 100


# Only these are paid for with the shared key: whatever has no price here can't be counted. The first one is what everybody starts with.
PRICES = {
    "claude-opus-5-6": Price("Claude Opus 5.6", "Draws well and thinks quickly", 4, 0.20, 20, takes=40),
    "claude-sonnet-5-6": Price("Claude Sonnet 5.6", "For simple parts, at half the price", 2, 0.10, 10, takes=20),
    "claude-fable-5-2": Price("Claude Fable 5.2", "For the hardest designs, at twice the price", 8, 0.20, 40, takes=80),
    "claude-haiku-5-5": Price("Claude Haiku 5.5", "", 0.10, 0.01, 0.50, long=(100_000, 5)),
}
OFFERED = [name for name in PRICES if name != "claude-haiku-5-5"]  # that one only draws the rough picture
# What a question may have in it. Anything else might cost what is not counted here: faster answers, searches, programs that run over there.
MAY_ASK = {"model", "max_tokens", "thinking", "output_config", "system", "tools", "tool_choice", "messages", "cache_control", "stream", "temperature", "metadata", "stop_sequences"}


def month(at: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if at is None else at, UTC).strftime("%Y-%m")


class Ledger:
    """Who has spent how much in which month, in cents. It lies outside every box."""

    def __init__(self, file: Path) -> None:
        self.file, self._lock = file, threading.Lock()
        # When it can't be read nobody spends anything: to begin again at nothing would forget every limit.
        self._all: dict[str, dict[str, float]] = json.loads(file.read_text("utf-8")) if file.exists() else {}

    def add(self, who: str, cents: float) -> None:
        with self._lock:
            now = self._all.setdefault(month(), {})
            now[who] = round(now.get(who, 0.0) + cents, 6)
            put(self.file, json.dumps(self._all, indent=1))

    def of(self, who: str) -> float:
        with self._lock:
            return self._all.get(month(), {}).get(who, 0.0)

    def together(self) -> float:
        with self._lock:
            return sum(self._all.get(month(), {}).values())


def put(file: Path, text: str) -> None:
    """All of it or nothing, and only for this user. A link that stands there is replaced, and not followed."""

    fresh = file.with_name(f".{file.name}.{secrets.token_hex(4)}")
    line = os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(line, "w", encoding="utf-8") as kept:
            kept.write(text)
            kept.flush()
            os.fsync(kept.fileno())
        os.replace(fresh, file)
    except BaseException:
        fresh.unlink(missing_ok=True)
        raise


def read_key(file: Path) -> str:
    """A file with the key and nothing else, or the settings of an Open Maker (for trying it out). It is read each time, so a new key counts at once."""

    try:
        said = file.read_text("utf-8").strip()
        key = json.loads(said).get("api_key") or "" if said.startswith("{") else said
    except (OSError, ValueError):
        return ""
    return key if isinstance(key, str) and key.isascii() and key.isprintable() and " " not in key else ""


class No(Exception):
    def __init__(self, status: int, kind: str, says: str) -> None:
        super().__init__(says)
        self.status, self.kind = status, kind


class Desk:
    """One person's. ``limit`` and ``all_limit`` are asked each time, in cents."""

    def __init__(self, who: str, ledger: Ledger, *, key: Callable[[], str], limit: Callable[[], float], all_limit: Callable[[], float], upstream: str = "https://api.anthropic.com") -> None:
        self.who, self.ledger, self.key, self.limit, self.all_limit, self.upstream = who, ledger, key, limit, all_limit, upstream
        self.word = "omf_" + secrets.token_urlsafe(24)  # what this person's Open Maker shows in place of a key. It is worth nothing anywhere else
        self.last = 0.0  # when something was asked here
        self.now = 0  # how many answers are on their way
        self._turns: dict[str, float] = {}  # what each message has cost
        self._lock = threading.Lock()

    def begins(self, more: int) -> None:
        with self._lock:
            self.last, self.now = time.monotonic(), self.now + more

    def left(self) -> int:
        return max(0, math.floor(self.limit() - self.ledger.of(self.who)))

    def says_left(self, over: str | None) -> dict[str, Any]:
        of, left = max(0, math.floor(self.limit())), self.left()
        full = "Everybody's budget for this month is used up. It goes on next month." if left and self.ledger.together() >= self.all_limit() else ""
        said: dict[str, Any] = {"share": left / of if of else 0.0, "pots": [{"name": "Any model", "left": left, "of": of}], "over": [] if left else OFFERED}
        if full:
            said["full"] = full
        if over:
            with self._lock:
                cost = self._turns.pop(over, 0.0)
            said |= {"credits": math.ceil(cost - 1e-9), "line": ""}
        return said

    def may(self, turn: str) -> None:
        """Before each question. A message goes on over the limit when it began below it, but not without end. Open Maker shows a sentence
        of whoever stands here only with this kind of error (``open_maker/ai/api_key.py``)."""

        with self._lock:
            goes_on = turn in self._turns
        loose = OVER if goes_on else 1.0
        if self.ledger.of(self.who) >= self.limit() * loose:
            raise No(400, "invalid_request_error", "Your credits for this month are used up. There are new ones on the first of next month.")
        if self.ledger.together() >= self.all_limit() * loose:
            raise No(400, "invalid_request_error", "Everybody's budget for this month is used up. It goes on next month.")

    def count(self, turn: str, cents: float) -> None:
        self.ledger.add(self.who, cents)
        with self._lock:
            if turn:
                self._turns[turn] = self._turns.get(turn, 0.0) + cents
                while len(self._turns) > 50:
                    self._turns.pop(next(iter(self._turns)))


def checked(body: bytes) -> dict[str, Any]:
    try:
        asked = json.loads(body)
    except ValueError:
        raise No(400, "invalid_request_error", "This is no JSON.") from None
    if not isinstance(asked, dict) or (more := set(asked) - MAY_ASK):
        raise No(400, "invalid_request_error", f"This can't be asked here: {', '.join(sorted(more)) if isinstance(asked, dict) else 'a list'}")
    if asked.get("model") not in PRICES:
        raise No(404, "not_found_error", "This model isn't offered here.")
    tools = asked.get("tools", [])
    if not isinstance(tools, list) or any(not isinstance(one, dict) or one.get("type", "custom") != "custom" for one in tools):
        raise No(400, "invalid_request_error", "Only tools of one's own can be used here.")
    return asked


class Used:
    """What an answer used, read along while it goes by."""

    def __init__(self) -> None:
        self.told: dict[str, Any] = {}
        self._rest, self._letters, self._ended, self._begun = b"", 0, False, time.monotonic()

    def hear(self, piece: bytes) -> None:
        *lines, self._rest = (self._rest + piece).split(b"\n")
        for line in lines:
            if line.startswith(b"data:"):
                self._one(line[5:])

    def _one(self, line: bytes) -> None:
        try:
            said = json.loads(line)
        except ValueError:
            return
        if not isinstance(said, dict):
            return
        kind = said.get("type")
        if kind == "message_start":
            self._take(said.get("message", {}).get("usage"))
        elif kind == "message_delta":
            self._take(said.get("usage"))
            self._ended = True
        elif kind == "content_block_delta":
            self._letters += sum(len(one) for name, one in said.get("delta", {}).items() if name != "type" and isinstance(one, str))

    def whole(self, body: bytes) -> None:
        with contextlib.suppress(ValueError, AttributeError):
            self._take(json.loads(body).get("usage"))
        self._ended = True

    def _take(self, usage: Any) -> None:
        if isinstance(usage, dict):
            self.told |= {name: value for name, value in usage.items() if value is not None}

    def all(self) -> dict[str, Any]:
        """When somebody pressed Stop, the last number never came. What was written until then is billed all the same, so it is estimated:
        by its letters, and by the time, because what it thinks isn't sent here."""

        if self._ended or not self.told:
            return self.told
        return self.told | {"output_tokens": max(self.told.get("output_tokens") or 0, math.ceil(self._letters / 3), int((time.monotonic() - self._begun) * A_SECOND))}


class Window(BaseHTTPRequestHandler):
    server: DeskServer
    protocol_version = "HTTP/1.1"
    timeout = 900

    def log_message(self, *_: Any) -> None: ...

    def address_string(self) -> str:
        return self.server.desk.who

    def _say(self, status: int, body: dict[str, Any]) -> None:
        sent = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(sent)))
        self.end_headers()
        self.wfile.write(sent)

    def _no(self, no: No) -> None:
        self.close_connection = True
        self._say(no.status, {"type": "error", "error": {"type": no.kind, "message": str(no)}})

    def _is_ours(self) -> bool:
        """They come with the word of this desk, or with a key of their own. That one only passes through."""

        shown = self.headers.get("x-api-key") or ""
        return secrets.compare_digest(shown.encode("utf-8", "replace"), self.server.desk.word.encode())

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.partition("?")[0]
        try:
            if path == "/v1/left" and self._is_ours():
                self._say(200, self.server.desk.says_left(self.headers.get("Open-Maker-Over")))
            elif path == "/v1/models":
                self._models() if self._is_ours() else self._passes(b"")
            else:
                raise No(404, "not_found_error", "There is nothing here.")
        except No as no:
            self._no(no)
        except OSError:
            self.close_connection = True

    def _models(self) -> None:
        """Anthropic says what each of them can do. Only those with a price come through, in our order."""

        status, _, body = self._ask("GET", "/v1/models?limit=1000", b"", self._key())
        if status != 200:
            raise No(502, "api_error", "Anthropic did not say which models there are.")
        found = {one.get("id"): one for one in json.loads(body).get("data", []) if isinstance(one, dict)}
        rows = [{**found[name], "display_name": PRICES[name].name, "maker": "Anthropic", "about": PRICES[name].about, "takes": PRICES[name].takes} for name in OFFERED if name in found]
        self._say(200, {"data": rows, "has_more": False, "first_id": None, "last_id": None})

    def _key(self) -> str:
        if not (key := self.server.desk.key()):
            raise No(503, "api_error", "There is no AI here at the moment. Ask whoever invited you.")
        return key

    def _line(self) -> http.client.HTTPConnection:
        safe, _, host = self.server.desk.upstream.partition("://")
        if safe == "https":
            return http.client.HTTPSConnection(host, timeout=600, context=ssl.create_default_context())
        return http.client.HTTPConnection(host, timeout=600)

    def _headers(self, key: str, *, theirs: bool) -> dict[str, str]:
        passes = ("anthropic-version", "content-type", "accept", *(("anthropic-beta",) if theirs else ()))
        return {name: value for name in passes if (value := self.headers.get(name))} | {"x-api-key": key, "accept-encoding": "identity"}

    def _ask(self, how: str, path: str, body: bytes, key: str) -> tuple[int, Any, bytes]:
        line = self._line()
        try:
            line.request(how, path, body or None, self._headers(key, theirs=False))
            answer = line.getresponse()
            return answer.status, answer.headers, answer.read()
        except (OSError, http.client.HTTPException):
            raise No(502, "api_error", "Anthropic could not be reached.") from None
        finally:
            line.close()

    def do_POST(self) -> None:  # noqa: N802
        try:
            length = self.headers.get("Content-Length") or ""
            if not length.isascii() or not length.isdigit() or int(length) > MOST_ASKED:
                raise No(413, "request_too_large", "This is too large.")
            if self.path.partition("?")[0] != "/v1/messages":
                raise No(404, "not_found_error", "There is nothing here.")
            body = self.rfile.read(int(length))
            self._passes(body) if not self._is_ours() else self._paid(body)
        except No as no:
            self._no(no)
        except OSError:
            self.close_connection = True

    def _paid(self, body: bytes) -> None:
        desk, asked, turn = self.server.desk, checked(body), (self.headers.get("Open-Maker-Turn") or "")[:40]
        desk.may(turn)
        price, used = PRICES[asked["model"]], Used()
        said = {"Open-Maker-By": asked["model"], "Open-Maker-Name": price.name} if asked["model"] in OFFERED else {}
        try:
            self._passes(body, self._key(), used, said)
        finally:
            if told := used.all():
                desk.count(turn, price.cents(told))

    def _passes(self, body: bytes, key: str = "", used: Used | None = None, more: dict[str, str] | None = None) -> None:
        """There and back, as it comes. ``key``: ours, for a question that is paid here."""

        desk = self.server.desk
        theirs = self.headers.get("x-api-key") or ""
        if not key and not theirs.startswith("sk-ant-"):
            raise No(401, "authentication_error", "This is no key.")
        path = "/v1/messages" if body else "/v1/models?limit=1000"
        line, begun = self._line(), False
        desk.begins(1)
        try:
            line.request("POST" if body else "GET", path, body or None, self._headers(key or theirs, theirs=not key))
            answer = line.getresponse()
            self.close_connection = True
            self.send_response(answer.status)
            for name in ("Content-Type", "retry-after", "request-id"):
                if value := answer.headers.get(name):
                    self.send_header(name, value)
            for name, value in (more or {}).items():
                self.send_header(name, value)
            self.send_header("Connection", "close")
            self.end_headers()
            begun, streams, whole = True, "event-stream" in (answer.headers.get("Content-Type") or ""), b""
            while piece := answer.read1(65536):
                if used and answer.status == 200:
                    used.hear(piece) if streams else (whole := whole + piece)
                self.wfile.write(piece)
                self.wfile.flush()
            if used and whole:
                used.whole(whole)
        except (OSError, http.client.HTTPException) as exc:
            if not begun:
                raise No(502, "api_error", "Anthropic could not be reached.") from None
            print(f"[desk] {desk.who}: broke off: {type(exc).__name__}", file=sys.stderr, flush=True)
        finally:
            line.close()
            desk.begins(-1)


class DeskServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    request_queue_size = 64

    def __init__(self, socket_file: Path, desk: Desk) -> None:
        self.desk = desk
        socket_file.unlink(missing_ok=True)
        super().__init__(str(socket_file), Window)
        socket_file.chmod(0o600)

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exception()
        if not isinstance(exc, OSError):
            print(f"[desk] {self.desk.who}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
