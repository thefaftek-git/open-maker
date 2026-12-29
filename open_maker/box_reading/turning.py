"""What in a machine probably turns: toothed wheels and how many teeth they have, which of them drive each other, and shafts in their bearings.

A STEP file says nothing of it. But its surfaces do: a gear looks the same again after each of its teeth. In the box, beside ``exact.py``.
"""

from __future__ import annotations

import itertools
import math
import re
from collections import defaultdict
from typing import Any, NamedTuple

import numpy as np

LEAST_TEETH, MOST_TEETH = 8, 400
MOST_FACES = 6000
OUTSIDE = 0.8  # of its radius: the middles of what may be a tooth lie further out. Further in there are holes and splines
BEARING = re.compile(r"bearing|bushing|bush\b|lager|roulement|rodamiento|cuscinetto", re.IGNORECASE)
MOST_LINES = 60


class Wheel(NamedTuple):
    """A part with teeth, as it lies in the file by itself."""

    teeth: int
    d: float  # over all, without what sticks out of it on one side only
    at: np.ndarray
    along: np.ndarray


class Placed(NamedTuple):
    number: int
    wheel: Wheel
    at: np.ndarray
    along: np.ndarray
    begin: float
    end: float


def wheel_of(shape: Any, points: np.ndarray) -> Wheel | None:
    """A toothed wheel, if this is one."""

    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    some, each = [], TopExp_Explorer(shape, TopAbs_FACE)
    while each.More() and len(some) <= MOST_FACES:
        some.append(TopoDS.Face_s(each.Current()))
        each.Next()
    if not 2 * LEAST_TEETH <= len(some) <= MOST_FACES:
        return None
    faces, axes = [], defaultdict(float)
    for face in some:
        surface, mass = BRepAdaptor_Surface(face, True), GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, mass)
        area = abs(mass.Mass())
        if surface.GetType() == GeomAbs_Cylinder and surface.LastUParameter() - surface.FirstUParameter() > 6.2:
            area = 0.0  # a hole goes all the way around, and a tooth never does
        faces.append((surface.GetType(), area, np.array(mass.CentreOfMass().Coord())))
        if surface.GetType() == GeomAbs_Cylinder:
            line = surface.Cylinder().Axis()
            along, on = np.array(line.Direction().Coord()), np.array(line.Location().Coord())
            along = -along if next((one for one in along if abs(one) > 1e-6), 1.0) < 0 else along
            axes[(*(round(float(one), 4) + 0.0 for one in along), *(round(float(one), 2) + 0.0 for one in on - along * float(on @ along)))] += abs(mass.Mass())
    ranked = sorted(axes, key=lambda one: -axes[one])[:4]
    return teeth(faces, [(np.array(one[3:]), np.array(one[:3]) / np.linalg.norm(one[:3])) for one in ranked], points)


def teeth(faces: list[tuple[Any, float, np.ndarray]], axes: list[tuple[np.ndarray, np.ndarray]], points: np.ndarray) -> Wheel | None:
    """``faces``: of each surface its kind, its area and its middle. ``axes``: a point and a direction of each round surface, the one with the most surface first."""

    if not LEAST_TEETH <= len(faces) <= MOST_FACES or not axes:
        return None
    kinds, areas, middles = [one[0] for one in faces], np.array([one[1] for one in faces]), np.array([one[2] for one in faces])
    best = None
    for at, along in _different(axes)[:4]:
        out = middles - at
        high = out @ along
        flat = out - high[:, None] * along
        far = np.linalg.norm(flat, axis=1)
        alike = defaultdict(list)
        its = np.linalg.norm(points - at - ((points - at) @ along)[:, None] * along, axis=1)
        edge = float(its.max())
        for face in np.flatnonzero((far > OUTSIDE * edge) & (areas > 0)):
            alike[kinds[face], round(math.log(max(areas[face], 1e-6)) * 50), round(float(far[face]) * 20)].append(int(face))
        across = np.cross(along, np.eye(3)[int(np.argmin(np.abs(along)))])
        across /= np.linalg.norm(across)
        angles = np.degrees(np.arctan2(flat @ np.cross(along, across), flat @ across)) % 360
        votes: dict[int, float] = defaultdict(float)
        for some in alike.values():
            if len(some) >= LEAST_TEETH and (many := _again(angles[some])) and ((its > edge * (1 - 6 / many)) & (its < edge * (1 - 1.2 / many))).any():  # it goes in between the teeth, and a disc of many flat sides doesn't
                votes[many] += float(areas[some].sum())  # a knurl beside the teeth has many surfaces, but small ones
        if votes:
            many = max(votes, key=lambda one: (votes[one], one))
            if best is None or votes[many] > best[0]:
                best = (votes[many], many, edge, at, along)
    return Wheel(best[1], 2 * best[2], *best[3:]) if best else None


def _different(axes: list[tuple[np.ndarray, np.ndarray]]) -> list[tuple[np.ndarray, np.ndarray]]:
    found: list[tuple[np.ndarray, np.ndarray]] = []
    for at, along in axes:
        if not any(abs(abs(along @ its)) > 0.99999 and np.linalg.norm(np.cross(at - on, its)) < 0.02 for on, its in found):
            found.append((at, along))
    return found


def _again(angles: np.ndarray) -> int:
    """How many times these look the same in one turn, or 0."""

    many = len(angles)
    around = np.exp(1j * np.radians(np.sort(angles)))
    for count in sorted((one for one in range(LEAST_TEETH, min(many, MOST_TEETH) + 1) if many % one == 0), reverse=True):
        turned = around * np.exp(2j * np.pi / count)
        if np.abs(turned[:, None] - around[None, :]).min(axis=1).max() < 0.004:
            return count
    return 0


def told(parts: list, features: dict[int, list], wheels: dict[int, Wheel]) -> list[str]:
    """In words, for the list of the shared axes."""

    names = {part.number: part.name if len(part.name) <= 40 else part.name[:39] + "…" for part in parts}
    placed = []
    for part in parts:
        if wheel := wheels.get(part.number):
            for place in part.places:
                along, at = place[:, :3] @ wheel.along, place[:, :3] @ wheel.at + place[:, 3]
                if next((value for value in along if abs(value) > 1e-6), 1.0) < 0:
                    along = -along
                high = (part.points @ place[:, :3].T + place[:, 3]) @ along
                placed.append(Placed(part.number, wheel, at - along * float(at @ along), along, float(high.min()), float(high.max())))
    said = ["2b. WHAT PROBABLY TURNS. Worked out from the shapes, so look at the names as well. The teeth were counted on the surfaces."]
    for number, wheel in sorted(wheels.items()):
        said.append(f"- P{number} “{names[number]}” has {wheel.teeth} teeth, ⌀{wheel.d:.4g} over all, {sum(one.number == number for one in placed)} times")
    for (kind, one, other), (many, far, where) in _pairs(placed).items():
        a, b = wheels[one], wheels[other]
        how = "touch each other like gears, so they turn against each other" if kind == "gears" else "lie in one plane with teeth of the same size, as for a belt or a chain, and would turn the same way"
        said.append(f"- P{one} ({a.teeth} teeth) and P{other} ({b.teeth} teeth), {far:.4g} apart, {how}: one turn of P{one} is {a.teeth / b.teeth:.4g} turns of P{other}. {many} times, first at {where}")
    said += _bearings(parts, features, names)
    return said if len(said) > 1 else ["2b. WHAT PROBABLY TURNS: no teeth and no bearings were found."]


def _pairs(placed: list[Placed]) -> dict[tuple[str, int, int], tuple[int, float, str]]:
    found: dict[tuple[str, int, int], tuple[int, float, str]] = {}
    for one, other in itertools.combinations(placed, 2):
        if abs(one.along @ other.along) < 0.9999 or min(one.end, other.end) - max(one.begin, other.begin) < 0.3 * min(one.end - one.begin, other.end - other.begin):
            continue
        far = float(np.linalg.norm(one.at - other.at))
        size, its = one.wheel.d / one.wheel.teeth, other.wheel.d / other.wheel.teeth
        if far < 1 or not 0.75 < size / its < 1.33:
            continue
        touch = (one.wheel.d + other.wheel.d) / 2
        if 0.80 * touch < far < 1.005 * touch:
            kind = "gears"
        elif far > touch and far < 1000:
            kind = "belt"
        else:
            continue
        key = (kind, *sorted((one.number, other.number)))
        many, least, where = found.get(key, (0, math.inf, ""))
        middle = one.at + one.along * (max(one.begin, other.begin) + min(one.end, other.end)) / 2
        if far < least:
            least, where = far, f"({', '.join(f'{value + 0.0:.5g}' for value in middle)})"
        found[key] = (many + 1, least, where)  # type: ignore[index]
    return dict(sorted(found.items(), key=lambda one: (one[0][0] != "gears", one[1][1]))[:MOST_LINES])


def _bearings(parts: list, features: dict[int, list], names: dict[int, str]) -> list[str]:
    """The axes that bearings sit on, and what goes through them."""

    lines: dict[tuple[float, ...], dict[int, float]] = defaultdict(dict)
    feet: dict[tuple[float, ...], tuple[np.ndarray, np.ndarray, list[float]]] = {}
    for part in parts:
        for place in part.places:
            for one in features[part.number]:
                along, at = place[:, :3] @ one.along, place[:, :3] @ one.at + place[:, 3]
                if next((value for value in along if abs(value) > 1e-6), 1.0) < 0:
                    along = -along
                high = float(at @ along)
                foot = at - along * high
                key = (*(round(float(value), 3) + 0.0 for value in along), *(round(float(value), 1) + 0.0 for value in foot))
                lines[key][part.number] = max(lines[key].get(part.number, 0), one.d)
                feet.setdefault(key, (along, foot, []))[2].extend((high - one.long / 2, high + one.long / 2))
    said = []
    for key, its in lines.items():
        bearings = [number for number in its if BEARING.search(names[number])]
        if not bearings or len(its) < 2:
            continue
        along, foot, ends = feet[key]
        begin, end = (f"({', '.join(f'{value + 0.0:.5g}' for value in foot + along * high)})" for high in (min(ends), max(ends)))
        others = sorted((number for number in its if number not in bearings), key=lambda one: -its[one])
        said.append((len(its), f"- bearings {', '.join(f'P{one}' for one in bearings[:4])} on the axis from {begin} to {end}, with {', '.join(f'P{one} “{names[one]}”' for one in others[:8])}{f' and {len(others) - 8} more' if len(others) > 8 else ''}"))
    return [one for _, one in sorted(said, key=lambda one: -one[0])[:MOST_LINES]]
