"""``materials.json`` beside a version. A version without one takes that of the last one before it."""

from __future__ import annotations

from collections.abc import Sequence

from ..designs import FORMAT, Design, Designs, as_json, inside, write, writes
from ..engine.errors import MakerError
from ..words import understood
from .said import Row, read

FILE = "materials.json"


@writes
def keep(_designs: Designs, design: Design, number: int, rows: Sequence[Row]) -> None:
    write(design.folder / str(number) / FILE, as_json({"format": FORMAT, "made_of": rows}))


def written(design: Design, number: int) -> tuple[int, list[Row]] | None:
    """For which version somebody said it, and what. A damaged file is as good as none."""

    for one in sorted((version["number"] for version in design.versions if version["number"] <= number), reverse=True):
        try:
            return one, read(understood(inside(design.folder, str(one), FILE).read_text(encoding="utf-8"))["made_of"])
        except (OSError, ValueError, KeyError, TypeError, MakerError):
            continue
    return None
