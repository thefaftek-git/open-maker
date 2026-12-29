"""A model on one's own computer: what it is sent and what it is not, and what somebody reads when its server doesn't answer as it should."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from open_maker.ai import always, api_key, instructions, local
from open_maker.ai.local import LocalModel
from open_maker.ai.models import How
from open_maker.designs import Designs
from open_maker.engine.errors import MakerError
from open_maker.plugins import Plugins
from open_maker.settings import Settings
from open_maker.turn import Turn

KEY = "sk-ant-this-one-is-made-up"
SAYS = [
    {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "m", "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "A tray it is."}},
    {"type": "content_block_stop", "index": 0},
    {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 5}},
    {"type": "message_stop"},
]
PICTURE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}}


class Stand(ThreadingHTTPServer):
    """In the place of a model's server. ``first`` are answers that come before it talks: a status and what it says."""

    first: list[tuple[int, Any]]
    asked: list[dict[str, Any]]
    headers: list[dict[str, str]]
    models: Any = {"object": "list", "data": [{"id": "small-one", "object": "model"}, {"id": "large-one", "object": "model"}]}


class Answer(BaseHTTPRequestHandler):
    server: Stand

    def log_message(self, *_: Any) -> None: ...

    def _send(self, status: int, body: str, kind: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self) -> None:  # noqa: N802
        self._send(200, json.dumps(self.server.models)) if self.path.startswith("/v1/models") else self._send(404, "")

    def do_POST(self) -> None:  # noqa: N802
        self.server.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.server.headers.append({name.lower(): value for name, value in self.headers.items()})
        if self.path != "/v1/messages":
            return self._send(404, "")
        if self.server.first:
            status, says = self.server.first.pop(0)
            return self._send(status, says if isinstance(says, str) else json.dumps(says))
        self._send(200, "".join(f"event: {one['type']}\ndata: {json.dumps(one)}\n\n" for one in SAYS), "text/event-stream")


@pytest.fixture
def stand(monkeypatch: pytest.MonkeyPatch) -> Iterator[Stand]:
    server = Stand(("127.0.0.1", 0), Answer)
    server.asked, server.headers, server.first, server.daemon_threads = [], [], [], True
    monkeypatch.setattr(api_key, "AGAIN_AFTER", (0.01, 0.02))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    # Whatever this computer uses to reach the internet has nothing to do with it, and neither has a key for Anthropic.
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def begun(tmp_path: Path, stand: Stand) -> tuple[LocalModel, Turn]:
    settings = Settings(tmp_path / "settings")
    settings.set(api_key=KEY, local_address=f"http://127.0.0.1:{stand.server_port}/v1/")
    plugins, designs = Plugins(settings), Designs(tmp_path / "designs", b"only for this test")
    return LocalModel(settings, plugins), Turn(None, designs, designs.new("Tray"), plugins, "A tray")  # type: ignore[arg-type]


def test_it_gets_what_anthropic_would_get_without_a_key_and_without_what_only_claude_takes(stand: Stand, begun: tuple[LocalModel, Turn]) -> None:
    model, turn = begun
    assert model.address() == f"http://127.0.0.1:{stand.server_port}"  # the /v1 that many write behind it is no part of it
    model.work(turn, How())
    assert "".join(turn.said) == "A tray it is."
    asked, headers = stand.asked[0], stand.headers[0]
    assert asked["model"] == "small-one" and asked["stream"] is True and asked["max_tokens"] == local.MAX_TOKENS  # the server's first one, since nobody chose
    assert not {"thinking", "output_config", "cache_control"} & asked.keys() and len(asked["tools"]) > 10 and "Open Maker" in asked["system"]
    assert KEY not in json.dumps(headers) and KEY not in json.dumps(asked) and headers["x-api-key"] == "none"
    model.work(Turn(None, turn.designs, turn.design, turn.plugins, "Deeper"), How("large-one"))  # type: ignore[arg-type]
    assert stand.asked[1]["model"] == "large-one" and len(stand.asked[1]["messages"]) == 1  # another model begins anew


def test_which_models_it_has(stand: Stand, begun: tuple[LocalModel, Turn]) -> None:
    found = begun[0].models()
    assert [(one["id"], one["name"]) for one in found] == [("", "small-one"), ("small-one", "small-one"), ("large-one", "large-one")]
    stand.models = {"nothing": "of the kind"}
    assert begun[0].models() == []
    begun[0].settings.set(local_address=None)
    assert begun[0].models() == []


def test_a_model_that_sees_no_pictures_gets_words_from_then_on(stand: Stand, begun: tuple[LocalModel, Turn]) -> None:
    model, turn = begun
    knows = turn.designs.knows()
    told = instructions(model.plugins, knows)
    assert always(knows) in told or not always(knows)
    before = [
        {"role": "user", "content": "A tray"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "look", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": "From the front."}, PICTURE], "is_error": False}]},
    ]
    model._talks[turn.design.id] = (f"{model.address()}\nsmall-one\n{told}", before)
    stand.first = [(500, {"error": {"code": 500, "message": "image input is not supported - hint: if this is unexpected, you may need to provide the mmproj", "type": "server_error"}})] * 3
    model.work(turn, How())
    *_, with_picture, in_words = stand.asked  # a server that fails is asked again twice, as Anthropic would be
    assert with_picture["messages"][2]["content"][0]["content"][1]["type"] == "image"
    assert in_words["messages"][2]["content"][0]["content"] == [{"type": "text", "text": "From the front."}, {"type": "text", "text": local.NO_PICTURE}]
    assert "".join(turn.said) == "A tray it is." and model.address() in model._blind
    model.work(Turn(None, turn.designs, turn.design, turn.plugins, "Deeper"), How())  # type: ignore[arg-type]
    assert len(stand.asked) == 5 and "image" not in json.dumps(stand.asked[4]["messages"])  # asked once only, and never with a picture again


@pytest.mark.parametrize(
    ("answers", "code", "says"),
    [
        ((400, {"error": {"code": 400, "message": "the request exceeds the available context size, try increasing it", "type": "exceed_context_size_error"}}), "too_long", "more than the model can read at once"),
        ((404, ""), "not_this_kind", "has no Messages API"),
        ((404, {"error": {"message": "model 'x' not found", "type": "not_found_error"}}), "api_failed", "It says: model 'x' not found"),
        ((401, {"error": {"message": "Invalid API Key", "type": "authentication_error"}}), "wants_a_key", "sends none to a model of your own"),
        ((500, {"error": {"message": "model name=x failed to load", "type": "server_error"}}), "api_failed", "It says: model name=x failed to load"),
        ((418, "no reason at all"), "api_failed", "It says: no reason at all"),
        ((418, {"odd": 1}), "api_failed", "gave no reason (418)"),
    ],
)
def test_what_went_wrong_is_said_in_words(stand: Stand, begun: tuple[LocalModel, Turn], answers: Any, code: str, says: str) -> None:
    stand.first = [answers] * 3
    with pytest.raises(MakerError) as wrong:
        begun[0].work(begun[1], How("x"))
    assert wrong.value.code == code and says in str(wrong.value) and KEY not in str(wrong.value)


def test_a_server_that_is_not_there(begun: tuple[LocalModel, Turn]) -> None:
    begun[0].settings.set(local_address="http://127.0.0.1:9")
    with pytest.raises(MakerError) as wrong:
        begun[0].work(begun[1], How("x"))
    assert wrong.value.code == "offline" and "The model at http://127.0.0.1:9 could not be reached. Is its server running" in str(wrong.value)


@pytest.mark.parametrize("typed", ["ftp://somewhere", "127.0.0.1:8080", "http://", "http://a b", "http://host/path?key=1", "javascript:alert(1)"])
def test_only_an_address_of_a_server_is_saved(typed: str) -> None:
    with pytest.raises(MakerError) as wrong:
        local.checked(typed)
    assert "It looks like http://127.0.0.1:8080" in str(wrong.value)


def test_addresses_that_are_fine() -> None:
    for typed in ("http://127.0.0.1:8080", " https://models.example/v1 ", "http://[::1]:1234", "http://my-laptop:8090/v1/", ""):
        assert local.checked(typed) == typed.strip()
