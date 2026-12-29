"""``sums.json`` beside a version: the calculators that an AI has set up for it. A version without one shows those of the last one before it."""

from __future__ import annotations

import itertools
from typing import Any

from ..designs import FORMAT, Design, Designs, as_json, inside
from ..words import understood

FILE = "sums.json"
MOST = 12


def written(design: Design, number: int) -> tuple[int, list[dict[str, Any]]] | None:
    for one in sorted((version["number"] for version in design.versions if version["number"] <= number), reverse=True):
        try:
            said = understood(inside(design.folder, str(one), FILE).read_text(encoding="utf-8"))["sums"]
            if isinstance(said, list) and said and all(isinstance(each, dict) and type(each.get("id")) is int for each in said):
                return one, said
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def keep(designs: Designs, design: Design, number: int, new: dict[str, Any]) -> list[dict[str, Any]]:
    """One with the same title takes the place of the one before. Those of an older version stay with that one."""

    before = written(design, number)
    mine = before[1] if before and before[0] == number else []
    taken = {one["id"]: one.get("title") for one in mine}
    # The one that it replaces gives it its number, so that it stays open on the page.
    new["id"] = next((one for one, title in taken.items() if title == new["title"]), None) or next(one for one in itertools.count(1) if one not in taken)
    sums = [*(one for one in mine if one.get("title") != new["title"]), new][-MOST:]
    designs.keep_with(design, number, FILE, as_json({"format": FORMAT, "sums": sums}))
    return sums
