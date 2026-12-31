"""The door, the desk and the people. The rooms are stand-ins here: a small server at the same socket file. `python3 -m pytest friends`, with PyJWT and cryptography."""

from __future__ import annotations

import http.client
import json
import os
import re
import socket
import socketserver
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import desk as desks  # noqa: E402
import door as doors  # noqa: E402
import people as persons  # noqa: E402
import rooms as all_rooms  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from try_it import Access  # noqa: E402

KEY = "sk-ant-the-shared-one"
OPUS = "claude-opus-5-6"


class Inside(BaseHTTPRequestHandler):
    """What stands in for an Open Maker in somebody's box."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *_: Any) -> None: ...

    def address_string(self) -> str:
        return "inside"

    def _say(self, content: bytes, kind: str = "application/json", **more: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Set-Cookie", "open-maker-8765=secret")
        for name, value in more.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:  # noqa: N802
        self.server.heard.append((self.path, dict(self.headers), b""))
        if self.path == "/api/health":
            return self._say(b'{"ok":true,"data":{"busy":false}}')
        self._say(json.dumps({"ok": True, "data": {"room": self.server.room}}).encode())

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.heard.append((self.path, dict(self.headers), body))
        if self.path != "/api/say":
            return self._say(json.dumps({"ok": True, "data": {"length": len(body)}}).encode())
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b"event: text\ndata: {")
        self.wfile.flush()
        time.sleep(0.5)  # in the middle of one nothing may be said
        self.wfile.write(b"}\n\n")
        self.wfile.flush()
        time.sleep(0.5)
        self.wfile.write(b"event: over\ndata: {}\n\n")


class InsideServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class Anthropic(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_: Any) -> None: ...

    def _say(self, content: bytes, kind: str = "application/json") -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:  # noqa: N802
        self.server.heard.append((self.path, dict(self.headers), b""))
        self._say(json.dumps({"data": [{"id": name, "display_name": name, "capabilities": {}} for name in ("claude-haiku-5-5", "claude-old-1", "claude-sonnet-5-6", OPUS)]}).encode())

    def do_POST(self) -> None:  # noqa: N802
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.heard.append((self.path, dict(self.headers), body))
        if not json.loads(body).get("stream"):
            return self._say(json.dumps({"usage": self.server.usage}).encode())
        said = [
            {"type": "message_start", "message": {"usage": {**self.server.usage, "output_tokens": 1}}},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "x" * 300}},
            *([] if self.server.breaks_off else [{"type": "message_delta", "usage": {"output_tokens": self.server.usage["output_tokens"]}}]),
        ]
        self._say("".join(f"event: {one['type']}\ndata: {json.dumps(one)}\n\n" for one in said).encode(), "text/event-stream")


@pytest.fixture
def anthropic() -> Iterator[Any]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Anthropic)
    server.heard, server.breaks_off = [], False
    server.usage = {"input_tokens": 100_000, "output_tokens": 50_000}  # 40 cents and 100 cents with Opus
    threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def home(tmp_path: Path) -> Path:
    (tmp_path / "key").write_text(KEY + "\n")
    people = persons.People(tmp_path)
    people.save({"sam": {"email": "sam@example.org", "name": "Sam", "limit": 3}, "alex": {"email": "Alex@Example.org", "name": "Alex <b>"}, "kim": {"email": "kim@example.org", "gone": True}})
    return tmp_path


class All:
    door: doors.Door
    access: Access
    inside: dict[str, Any]

    def ask(self, path: str, body: bytes | None = None, *, how: str = "", email: str = "sam@example.org", token: str | None = None, **more: str) -> tuple[int, dict[str, str], bytes]:
        line = http.client.HTTPConnection("127.0.0.1", self.door.server_port, timeout=20)
        headers = {"Host": self.door.host, "Cf-Access-Jwt-Assertion": self.access.token(email=email) if token is None else token, "Sec-Fetch-Site": "same-origin"}
        if body is not None:
            headers |= {"Origin": self.door.said["origin"], "Content-Type": "application/json"}
        for name, value in more.items():
            name = name.replace("_", "-")
            headers.pop(name, None)
            if value:
                headers[name] = value
        line.request(how or ("GET" if body is None else "POST"), path, body, headers)
        answer = line.getresponse()
        said = answer.status, dict(answer.headers), answer.read()
        line.close()
        return said

    def awake(self, email: str = "sam@example.org") -> None:
        until = time.monotonic() + 10
        while self.ask("/api/health", email=email)[0] == 503 and time.monotonic() < until:
            time.sleep(0.02)


@pytest.fixture
def all_(home: Path, anthropic: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[All]:
    it = All()
    it.inside, it.access = {}, Access(0, 0, "sam@example.org")
    threading.Thread(target=it.access.serve_forever, args=(0.02,), daemon=True).start()

    def wake(room: all_rooms.Room) -> None:
        file = room.place / "run" / "om.sock"
        file.unlink(missing_ok=True)
        server = InsideServer(str(file), Inside)
        server.heard, server.room = [], room.id
        it.inside[room.id] = server
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        room.state = "awake"

    class Done:
        returncode, stdout, stderr = 0, "", ""

    monkeypatch.setattr(all_rooms.Room, "wake", wake)
    monkeypatch.setattr(all_rooms.subprocess, "run", lambda *_, **__: Done())
    monkeypatch.setattr(doors, "STILL_THERE", 0.2)
    page = home / "page"
    (page / "assets").mkdir(parents=True)
    (page / "index.html").write_text('<!doctype html><html lang="en"><title>The Workshop</title>')
    (page / "assets" / "it.js").write_text("1")
    (home / "read" / ".venv" / "bin").mkdir(parents=True)
    (home / "read" / ".venv" / "bin" / "python").symlink_to("/somewhere/open-maker/shared/python/bin/python3")
    real = doors.Page
    monkeypatch.setattr(doors, "Page", lambda _: real(page))
    said = persons.USUAL | {"origin": "https://cad.example.com", "team": it.access.team, "aud": it.access.aud, "port": 0, "keep_free_gb": 0}
    it.door = doors.Door(home, said, home, upstream=f"http://127.0.0.1:{anthropic.server_port}")
    threading.Thread(target=it.door.serve_forever, args=(0.02,), daemon=True).start()
    assert it.door.rooms.inside == "/somewhere/open-maker"
    yield it
    it.door.shutdown()
    it.door.server_close()
    it.access.shutdown()


# Who may come in


def test_whoever_is_signed_in_and_on_the_list_gets_the_page_with_their_name(all_: All) -> None:
    status, headers, page = all_.ask("/")
    assert status == 200 and b"sam@example.org" in page and b'data-hosted=""' in page and headers["Cache-Control"] == "no-store"
    assert b"&lt;b&gt;" in all_.ask("/", email="alex@example.org")[2]  # a name is no html, and an address counts however it is written
    assert all_.ask("/assets/it.js")[2] == b"1" and all_.ask("/assets/../../key")[0] == 404
    assert all_.ask("/open/some-design")[2] == page


def test_nobody_else_comes_in(all_: All) -> None:
    other = rsa.generate_private_key(65537, 2048)
    ours, all_.access.key = all_.access.key, other
    forged = all_.access.token()  # signed by somebody else, under the name of the right key
    all_.access.key = ours
    now = int(time.time())
    head, said, signed = all_.access.token().split(".")
    import base64

    none = base64.urlsafe_b64encode(b'{"alg":"none","kid":"one"}').rstrip(b"=").decode()
    wrong = {
        "nothing": "",
        "nonsense": "a.b.c",
        "forged": forged,
        "over": all_.access.token(exp=now - 60, iat=now - 90),
        "not yet": all_.access.token(nbf=now + 600),
        "for another application": all_.access.token(aud=["0" * 64]),
        "from another team": all_.access.token(iss="https://other.cloudflareaccess.com"),
        "without an address": all_.access.token(email=None),
        "with no signature": f"{none}.{said}.",
        "with a letter changed": f"{head}.{said[:-2]}AA.{signed}",
        "not on the list": all_.access.token(email="eve@example.org"),
        "was removed": all_.access.token(email="kim@example.org"),
    }
    for path in ("/", "/api/health", "/-/you", "/assets/it.js"):
        assert {name: all_.ask(path, token=token)[0] for name, token in wrong.items()} == dict.fromkeys(wrong, 403)
    assert all_.ask("/api/say", b"{}", token=forged)[0] == 403
    assert not all_.inside


def test_two_answers_about_who_it_is_are_none(all_: All) -> None:
    line = socket.create_connection(("127.0.0.1", all_.door.server_port), 5)
    tokens = "".join(f"Cf-Access-Jwt-Assertion: {all_.access.token(email=one)}\r\n" for one in ("sam@example.org", "alex@example.org"))
    line.sendall(f"GET / HTTP/1.1\r\nHost: {all_.door.host}\r\n{tokens}\r\n".encode())
    assert b" 403 " in line.recv(100)


def test_somebody_who_is_taken_off_the_list_is_out_at_once(all_: All, home: Path) -> None:
    all_.awake()
    assert all_.ask("/api/designs")[0] == 200
    people = persons.People(home)
    people.save({**people.all(), "sam": {**people.all()["sam"], "gone": True}})
    assert all_.ask("/api/designs")[0] == 403
    (home / "people.json").write_text("{")  # broken: nobody comes in
    assert all_.ask("/", email="alex@example.org")[0] == 403


def test_another_website_can_do_nothing(all_: All) -> None:
    all_.awake()
    assert all_.ask("/api/say", b"{}", Origin="https://evil.example")[0] == 403
    assert all_.ask("/api/say", b"{}", Origin="")[0] == 403
    assert all_.ask("/api/say", b"{}", Sec_Fetch_Site="cross-site")[0] == 403
    assert all_.ask("/api/designs", Sec_Fetch_Site="cross-site")[0] == 403
    assert all_.ask("/api/designs", Sec_Fetch_Site="same-site", Sec_Fetch_Mode="navigate", Sec_Fetch_Dest="document")[0] == 403
    assert all_.ask("/", Sec_Fetch_Site="cross-site", Sec_Fetch_Mode="navigate", Sec_Fetch_Dest="document")[0] == 200  # as Cloudflare sends them back after they signed in
    assert all_.ask("/", Host="other.example.com")[0] == 421


# Into the room


def test_each_of_them_gets_to_their_own_room_and_nothing_of_the_browser_goes_along(all_: All) -> None:
    all_.awake()
    all_.awake("alex@example.org")
    assert json.loads(all_.ask("/api/designs")[2])["data"]["room"] == "sam"
    assert json.loads(all_.ask("/api/designs", email="alex@example.org", Cookie="open-maker-8765=x; CF_Authorization=y")[2])["data"]["room"] == "alex"
    _, headers, _ = all_.inside["alex"].heard[-1]
    keys = {one: (all_.door.home / "keys" / one).read_text() for one in ("sam", "alex")}
    assert headers["Cookie"] == f"open-maker-8765={keys['alex']}" and keys["sam"] != keys["alex"] and headers["Host"] == "127.0.0.1:8765"
    assert not {"Origin", "Sec-Fetch-Site", "Cf-Access-Jwt-Assertion"} & headers.keys()
    assert "Set-Cookie" not in all_.ask("/api/designs")[1]


def test_what_is_not_for_them_is_not_passed_on(all_: All) -> None:
    all_.awake()
    before = len(all_.inside["sam"].heard)
    assert all_.ask("/tools", b"{}")[0] == 404 and all_.ask("/-/nothing")[0] == 404 and all_.ask("/api/designs", how="DELETE")[0] == 501
    assert len(all_.inside["sam"].heard) == before


def test_a_link_in_the_place_of_the_socket_leads_nowhere(all_: All) -> None:
    all_.awake()
    all_.awake("alex@example.org")
    file = all_.door.home / "rooms" / "sam" / "run" / "om.sock"
    file.unlink()
    file.symlink_to(all_.door.home / "rooms" / "alex" / "run" / "om.sock")
    before = len(all_.inside["alex"].heard)
    assert all_.ask("/api/designs")[0] == 503 and len(all_.inside["alex"].heard) == before


def test_a_long_silence_is_broken_only_between_two_events(all_: All) -> None:
    all_.awake()
    status, _, said = all_.ask("/api/say", b"{}")
    assert status == 200 and b": still here\n\n" in said
    assert re.sub(rb": still here\n\n", b"", said) == b"event: text\ndata: {}\n\nevent: over\ndata: {}\n\n" and b"{: still" not in said


def test_a_large_file_comes_in_pieces_and_goes_in_whole(all_: All, monkeypatch: pytest.MonkeyPatch) -> None:
    all_.awake()
    monkeypatch.setattr(doors, "PIECE", 1000)
    content, id_ = os.urandom(2500), "ab" * 16

    def piece(at: int, *, whole: int = 2500, id_: str = id_, email: str = "sam@example.org") -> tuple[int, dict[str, Any]]:
        status, _, said = all_.ask("/-/pieces", content[at : at + 1000], email=email, X_Piece_Of=id_, X_Piece_At=str(at), X_Whole_Length=str(whole), X_File_Name="big.step", Content_Type="application/octet-stream")
        return status, json.loads(said)

    assert piece(0) == (200, {"ok": True, "data": {"goes_on": True}})
    assert piece(2000)[0] == 409  # one is missing
    all_.awake("alex@example.org")
    assert piece(1000, email="alex@example.org")[0] == 409  # that is somebody else's
    assert piece(1000)[0] == 200
    assert piece(2000) == (200, {"ok": True, "data": {"length": 2500}})
    path, headers, body = all_.inside["sam"].heard[-1]
    assert path == "/api/files" and body == content and headers["x-file-name"] == "big.step" and headers["content-type"] == "application/octet-stream"
    assert not list((all_.door.home / "coming").iterdir())
    assert piece(0, whole=2_000_000_000)[0] == 413 and piece(0, id_="../../x")[0] == 400 and piece(0, whole=10)[0] == 400


def test_nothing_is_guessed_about_how_long_it_is(all_: All) -> None:
    all_.awake()
    assert all_.ask("/api/say", b"0\r\n\r\n", Transfer_Encoding="chunked", Content_Length="")[0] == 411
    assert all_.ask("/api/say", b"{}", Content_Length="9000000")[0] == 413


def test_when_the_space_is_full_nothing_new_is_taken(all_: All) -> None:
    all_.awake()
    all_.door.said["space_gb"] = 0
    room = all_.door.rooms.of("sam")
    (room.place / "designs" / "x").write_bytes(b"x" * 10_000)
    room._measured = 0.0  # noqa: SLF001
    status, _, said = all_.ask("/api/say", b"{}")
    assert status == 507 and b"Your space is full" in said and all_.ask("/api/designs")[0] == 200


def test_only_so_many_are_awake_at_once_and_the_one_that_rests_makes_room(all_: All) -> None:
    all_.door.said["at_once"] = 1
    all_.awake()
    status, _, said = all_.ask("/api/health", email="alex@example.org")
    assert status == 503 and json.loads(said)["error"]["code"] == "full"
    all_.door.rooms.of("sam").last -= 1000
    all_.door.rooms.of("sam").desk.last = -1000.0
    all_.awake("alex@example.org")
    assert all_.ask("/api/designs", email="alex@example.org")[0] == 200 and all_.door.rooms.of("sam").sleeps


# The desk


class Unix(http.client.HTTPConnection):
    def __init__(self, file: Path) -> None:
        super().__init__("desk", timeout=10)
        self.file = file

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(str(self.file))


class AtDesk:
    def __init__(self, home: Path, anthropic: Any, limit: float = 300, all_limit: float = 5000) -> None:
        self.home, self.limit = home, limit
        self.desk = desks.Desk("sam", desks.Ledger(home / "spent.json"), key=lambda: desks.read_key(home / "key"), limit=lambda: self.limit, all_limit=lambda: all_limit, upstream=f"http://127.0.0.1:{anthropic.server_port}")
        self.server = desks.DeskServer(home / "ai.sock", self.desk)
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def ask(self, path: str, body: Any = None, key: str | None = None, **more: str) -> tuple[int, dict[str, str], Any]:
        line = Unix(self.home / "ai.sock")
        headers = {"x-api-key": self.desk.word if key is None else key, "anthropic-version": "2023-06-01", **{name.replace("_", "-"): value for name, value in more.items()}}
        line.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
        answer = line.getresponse()
        content = answer.read()
        return answer.status, dict(answer.headers), json.loads(content) if content.startswith(b"{") else content

    def say(self, turn: str = "", **more: Any) -> tuple[int, dict[str, str], Any]:
        return self.ask("/v1/messages", {"model": OPUS, "max_tokens": 9, "messages": [], "stream": True, **more}, Open_Maker_Turn=turn)


@pytest.fixture
def at(home: Path, anthropic: Any) -> Iterator[AtDesk]:
    it = AtDesk(home, anthropic)
    yield it
    it.server.shutdown()


def test_the_key_is_put_in_here_and_never_shown(at: AtDesk, anthropic: Any) -> None:
    status, headers, said = at.say()
    path, sent, _ = anthropic.heard[-1]
    assert status == 200 and path == "/v1/messages" and sent["x-api-key"] == KEY and KEY not in f"{headers}{said}"
    assert headers["Open-Maker-Name"] == "Claude Opus 5.6"
    assert at.ask("/v1/messages", {"model": OPUS}, key="wrong")[0] == 401 and at.ask("/v1/left", key="wrong")[0] == 404


def test_every_answer_is_counted_and_kept(at: AtDesk, home: Path) -> None:
    assert at.ask("/v1/left")[2] == {"share": 1.0, "pots": [{"name": "Any model", "left": 300, "of": 300}], "over": []}
    at.say("one")
    assert desks.Ledger(home / "spent.json").of("sam") == pytest.approx(140)
    left = at.ask("/v1/left", Open_Maker_Over="one")[2]
    assert left["credits"] == 140 and left["pots"][0]["left"] == 160
    at.say(stream=False)
    assert at.desk.ledger.of("sam") == pytest.approx(280)


def test_the_prices_are_right() -> None:
    million = 1_000_000
    opus, haiku = desks.PRICES[OPUS], desks.PRICES["claude-haiku-5-5"]
    assert opus.cents({"input_tokens": million}) == 400 and opus.cents({"output_tokens": million}) == 2000 and opus.cents({"cache_read_input_tokens": million}) == pytest.approx(20)
    assert opus.cents({"cache_creation_input_tokens": million}) == 500
    assert opus.cents({"cache_creation_input_tokens": million, "cache_creation": {"ephemeral_1h_input_tokens": million, "ephemeral_5m_input_tokens": 0}}) == 800
    assert haiku.cents({"input_tokens": 100_000}) == pytest.approx(1) and haiku.cents({"input_tokens": 200_000}) == pytest.approx(10)


def test_when_it_is_used_up_only_what_has_begun_goes_on_and_not_without_end(at: AtDesk, anthropic: Any) -> None:
    at.limit = 130
    assert at.say("one")[0] == 200  # 140 of 130
    assert at.say("one")[0] == 200  # 280: it began below the limit
    asked = len(anthropic.heard)
    status, _, said = at.say("one")
    assert status == 400 and said["error"]["type"] == "invalid_request_error" and "used up" in said["error"]["message"]
    assert at.say("two")[0] == 400 and at.say()[0] == 400 and len(anthropic.heard) == asked
    assert at.ask("/v1/left")[2]["share"] == 0


def test_everybody_together_has_a_limit_too(home: Path, anthropic: Any) -> None:
    at = AtDesk(home, anthropic, all_limit=100)
    at.desk.ledger.add("alex", 100)
    status, _, said = at.say()
    assert status == 400 and "Everybody" in said["error"]["message"] and "Everybody" in at.ask("/v1/left")[2]["full"]
    at.server.shutdown()


def test_what_was_stopped_in_the_middle_is_counted_too(at: AtDesk, anthropic: Any) -> None:
    anthropic.breaks_off = True
    at.say()
    assert at.desk.ledger.of("sam") == pytest.approx(40 + 100 * 20 / 10_000)  # what was read, and 300 letters as 100 tokens


def test_what_it_only_thought_is_counted_by_the_time() -> None:
    used = desks.Used()
    used.hear(b'data: {"type":"message_start","message":{"usage":{"input_tokens":5,"output_tokens":1}}}\n')
    used._begun -= 10  # noqa: SLF001
    assert 800 <= used.all()["output_tokens"] < 900


def test_what_can_not_be_counted_can_not_be_asked(at: AtDesk, anthropic: Any) -> None:
    for more in ({"model": "claude-old-1"}, {"speed": "fast"}, {"inference_geo": "us"}, {"mcp_servers": []}, {"container": "x"}, {"tools": [{"type": "web_search_20260209", "name": "web_search"}]}):
        assert at.say(**more)[0] in (400, 404), more
    assert at.ask("/v1/files")[0] == 404 and at.ask("/v1/messages/batches", {})[0] == 404 and not anthropic.heard


def test_only_models_with_a_price_are_offered(at: AtDesk) -> None:
    assert [one["id"] for one in at.ask("/v1/models")[2]["data"]] == [OPUS, "claude-sonnet-5-6"]


def test_a_key_of_their_own_only_passes_through(at: AtDesk, anthropic: Any) -> None:
    at.limit = 0
    status, _, _ = at.ask("/v1/messages", {"model": "claude-old-1", "stream": True}, key="sk-ant-theirs")
    assert status == 200 and anthropic.heard[-1][1]["x-api-key"] == "sk-ant-theirs" and at.desk.ledger.of("sam") == 0


def test_a_broken_ledger_lets_nobody_spend(home: Path) -> None:
    (home / "spent.json").write_text("{")
    with pytest.raises(ValueError, match="Expecting"):
        desks.Ledger(home / "spent.json")


# The settings


def test_the_settings_say_what_is_wrong(tmp_path: Path) -> None:
    good = {"origin": "https://cad.example.com", "team": "https://us.cloudflareaccess.com", "aud": "0" * 64, "source": "https://github.com/somebody/open-maker/tree/abc"}
    for wrong in ({}, {"origin": "http://cad.example.com"}, {"team": "https://evil.example"}, {"team": "http://127.0.0.1:1"}, {"aud": "x"}, {"source": ""}, {"source": "javascript:x"}, {"lmit": 3}):
        (tmp_path / "friends.json").write_text(json.dumps(good | wrong))
        if wrong:
            with pytest.raises(persons.Wrong):
                persons.settings(tmp_path)
        else:
            assert persons.settings(tmp_path)["limit"] == 10
