"""What an AI wants to have tried. It is read with care, as all that an AI says. Names of parts are looked up later, in ``work``."""

from __future__ import annotations

import itertools
import math
from typing import Any

from ..engine.errors import MakerError
from ..engine.geometry import is_number
from ..made.said import word

SHAPES, SOFT, BASES = ("ball", "egg", "cylinder", "box"), ("hard", "rubber", "foam"), ("held", "drives", "free")
SPRINGS = ("spring", "elastic", "cord")  # pushes and pulls, only pulls, doesn't stretch at all
ROOM = "room"  # in place of a part or a thing: a spot that stands still
TITLE, SAYS = 60, 300
LONGEST, MOST_THINGS, MOST_DRIVES, MOST_POINTS, MOST_ROWS = 20.0, 60, 40, 60, 40
FARTHEST_MM, FASTEST, STRONGEST = 1e5, 1e6, 1e6


def read(given: dict[str, Any]) -> dict[str, Any]:
    title, says = word(given.get("title")), word(given.get("says"))
    if not 1 <= len(title) <= TITLE or not 1 <= len(says) <= SAYS:
        raise odd(f"Give it a title of up to {TITLE} letters, and say in a sentence or two what is tried, in up to {SAYS}.")
    seconds = _number(given, "seconds", 0.1, LONGEST, None)
    return {
        "title": title, "says": says, "seconds": seconds,
        "drives": [_drive(one, seconds) for one in _rows(given, "drives", MOST_DRIVES)],
        "loose": [{"joint": _name(one, "joint"), "spring": _number(one, "spring", 0, STRONGEST, 0.0), "rest": _number(one, "rest", -FASTEST, FASTEST, 0.0), "damping": _number(one, "damping", 0, STRONGEST, 0.0)} for one in _rows(given, "loose", MOST_ROWS)],
        "begins": [{"joint": _name(one, "joint"), "at": _number(one, "at", -FASTEST, FASTEST, None)} for one in _rows(given, "begins", MOST_ROWS)],
        "base": _base(given.get("base")), "ground": _ground(given.get("ground")),
        "things": _things(_rows(given, "things", MOST_THINGS)),
        "surfaces": [{"parts": _names(one), "grip": _number(one, "grip", 0, 5, 0.5), "soft": _one_of(one, "soft", SOFT, "hard")} for one in _rows(given, "surfaces", MOST_ROWS)],
        "pushes": [_push(one, seconds) for one in _rows(given, "pushes", MOST_ROWS)],
        "springs": [_spring(one, at) for at, one in enumerate(_rows(given, "springs", MOST_ROWS), 1)],
        "magnets": [_magnet(one, at) for at, one in enumerate(_rows(given, "magnets", MOST_ROWS), 1)],
        "air": _air(given.get("air")), "water": _water(given.get("water")),
        "wants": [_want(one) for one in _rows(given, "wants", MOST_ROWS)],
    }  # fmt: skip


def _drive(one: dict[str, Any], seconds: float) -> dict[str, Any]:
    kinds = [kind for kind in ("to", "speed") if one.get(kind) is not None]
    if len(kinds) != 1:
        raise odd("Each drive has either to, the places that the joint goes to, or speed.")
    kind, said = kinds[0], one[kinds[0]]
    # A single number means: there within the first second, or up to that speed within the first fifth of one.
    plan = [[min(seconds, 1.0 if kind == "to" else 0.2), float(said)]] if is_number(said) else _plan(said, 2, kind)
    if any(abs(value) > FASTEST for _, value in plan):
        raise odd(f"{kind} is in degrees or millimetres{' per second' if kind == 'speed' else ''}, up to {FASTEST:g}.")
    most, fastest = _number(one, "most", 1e-6, STRONGEST, math.nan), _number(one, "fastest", 1e-3, FASTEST, math.nan)
    if not math.isnan(fastest) and math.isnan(most):
        raise odd("fastest needs most as well: a motor has all of its force when it stands, and none at its fastest.")
    amps, volts = _number(one, "amps", 1e-4, 1e5, math.nan), _number(one, "volts", 0.1, 1e5, math.nan)
    if not math.isnan(amps) and math.isnan(most):
        raise odd("amps needs most as well: it is the current that the motor draws at that torque or force.")
    return {
        "joint": _name(one, "joint"), "kind": kind, "plan": plan, "most": None if math.isnan(most) else most, "fastest": None if math.isnan(fastest) else fastest, "rotor": _number(one, "rotor", 0, 1e4, 0.0),
        "amps": None if math.isnan(amps) else amps, "volts": None if math.isnan(volts) else volts,
    }  # fmt: skip


def _plan(said: Any, long: int, what: str) -> list[list[float]]:
    if not isinstance(said, list) or not 1 <= len(said) <= MOST_POINTS or not all(isinstance(point, list) and len(point) == long and all(map(is_number, point)) for point in said):
        raise odd(f"{what} is a list of up to {MOST_POINTS} points, each a time in seconds and what is to be then.")
    plan = [[float(side) for side in point] for point in said]
    if plan[0][0] < 0 or any(b[0] <= a[0] for a, b in itertools.pairwise(plan)):
        raise odd(f"The times in {what} begin at 0 or later, and each is later than the one before.")
    return plan


def _base(said: Any) -> dict[str, Any]:
    said = {"kind": "held"} if said is None else said
    if not isinstance(said, dict):
        raise odd("base is {kind: held, drives or free}.")
    kind = _one_of(said, "kind", BASES, "held")
    if (kind == "drives") != (said.get("plan") is not None):
        raise odd("A base that drives needs a plan, and no other has one: points [seconds, x, y, degrees] from where it stands.")
    plan = _plan(said["plan"], 4, "plan") if kind == "drives" else []
    if any(abs(side) > FARTHEST_MM for point in plan for side in point[1:]):
        raise odd("That is too far.")
    return {"kind": kind, "plan": plan if not plan or plan[0][0] == 0 else [[0.0, 0.0, 0.0, 0.0], *plan]}


def _ground(said: Any) -> dict[str, Any] | None:
    if said is False:
        return None
    if said in (None, True):
        said = {}
    if not isinstance(said, dict):
        raise odd("ground is false for none, or {z, grip}.")
    return {"z": None if said.get("z") is None else _number(said, "z", -FARTHEST_MM, FARTHEST_MM, None), "grip": _number(said, "grip", 0, 5, 0.7)}


def _things(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for one in rows:
        name, size = word(one.get("name")), one.get("size")
        if not 1 <= len(name) <= 40 or any(name.casefold() == other["name"].casefold() for other in found):
            raise odd("Each thing needs a name of its own, of up to 40 letters.")
        size = [size] * 3 if is_number(size) else size
        if not isinstance(size, list) or len(size) != 3 or not all(is_number(side) and 1 <= side <= 5000 for side in size):
            raise odd(f"“{name}”: size is its full size along x, y and z, from 1 to 5000 mm. A cylinder lies along z.")
        shape = _one_of(one, "shape", SHAPES, None)
        if (shape == "ball" and len(set(size)) > 1) or (shape == "cylinder" and size[0] != size[1]):
            raise odd(f"“{name}” isn't round. Use an egg or a box, or make its sizes alike.")
        fixed = one.get("fixed") is True  # it stands where it is, whatever runs into it: a ramp, a step, a wall
        found.append({
            "name": name, "shape": shape, "size": [float(side) for side in size], "grams": _number(one, "grams", 0.01, 1e6, 1000.0 if fixed else None), "hollow": one.get("hollow") is True, "at": point(one.get("at"), "at"), "fixed": fixed,
            "turned": point(one.get("turned") or [0, 0, 0], "turned", 360), "speed": point(one.get("speed") or [0, 0, 0], "speed", FASTEST),
            "grip": _number(one, "grip", 0, 5, 0.5), "soft": _one_of(one, "soft", SOFT, "hard"), "bounce": _number(one, "bounce", 0, 0.95, 0.0), "rolls": _number(one, "rolls", 0, 0.5, 0.01),
        })  # fmt: skip
    return found


def _end(one: dict[str, Any], what: str) -> dict[str, Any]:
    """One end of a spring or of a pair of magnets: on a part, on a thing, or at a spot in the room."""

    said = one.get(what)
    if not isinstance(said, dict):
        raise odd(f"{what} is {{on, at}}: the name of a part or of a thing, or “{ROOM}” for a spot that stands still, and the point there.")
    return {"on": _name(said, "on"), "at": point(said.get("at"), "at")}


def _spring(one: dict[str, Any], number: int) -> dict[str, Any]:
    kind = _one_of(one, "kind", SPRINGS, "spring")
    return {
        "name": word(one.get("name"))[:40] or f"{kind.capitalize()} {number}", "kind": kind, "from": _end(one, "from"), "to": _end(one, "to"),
        "stiff": 0.0 if kind == "cord" else _number(one, "stiff", 1e-6, STRONGEST, None), "rest": None if one.get("rest") is None else _number(one, "rest", 0.01, FARTHEST_MM, None), "damping": _number(one, "damping", 0, STRONGEST, 0.0),
    }  # fmt: skip


def _magnet(one: dict[str, Any], number: int) -> dict[str, Any]:
    return {"name": word(one.get("name"))[:40] or f"Magnet {number}", "from": _end(one, "from"), "to": _end(one, "to"), "pull": _number(one, "pull", 0.001, STRONGEST, None), "reach": _number(one, "reach", 0.1, 500, 2.0)}


def _air(said: Any) -> dict[str, Any] | None:
    if said in (None, False):
        return None
    if said is True:
        said = {}
    if not isinstance(said, dict):
        raise odd("air is true for still air that brakes what moves, or {wind: [x, y, z]} in metres per second.")
    return {"wind": point(said.get("wind") or [0, 0, 0], "wind", 100)}


def _water(said: Any) -> dict[str, Any] | None:
    if said in (None, False):
        return None
    if not isinstance(said, dict):
        raise odd("water is {level}: how high it stands, in mm.")
    return {"level": _number(said, "level", -FARTHEST_MM, FARTHEST_MM, None), "density": _number(said, "density", 100, 20000, 1000.0)}


def _push(one: dict[str, Any], seconds: float) -> dict[str, Any]:
    begin, end = _number(one, "from", 0, LONGEST, 0.0), _number(one, "to", 0, LONGEST, seconds)
    if end <= begin:
        raise odd("A push has to end after it begins.")
    return {"on": _name(one, "on"), "at": None if one.get("at") is None else point(one["at"], "at"), "force": point(one.get("force"), "force", STRONGEST), "from": begin, "to": end}


def _want(one: dict[str, Any]) -> dict[str, Any]:
    kind = _one_of(one, "kind", ("ends_in", "reaches", "stays_upright", "softly", "base_reaches", "floats"), None)
    if kind == "base_reaches":
        said = one.get("at")
        if not isinstance(said, list) or len(said) != 2 or not all(is_number(side) and abs(side) <= FARTHEST_MM for side in said):
            raise odd("base_reaches needs at: [x, y] in mm from where the base begins.")
        return {"kind": kind, "at": [float(side) for side in said], "within": _number(one, "within", 0.1, FARTHEST_MM, 30.0)}
    if kind == "floats":
        return {"kind": kind, "thing": _name(one, "thing")}
    if kind == "ends_in":
        low, high = point(one.get("low"), "low"), point(one.get("high"), "high")
        if any(b <= a for a, b in zip(low, high, strict=True)):
            raise odd("ends_in goes from low to high: each number of high is larger than that of low.")
        return {"kind": kind, "thing": _name(one, "thing"), "low": low, "high": high, "room": one.get("room") is True}
    if kind == "reaches":
        return {"kind": kind, "joint": _name(one, "joint"), "at": _number(one, "at", -FASTEST, FASTEST, None), "within": _number(one, "within", 0.001, FASTEST, 2.0)}
    if kind == "softly":
        return {"kind": kind, "thing": _name(one, "thing"), "most_n": _number(one, "most_n", 0.001, STRONGEST, None)}
    return {"kind": kind, "leans": _number(one, "leans", 0.1, 90, 10.0)}


def _rows(given: dict[str, Any], what: str, most: int) -> list[dict[str, Any]]:
    said = given.get(what)
    said = [] if said is None else said
    if not isinstance(said, list) or len(said) > most or not all(isinstance(one, dict) for one in said):
        raise odd(f"{what} is a list of up to {most}.")
    return said


def _number(given: dict[str, Any], what: str, least: float, most: float, usual: float | None) -> float:
    value = given.get(what)
    if value is None and usual is not None:
        return usual
    if not is_number(value) or not least <= value <= most:
        raise odd(f"{what} is a number from {least:g} to {most:g}.")
    return float(value)


def _one_of(given: dict[str, Any], what: str, some: tuple[str, ...], usual: str | None) -> str:
    value = given.get(what, usual)
    if value not in some:
        raise odd(f"{what} is one of {', '.join(some)}.")
    return value


def _name(given: dict[str, Any], what: str) -> str:
    name = word(given.get(what))
    if not name or len(name) > 300:
        raise odd(f"{what} is missing: the name of it.")
    return name


def _names(given: dict[str, Any]) -> list[str]:
    said = given.get("parts")
    if not isinstance(said, list) or not 1 <= len(said) <= 100 or not all(word(one) for one in said):
        raise odd("parts is a list of names, of the design's own parts or of those in the STEP file. A * stands for any letters.")
    return [word(one)[:300] for one in said]


def point(said: Any, what: str, most: float = FARTHEST_MM) -> list[float]:
    if not isinstance(said, list) or len(said) != 3 or not all(is_number(one) and abs(one) <= most for one in said):
        raise odd(f"{what} is three numbers, [x, y, z].")
    return [float(one) for one in said]


def odd(message: str) -> MakerError:
    return MakerError(422, "bad_trial", message)
