"""What isn't stiff: cords, bands, springs, cables and hoses. Each goes through points that lie on other parts, and follows them.

Between two points on one and the same part it goes along with that part. Between points on two parts it is drawn straight from the one to the
other, longer or shorter than it was: so a coil spring stretches, and a cord shows how much of it would be needed. The page does the same
(`web/src/parts/cords.ts`).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

MOST_POINTS = 60
STILL = np.eye(4)


def spans(cord: Mapping[str, Any], places: Mapping[str, np.ndarray]) -> list[np.ndarray]:
    """For each stretch between two points how its corners go, as a matrix of 4 x 4. ``places``: where each part is."""

    found = []
    for (one, begin), (other, end) in itertools.pairwise(cord["through"]):
        if one == other:
            found.append(places[one])
            continue
        a, b = np.array(begin), np.array(end)
        there, its_end = _at(places[one], a), _at(places[other], b)
        old, new = b - a, its_end - there
        long, longer = float(np.linalg.norm(old)), max(1e-6, float(np.linalg.norm(new)))
        along = old / long
        carried = places[one][:3, :3]
        go = np.eye(4)
        go[:3, :3] = _shortest_turn(carried @ along, new / longer) @ carried @ (np.eye(3) + (longer / long - 1) * np.outer(along, along))
        go[:3, 3] = there - go[:3, :3] @ a
        found.append(go)
    return found


def _at(place: np.ndarray, point: np.ndarray) -> np.ndarray:
    return place[:3, :3] @ point + place[:3, 3]


def _shortest_turn(one: np.ndarray, other: np.ndarray) -> np.ndarray:
    """From the one direction to the other."""

    about, same = np.cross(one, other), float(one @ other)
    if same < -0.999999:  # right back: any line across will do
        across = np.cross(one, np.eye(3)[int(np.argmin(np.abs(one)))])
        across /= np.linalg.norm(across)
        return 2 * np.outer(across, across) - np.eye(3)
    cross = np.array([[0, -about[2], about[1]], [about[2], 0, -about[0]], [-about[1], about[0], 0]])
    return np.eye(3) + cross + cross @ cross / (1 + same)


def nearest(cord: Mapping[str, Any], points: np.ndarray) -> np.ndarray:
    """On which of its stretches each corner lies, as it is drawn. Of two that are as near, the first one."""

    least, found = np.full(len(points), np.inf), np.zeros(len(points), dtype=np.int64)
    for at, ((_, begin), (_, end)) in enumerate(itertools.pairwise(cord["through"])):
        a, along = np.array(begin), np.array(end) - np.array(begin)
        far = np.clip((points - a) @ along / float(along @ along), 0, 1)
        away = np.linalg.norm(points - a - far[:, None] * along, axis=1)
        nearer = away < least - 1e-6
        least[nearer], found[nearer] = away[nearer], at
    return found


def bent(corners: np.ndarray, cord: Mapping[str, Any], places: Mapping[str, np.ndarray]) -> np.ndarray:
    """Its triangles, where the parts have taken it."""

    flat = corners.reshape(-1, 3)
    ways = np.stack(spans(cord, places))[nearest(cord, flat)]
    return (np.einsum("nij,nj->ni", ways[:, :3, :3], flat) + ways[:, :3, 3]).reshape(corners.shape)


def line(cord: Mapping[str, Any], places: Mapping[str, np.ndarray]) -> np.ndarray:
    """The points that it goes through, where they are."""

    return np.array([_at(places[name], np.array(point)) for name, point in cord["through"]])


def needs(cord: Mapping[str, Any], places: Mapping[str, np.ndarray], turned: Mapping[str, float]) -> float:
    """How long it would have to be, in millimetres: what lies between its points, and what is wound on a drum. ``turned``: the degrees of each joint."""

    long = float(np.linalg.norm(np.diff(line(cord, places), axis=0), axis=1).sum())
    winds = cord.get("winds")
    return long + (winds["mm"] / 360 * turned.get(winds["on"], 0.0) if winds else 0.0)


def says(name: str, cord: Mapping[str, Any], drawn: float, found: Sequence[tuple[float, str]]) -> tuple[bool, str]:
    """``found``: how long it would have to be at each of the places that were looked at, and how the joints stand there, in words."""

    (least, least_at), (most, most_at) = min(found), max(found)
    room = drawn * cord["stretches"] / 100
    enough = most - drawn <= max(0.5, room)
    sentence = f"{drawn:.4g} mm as it is drawn. Of all places that were looked at it needs the most at {most_at}: {most:.4g} mm, {_more(most - drawn)}. And the least at {least_at}: {least:.4g} mm, {_more(least - drawn)}."
    if cord["stretches"]:
        sentence += f" It may stretch by {cord['stretches']:g} %, which is {room:.3g} mm."
    if not enough:
        sentence += " That is more than it gives: it would hold the joints back, or tear, unless something pays it out."
    elif drawn - least > max(2.0, 0.01 * drawn):
        sentence += " There it hangs loose, unless something takes it in."
    return enough, sentence


def _more(by: float) -> str:
    return "as much as drawn" if math.fabs(by) < 0.05 else f"{abs(by):.3g} mm {'more' if by > 0 else 'less'}"
