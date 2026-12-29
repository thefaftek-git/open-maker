"""``tests.json`` beside a version, and for each test a file with the surface and its stresses. A version without them shows those of the last one before it."""

from __future__ import annotations

from typing import Any

from ..designs import FORMAT, Design, Designs, as_json, inside
from ..words import understood

FILE = "tests.json"
MOST = 12


def surface(number: int) -> str:
    return f"test-{number}.bin"


def written(design: Design, number: int) -> tuple[int, list[dict[str, Any]]] | None:
    for one in sorted((version["number"] for version in design.versions if version["number"] <= number), reverse=True):
        try:
            said = understood(inside(design.folder, str(one), FILE).read_text(encoding="utf-8"))["tests"]
            if isinstance(said, list) and said and all(isinstance(test, dict) and type(test.get("id")) is int for test in said):
                return one, said
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def keep(designs: Designs, design: Design, number: int, test: dict[str, Any], content: bytes) -> list[dict[str, Any]]:
    """One with the same title takes the place of the one before. Those of an older version stay with that one."""

    before = written(design, number)
    tests = [one for one in before[1] if one.get("title") != test["title"]] if before and before[0] == number else []
    old = {one["id"] for one in (before[1] if before and before[0] == number else [])}
    test["id"] = next(one for one in range(1, 1000) if one not in old)
    tests = [*tests, test][-MOST:]
    designs.keep_with(design, number, surface(test["id"]), content)
    designs.keep_with(design, number, FILE, as_json({"format": FORMAT, "tests": tests}))
    return tests
