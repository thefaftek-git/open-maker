"""Asks a locked box which parts of STEP files are flat plates, tubes or bars (``box_reading/flat.py``), and believes nothing of what it says.

What comes back is numbers and a few known words. A drawing is only taken when each of its loops is closed, when its holes lie in its outline,
and when its area times the thickness is at least as much as the part has.
"""

from __future__ import annotations

import contextlib
import json
import math
import shutil
import tempfile
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from ..parts import drawing
from ..words import understood
from . import box
from .geometry import is_number
from .reading import AT_THE_SAME_TIME, MODEL_MEMORY, SCRIPTS, Unreadable, _left, _run_in_python

Part = tuple[str, int]  # the name of the file, and the number of the part in it
FARTHEST = 100_000.0  # millimetres
MOST_PIECES, MOST_NUMBERS, MOST_WORK = 40_000, 2_000_000, 3000
IN_ONE_BOX = 12  # parts, before it is worth to open another box: that takes a second
OPEN = 0.005  # so far apart two ends may be that belong together
WORKS = ("across", "blind", "chamfer", "counterbore", "countersink", "dimple", "groove", "mitre", "other", "pocket", "rounded", "slope", "step", "turned")
FORMS = ("round", "rectangular", "hex", "angle", "profile")
WHY = ("bent", "bodies", "intricate", "open", "shape", "stuck", "unsure")


class Work(NamedTuple):
    """What is left to do after a straight cut. Sizes in millimetres."""

    what: str  # one of WORKS
    side: str  # A, B, or none when it is reached from neither. Of a tube or bar: the end, B is where it begins
    deep: float
    at: tuple[float, float]
    size: tuple[float, float]
    low: float  # above side B
    high: float
    d: float = 0.0  # across, where it is round
    to: float = 0.0  # and where it ends, or how wide a chamfer is
    long: float = 0.0
    walls: int = 1  # that a hole from the side goes through
    through: bool = False
    angle: float = 0.0  # degrees
    slant: float = 0.0  # degrees between a hole from the side and the sheet


class Plate(NamedTuple):
    thick: float
    size: tuple[float, float]
    area: float
    wide: float  # how wide the material is on average between holes and outline
    cut: list[list[list]]  # loops, the outline first. See parts/drawing.py
    other: list[list]  # edges that are not cut through
    work: tuple[Work, ...]
    gone: float  # mm³ that come off after cutting


class Stock(NamedTuple):
    """A piece of a tube or bar."""

    long: float
    form: str  # one of FORMS
    across: tuple[float, ...]  # its diameter, its two sides, across the flats of a hex, or the two sides and the thickness of an angle
    wall: float  # 0 when it isn't hollow
    corner: float
    bores: tuple[float, ...]  # diameters of the holes that run all along it
    hollows: int  # what else runs all along it
    area: float
    share: float  # of the walls that such a piece would have, how much is really there
    work: tuple[Work, ...]
    gone: float


class Shape(NamedTuple):
    mm3: float = 0.0
    flat: Plate | None = None
    long: Stock | None = None
    why: str = ""  # one of WHY, when it is neither
    thick: float = 0.0  # when it isn't flat, but has the same thickness everywhere, like a bent sheet
    size: tuple[float, ...] = ()
    many: int = 1  # bodies in it


def look(files: Mapping[str, Path], parts: Sequence[Part]) -> dict[Part, Shape]:
    """What these parts are. ``files``: where the parts of each STEP file lie (``.real``). Each part is there afterwards, if need be with a ``why``."""

    asked = list(dict.fromkeys(part for part in parts if part[0] in files))
    found: dict[Part, Shape] = {part: Shape(why="unsure") for part in parts}
    if box.why_not() is not None or not asked:
        return found
    many = min(AT_THE_SAME_TIME, 1 + len(asked) // IN_ONE_BOX)

    def some(left: list[int]) -> None:
        while left:
            done, stuck = _look(files, [(at, asked[at]) for at in left])
            for at, shape in done.items():
                found[asked[at]] = shape
            if stuck is not None:
                found[asked[stuck]] = Shape(why="stuck")
            if not done and stuck is None:
                return
            left = [at for at in left if at not in done and at != stuck]

    with ThreadPoolExecutor(many) as each:
        list(each.map(some, [list(range(start, len(asked), many)) for start in range(many)]))
    return found


def _look(files: Mapping[str, Path], parts: list[tuple[int, Part]]) -> tuple[dict[int, Shape], int | None]:
    """What one box finds out, until it is through or gets stuck: and on which one."""

    needed = {file for _, (file, _) in parts}
    with tempfile.TemporaryDirectory(prefix="open-maker-", ignore_cleanup_errors=box.WINDOWS) as folder:
        root = Path(folder).resolve()
        script, lines = shutil.copy(SCRIPTS / "flat.py", root / "flat.py"), root / "lines"
        shutil.copy(SCRIPTS.parent / "parts" / "drawing.py", root / "drawing.py")
        there = {name: str(shutil.copyfile(file, root / f"file{at}")) for at, (name, file) in enumerate(files.items()) if name in needed}
        (root / "job").write_text(json.dumps({"files": there, "parts": parts}), encoding="utf-8")
        with contextlib.suppress(Unreadable):
            _run_in_python([str(script), str(root / "job")], root, box.REAL_SECONDS, MODEL_MEMORY // 4, lines)
        done: dict[int, Shape] = {}
        begun, asked = None, {at for at, _ in parts}
        for line in _left(lines).splitlines():
            with contextlib.suppress(ValueError, KeyError, TypeError, IndexError):
                one = understood(line)
                if "begins" in one:
                    begun = one["begins"] if one["begins"] in asked else None
                elif one["number"] in asked:
                    done[one["number"]] = Shape(why="unsure")
                    done[one["number"]] = _shape(one["what"])
        return done, begun if begun not in done else None


# What came out of the box


def _need(so: bool) -> None:
    if not so:
        raise ValueError("The box said something that can't be.")


def _number(value: Any, least: float = -FARTHEST, most: float = FARTHEST) -> float:
    _need(is_number(value) and least <= value <= most)
    return float(value)


def _numbers(values: Any, many: int, least: float = -FARTHEST) -> tuple[float, ...]:
    _need(isinstance(values, list) and len(values) == many)
    return tuple(_number(value, least) for value in values)


def _one_of(value: Any, words: tuple[str, ...]) -> str:
    _need(isinstance(value, str) and value in words)
    return value


def _count(value: Any, most: int = 100_000) -> int:
    _need(type(value) is int and 0 <= value <= most)
    return value


def _shape(what: Any) -> Shape:
    if what["kind"] != "cut":
        why = what["why"] if what["kind"] == "other" else "unsure"
        return Shape(
            why=why if why in WHY else "unsure", mm3=_number(what.get("mm3", 0), 0, FARTHEST**3), thick=_number(what.get("thick", 0), 0),
            size=_numbers(what.get("size", [0.0] * 3), 3, 0), many=_count(what.get("many", 1)),
        )  # fmt: skip
    mm3 = _number(what["mm3"], 1e-9, FARTHEST**3)
    flat, long = (read(what[key], mm3) if key in what else None for key, read in (("flat", _plate), ("long", _stock)))
    return Shape(mm3, flat, long, "", _number(what.get("thick", 0), 0), _numbers(what["size"], 3, 0))


def _plate(what: Any, mm3: float) -> Plate:
    thick, area = _number(what["thick"], 1e-3), _number(what["area"], 1e-6, FARTHEST**2)
    size = _numbers(what["size"], 2, 1e-3)
    _need(isinstance(what["cut"], list) and 0 < len(what["cut"]) <= MOST_PIECES and isinstance(what["other"], list))
    left = [MOST_PIECES, MOST_NUMBERS]
    cut = [_loop(loop, left) for loop in what["cut"]]
    other = [_piece(piece, left) for piece in what["other"]]
    region = drawing.Region(cut)
    low, high = drawing.limits_of(region)
    outline = region.drawn[0]
    _need(region.outlines == 1 and region.depth[0] == 0 and abs(region.area - area) <= 1e-6 * area + 1e-3)
    _need(np.abs(low).max() < 0.01 and np.abs(high - size).max() < 0.01)
    _need(all(drawing.inside(outline, some).mean() > 0.9 for some in region.drawn[1:]))
    gone = area * thick - mm3
    _need(gone > -1e-3 * mm3)
    return Plate(thick, (size[0], size[1]), area, _number(what["wide"], 0), cut, other, _works(what["work"]), max(0.0, gone))


def _stock(what: Any, mm3: float) -> Stock:
    long, area, form = _number(what["long"], 1e-3), _number(what["area"], 1e-6, FARTHEST**2), _one_of(what["form"], FORMS)
    across = _numbers(what["across"], {"round": 1, "hex": 1, "angle": 3}.get(form, 2), 1e-3)
    _need(isinstance(what["bores"], list) and len(what["bores"]) <= MOST_WORK)
    gone = area * long - mm3
    _need(gone > -3e-3 * mm3)
    return Stock(
        long, form, across, _number(what["wall"], 0), _number(what["corner"], 0), _numbers(what["bores"], len(what["bores"]), 0), _count(what["hollows"]),
        area, _number(what["share"], 0), _works(what["work"]), max(0.0, gone),
    )  # fmt: skip


def _works(what: Any) -> tuple[Work, ...]:
    _need(isinstance(what, list) and len(what) <= MOST_WORK)
    return tuple(
        Work(
            _one_of(one["what"], WORKS), _one_of(one["side"], ("", "A", "B", "AB")), _number(one["deep"]), _pair(one["at"]), _pair(one["size"]),
            _number(one["low"]), _number(one["high"]), *(_number(one.get(key, 0), 0) for key in ("d", "to", "long")), _count(one.get("walls", 1)),
            one.get("through") is True, *(_number(one.get(key, 0), 0, 360) for key in ("angle", "slant")),
        )
        for one in what
    )  # fmt: skip


def _pair(value: Any) -> tuple[float, float]:
    a, b = _numbers(value, 2)
    return a, b


def _piece(piece: Any, left: list[int]) -> list:
    _need(isinstance(piece, list) and len(piece) > 3)
    left[0] -= 1
    left[1] -= len(piece)
    _need(min(left) >= 0)
    kind = _one_of(piece[0], ("l", "a", "c", "p"))
    _need(len(piece) % 2 == 1 and len(piece) >= 5 if kind == "p" else len(piece) == {"l": 5, "a": 6, "c": 4}[kind])
    numbers = [_number(value) for value in piece[1:]]
    if kind in "ac":
        _need(numbers[2] > 1e-6)
    if kind == "a":
        _need(1e-9 < abs(numbers[4]) < 2 * math.pi + 1e-6 and abs(numbers[3]) < 100)
    return [kind, *numbers]


def _loop(loop: Any, left: list[int]) -> list[list]:
    _need(isinstance(loop, list) and len(loop) > 0)
    pieces = [_piece(piece, left) for piece in loop]
    _need(pieces[0][0] == "c" if len(pieces) == 1 and pieces[0][0] != "p" else all(piece[0] != "c" for piece in pieces))
    for before, piece in zip([pieces[-1], *pieces], pieces, strict=False):
        _need(piece[0] == "c" or math.dist(drawing.ends_of(before)[1], drawing.ends_of(piece)[0]) < OPEN)
    return pieces
