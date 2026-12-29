"""What a design says about its parts. It comes out of the locked box or out of a file, so nothing of it is believed unread."""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np

from ..engine.errors import MakerError
from ..engine.geometry import is_number, size_mm, viewer_mesh
from ..engine.stl import Corners, Triangle
from . import cords

MOST = 200
LONGEST_NAME = 40
FARTHEST_MM = 10_000.0
MOST_TURNS = 3600.0  # degrees that a joint goes one way: a wheel turns more than once
ALIKE_COLOURS = re.compile(r"#[0-9a-f]{6}\Z")
# A side of a part, and the way out of there. An AI may write either word.
WAYS: dict[str, tuple[int, int, int]] = {"up": (0, 0, 1), "down": (0, 0, -1), "left": (-1, 0, 0), "right": (1, 0, 0), "front": (0, -1, 0), "back": (0, 1, 0)}
SIDES = {"bottom": "down", "top": "up", "left": "left", "right": "right", "front": "front", "back": "back"}


class Part(NamedTuple):
    name: str
    triangles: Sequence[Triangle]  # where it sits when everything is put together
    lies_on: str = "bottom"  # the side of it that lies on the bed: one of SIDES
    opens: dict[str, Any] | None = None  # {"to": "up", "by": 40.0} or {"turn": 110.0, "round": [[x, y, z], [x, y, z]]}
    on: str | None = None  # the part that carries it: when that one moves, this one goes along
    bends: dict[str, Any] | None = None  # {"label": "Arm", "round": [[x, y, z], [x, y, z]], "from": -30.0, "to": 80.0, "at": 10.0}, in degrees from how it is drawn. With "slides" it goes along that line, in millimetres. With "with" and "times" it goes as another joint does
    real: tuple[dict[str, Any], ...] = ()  # what it is made of, when that came out of a STEP file: {"file", "place", "part", "name", "triangles", "colour", "at"}, one after the other in its triangles
    cord: dict[str, Any] | None = None  # {"through": [["Frame", [x, y, z]], ["Arm", [x, y, z]]], "stretches": 0.0}: it isn't stiff, and goes through points on other parts. With "winds" some of it lies on a drum
    painted: tuple[tuple[str, int], ...] = ()  # the colours that it has in its STEP file, each with so many triangles

    @property
    def is_real(self) -> bool:
        return bool(self.painted)


def read(said: Any, triangles: int) -> list[dict[str, Any]]:
    """The names of the parts, how many of the triangles belong to each, on which side it lies and how it opens."""

    if not isinstance(said, list) or not 1 <= len(said) <= MOST or not all(isinstance(one, dict) for one in said):
        raise _odd(f"A design has 1 to {MOST} parts.")
    found: list[dict[str, Any]] = []
    for one in said:
        name, count = one.get("name"), one.get("triangles")
        name = _word(name)
        if not 1 <= len(name) <= LONGEST_NAME:
            raise _odd(f"Each part needs a name of 1 to {LONGEST_NAME} letters.")
        if any(name.casefold() == other["name"].casefold() for other in found):
            raise _odd(f"Two parts are called “{name}”. Give each its own name.")
        if type(count) is not int or count < 1:
            raise _odd(f"The part “{name}” is empty.")
        found.append({"name": name, "triangles": count, "lies_on": _side(name, one.get("lies_on")), "opens": _opens(name, one.get("opens")), "on": one.get("on"), "bends": _joint(name, one.get("bends"), one.get("slides"))})
        if one.get("cord") is not None:
            found[-1]["cord"] = _cord(name, one["cord"])
        if one.get("real") is not None:
            found[-1]["real"] = _runs(name, one["real"], count)
        if found[-1]["opens"] and found[-1]["bends"]:
            raise _odd(f"“{name}” either opens or bends. Say only one of both.")
    _carried(found)
    _linked(found)
    _held(found)
    if sum(one["triangles"] for one in found) != triangles:
        raise _odd("The parts don't add up to the whole design.")
    return found


def _carried(found: list[dict[str, Any]]) -> None:
    """Each ``on`` is the name of another part, and nothing carries itself in the end."""

    names = {one["name"].casefold(): one["name"] for one in found}
    for one in found:
        if one["on"] is not None:
            one["on"], own = names.get(_word(one["on"]).casefold()), one["name"]
            if one["on"] in (None, own):
                raise _odd(f"“{own}”: on has to be the name of another part, the one that carries it.")
    under = {one["name"]: one["on"] for one in found}
    for name in under:
        at: str | None = name
        for _ in under:
            at = under[at] if at else None
        if at:
            raise _odd(f"“{name}” is carried by a part that it carries itself.")


def _side(name: str, said: Any) -> str:
    if said is None:
        return "bottom"
    side = {"up": "top", "down": "bottom"}.get(said, said) if isinstance(said, str) else None
    if side not in SIDES:
        raise _odd(f"“{name}”: lies_on has to be one of {', '.join(SIDES)}.")
    return side


def _opens(name: str, said: Any) -> dict[str, Any] | None:
    if said is None:
        return None
    if isinstance(said, dict) and set(said) == {"to", "by"}:  # as it is kept
        said = {said["to"]: said["by"]} if isinstance(said["to"], str) else None
    if isinstance(said, dict) and set(said) == {"turn", "round"}:
        turn = said["turn"]
        if not is_number(turn) or not 1 <= abs(turn) <= 270:
            raise _odd(f"“{name}”: turn is how far it opens, in degrees from 1 to 270.")
        return {"turn": abs(float(turn)), "round": _edge(name, said["round"])}
    if isinstance(said, dict) and len(said) == 1:
        way, by = next(iter(said.items()))
        way = SIDES.get(way, way)
        if way in WAYS and is_number(by) and 0 < by <= FARTHEST_MM:
            return {"to": way, "by": float(by)}
    raise _odd(f"“{name}”: opens has to be a direction with millimetres, like {{\"up\": 40}}, or {{\"turn\": 110, \"round\": [(x, y, z), (x, y, z)]}} with two points on the edge that it turns on. The directions are {', '.join(WAYS)}.")


def _edge(name: str, said: Any, what: str = "round is the edge it turns on, as two different points (x, y, z) on it") -> list[list[float]]:
    if not isinstance(said, list) or len(said) != 2 or not all(isinstance(end, list) and len(end) == 3 and all(is_number(at) and abs(at) < 10 * FARTHEST_MM for at in end) for end in said) or said[0] == said[1]:
        raise _odd(f"“{name}”: {what}.")
    return [[float(at) for at in end] for end in said]


def _joint(name: str, bends: Any, slides: Any) -> dict[str, Any] | None:
    """How it turns or slides. What the program says of either becomes one and the same here, as it is kept."""

    if bends is None and slides is None:
        return None
    if bends is not None and slides is not None:
        raise _odd(f"“{name}” either bends or slides. For both, make two parts of it: one that slides, and one on it that bends.")
    if isinstance(bends, dict) and bends.get("slides") is True:  # as it is kept
        slides, bends = {"along" if key == "round" else key: value for key, value in bends.items() if key != "slides"}, None
    said, line, unit = (bends, "round", "degrees") if slides is None else (slides, "along", "millimetres")
    how = f"{{\"{line}\": [(x, y, z), (x, y, z)], \"from\": -30, \"to\": 80}}: two points on {'the axis of the joint' if slides is None else 'the line that it slides along'}, and how far it goes both ways in {unit}. \"at\" says how it stands at first, and \"label\" what one calls this joint. If another joint drives it: {{\"{line}\": [...], \"with\": \"Name of that part\", \"times\": -0.5}}"
    if not isinstance(said, dict) or not {line} <= set(said) <= {line, "from", "to", "at", "label", "with", "times"} or not ({"from", "to"} <= set(said) or "with" in said):
        raise _odd(f"“{name}”: {'bends' if slides is None else 'slides'} has to be {how}.")
    label = _word(said.get("label", name))
    if not 1 <= len(label) <= LONGEST_NAME:
        raise _odd(f"“{name}”: the label of a joint has 1 to {LONGEST_NAME} letters.")
    own = {"slides": True} if slides is not None else {}
    if "with" in said:
        times = said.get("times", 1)
        if not is_number(times) or not times or abs(times) > 10_000 or not _word(said["with"]):
            raise _odd(f"“{name}”: with is the name of the part whose joint drives this one, and times is how much further this one goes than that one.")
        return {"label": label, "round": _edge(name, said[line]), "from": 0.0, "to": 0.0, "at": 0.0, **own, "with": said["with"], "times": float(times)}
    low, high, at = said["from"], said["to"], said.get("at", 0)
    most = FARTHEST_MM if own else MOST_TURNS
    if not all(map(is_number, (low, high, at))) or not -most <= low <= 0 <= high <= most or high - low < (0.1 if own else 1) or not low <= at <= high:
        raise _odd(f"“{name}”: a joint goes from {-most:g} to {most:g} {unit} at most. 0 is how it is drawn, so 0 has to lie between from and to, and “at” as well.")
    return {"label": label, "round": _edge(name, said[line]), "from": float(low), "to": float(high), "at": float(at), **own}


def _cord(name: str, said: Any) -> dict[str, Any]:
    """The points that it goes through, each with the part that it lies on."""

    how = '"cord" has to be {"through": [("Name of a part", (x, y, z)), ("Name of another", (x, y, z))]}: the points that it goes through, as it is drawn, each with the part that holds it there. "stretches" is by how many percent it may get longer. "winds": {"on": "Drum", "mm": 40} for what a drum with a joint takes in with each turn'
    if isinstance(said, list):
        said = {"through": said}
    through = said.get("through") if isinstance(said, dict) else None
    if not isinstance(through, list) or set(said) - {"through", "stretches", "winds"} or not 2 <= len(through) <= cords.MOST_POINTS or not all(isinstance(one, list) and len(one) == 2 and _word(one[0]) for one in through):
        raise _odd(f"“{name}”: {how}. 2 to {cords.MOST_POINTS} points.")
    for (_, begin), (_, end) in itertools.pairwise(through):
        _edge(name, [begin, end], "a cord goes through different points (x, y, z), one after the other")
    stretches, winds = said.get("stretches", 0), said.get("winds")
    if not is_number(stretches) or not 0 <= stretches <= 2000:
        raise _odd(f"“{name}”: stretches is by how many percent it may get longer, from 0 to 2000.")
    if winds is not None and not (isinstance(winds, dict) and set(winds) == {"on", "mm"} and _word(winds["on"]) and is_number(winds["mm"]) and 0 < abs(winds["mm"]) <= FARTHEST_MM):
        raise _odd(f"“{name}”: {how}.")
    return {"through": [[_word(part), [float(at) for at in point]] for part, point in through], "stretches": float(stretches), **({"winds": {"on": _word(winds["on"]), "mm": float(winds["mm"])}} if winds else {})}


def _held(found: list[dict[str, Any]]) -> None:
    """A cord is held by other parts, by such as are stiff. It has no place and no joint of its own."""

    stiff = {one["name"].casefold(): one for one in found if not one.get("cord")}
    for one in found:
        cord = one.get("cord")
        if one["on"] is not None and names_a_cord(found, one["on"]):
            raise _odd(f"“{one['name']}” can't be on “{one['on']}”, which is a cord. Name the part that carries both.")
        if not cord:
            continue
        if one["on"] or one["bends"] or one["opens"]:
            raise _odd(f"“{one['name']}” is a cord: it goes with the parts that its points lie on, and takes no on, bends, slides or opens.")
        for point in cord["through"]:
            if point[0].casefold() not in stiff:
                raise _odd(f"“{one['name']}”: there is no part “{point[0]}” to hold it, or that is a cord itself.")
            point[0] = stiff[point[0].casefold()]["name"]
        if winds := cord.get("winds"):
            drum = stiff.get(winds["on"].casefold())
            if drum is None or not drum["bends"] or drum["bends"].get("slides"):
                raise _odd(f"“{one['name']}”: winds goes on a part that turns by a joint of its own. “{winds['on']}” doesn't.")
            winds["on"] = drum["name"]


def names_a_cord(parts: Iterable[Mapping[str, Any]], name: str) -> bool:
    return any(one["name"] == name and one.get("cord") for one in parts)


def _linked(found: list[dict[str, Any]]) -> None:
    """A joint that another one drives, as gears and belts do: it stands and ends where that one takes it."""

    joints = {one["name"].casefold(): one for one in found if one["bends"]}
    for one in joints.values():
        if "with" in one["bends"]:
            leads = joints.get(_word(one["bends"]["with"]).casefold())
            if leads is None or leads is one:
                raise _odd(f"“{one['name']}”: with has to be the name of another part that has a joint. {', '.join(repr(other['name']) for other in joints.values() if other is not one) or 'None'} has one.")
            one["bends"]["with"] = leads["name"]
    for one in joints.values():
        first, times = driver({part["name"]: part["bends"] for part in joints.values()}, one["name"])
        if not first:
            raise _odd(f"“{one['name']}” is driven by a joint that it drives itself.")
        if first != one["name"]:
            leads = joints[first.casefold()]["bends"]
            ends = sorted((leads["from"] * times, leads["to"] * times))
            one["bends"].update({"from": ends[0] + 0.0, "to": ends[1] + 0.0, "at": leads["at"] * times + 0.0})


def driver(joints: Mapping[str, dict[str, Any]], name: str) -> tuple[str, float]:
    """The joint that moves this one in the end, and how much further this one goes. No name if they go round in a circle."""

    times = 1.0
    for _ in range(len(joints) + 1):
        its = joints[name]
        if "with" not in its:
            return name, times
        name, times = its["with"], times * its["times"]
    return "", 0.0


def driven(parts: Sequence[Any], set_to: Mapping[str, float]) -> dict[str, float]:
    """``set_to``: some joints by the names of their parts. The same, and all that go along with them."""

    joints = {part["name"]: part["bends"] for part in parts if part["bends"]}
    found = {}
    for name in joints:
        first, times = driver(joints, name)
        if first in set_to:
            found[name] = set_to[first] * times + 0.0
    return found


def _runs(name: str, said: Any, triangles: int) -> list[dict[str, Any]]:
    """What came out of a STEP file. The names in it are somebody else's words, so they are cut short."""

    if not isinstance(said, list) or not said or len(said) > 200_000:
        raise _odd(f"“{name}”: Open Maker could not read what it is made of.")
    found: list[dict[str, Any]] = []
    for one in said:
        count = one.get("triangles") if isinstance(one, dict) else None
        if type(count) is not int or count < 0:
            raise _odd(f"“{name}”: Open Maker could not read what it is made of.")
        if "file" not in one:
            found.append({"triangles": count})
            continue
        at = one.get("at")
        if not (isinstance(at, list) and len(at) == 3 and all(isinstance(row, list) and len(row) == 4 and all(map(is_number, row)) for row in at)) or type(one.get("place")) is not int or type(one.get("part")) is not int:
            raise _odd(f"“{name}”: Open Maker could not read what it is made of.")
        colour = one.get("colour")
        found.append({"file": _word(one["file"])[:300], "place": one["place"], "part": one["part"], "name": _word(one.get("name"))[:80], "triangles": count, "colour": colour if isinstance(colour, str) and ALIKE_COLOURS.match(colour) else "", "at": at})
    if sum(one["triangles"] for one in found) != triangles:
        raise _odd(f"“{name}”: what it is made of doesn't add up.")
    return found


def _word(said: Any) -> str:
    return " ".join("".join(letter if letter.isprintable() else " " for letter in said).split()) if isinstance(said, str) else ""


def divided(about: Iterable[dict[str, Any]], triangles: Sequence[Triangle]) -> tuple[Part, ...]:
    """The parts themselves. Their triangles stand in the whole design one part after the other."""

    parts, at = [], 0
    for one in about:
        parts.append(Part(one["name"], triangles[at : at + one["triangles"]], one["lies_on"], one["opens"], one["on"], one["bends"], tuple(one.get("real") or ()), one.get("cord"), tuple((str(colour), many) for colour, many in one.get("colours") or colours(one.get("real") or ()))))
        at += one["triangles"]
    return tuple(parts)


def kept(parts: Iterable[Part]) -> list[dict[str, Any]]:
    """The way ``version.json`` holds them and the page gets them. The triangles themselves are in ``part.stl``."""

    return [{"name": part.name, "triangles": len(part.triangles), "size_mm": size_mm(part.triangles), "lies_on": part.lies_on, "opens": part.opens, "on": part.on, "bends": part.bends, **({"cord": part.cord} if part.cord else {}), **({"colours": [list(one) for one in part.painted]} if part.painted else {})} for part in parts]


def colours(real: Iterable[dict[str, Any]]) -> list[list[Any]]:
    """What came out of a STEP file has its own colours there: each with so many triangles, one after the other."""

    found: list[list[Any]] = []
    for one in real:
        colour = one.get("colour", "")
        if found and found[-1][0] == colour:
            found[-1][1] += one["triangles"]
        elif one["triangles"]:
            found.append([colour, one["triangles"]])
    return found


def mesh(triangles: Sequence[Triangle], about: Sequence[dict[str, Any]]) -> dict[str, list[Any]]:
    """For the page: the whole design, and whose its triangles are. Two parts that touch have no corner in common there."""

    parts = of(about, triangles)
    if isinstance(triangles, Corners) and len(triangles) > PLENTY:
        return _in_one_go(parts, triangles, about)
    found: dict[str, list[Any]] = {"vertices": [], "indices": [], "parts": list(about) if parts else []}
    for some in [part.triangles for part in parts] or [list(triangles)]:
        one, before = viewer_mesh(some), len(found["vertices"]) // 3
        found["vertices"].extend(one["vertices"])
        found["indices"].extend(corner + before for corner in one["indices"])
    return found


PLENTY = 100_000


def _in_one_go(parts: Sequence[Part], triangles: Corners, about: Sequence[dict[str, Any]]) -> dict[str, list[Any]]:
    """Of a large machine: a tenth of a micrometre is enough for a picture, and makes a third of the letters."""

    each, vertices, indices, before = [part.triangles for part in parts] or [triangles], [], [], 0
    for some in each:
        one = viewer_mesh(Corners(np.asarray(some, dtype=np.float64).round(4)))
        vertices.append(one["vertices"])
        indices.append((np.asarray(one["indices"], dtype=np.int64) + before).tolist())
        before += len(one["vertices"]) // 3
    return {"vertices": list(itertools.chain.from_iterable(vertices)), "indices": list(itertools.chain.from_iterable(indices)), "parts": list(about) if parts else []}


def again(about: Any) -> list[dict[str, Any]]:
    """What :func:`kept` wrote into a file. If that is damaged, the design is still there, as a whole."""

    try:
        counts = [one["triangles"] for one in about]
        sizes = [one["size_mm"] for one in about]
        if not all(len(size) == 3 and all(map(is_number, size)) for size in sizes):
            return []
        return [{**one, "size_mm": size, **_kept_colours(was), **({"real": was["real"]} if was.get("real") else {})} for one, size, was in zip(read(about, sum(counts)), sizes, about, strict=True)] if len(about) > 1 else []
    except (MakerError, KeyError, TypeError, ValueError):
        return []


def _kept_colours(was: dict[str, Any]) -> dict[str, Any]:
    some = was.get("colours")
    good = isinstance(some, list) and all(isinstance(one, list) and len(one) == 2 and isinstance(one[0], str) and (not one[0] or ALIKE_COLOURS.match(one[0])) and type(one[1]) is int and one[1] > 0 for one in some)
    return {"colours": some} if some and good and sum(one[1] for one in some) == was["triangles"] else {}


def posed(about: Iterable[dict[str, Any]], bent: Mapping[str, float]) -> list[dict[str, Any]]:
    """The same parts, their joints as somebody left them. ``bent``: the names of those that stand otherwise than the program says."""

    about = list(about)
    stand = driven(about, bent) if bent else {}
    return [{**one, "bends": {**one["bends"], "at": stand[one["name"]]}} if one["name"] in stand else one for one in about]


def left_so(parts: Iterable[Part], before: Iterable[dict[str, Any]], bent: Mapping[str, float]) -> dict[str, float]:
    """How the joints of a new drawing stand: as they were left before. Where its program says something new about one, that counts."""

    said = {one["name"]: one["bends"]["at"] for one in before if one["bends"]}
    return {
        part.name: min(part.bends["to"], max(part.bends["from"], float(bent[part.name])))
        for part in parts
        if part.bends and "with" not in part.bends and part.name in bent and part.bends["at"] == said.get(part.name) != bent[part.name]
    }


def of(about: Sequence[dict[str, Any]], triangles: Sequence[Triangle]) -> tuple[Part, ...]:
    """The parts of a version. None, when it is in one or when they don't fit to its mesh."""

    return divided(about, triangles) if about and sum(one["triangles"] for one in about) == len(triangles) else ()


def _odd(message: str) -> MakerError:
    return MakerError(422, "bad_parts", message)
