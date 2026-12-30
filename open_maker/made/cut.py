"""The files to cut a machine from, out of what somebody said about its parts: ``/api/designs/<design>/<number>/cut.zip``, and the same list for the AI."""

from __future__ import annotations

import re
import threading
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any

from ..brought import files_of
from ..designs import Design, Designs, Version
from ..engine import Engine
from ..engine.cutting import Shape
from ..engine.errors import MakerError
from ..files import file_name
from ..parts import cutting
from ..parts.cutting import Piece
from ..parts.page import saved_as
from .drawn import DRAWN, exact, numbered
from .weigh import weighed

ASKED = re.compile(r"/api/designs/([a-z0-9-]+)/(\d+)/cut\.zip\Z")
NEVER_CUT = ("bought", "printed", "other")
IN_MEMORY = 4000  # parts, of which one is a few kilobytes

TOOL: dict[str, Any] = {
    "name": "cut_list",
    "description": "What has to be cut for the shown version, of parts out of STEP files and of named parts that you drew, from which material, in which sizes and how many, and what is left to do by hand afterwards. The person gets a DXF for each flat part and this list under Download, DXF. Say the materials first. It takes up to a minute the first time.",
    "input_schema": {"type": "object", "additionalProperties": False, "properties": {}},
}

_known: OrderedDict[tuple[str, int, int, int], Shape] = OrderedDict()
_lock = threading.Lock()
_one = threading.Lock()  # whoever presses twice waits for the first one


def _shapes(files: dict[str, Path], parts: list[tuple[str, int]]) -> dict[tuple[str, int], Shape]:
    """A STEP file never changes once it is here, so what a part of it is holds."""

    marks = {}
    for name, file in files.items():
        seen = file.stat()
        marks[name] = str(file), seen.st_size, seen.st_mtime_ns
    with _one:
        with _lock:
            missing = [part for part in parts if (*marks[part[0]], part[1]) not in _known]
        found = cutting.shapes_of(files, missing) if missing else {}
        with _lock:
            for (name, number), shape in found.items():
                if shape.why != "stuck":  # another time the computer may be less busy
                    _known[*marks[name], number] = shape
            whole = {part: found[part] if part in found else _known[*marks[part[0]], part[1]] for part in parts}
            while len(_known) > IN_MEMORY:
                _known.popitem(last=False)
    return whole


def to_cut(designs: Designs, design: Design, version: Version, engine: Engine | None = None) -> tuple[list[Piece], dict[tuple[str, int], Shape], bool]:
    """All parts, what each of them is, and whether somebody has said the materials. Those out of STEP files, and the named parts that the
    program drew itself: for these ``engine`` draws the version once more, the first time, to have their exact shapes (``drawn.py``)."""

    found = weighed(design, version, designs.triangles(design, version))
    mixed, beside = {one.whose for one in found.pieces if one.file}, Counter[int]()  # a named part with parts of a file in it, and what was drawn beside them

    def which(one: Any) -> tuple[str, int]:
        if one.file:
            return one.file, one.number
        beside[one.whose] += one.whose in mixed
        return DRAWN, numbered(one.whose, beside[one.whose])

    many = Counter((*which(one), one.name, one.whose, (one.row or {}).get("material", ""), (one.row or {}).get("how", "")) for one in found.pieces)
    if not version.parts:  # a design in one piece is its only part
        pieces = [Piece(DRAWN, 1, design.title, design.title, 1, "", "")]
    else:
        pieces = [Piece(file, number, name, found.parts[whose].name, count, material, how) for (file, number, name, whose, material, how), count in many.items()]
    if not pieces:
        raise MakerError(404, "nothing_to_cut", "This design has nothing that could be cut.")
    find = files_of(design)
    parts = sorted({(one.file, one.number) for one in pieces if one.how not in NEVER_CUT})
    return pieces, _shapes({name: exact(design, version, engine) if name == DRAWN else find(name) for name in {file for file, _ in parts}}, parts) if parts else {}, found.version is not None


def answer(designs: Designs, path: str, engine: Engine | None = None) -> tuple[str, bytes, dict[str, str]] | None:
    asked = ASKED.match(path)
    if not asked:
        return None
    design = designs.open(asked[1])
    version = designs.version(design, int(asked[2]))
    pieces, shapes, _ = to_cut(designs, design, version, engine)
    return "application/zip", cutting.packed(pieces, shapes, design.title), saved_as(file_name(f"{design.title} to cut", version.number, "zip"))


def use(designs: Designs, design: Design, version: Version, engine: Engine | None = None) -> str:
    """The list for the AI: short, without the names of files."""

    pieces, shapes, said = to_cut(designs, design, version, engine)
    rows = cutting.cut_list(pieces, shapes)
    lines = [] if said else ["Nobody has said the materials yet, so what is bought and what is cut was guessed from the shapes alone. Say them with `materials` first."]
    for row in rows:
        size = f"{row['thickness_mm']:g} mm, {' x '.join(f'{side:g}' for side in row['size_mm'])}" if row["kind"] == "sheet" else f"{row['section']}, {row['length_mm']:g} long" if row["kind"] in ("tube", "bar") else ""
        lines.append("; ".join(str(one) for one in (f"{row['kind']}: {row['count']} x {row['name']}", row["material"], size, *row["work"], row["note"]) if one))
    return "\n".join(lines)
