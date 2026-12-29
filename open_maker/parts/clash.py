"""Whether the parts of a whole machine run into each other: as it stands, and while each joint goes from its one end to its other.

A machine out of a STEP file has a thousand parts. So first their boxes are compared, all at once. What is left goes into locked boxes,
several at the same time (``box_reading/clash.py``): there their triangles are compared, and then they are cut with each other as exact shapes.
What two parts have in common there is the volume that a CAD program would show.
"""

from __future__ import annotations

import contextlib
import json
import math
import threading
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from ..engine import reading
from ..engine.errors import MakerError
from ..words import understood
from . import apart, rays
from .named import Part, of

KEPT = "clash.json"
FORMAT = 2
STEPS, MOST_STEPS, STEP_DEGREES = 6, 13, 10.0  # in so many places a joint is looked at on its way to each end. 13 for a whole turn: with 12, whatever has six arms would always look the same
NEARER = 5  # and where it hits something, so many times it is looked at halfway: then the place is known to a thirtieth of a step
LEAST_MM3 = 0.5  # less in common is a touch
LEAST_DEEP = 0.25  # millimetres. On the way of a joint, what is less deep in each other isn't cut: that is every shaft that turns in its bearing
SHOWN = 14
_ONE = threading.Lock()


class Piece(NamedTuple):
    """One single part of the file, or something that the program drew itself."""

    whose: int  # the named part of the design that it belongs to
    name: str
    corners: np.ndarray  # as it lies in the file by itself
    low: np.ndarray
    high: np.ndarray
    at: np.ndarray  # 4 x 4: where it is drawn
    file: str = ""  # none, when the program drew it itself
    number: int = 0


Pairs = dict[tuple[int, int], float]  # two pieces, and the cubic millimetres that they have in common


def rows(version: Any, triangles: Sequence[Any], files: Callable[[str], Path], keep: Callable[[str, str], None]) -> list[dict[str, str]]:
    """For "Will it print?" and for the AI. It is found out once for each version, and then it lies beside it."""

    with _ONE:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            kept = understood((version.folder / KEPT).read_text(encoding="utf-8"))
            if kept["format"] == FORMAT and kept["bent"] == version.bent:
                return [{key: str(row[key]) for key in ("id", "label", "status", "says")} for row in kept["rows"]]
        real = {part["name"]: part.get("real") for part in version.with_real}
        found = look([part._replace(real=tuple(real.get(part.name) or ())) for part in of(version.posed, triangles)], files)
        with contextlib.suppress(OSError, MakerError):
            keep(KEPT, json.dumps({"format": FORMAT, "bent": version.bent, "rows": found}, ensure_ascii=False))
        return found


def look(parts: Sequence[Part], files: Callable[[str], Path]) -> list[dict[str, str]]:
    pieces = [piece for at, part in enumerate(parts) for piece in _pieces(at, part)]
    first = apart.at_first(parts)
    stands = _places(parts, first)
    exact = _Exact(pieces, files)
    ways = [_Way(parts, at, first) for at, part in enumerate(parts) if part.bends and "with" not in part.bends]
    # All places in one go: to open a box takes longer than most of what is done in it.
    here, *on_their_way = exact.each([(stands, None), *((there, stands) for way in ways for there in way.places())])
    middles = exact.around(stands)
    for way in ways:
        mine, on_their_way = on_their_way[: len(way.steps)], on_their_way[len(way.steps) :]
        way.found(mine, here)
    for _ in range(NEARER):
        halfway = [(way, end, far, there) for way in ways for end, far, there in way.halfway()]
        for (way, end, far, _), new in zip(halfway, exact.each([(there, stands) for *_, there in halfway]), strict=True):
            way.nearer(end, far, new, here)
    found = [_at_rest(parts, pieces, here, middles), *(way.says(parts, pieces) for way in ways)]
    if exact.unsure:
        found.append(_row("unsure", "Not settled", False, f"For {len(exact.unsure)} pairs the CAD kernel gave no answer, mostly because of faulty surfaces: {_names(pieces, exact.unsure)}. They are not among the numbers above."))
    return found


def _pieces(at: int, part: Part) -> list[Piece]:
    corners, start, found = np.asarray(part.triangles, dtype=np.float64), 0, []
    for one in part.real or ({"triangles": len(corners)},):
        mine = corners[start : start + one["triangles"]]
        start += one["triangles"]
        if not len(mine):
            continue
        place = np.eye(4)
        if "at" in one:
            place[:3] = one["at"]
            mine = (mine - place[:3, 3]) @ np.linalg.inv(place[:3, :3]).T
        flat = mine.reshape(-1, 3)
        found.append(Piece(at, one.get("name") or part.name, mine, flat.min(axis=0), flat.max(axis=0), place, one.get("file", ""), one.get("part", 0)))
    return found


def _places(parts: Sequence[Part], angles: dict[int, float]) -> np.ndarray:
    """For each named part how it is moved from where it is drawn, as a matrix of 4 x 4."""

    corner = np.array([[[0.0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 0, 1], [0, 0, 0], [0, 0, 0]]])
    found = np.tile(np.eye(4), (len(parts), 1, 1))
    for at, there in enumerate(apart.posed(parts, [corner] * len(parts), apart.together_with(parts, angles))):
        zero = there[0, 0]
        found[at, :3] = np.stack([there[0, 1] - zero, there[0, 2] - zero, there[1, 0] - zero, zero], axis=1)
    return found


class _Exact:
    """The volume that two pieces have in common. What was found out for two holds wherever they stand to each other in the same way."""

    def __init__(self, pieces: Sequence[Piece], files: Callable[[str], Path]) -> None:
        self.pieces, self.files = pieces, files
        self.known: dict[Any, tuple[float, ...] | None] = {}  # how much, and its middle as the first of them sees it
        self.keys: list[dict[tuple[int, int], Any]] = []  # of the places that were asked for last
        self.unsure: set[tuple[int, int]] = set()
        self._whose = np.array([piece.whose for piece in pieces])
        self._at = np.array([piece.at for piece in pieces])
        self._middle = np.array([(piece.low + piece.high) / 2 for piece in pieces])
        self._half = np.array([(piece.high - piece.low) / 2 for piece in pieces])
        self._one, self._other = np.triu_indices(len(pieces), 1)

    def each(self, looks: Sequence[tuple[np.ndarray, np.ndarray | None]]) -> list[Pairs]:
        """For each of these places: the pairs that share some space there. With another place beside it, only those that stood otherwise
        to each other there. So two that move in different ways are among them, such as two gears, and two that move together aren't."""

        jobs: dict[Any, tuple[tuple[int, int], np.ndarray, float]] = {}
        said = []
        for stands, before in looks:
            keys = {}
            for pair, between in self._near(stands, before):
                a, b = (self.pieces[at] for at in pair)
                how = (np.round(between[:3], 3) + 0.0).tobytes()
                key = keys[pair] = (a.file, a.number, b.file, b.number, how) if a.file and b.file else (*pair, how)
                if key not in self.known:
                    jobs.setdefault(key, (pair, between, 0.0 if before is None else LEAST_DEEP))
            said.append(keys)
        if jobs:
            self._ask(jobs)
        self.keys = said
        self.unsure |= {pair for keys in said for pair, key in keys.items() if self.known[key] is None}
        return [{pair: common[0] for pair, key in keys.items() if (common := self.known[key]) is not None and common[0] >= LEAST_MM3} for keys in said]

    def around(self, stands: np.ndarray) -> dict[tuple[int, int], np.ndarray]:
        """Of the first of the places that were asked for last: the middle of what each pair shares there."""

        found = {}
        for pair, key in self.keys[0].items():
            if (common := self.known[key]) and common[0] >= LEAST_MM3:
                piece = self.pieces[pair[0]]
                found[pair] = (stands[piece.whose] @ piece.at @ np.array([*common[1:], 1.0]))[:3]
        return found

    def _near(self, stands: np.ndarray, before: np.ndarray | None) -> list[tuple[tuple[int, int], np.ndarray]]:
        """Pairs whose boxes meet, each box lying as its part does, and how the second stands to the first."""

        there = stands[self._whose] @ self._at
        middle = np.einsum("nij,nj->ni", there[:, :3, :3], self._middle) + there[:, :3, 3]
        reach = np.einsum("nij,nj->ni", np.abs(there[:, :3, :3]), self._half) - 0.01
        one, other = self._one, self._other
        if before is not None:
            moved = _otherwise(stands, before)[self._whose[one], self._whose[other]]
            one, other = one[moved], other[moved]
        near = (np.abs(middle[one] - middle[other]) < reach[one] + reach[other]).all(axis=1)
        one, other = one[near], other[near]
        between = np.linalg.inv(there[one]) @ there[other]
        meets = np.ones(len(one), dtype=bool)
        for a, b, way in ((one, other, between), (other, one, np.linalg.inv(between))):  # seen from the one, and from the other
            away = np.abs(np.einsum("nij,nj->ni", way[:, :3, :3], self._middle[b]) + way[:, :3, 3] - self._middle[a])
            meets &= (away < self._half[a] + np.einsum("nij,nj->ni", np.abs(way[:, :3, :3]), self._half[b]) - 0.01).all(axis=1)
        return [((int(a), int(b)), way) for a, b, way in zip(one[meets], other[meets], between[meets], strict=True)]

    def _ask(self, jobs: dict[Any, tuple[tuple[int, int], np.ndarray, float]]) -> None:
        asked, keys = [], []
        for key, (pair, between, least) in jobs.items():
            a, b = (self.pieces[at] for at in pair)
            if a.file and b.file:
                keys.append(key)
                asked.append([[a.file, a.number], [b.file, b.number], np.round(between[:3], 9).tolist(), least])
            else:  # what the program drew itself is measured by its triangles
                its = b.corners @ between[:3, :3].T + between[:3, 3]
                (low, high), (its_low, its_high) = rays.box_of(a.corners), rays.box_of(its)
                self.known[key] = (rays.overlap_mm3(a.corners, its), *((np.maximum(low, its_low) + np.minimum(high, its_high)) / 2))
        if asked:
            names = {some[0] for pair in asked for some in pair[:2]}
            self.known |= dict(zip(keys, reading.common_volumes({name: self.files(name) for name in names}, asked), strict=True))


def _otherwise(stands: np.ndarray, before: np.ndarray) -> np.ndarray:
    """For each two named parts: whether they stand to each other otherwise than before."""

    now, then = (np.einsum("aij,bjk->abik", np.linalg.inv(places), places) for places in (stands, before))
    return np.abs(now - then).max(axis=(2, 3)) > 1e-6


# In words


def _names(pieces: Sequence[Piece], pairs: set[tuple[int, int]]) -> str:
    some = list(dict.fromkeys(f"“{pieces[one].name}” with “{pieces[other].name}”" for one, other in sorted(pairs)))
    return ", ".join(some[:6]) + (f" and {len(some) - 6} more" if len(some) > 6 else "")


def _said(parts: Sequence[Part], pieces: Sequence[Piece], clashes: Pairs, middles: dict[tuple[int, int], np.ndarray] | None = None) -> str:
    """The largest first. The same two names are said once, with how often. ``middles``: where, since many parts of a machine have the same name."""

    alike: dict[tuple[str, str, int, int], list[float]] = defaultdict(list)
    where: dict[tuple[str, str, int, int], tuple[float, tuple[int, int]]] = {}
    for pair, mm3 in clashes.items():
        a, b = sorted((pieces[at] for at in pair), key=lambda piece: (piece.name, piece.whose))
        key = (a.name, b.name, a.whose, b.whose)
        alike[key].append(mm3)
        where[key] = max(where.get(key, (0.0, pair)), (mm3, pair))
    most, says = sorted(alike.items(), key=lambda one: -max(one[1])), []
    for (a_name, b_name, a_whose, b_whose), some in most[:SHOWN]:
        both = f"“{a_name}” and “{b_name}”, both in {parts[a_whose].name}" if a_whose == b_whose else f"“{a_name}” in {parts[a_whose].name} and “{b_name}” in {parts[b_whose].name}"
        spot = "" if middles is None else f" at ({', '.join(f'{round(float(one)) + 0:g}' for one in middles[where[a_name, b_name, a_whose, b_whose][1]])})"
        says.append(f"{both}: {max(some):.3g} mm³{spot}{f', {len(some)} times' if len(some) > 1 else ''}")
    return "; ".join(says) + (f"; and {len(most) - SHOWN} other pairs of names with less" if len(most) > SHOWN else "")


def _at_rest(parts: Sequence[Part], pieces: Sequence[Piece], clashes: Pairs, middles: dict[tuple[int, int], np.ndarray]) -> dict[str, str]:
    if not clashes:
        return _row("clash", "Parts in the same place", True, f"None of the {len(pieces)} parts is inside another one, as it stands now.")
    return _row("clash", "Parts in the same place", False, f"{len(clashes)} pairs of the {len(pieces)} parts share some space as it stands now. Screws in threads and press fits are among them, if they are drawn so. The largest first, and around which point: {_said(parts, pieces, clashes, middles)}.")


class _Way:
    """One joint, from how it stands to its one end and to its other."""

    def __init__(self, parts: Sequence[Part], at: int, first: dict[int, float]) -> None:
        self.parts, self.at, self.first = parts, at, first
        self.bends = parts[at].bends or {}
        begin = self.bends["at"]
        self.steps = []
        for end in (self.bends["from"], self.bends["to"]):
            if end != begin:
                # of what turns round and round, the first round is enough
                far = end if self.bends.get("slides") else begin + float(np.clip(end - begin, -360, 360))
                many = STEPS if self.bends.get("slides") else min(MOST_STEPS, max(STEPS, math.ceil(abs(far - begin) / STEP_DEGREES)))
                self.steps += [(end, begin + (far - begin) * step / many) for step in range(1, many + 1)]
        self.hits: dict[float, tuple[float, float, Pairs]] = {}  # for an end: until where it is free, where it hits something, and what
        self.later: dict[float, Pairs] = {}  # and what else it would hit further on

    def places(self) -> list[np.ndarray]:
        return [self._there(far) for _, far in self.steps]

    def _there(self, far: float) -> np.ndarray:
        return _places(self.parts, {**self.first, self.at: far})

    @staticmethod
    def _new(met: Pairs, before: Pairs) -> Pairs:
        """A shaft in a press fit is in its hole before, and stays there while it turns."""

        return {pair: mm3 for pair, mm3 in met.items() if mm3 > LEAST_MM3 + 1.2 * before.get(pair, 0.0)}

    def found(self, met: Sequence[Pairs], before: Pairs) -> None:
        free = dict.fromkeys((self.bends["from"], self.bends["to"]), self.bends["at"])
        for (end, far), its in zip(self.steps, met, strict=True):
            new = self._new(its, before)
            if end in self.hits:
                later = self.later.setdefault(end, {})
                later |= {pair: max(mm3, later.get(pair, 0.0)) for pair, mm3 in new.items()}
            elif new:
                self.hits[end] = (free[end], far, new)
            else:
                free[end] = far

    def halfway(self) -> list[tuple[float, float, np.ndarray]]:
        return [(end, (free + far) / 2, self._there((free + far) / 2)) for end, (free, far, _) in self.hits.items()]

    def nearer(self, end: float, middle: float, met: Pairs, before: Pairs) -> None:
        free, far, was = self.hits[end]
        new = self._new(met, before)
        self.hits[end] = (free, middle, new) if new else (middle, far, was)

    def says(self, parts: Sequence[Part], pieces: Sequence[Piece]) -> dict[str, str]:
        unit = " mm" if self.bends.get("slides") else "°"
        said = []
        for end, (free, far, new) in self.hits.items():
            said.append(f"Towards {end:g}{unit} it is free until {free:.4g}{unit}, and at {far:.4g}{unit} it runs into something: {_said(parts, pieces, new)}.")
            if more := {pair: mm3 for pair, mm3 in self.later.get(end, {}).items() if pair not in new or mm3 > 3 * new[pair]}:
                said.append(f"If it went on from there to {end:g}{unit}, at the most: {_said(parts, pieces, more)}.")
        free = f"Free on its way from {self.bends['from']:g}{unit} to {self.bends['to']:g}{unit}, looked at in {len(self.steps)} places, the other joints as they stand. What touches by less than {LEAST_DEEP:g} mm isn't counted there."
        return _row(f"joint-{self.at + 1}", f"{self.bends['label']} moves", not said, " ".join(said) or free)


def _row(name: str, label: str, good: bool, sentence: str) -> dict[str, str]:
    return {"id": name, "label": label, "status": "good" if good else "look", "says": sentence}
