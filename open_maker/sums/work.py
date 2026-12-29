"""A calculator is reckoned before it is kept: at its start values, where every result has to be a number, and at the ends of every slider, where the AI is told what isn't one."""

from __future__ import annotations

import itertools
from collections.abc import Iterator
from typing import Any

from ..designs import Design, Designs, Version
from .formula import Cannot, reckon
from .kept import keep
from .said import odd

WHY = {
    "divided": "it divides by nothing",
    "outside": "there is no such number, as with a root or a logarithm of less than nothing, an asin or acos of more than 1, or a power of less than nothing that isn't whole",
    "endless": "it gets larger than a number can be",
    "needs": "a result before it gives no number",
}


def reckoned(results: list[dict[str, Any]], values: dict[str, float]) -> list[float | str]:
    """Each result with these inputs, one after the other: its number, or why there is none (``formula.Cannot``)."""

    known, found = dict(values), []
    for one in results:
        try:
            known[one["name"]] = reckon(one["tree"], known)
            found.append(known[one["name"]])
        except Cannot as exc:
            found.append(exc.why)
    return found


def fine(result: dict[str, Any], number: float) -> bool | None:
    """Whether the number is inside of what is good. ``None``: nobody has said what is."""

    good = result["good"]
    return None if good is None else (good["min"] is None or number >= good["min"]) and (good["max"] is None or number <= good["max"])


def set_up(designs: Designs, design: Design, version: Version, asked: dict[str, Any]) -> dict[str, Any]:
    inputs, results = asked["inputs"], asked["results"]
    figures = []
    for one, number in zip(results, reckoned(results, {one["name"]: one["value"] for one in inputs}), strict=True):
        if isinstance(number, str):
            raise odd(f"“{one['label']}” gives no number at the start values: {WHY[number]}. Change its formula or the start values.")
        figures.append({**one, "value": number, "fine": fine(one, number)})
    weak: dict[str, str] = {}
    for values, where in _ends(inputs):
        for one, number in zip(results, reckoned(results, values), strict=True):
            if isinstance(number, str) and number != "needs" and one["name"] not in weak:
                weak[one["name"]] = f"“{one['label']}” gives no number with {where}: {WHY[number]}."
    keep(designs, design, version.number, {key: asked[key] for key in ("title", "says", "inputs", "results", "plot", "notes")})
    return {"title": asked["title"], "version": version.number, "figures": figures, "weak": [weak[one["name"]] for one in results if one["name"] in weak]}


def _ends(inputs: list[dict[str, Any]]) -> Iterator[tuple[dict[str, float], str]]:
    """First one slider at an end and the others as they begin, which is said in few words. Then all of them at their ends, each way round."""

    start = {one["name"]: one["value"] for one in inputs}
    for one, end in itertools.product(inputs, ("min", "max")):
        yield {**start, one["name"]: one[end]}, _at(one, end)
    for ends in itertools.product(("min", "max"), repeat=len(inputs)):
        yield {one["name"]: one[end] for one, end in zip(inputs, ends, strict=True)}, ", ".join(_at(one, end) for one, end in zip(inputs, ends, strict=True))


def _at(one: dict[str, Any], end: str) -> str:
    return f"{one['label']} at {one[end]:g}{' ' + one['unit'] if one['unit'] else ''}"
