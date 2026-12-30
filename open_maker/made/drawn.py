"""The exact shapes of what a version's program drew itself, kept beside it as the parts of a STEP file are kept.

A drawing is triangles. Whoever loads a part or cuts it from a sheet needs its true surfaces, so the version is drawn once more the first
time somebody asks, and what comes out stays beside it: each named part of the design by the number of its place from 1, a design in
one piece as part 1. Parts of a STEP file aren't in it: those lie with their file. What the program drew beside them in the same named
part is, each such thing with a number of its own (``numbered``).
"""

from __future__ import annotations

from pathlib import Path

from ..brought import files_of
from ..designs import Design, Version, is_link, write
from ..engine import Engine
from ..engine.errors import MakerError

DRAWN = "drawn-2.real"
BEFORE = "drawn.real"  # without what was drawn beside parts of a STEP file
BESIDE = 1000  # more named parts than a design may have (box/run_design.py)


def numbered(whose: int, beside: int = 0) -> int:
    """Of the named part in place ``whose``, from 0, when the program drew all of it. ``beside``: of what it drew beside parts of a
    STEP file there, the first, second, … such thing."""

    return (whose + 1) * BESIDE + beside if beside else whose + 1


def exact(design: Design, version: Version, engine: Engine | None) -> Path:
    """Where they lie. ``engine``: draws the version once more if they aren't there yet."""

    kept = version.folder / DRAWN
    if is_link(kept):
        raise MakerError(409, "a_link", "The exact shapes of this version are a link that leads somewhere else.")
    if not kept.is_file():
        if engine is None or not version.ours:
            raise MakerError(422, "no_exact", "The exact shape of this part isn't there, and this version can't be drawn once more to have it. Draw the design anew.")
        write(kept, engine.exact(version.code, version.sizes, files_of(design)))
        if not is_link(version.folder / BEFORE):
            (version.folder / BEFORE).unlink(missing_ok=True)
    return kept
