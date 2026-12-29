"""What an AI wants to have worked out. It is read with care, as all that an AI says."""

from __future__ import annotations

import math
import re
from typing import Any

from ..engine.errors import MakerError
from ..engine.geometry import is_number
from ..made.said import word
from .formula import TAKES, Odd, tree_of

TITLE, SAYS, LABEL, UNIT, NOTE = 60, 240, 40, 12, 200
MOST_INPUTS, MOST_RESULTS, MOST_LINES, MOST_NOTES = 8, 10, 3, 6
LARGEST, MOST_STOPS, FINEST = 1e12, 100_000, 6
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,23}\Z")


def read(given: dict[str, Any]) -> dict[str, Any]:
    title, says = word(given.get("title")), word(given.get("says"))
    if not 1 <= len(title) <= TITLE or not 1 <= len(says) <= SAYS:
        raise odd(f"Give it a title of up to {TITLE} letters, and say in one sentence which question it answers, in up to {SAYS}.")
    moved, wanted = _rows(given, "inputs", MOST_INPUTS), _rows(given, "results", MOST_RESULTS)
    names = _names([*moved, *wanted])
    inputs = [_input(one, name) for one, name in zip(moved, names, strict=False)]
    results = [_result(one, name, names[:at], names[at + 1 :]) for at, (one, name) in enumerate(zip(wanted, names[len(moved) :], strict=True), len(moved))]
    return {"title": title, "says": says, "inputs": inputs, "results": results, "plot": _plot(given.get("plot"), inputs, results), "notes": _notes(given.get("notes"))}


def _rows(given: dict[str, Any], what: str, most: int) -> list[dict[str, Any]]:
    said = given.get(what)
    if not isinstance(said, list) or not 1 <= len(said) <= most or not all(isinstance(one, dict) for one in said):
        raise odd(f"{what} is a list of 1 to {most}.")
    return said


def _names(rows: list[dict[str, Any]]) -> list[str]:
    found: list[str] = []
    for one in rows:
        name = one.get("name")
        if not isinstance(name, str) or not _NAME.match(name) or name in TAKES or name == "pi" or any(name.casefold() == other.casefold() for other in found):
            shown = word(name)[:40]
            raise odd(f"Each input and each result needs a name of its own for the formulas, such as arm_mm: letters, digits and _, a letter first, up to 24. “{shown}” isn't one, or is taken, or is a word of the formulas.")
        found.append(name)
    return found


def _label(one: dict[str, Any], name: str) -> str:
    label = word(one.get("label"))
    if not 1 <= len(label) <= LABEL:
        raise odd(f"“{name}” needs a label of up to {LABEL} letters, as the person reads it, such as “Length of the arm”.")
    return label


def _input(one: dict[str, Any], name: str) -> dict[str, Any]:
    label = _label(one, name)
    value, least, most = (_amount(one.get(what)) for what in ("value", "min", "max"))
    if value is None or least is None or most is None or not least < most or not least <= value <= most:
        raise odd(f"“{label}”: value, min and max are numbers up to {LARGEST:g}, min is less than max, and value lies between them.")
    step = _usual_step(least, most) if one.get("step") is None else _amount(one["step"])
    if step is None or not 0 < step <= most - least or (most - least) / step > MOST_STOPS:
        raise odd(f"“{label}”: step is more than nothing, no more than from min to max, and so that the slider has no more than {MOST_STOPS} stops.")
    if any(round(side, FINEST) != side for side in (value, least, most, step)):
        raise odd(f"“{label}”: its numbers have up to {FINEST} digits behind the point. Take a smaller unit, such as mm for m.")
    return {"name": name, "label": label, "value": value, "min": least, "max": most, "step": step, "unit": word(one.get("unit"))[:UNIT]}


def _amount(said: Any) -> float | None:
    return float(said) if is_number(said) and abs(said) <= LARGEST else None


def _usual_step(least: float, most: float) -> float:
    """About a hundredth of the way, as a round number: 1, 2 or 5 times a power of ten."""

    far = (most - least) / 100
    ten = 10.0 ** math.floor(math.log10(far))
    return max(10.0**-FINEST, round(next(times * ten for times in (1, 2, 5, 10) if times * ten >= far * 0.999), FINEST))


def _result(one: dict[str, Any], name: str, known: list[str], later: list[str]) -> dict[str, Any]:
    label = _label(one, name)
    try:
        tree = tree_of(one.get("formula"), known, later)
    except Odd as exc:
        raise odd(f"The formula of “{label}” {exc}") from None
    digits = one.get("digits")
    if digits is not None and not (is_number(digits) and digits == int(digits) and 0 <= digits <= FINEST):
        raise odd(f"“{label}”: digits is how many stand behind the point, from 0 to {FINEST}. Without it there are three telling digits.")
    return {"name": name, "label": label, "formula": word(one["formula"]), "tree": tree, "unit": word(one.get("unit"))[:UNIT], "digits": None if digits is None else int(digits), "good": _good(one.get("good"), label)}


def _good(said: Any, label: str) -> dict[str, float | None] | None:
    if said is None:
        return None
    least, most = (said.get(what) for what in ("min", "max")) if isinstance(said, dict) else (None, None)
    if (least is None and most is None) or not all(side is None or is_number(side) for side in (least, most)) or (least is not None and most is not None and least > most):
        raise odd(f"“{label}”: good is {{\"min\": number}}, {{\"max\": number}} or both, and min is no more than max.")
    return {"min": None if least is None else float(least), "max": None if most is None else float(most)}


def _plot(said: Any, inputs: list[dict[str, Any]], results: list[dict[str, Any]]) -> dict[str, Any] | None:
    if said is None:
        return None
    x, y = (said.get("x"), said.get("y")) if isinstance(said, dict) else (None, None)
    y = [y] if isinstance(y, str) else y
    units = {one["name"]: one["unit"] for one in results}
    if not any(x == one["name"] for one in inputs) or not isinstance(y, list) or not 1 <= len(y) <= MOST_LINES or not all(isinstance(name, str) and name in units for name in y) or len(set(y)) < len(y):
        raise odd(f"plot is {{\"x\": the name of one input, \"y\": the names of 1 to {MOST_LINES} results}}.")
    if len({units[name] for name in y}) > 1:
        raise odd("The results in a plot stand on one scale, so they need the same unit. Leave one out, or give no plot.")
    return {"x": x, "y": y}


def _notes(said: Any) -> list[str]:
    said = [] if said is None else said
    if not isinstance(said, list) or len(said) > MOST_NOTES or not all(isinstance(one, str) for one in said):
        raise odd(f"notes is a list of up to {MOST_NOTES} short sentences.")
    return [word(one)[:NOTE] for one in said if word(one)]


def odd(message: str) -> MakerError:
    return MakerError(422, "bad_sum", message)
