"""What an AI wants to have tested. It is read with care, as all that an AI says."""

from __future__ import annotations

import math
from typing import Any

from ..engine.errors import MakerError
from ..engine.geometry import is_number
from ..made.said import word

KINDS = ("fixed", "pin", "slides")
MOST_PLACES, TITLE, SAYS = 12, 60, 240
FARTHEST_MM, STRONGEST_N = 1e5, 1e7


def read(given: dict[str, Any]) -> dict[str, Any]:
    title, says, part = word(given.get("title")), word(given.get("says")), word(given.get("part"))
    if not 1 <= len(title) <= TITLE or not 1 <= len(says) <= SAYS:
        raise _odd(f"Give it a title of up to {TITLE} letters, and say in one sentence what is tested, in up to {SAYS}.")
    if not part or len(part) > 300:
        raise _odd("part is the name of one part, as it stands in the STEP file.")
    between = given.get("pressed_between")
    holds, loads = _list(given.get("holds"), "holds"), _list(given.get("loads"), "loads")
    if between is not None:
        if holds or loads:
            raise _odd("Say either pressed_between, or holds and loads.")
        if not isinstance(between, dict) or not is_number(between.get("force_n")) or not 0 < abs(between["force_n"]) <= STRONGEST_N:
            raise _odd("pressed_between has a and b, the middles of two round holes, and force_n: positive presses it together, negative pulls it apart.")
        a, b = _point(between.get("a"), "a"), _point(between.get("b"), "b")
        if math.dist(a, b) < 1:
            raise _odd("a and b are the same place.")
        found: dict[str, Any] = {"between": {"a": a, "b": b, "force_n": float(between["force_n"])}}
    elif not loads:
        raise _odd("Without a load there is nothing to test. Say loads, or pressed_between.")
    else:
        found = {
            "holds": [{"at": _point(one.get("at"), "at"), "hole": one.get("hole") is True, "kind": _kind(one)} for one in holds],
            "loads": [{"at": _point(one.get("at"), "at"), "hole": one.get("hole") is True, "force": _point(one.get("force"), "force", STRONGEST_N)} for one in loads],
        }
        if any(math.hypot(*one["force"]) < 1e-9 for one in found["loads"]):
            raise _odd("A load of nothing. force is [x, y, z] in newtons.")
    own = {}
    for name, least, most in (("e_mpa", 0.1, 2e6), ("nu", 0.0, 0.49), ("allowed_mpa", 0.01, 1e5)):
        value = given.get(name)
        if value is not None:
            if not is_number(value) or not least <= value <= most:
                raise _odd(f"{name} goes from {least:g} to {most:g}.")
            own[name] = float(value)
    return {"title": title, "says": says, "part": part, "material": word(given.get("material"))[:60], **own, **found}


def _list(said: Any, what: str) -> list[dict[str, Any]]:
    said = [] if said is None else said
    if not isinstance(said, list) or len(said) > MOST_PLACES or not all(isinstance(one, dict) for one in said):
        raise _odd(f"{what} is a list of up to {MOST_PLACES} places.")
    return said


def _kind(one: dict[str, Any]) -> str:
    kind = one.get("kind")
    if kind not in KINDS:
        raise _odd("kind is fixed (nothing moves there), pin (a round hole that may only turn on its pin) or slides (a flat face that may only slide).")
    if (kind == "pin") != (one.get("hole") is True) and kind != "fixed":
        raise _odd("A pin goes through a hole (hole: true), and slides is for a flat face.")
    return kind


def _point(said: Any, what: str, most: float = FARTHEST_MM) -> list[float]:
    if not isinstance(said, list) or len(said) != 3 or not all(is_number(one) and abs(one) <= most for one in said):
        raise _odd(f"{what} is three numbers, [x, y, z].")
    return [float(one) for one in said]


def _odd(message: str) -> MakerError:
    return MakerError(422, "bad_test", message)
