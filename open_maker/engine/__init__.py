"""Draws a design. This file is all that the rest of Open Maker knows about how that is done.

An engine takes a program and its sizes, and gives back a :class:`Drawing`, or raises a ``MakerError`` in words that a
person and an AI can act on. It knows nothing of AIs, pages or folders, and nobody who asks it for a drawing knows which
engine it is. There is one so far, :mod:`native`: build123d in a box that macOS locks.

Whatever an engine runs, it runs inside a locked box. One that has no box on this computer says so in ``why_not`` and
draws nothing.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

from .errors import MakerError
from .stl import Triangle

if TYPE_CHECKING:
    from ..parts.named import Part


class Drawing(NamedTuple):
    program: str
    schema: dict[str, dict[str, float | str]]  # the sizes that a person may change: value, min, max, step, label
    sizes: dict[str, float]  # the values it was drawn with
    triangles: Sequence[Triangle]  # one closed solid, or several parts one after the other, in millimetres, Z up
    stl: bytes
    notes: tuple[str, ...]  # what the engine did differently from what was asked
    parts: tuple[Part, ...] = ()  # only when the program names several. Each is a closed solid of its own
    changed: bytes = b""  # the parts of a STEP file that the program gave another shape, exactly, as the parts of a file are kept (box/real.py)


class Rough(NamedTuple):
    """What is on the screen while somebody moves a slider."""

    triangles: Sequence[Triangle]
    parts: list[dict[str, Any]] = []  # noqa: RUF012 - nobody changes it. What the program says of its parts, as ``parts/named.py`` reads it


def never() -> bool:
    return False


Files = Callable[[str], Path]  # for the name of a STEP file that a design has: where its parts lie
OUTLINE = "outline/"  # before the name of a flat drawing, an SVG or a DXF file: where its shapes lie

CHANGED = "changed/"  # what a real part with another shape has in place of its file's name, with the checksum of what was kept behind it


def changed_name(content: bytes) -> str:
    return CHANGED + hashlib.sha256(content).hexdigest()[:20]


def no_files(name: str) -> Path:
    raise MakerError(422, "no_file", f"This design has no file “{name}”, so there are no parts to take from it.")


class Engine(Protocol):
    id: str

    @property
    def at_work(self) -> bool: ...

    def why_not(self) -> str | None:
        """Why it can't draw on this computer, or ``None`` when it can."""

    def draw(self, program: Any, sizes: Any = None, stopped: Callable[[], bool] = never, files: Files = no_files) -> Drawing:
        """``sizes``: only those that differ from the program's own. ``stopped`` is asked again and again while it draws. ``files``: where the parts of a STEP file are that the program takes."""

    def step(self, program: Any, sizes: Any, name: str, files: Files = no_files) -> bytes:
        """The same shape once more, as a STEP file. ``name`` stands in it, in plain letters."""

    def exact(self, program: Any, sizes: Any, files: Files = no_files) -> bytes:
        """The same shape once more, kept as exactly as the parts of a STEP file are: each named part that the program drew itself, by the number of its place from 1."""

    def rough(self, program: Any, sizes: dict[str, Any], newer: Callable[[], bool] = never, files: Files = no_files) -> Rough | None:
        """The same shape sooner and less finely, while somebody moves a slider. It is looked at and never kept.

        ``newer``: whether other sizes are wanted by now. Then it may give up, and says so with ``None``.
        """

    def soon(self) -> None:
        """Somebody is about to draw. A chance to get ready; it may do nothing."""

    def close(self) -> None:
        """End whatever is still running."""
