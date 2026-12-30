"""With a key of one's own, a small model draws the rough picture of a new design while the large one thinks."""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from open_maker.ai import api_key
from open_maker.ai.api_key import ApiKey
from open_maker.ai.models import How
from open_maker.designs import Designs
from open_maker.engine import Drawing
from open_maker.plugins import Plugins
from open_maker.settings import Settings
from open_maker.turn import Turn

SAYS = [
    {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "m", "content": [], "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "A lamp it is."}},
    {"type": "content_block_stop", "index": 0},
    {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 5}},
    {"type": "message_stop"},
]
ROUGH = {"says": "A lamp on a round foot", "shapes": [{"kind": "rod", "from": [0, 0, 0], "to": [0, 0, 0], "d": 2}, {"kind": "rod", "from": [0, 0, 0], "to": [0, 0, 20], "d": 120}, {"kind": "rod", "from": [0, 0, 20], "to": [0, 0, 380], "d": 14}]}


class Stand(ThreadingHTTPServer):
    asked: list[dict[str, Any]]
    sketch: Any = ROUGH
    slow: float = 0.0
    refuses: bool = False  # whatever goes on from an earlier answer


class Answer(BaseHTTPRequestHandler):
    server: Stand

    def log_message(self, *_: Any) -> None: ...

    def do_POST(self) -> None:  # noqa: N802
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append(asked)
        if asked.get("stream") and self.server.refuses and len(asked["messages"]) > 1:
            body = json.dumps({"type": "error", "error": {"type": "invalid_request_error", "message": "messages.1.content.0: Invalid `signature` in `thinking` block. The block is bound to a different conversation."}})
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            self.wfile.write(body.encode())
            return
        if asked.get("stream"):
            time.sleep(self.server.slow)  # the large model thinks
            body, kind = "".join(f"event: {one['type']}\ndata: {json.dumps(one)}\n\n" for one in SAYS), "text/event-stream"
        else:
            content = [{"type": "tool_use", "id": "t1", "name": "sketch", "input": self.server.sketch}] if self.server.sketch else [{"type": "text", "text": "No."}]
            body, kind = json.dumps({"id": "s", "type": "message", "role": "assistant", "model": asked["model"], "content": content, "stop_reason": "tool_use", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}), "application/json"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())


@pytest.fixture
def stand(monkeypatch: pytest.MonkeyPatch) -> Iterator[Stand]:
    server = Stand(("127.0.0.1", 0), Answer)
    server.asked, server.daemon_threads = [], True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def begun(tmp_path: Path) -> tuple[ApiKey, Turn]:
    settings = Settings(tmp_path / "settings")
    settings.set(api_key="sk-ant-this-one-is-made-up")
    plugins, designs = Plugins(settings), Designs(tmp_path / "designs", b"only for this test")
    return ApiKey(settings, plugins), Turn(None, designs, designs.new("Lamp"), plugins, "A desk lamp, 40 cm tall")  # type: ignore[arg-type]


def heard(turn: Turn) -> list[tuple[str, dict[str, Any]]]:
    found = []
    while not turn.events.empty():
        found.append(turn.events.get())
    return found


def test_a_new_design_gets_its_rough_picture_while_the_large_model_thinks(stand: Stand, begun: tuple[ApiKey, Turn]) -> None:
    stand.slow = 0.5
    key, turn = begun
    key.work(turn, How())
    events = heard(turn)
    kinds = [kind for kind, _ in events]
    assert kinds.index("sketch") < kinds.index("text")  # there before the large one says a word
    sketched = next(what for kind, what in events if kind == "sketch")
    assert sketched["says"] == "A lamp on a round foot" and len(sketched["shapes"]) == 2  # one that was no shape is left out
    quick, large = sorted(stand.asked, key=lambda one: bool(one.get("stream")))
    assert quick["model"] == api_key.SKETCHER and quick["tool_choice"] == {"type": "tool", "name": "sketch"} and [tool["name"] for tool in quick["tools"]] == ["sketch"]
    assert quick["messages"] == [{"role": "user", "content": "A desk lamp, 40 cm tall"}] and "thinking" not in quick
    assert "sketch" in {tool["name"] for tool in large["tools"]}  # the tools are the same in every request of a conversation
    assert large["messages"][0]["content"][-1] == {"type": "text", "text": api_key.SKETCHED}  # so the message says that it is not asked of the large one as well


def test_the_tools_stay_the_same_from_one_message_to_the_next(stand: Stand, begun: tuple[ApiKey, Turn]) -> None:
    key, turn = begun
    key.work(turn, How())
    triangle = [((0, 0, 0), (1, 0, 0), (0, 1, 1))]
    turn.designs.add(turn.design, Drawing("# 1", {}, {}, triangle, b"", ()), "First")
    key.work(Turn(None, turn.designs, turn.design, turn.plugins, "Taller"), How())  # type: ignore[arg-type]
    first, second = [one for one in stand.asked if one.get("stream")]
    assert first["tools"] == second["tools"] and first["system"] == second["system"] and second["messages"][0] == first["messages"][0] and len(second["messages"]) == 3


def test_thinking_that_no_longer_fits_begins_the_talk_anew(stand: Stand, begun: tuple[ApiKey, Turn]) -> None:
    key, turn = begun
    key.work(turn, How())
    heard(turn)
    stand.refuses = True
    again = Turn(None, turn.designs, turn.design, turn.plugins, "Taller")  # type: ignore[arg-type]
    key.work(again, How())
    large = [one for one in stand.asked if one.get("stream")]
    assert [len(one["messages"]) for one in large] == [1, 3, 1] and large[2]["messages"][0]["content"][-2]["text"] == "Taller"
    assert "".join(what["piece"] for kind, what in heard(again) if kind == "text") == "A lamp it is."


@pytest.mark.parametrize("sketch", [None, {"shapes": []}, {"shapes": [{"kind": "cone"}]}])
def test_a_rough_picture_that_fails_is_no_harm(stand: Stand, begun: tuple[ApiKey, Turn], sketch: Any) -> None:
    stand.sketch, stand.slow = sketch, 0.3
    key, turn = begun
    key.work(turn, How())
    events = heard(turn)
    assert "sketch" not in [kind for kind, _ in events] and "".join(what["piece"] for kind, what in events if kind == "text") == "A lamp it is."


def test_a_design_that_has_something_gets_none(stand: Stand, begun: tuple[ApiKey, Turn]) -> None:
    key, turn = begun
    triangle = [((0, 0, 0), (1, 0, 0), (0, 1, 1))]
    turn.designs.add(turn.design, Drawing("# 1", {}, {}, triangle, b"", ()), "First")
    key.work(turn, How())
    assert all(one.get("stream") for one in stand.asked) and "sketch" in {tool["name"] for tool in stand.asked[0]["tools"]}


def test_files_of_the_person_or_no_small_model_mean_none(stand: Stand, begun: tuple[ApiKey, Turn], monkeypatch: pytest.MonkeyPatch) -> None:
    key, turn = begun
    (turn.design.folder / "files").mkdir()
    key.work(turn, How())
    assert all(one.get("stream") for one in stand.asked)
    (turn.design.folder / "files").rmdir()
    monkeypatch.setattr(api_key, "SKETCHER", "")
    key.work(Turn(None, turn.designs, turn.design, turn.plugins, "Again"), How())  # type: ignore[arg-type]
    assert all(one.get("stream") for one in stand.asked)
