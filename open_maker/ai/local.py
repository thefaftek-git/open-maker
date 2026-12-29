"""Asks a model on this computer, or on another one of yours: through a server that speaks the Messages API as Anthropic's does.

llama.cpp's server, LM Studio, Ollama and vLLM do. It gets what Anthropic would get, without a key and without what only Claude takes:
how hard to think, and what to keep ready for the next question. Nothing goes to anybody else, and nothing through a proxy.

Such a model reads less at once than Claude. So its own thinking is not sent back to it, and when it says that it sees no pictures
it gets none from then on, with a sentence in their place.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from functools import partial
from typing import Any

from ..engine.errors import MakerError
from ..plugins import Plugins
from ..settings import Settings
from ..turn import TOOLS, Turn
from . import always, instructions
from .api_key import MAX_MESSAGES, MAX_STEPS, _heard
from .claude_code import _content
from .models import MOST, How, model

MAX_TOKENS = 16_000  # of one answer. A program of a design is a few thousand
LOADS_IN = 900.0  # seconds that the first word may take
NO_PICTURE = "There is a picture of it, which this model can't see."
ADDRESS = re.compile(r"https?://[A-Za-z0-9._\-\[\]:]{1,200}(/[A-Za-z0-9._~\-/]{0,200})?\Z")
_SEES_NONE = re.compile(r"image|multimodal|mmproj|vision", re.IGNORECASE)
_TOO_LONG = re.compile(r"context|too long|too many tokens|exceed", re.IGNORECASE)


class LocalModel:
    id = "local"

    def __init__(self, settings: Settings, plugins: Plugins) -> None:
        self.settings, self.plugins = settings, plugins
        self._talks: OrderedDict[str, tuple[str, list[dict[str, Any]]]] = OrderedDict()
        self._blind: set[str] = set()  # servers whose model said that it sees no pictures
        self._lock = threading.Lock()

    def address(self) -> str:
        """Where its server is, as somebody wrote it in the settings. With or without the /v1 that many write behind it."""

        return str(self.settings.get("local_address") or "").strip().rstrip("/").removesuffix("/v1")

    def _client(self, seconds: float | None = None) -> Any:
        import anthropic
        import httpx2

        # Straight there: a proxy that this computer uses for the internet has nothing to do with a model at home. Anthropic's own
        # client would take one from the system all the same, so it is a plain one. A large model may take minutes to load.
        straight = httpx2.Client(trust_env=False, follow_redirects=True, timeout=httpx2.Timeout(seconds or LOADS_IN, connect=10.0))
        return anthropic.Anthropic(api_key="none", base_url=self.address(), max_retries=0, http_client=straight)

    def models(self) -> list[dict[str, Any]]:
        """Which ones the server has. The first is the one that answers when nobody chose."""

        import anthropic
        import httpx2

        if not self.address():
            return []
        try:
            names = [str(row.id) for row in self._client(15).models.list() if getattr(row, "id", None)]
        except (anthropic.APIError, httpx2.TransportError, AttributeError, TypeError, ValueError):
            return []
        found = [model(name, name) for name in dict.fromkeys(names)][:MOST]
        return [{**found[0], "id": ""}, *found] if found else []

    def work(self, turn: Turn, how: How) -> None:
        import anthropic
        import httpx2

        address, client = self.address(), self._client()
        knows = turn.designs.knows()
        told, own = instructions(self.plugins, knows), always(knows)
        try:
            self._loop(client, told, own, turn, how.model or self._first())
        except (anthropic.APIError, httpx2.TransportError) as exc:
            if turn.stopped:
                return
            if _is_too_long(exc):
                with self._lock:
                    self._talks.pop(turn.design.id, None)  # the next message begins anew, with where the design stands
            raise _why(exc, address) from exc

    def _first(self) -> str:
        return next((one["id"] for one in self.models() if one["id"]), "local")

    def _loop(self, client: Any, told: str, own: str, turn: Turn, name: str) -> None:
        import anthropic

        address = self.address()
        with self._lock:
            before, messages = self._talks.pop(turn.design.id, ("", []))
        told_to = f"{address}\n{name}\n{told}"
        if before != told_to or len(messages) > MAX_MESSAGES:
            messages = []
        messages.append({"role": "user", "content": _content(turn, whole=not messages)})
        tools = [{"name": tool["name"], "description": tool["description"], "input_schema": tool["input_schema"]} for tool in TOOLS]
        for _step in range(MAX_STEPS):
            answer, begun = None, False
            for sees in (address not in self._blind, False):
                ask = partial(client.messages.stream, model=name, max_tokens=MAX_TOKENS, system=told, tools=tools, messages=messages if sees else _without_pictures(messages))
                try:
                    for piece in _heard(ask, turn):
                        if isinstance(piece, str):
                            turn.text(piece if begun or not turn.said else "\n\n" + piece)
                            begun = True
                        else:
                            answer = piece
                    break
                except anthropic.APIStatusError as exc:
                    if not sees or begun or not _has_pictures(messages) or not _SEES_NONE.search(_said(exc)):
                        raise
                    self._blind.add(address)  # and the same question once more, in words only
            if turn.stopped or answer is None:
                return
            if answer.stop_reason == "max_tokens":
                raise MakerError(502, "cut_off", "The model's answer reached its longest length before it was finished, so nothing of it was used. Ask for less at once.")
            said = [block.model_dump(exclude_none=True) for block in answer.content if block.type in ("text", "tool_use")]
            if not said:
                raise MakerError(502, "no_answer", "The model gave no answer. Send it again, or try another model.")
            messages.append({"role": "assistant", "content": said})
            calls = [block for block in answer.content if block.type == "tool_use"]
            if calls:
                messages.append({"role": "user", "content": [_result(block.id, turn.use(block.name, block.input)) for block in calls]})
            if not calls or turn.questions:
                with self._lock:
                    self._talks[turn.design.id] = (told_to, messages)
                    while len(self._talks) > 8:
                        self._talks.popitem(last=False)
                return
        raise MakerError(502, "too_many_steps", "It took too many steps and was stopped. Send a message to go on.")


def checked(address: str) -> str:
    """An address as it may be saved: of a server, and nothing more."""

    address = address.strip()
    if address and not ADDRESS.match(address):
        raise MakerError(422, "bad_address", "This is no address of a server. It looks like http://127.0.0.1:8080, with http:// or https:// in front.")
    return address


def _result(call: str, answer: Any) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": answer.text}]
    if answer.picture:
        content.append({"type": "image", "source": {"type": "base64", "media_type": answer.picture.media_type, "data": answer.picture.data}})
    return {"type": "tool_result", "tool_use_id": call, "content": content, "is_error": answer.failed}


def _has_pictures(messages: list[dict[str, Any]]) -> bool:
    return any(_is_picture(inner) for message in messages for block in _blocks(message) for inner in (block, *_blocks(block)))


def _without_pictures(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same conversation for a model that sees none: a sentence stands where each picture was."""

    def plain(blocks: list[Any]) -> list[Any]:
        return [{"type": "text", "text": NO_PICTURE} if _is_picture(block) else {**block, "content": plain(block["content"])} if isinstance(block, dict) and isinstance(block.get("content"), list) else block for block in blocks]

    return [{**message, "content": plain(message["content"])} if isinstance(message.get("content"), list) else message for message in messages]


def _blocks(some: Any) -> list[Any]:
    return some["content"] if isinstance(some, dict) and isinstance(some.get("content"), list) else []


def _is_picture(block: Any) -> bool:
    return isinstance(block, dict) and block.get("type") == "image"


def _said(exc: Any) -> str:
    """What the server wrote about it. Each of them has its own way to say it."""

    body = getattr(exc, "body", None)
    error = body.get("error") if isinstance(body, dict) else None
    said = error.get("message") if isinstance(error, dict) else error if isinstance(error, str) else body.get("message") if isinstance(body, dict) else body if isinstance(body, str) else None
    return " ".join(str(said or "").split())[:400]


def _is_too_long(exc: Any) -> bool:
    return getattr(exc, "status_code", 0) in (400, 413, 422, 500) and bool(_TOO_LONG.search(_said(exc)))


def _why(exc: Any, address: str) -> MakerError:
    """What went wrong, in words that say what to do. There is no key and no bill here, only a server of one's own."""

    import anthropic

    if isinstance(exc, anthropic.APITimeoutError):
        return MakerError(502, "offline", f"The model at {address} took too long to answer. Is it still loading? Send it again in a minute.")
    if isinstance(exc, anthropic.APIConnectionError):
        return MakerError(502, "offline", f"The model at {address} could not be reached. Is its server running, and is the address in the settings right?")
    if not isinstance(exc, anthropic.APIStatusError):
        return MakerError(502, "broke_off", "The connection to the model broke off in the middle of the answer. Send it again.")
    said = _said(exc)
    if _is_too_long(exc):
        return MakerError(422, "too_long", f"This is more than the model can read at once. Start its server with a longer context: Open Maker's own words and tools take about 16,000 tokens, and a large STEP file many more. Your next message begins anew with where the design stands.{f' The server says: {said[:200]}' if said else ''}")
    if exc.status_code == 404 and not said:
        return MakerError(409, "not_this_kind", f"The server at {address} has no Messages API as Anthropic's (/v1/messages). Newer versions of llama.cpp's server, LM Studio and Ollama have it.")
    if exc.status_code in (401, 403):
        return MakerError(409, "wants_a_key", f"The server at {address} wants a key, and Open Maker sends none to a model of your own. Start it without one, or reach it only from this computer.")
    return MakerError(502, "api_failed", f"The model's server didn't take this. It says: {said[:300]}" if said else f"The model's server didn't take this, and gave no reason ({exc.status_code}).")
