"""The exact shapes of what a version's program drew itself, kept beside it as the parts of a STEP file are kept.

A drawing is triangles. Whoever loads a part or cuts it from a sheet needs its true surfaces, so the version is drawn once more the first
time somebody asks, and what comes out stays beside it: each named part of the design by the number of its place from 1, a design in
one piece as part 1. Parts that are made of parts of a STEP file aren't in it: those lie with their file.
"""

from __future__ import annotations

from pathlib import Path

from ..brought import files_of
from ..designs import Design, Version, is_link, write
from ..engine import Engine
from ..engine.errors import MakerError

DRAWN = "drawn.real"


def exact(design: Design, version: Version, engine: Engine | None) -> Path:
    """Where they lie. ``engine``: draws the version once more if they aren't there yet."""

    kept = version.folder / DRAWN
    if is_link(kept):
        raise MakerError(409, "a_link", "The exact shapes of this version are a link that leads somewhere else.")
    if not kept.is_file():
        if engine is None or not version.ours:
            raise MakerError(422, "no_exact", "The exact shape of this part isn't there, and this version can't be drawn once more to have it. Draw the design anew.")
        write(kept, engine.exact(version.code, version.sizes, files_of(design)))
    return kept
