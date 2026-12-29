"""Volumes, grams, and the point where it balances. The volumes are those of the shapes as they are drawn: nothing here was put on a scale."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

import numpy as np

from ..designs import Design, Version
from ..parts import apart
from ..parts.named import Part, of
from .kept import written
from .said import Row, meant

LEAST_MM3 = 0.01
CLOSE = 0.15  # further apart than that, one of both is wrong. The CAD kernel may be, on a faulty surface


class Piece(NamedTuple):
    """One single thing: a part of a STEP file in its place, or what the program drew itself."""

    whose: int  # the named part of the design that it belongs to
    name: str
    file: str  # "" for something drawn
    number: int
    mm3: float
    centre: tuple[float, float, float]  # as it is drawn
    row: Row | None = None  # what was said about it
    grams: float | None = None  # ``None`` when nobody said enough


def pieces(parts: Sequence[Part]) -> list[Piece]:
    found = []
    for at, part in enumerate(parts):
        corners = np.asarray(part.triangles, dtype=np.float64)
        runs = [one for one in part.real or ({"triangles": len(corners)},) if one["triangles"]]
        if not runs:
            continue
        begins = np.cumsum([0, *(one["triangles"] for one in runs[:-1])])
        # From one point near the part to each triangle: so many small pyramids, whose volumes are added with their signs.
        near = corners.reshape(-1, 3).mean(axis=0)
        a, b, c = (corners[:, side] - near for side in range(3))
        six = np.einsum("ij,ij->i", a, np.cross(b, c))
        volume = np.add.reduceat(six, begins) / 6
        moment = np.add.reduceat(six[:, None] * (a + b + c) / 24, begins)
        boxes = np.stack([np.minimum.reduceat(corners.min(axis=1), begins), np.maximum.reduceat(corners.max(axis=1), begins)])
        for one, mm3, its, low, high in zip(runs, volume, moment, *boxes, strict=True):
            middle = its / mm3 + near if abs(mm3) > LEAST_MM3 else (low + high) / 2
            middle = np.clip(middle, low, high)  # a surface with a gap in it has no true volume
            exact = one.get("mm3")  # of its true surfaces. Flat triangles cut a thin round part short by a few percent
            mm3 = exact if exact and abs(abs(mm3) - exact) <= CLOSE * exact else abs(mm3)
            found.append(Piece(at, one.get("name") or part.name, one.get("file", ""), one.get("part", 0), float(mm3), tuple(float(side) for side in middle)))
    return found


def names(parts: Sequence[Part], some: Sequence[Piece]) -> list[str]:
    """All names that something can be said about: those of the file, and those of the design."""

    return list(dict.fromkeys([*(one.name for one in some), *(part.name for part in parts)]))


def with_materials(parts: Sequence[Part], some: Sequence[Piece], rows: Sequence[Row]) -> list[Piece]:
    """Each with the last row that is about it, and with its grams."""

    known, whose = names(parts, some), [parts[one.whose].name for one in some]
    row_of: list[int | None] = [None] * len(some)
    for number, row in enumerate(rows):
        its = meant(row, known)
        for at, one in enumerate(some):
            if one.name in its or whose[at] in its:
                row_of[at] = number
    total = Counter[int]()
    for one, number in zip(some, row_of, strict=True):
        if number is not None:
            total[number] += one.mm3  # type: ignore[assignment]
    found = []
    for one, number in zip(some, row_of, strict=True):
        row = rows[number] if number is not None else None
        found.append(one._replace(row=row, grams=None if row is None else _grams(one, row, float(total[number]))))  # type: ignore[index]
    return found


def _grams(one: Piece, row: Row, all_mm3: float) -> float | None:
    if row["grams"] is not None:
        return row["grams"]
    if row["together"] is not None:
        return row["together"] * one.mm3 / all_mm3 if all_mm3 > 0 else None
    return None if row["g_cm3"] is None else one.mm3 / 1000 * row["g_cm3"]


class Weight(NamedTuple):
    grams: float
    centre: tuple[float, float, float] | None


def of_each(parts: Sequence[Part], some: Sequence[Piece]) -> list[Weight]:
    """Of each named part, as it is drawn: the page moves them with their joints."""

    found = []
    for at in range(len(parts)):
        mine = [one for one in some if one.whose == at and one.grams]
        grams = sum(one.grams or 0.0 for one in mine)
        found.append(Weight(grams, tuple(float(side) for side in np.average([one.centre for one in mine], axis=0, weights=[one.grams for one in mine])) if grams > 0 else None))
    return found


def balance(parts: Sequence[Part], weights: Sequence[Weight], angles: Mapping[int, float]) -> tuple[float, float, float] | None:
    """Where all of it together balances when the joints stand like this. A cord goes with what holds its beginning."""

    stands = apart.places(parts, apart.together_with(parts, angles))
    at = {part.name: one for one, part in enumerate(parts)}
    total, moment = 0.0, np.zeros(3)
    for one, (part, weight) in enumerate(zip(parts, weights, strict=True)):
        if weight.centre is not None:
            its = stands[at[part.cord["through"][0][0]] if part.cord else one]
            moment += weight.grams * (its[:3, :3] @ np.array(weight.centre) + its[:3, 3])
            total += weight.grams
    return tuple(float(side) for side in moment / total) if total > 0 else None  # type: ignore[return-value]


class Weighed(NamedTuple):
    parts: tuple[Part, ...]
    pieces: list[Piece]
    version: int | None  # for which version somebody said the materials, or ``None`` if nobody has


def weighed(design: Design, version: Version, triangles: Sequence[Any]) -> Weighed:
    real = {part["name"]: part.get("real") for part in version.with_real}
    parts = tuple(part._replace(real=tuple(real.get(part.name) or ())) for part in of(version.posed, triangles))
    said, some = written(design, version.number), pieces(parts)
    return Weighed(parts, with_materials(parts, some, said[1] if said else ()), said[0] if said else None)


def open_ones(some: Sequence[Piece]) -> list[tuple[str, int, float]]:
    """Of which nobody has said enough: the name, how many of them, and the volume of one. The largest first."""

    many, large = Counter(one.name for one in some if one.grams is None), {one.name: one.mm3 for one in some}
    return sorted(((name, count, large[name]) for name, count in many.items()), key=lambda one: -one[1] * one[2])
