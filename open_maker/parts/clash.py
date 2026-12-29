"""Whether the parts of a whole machine run into each other: as it stands, while each joint goes from its one end to its other, and
while several of them move together.

A machine out of a STEP file has a thousand parts. So first their boxes are compared, all at once. What is left goes into locked boxes,
several at the same time (``box_reading/clash.py``): there their triangles are compared, and then they are cut with each other as exact shapes.
What two parts have in common there is the volume that a CAD program would show.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import threading
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from ..engine import reading
from ..engine.errors import MakerError
from ..words import understood
from . import apart, cords, poses, rays
from .named import Part, of

KEPT = "clash.json"
FORMAT = 4
NEARER = 5  # and where it hits something, so many times it is looked at halfway: then the place is known to a thirtieth of a step
LEAST_MM3 = 0.5  # less in common is a touch
LEAST_DEEP = 0.25  # millimetres. On the way of a joint, what is less deep in each other isn't cut: that is every shaft that turns in its bearing
SHOWN = 14
HAIRS = (0.0137, -0.0093, 0.0311)  # degrees or millimetres. The kernel is wrong now and then for one place alone, by many cubic millimetres: mostly where round surfaces touch all around. What really is in the way is still there when the joints stand by this further
Look = Callable[[float], np.ndarray]  # where the parts are, with the joints that are looked at by so much further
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
    pieces = [piece for at, part in enumerate(parts) if not part.cord for piece in _pieces(at, part)]
    first = apart.at_first(parts)
    stands = apart.places(parts, first)
    exact = _Exact(pieces, files)
    ways = [_Way(parts, at, first) for at, part in enumerate(parts) if part.bends and "with" not in part.bends]
    # All places in one go: to open a box takes longer than most of what is done in it.
    here, *on_their_way = exact.each([(lambda _: stands, None), *((there, stands) for way in ways for there in way.places())])
    middles = exact.around(stands)
    for way in ways:
        mine, on_their_way = on_their_way[: len(way.steps)], on_their_way[len(way.steps) :]
        way.found(mine, here)
    for _ in range(NEARER):
        halfway = [(way, end, far, there) for way in ways for end, far, there in way.halfway()]
        for (way, end, far, _), new in zip(halfway, exact.each([(there, stands) for *_, there in halfway]), strict=True):
            way.nearer(end, far, new, here)
    found = [_at_rest(parts, pieces, here, middles), *(way.says(parts, pieces) for way in ways)]
    found += _Together(parts, pieces, exact, first, here, {pair for way in ways for pair in way.all_hits()}).rows()
    found += [_row(*row) for row in poses.cord_rows(parts)] + _in_the_way_of_cords(parts, pieces, first)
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


class _Exact:
    """The volume that two pieces have in common. What was found out for two holds wherever they stand to each other in the same way."""

    def __init__(self, pieces: Sequence[Piece], files: Callable[[str], Path]) -> None:
        self.pieces, self.files = pieces, files
        self.known: dict[Any, tuple[float, ...] | None] = {}  # how much, and its middle as the first of them sees it
        self.keys: list[dict[tuple[int, int], Any]] = []  # of the places that were asked for last
        self.unsure: set[tuple[int, int]] = set()
        self.sure: set[tuple[int, int]] = set()  # pairs that really do run into each other somewhere
        self._whose = np.array([piece.whose for piece in pieces])
        self._at = np.array([piece.at for piece in pieces])
        self._middle = np.array([(piece.low + piece.high) / 2 for piece in pieces])
        self._half = np.array([(piece.high - piece.low) / 2 for piece in pieces])
        self._one, self._other = np.triu_indices(len(pieces), 1)
        self._pieces_of = {whose: np.flatnonzero(self._whose == whose) for whose in set(self._whose.tolist())}
        self._pairs_of: dict[tuple[int, int], tuple[np.ndarray, np.ndarray]] = {}

    def each(self, looks: Sequence[tuple[Look, np.ndarray | None]]) -> list[Pairs]:
        """For each of these places: the pairs that share some space there. With another place beside it, only those that stood otherwise
        to each other there. So two that move in different ways are among them, such as two gears, and two that move together aren't."""

        return self._each([(self._near(look(0.0), before), None if before is None else look) for look, before in looks])

    def each_of(self, looks: Sequence[tuple[Look, Sequence[tuple[int, int]]]]) -> list[Pairs]:
        """The same, but for each place only between these named parts."""

        return self._each([(self._near_of(look(0.0), whose), look) for look, whose in looks])

    def _each(self, looks: Sequence[tuple[list[tuple[tuple[int, int], np.ndarray]], Look | None]]) -> list[Pairs]:
        jobs: dict[Any, tuple[tuple[int, int], np.ndarray, Look | None]] = {}
        said = []
        for near, look in looks:
            keys = {}
            for pair, between in near:
                a, b = (self.pieces[at] for at in pair)
                how = (np.round(between[:3], 3) + 0.0).tobytes()
                key = keys[pair] = (a.file, a.number, b.file, b.number, how) if a.file and b.file else (*pair, how)
                if key not in self.known:
                    jobs.setdefault(key, (pair, between, look))
            said.append(keys)
        if jobs:
            self.known |= self._ask(jobs)
            self._once_more(jobs)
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

        one, other = self._one, self._other
        if before is not None:
            moved = _otherwise(stands, before)[self._whose[one], self._whose[other]]
            one, other = one[moved], other[moved]
        return self._meet(stands, one, other)

    def _near_of(self, stands: np.ndarray, whose: Sequence[tuple[int, int]]) -> list[tuple[tuple[int, int], np.ndarray]]:
        some = []
        for one, other in whose:
            if (one, other) not in self._pairs_of:
                a, b = (self._pieces_of.get(at, np.zeros(0, dtype=np.int64)) for at in (one, other))
                self._pairs_of[one, other] = np.repeat(a, len(b)), np.tile(b, len(a))
            some.append(self._pairs_of[one, other])
        return self._meet(stands, *(np.concatenate(side) for side in zip(*some, strict=True))) if some else []

    def _meet(self, stands: np.ndarray, one: np.ndarray, other: np.ndarray) -> list[tuple[tuple[int, int], np.ndarray]]:
        there = stands[self._whose] @ self._at
        middle = np.einsum("nij,nj->ni", there[:, :3, :3], self._middle) + there[:, :3, 3]
        reach = np.einsum("nij,nj->ni", np.abs(there[:, :3, :3]), self._half) - 0.01
        near = (np.abs(middle[one] - middle[other]) < reach[one] + reach[other]).all(axis=1)
        one, other = one[near], other[near]
        between = np.linalg.inv(there[one]) @ there[other]
        meets = np.ones(len(one), dtype=bool)
        for a, b, way in ((one, other, between), (other, one, np.linalg.inv(between))):  # seen from the one, and from the other
            away = np.abs(np.einsum("nij,nj->ni", way[:, :3, :3], self._middle[b]) + way[:, :3, 3] - self._middle[a])
            meets &= (away < self._half[a] + np.einsum("nij,nj->ni", np.abs(way[:, :3, :3]), self._half[b]) - 0.01).all(axis=1)
        return [((int(a), int(b)), way) for a, b, way in zip(one[meets], other[meets], between[meets], strict=True)]

    def _once_more(self, jobs: dict[Any, tuple[tuple[int, int], np.ndarray, Look | None]]) -> None:
        """What a joint runs into has to be there a hair further on as well. And where the kernel gave no answer, it may have one there."""

        asks = {}
        for key, (pair, _, look) in jobs.items():
            common = self.known[key]
            if look and (common is None or (pair not in self.sure and common[0] >= LEAST_MM3)):
                a, b = (self.pieces[at] for at in pair)
                for by in HAIRS:
                    stands = look(by)
                    asks[key, by] = (pair, np.linalg.inv(stands[a.whose] @ a.at) @ stands[b.whose] @ b.at, look)
        if not asks:
            return
        beside: dict[Any, list[tuple[float, ...]]] = {key: [] for key, _ in asks}
        for (key, _), common in self._ask(asks).items():
            if common is not None:
                beside[key].append(common)
        for key, answers in beside.items():
            least = min(answers, key=lambda common: common[0], default=None)
            if self.known[key] is None:
                if least is None or len(answers) < 2:
                    continue  # one answer beside none is not enough to go by
                self.known[key] = least
            elif least is not None and least[0] < LEAST_MM3:
                self.known[key] = least
            if self.known[key][0] >= LEAST_MM3:
                self.sure.add(jobs[key][0])

    def _ask(self, jobs: dict[Any, tuple[tuple[int, int], np.ndarray, Look | None]]) -> dict[Any, tuple[float, ...] | None]:
        asked, keys, found = [], [], {}
        for key, (pair, between, look) in jobs.items():
            a, b = (self.pieces[at] for at in pair)
            if a.file and b.file:
                keys.append(key)
                asked.append([[a.file, a.number], [b.file, b.number], np.round(between[:3], 9).tolist(), LEAST_DEEP if look else 0.0])
            else:  # what the program drew itself is measured by its triangles
                its = b.corners @ between[:3, :3].T + between[:3, 3]
                (low, high), (its_low, its_high) = rays.box_of(a.corners), rays.box_of(its)
                found[key] = (rays.overlap_mm3(a.corners, its), *((np.maximum(low, its_low) + np.minimum(high, its_high)) / 2))
        if asked:
            names = {some[0] for pair in asked for some in pair[:2]}
            found |= dict(zip(keys, reading.common_volumes({name: self.files(name) for name in names}, asked), strict=True))
        return found


def _otherwise(stands: np.ndarray, before: np.ndarray) -> np.ndarray:
    """For each two named parts: whether they stand to each other otherwise than before."""

    now, then = (np.einsum("aij,bjk->abik", np.linalg.inv(places), places) for places in (stands, before))
    return np.abs(now - then).max(axis=(2, 3)) > 1e-6


# In words


def _names(pieces: Sequence[Piece], pairs: set[tuple[int, int]]) -> str:
    some = list(dict.fromkeys(f"“{pieces[one].name}” with “{pieces[other].name}”" for one, other in sorted(pairs)))
    return ", ".join(some[:6]) + (f" and {len(some) - 6} more" if len(some) > 6 else "")


def _said(parts: Sequence[Part], pieces: Sequence[Piece], clashes: Pairs, middles: dict[tuple[int, int], np.ndarray] | None = None, most: int = SHOWN) -> str:
    """The largest first. The same two names are said once, with how often. ``middles``: where, since many parts of a machine have the same name."""

    alike: dict[tuple[str, str, int, int], list[float]] = defaultdict(list)
    where: dict[tuple[str, str, int, int], tuple[float, tuple[int, int]]] = {}
    for pair, mm3 in clashes.items():
        a, b = sorted((pieces[at] for at in pair), key=lambda piece: (piece.name, piece.whose))
        key = (a.name, b.name, a.whose, b.whose)
        alike[key].append(mm3)
        where[key] = max(where.get(key, (0.0, pair)), (mm3, pair))
    ranked, says = sorted(alike.items(), key=lambda one: -max(one[1])), []
    for (a_name, b_name, a_whose, b_whose), some in ranked[:most]:
        both = f"“{a_name}” and “{b_name}”, both in {parts[a_whose].name}" if a_whose == b_whose else f"“{a_name}” in {parts[a_whose].name} and “{b_name}” in {parts[b_whose].name}"
        spot = "" if middles is None else f" at ({', '.join(f'{round(float(one)) + 0:g}' for one in middles[where[a_name, b_name, a_whose, b_whose][1]])})"
        says.append(f"{both}: {max(some):.3g} mm³{spot}{f', {len(some)} times' if len(some) > 1 else ''}")
    return "; ".join(says) + (f"; and {len(ranked) - most} other pairs of names with less" if len(ranked) > most else "")


def _at_rest(parts: Sequence[Part], pieces: Sequence[Piece], clashes: Pairs, middles: dict[tuple[int, int], np.ndarray]) -> dict[str, str]:
    if not clashes:
        return _row("clash", "Parts in the same place", True, f"None of the {len(pieces)} parts is inside another one, as it stands now.")
    return _row("clash", "Parts in the same place", False, f"{len(clashes)} pairs of the {len(pieces)} parts share some space as it stands now. Screws in threads and press fits are among them, if they are drawn so. The largest first, and around which point: {_said(parts, pieces, clashes, middles)}.")


class _Way:
    """One joint, from how it stands to its one end and to its other."""

    def __init__(self, parts: Sequence[Part], at: int, first: dict[int, float]) -> None:
        self.parts, self.at, self.first = parts, at, first
        self.bends = parts[at].bends or {}
        self.steps = poses.steps(parts[at])
        self.hits: dict[float, tuple[float, float, Pairs]] = {}  # for an end: until where it is free, where it hits something, and what
        self.later: dict[float, Pairs] = {}  # and what else it would hit further on

    def places(self) -> list[Look]:
        return [self._there(far) for _, far in self.steps]

    def _there(self, far: float) -> Look:
        return _look(self.parts, self.first, {self.at: far})

    def all_hits(self) -> set[tuple[int, int]]:
        return {pair for _, _, new in self.hits.values() for pair in new} | {pair for later in self.later.values() for pair in later}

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

    def halfway(self) -> list[tuple[float, float, Look]]:
        return [(end, (free + far) / 2, self._there((free + far) / 2)) for end, (free, far, _) in self.hits.items()]

    def nearer(self, end: float, middle: float, met: Pairs, before: Pairs) -> None:
        free, far, was = self.hits[end]
        new = self._new(met, before)
        self.hits[end] = (free, middle, new) if new else (middle, far, was)

    def says(self, parts: Sequence[Part], pieces: Sequence[Piece]) -> dict[str, str]:
        unit = poses.unit(parts[self.at])
        said = []
        for end, (free, far, new) in self.hits.items():
            said.append(f"Towards {end:g}{unit} it is free until {free:.4g}{unit}, and at {far:.4g}{unit} it runs into something: {_said(parts, pieces, new)}.")
            if more := {pair: mm3 for pair, mm3 in self.later.get(end, {}).items() if pair not in new or mm3 > 3 * new[pair]}:
                said.append(f"If it went on from there to {end:g}{unit}, at the most: {_said(parts, pieces, more)}.")
        free = f"Free on its way from {self.bends['from']:g}{unit} to {self.bends['to']:g}{unit}, looked at in {len(self.steps)} places, the other joints as they stand. What touches by less than {LEAST_DEEP:g} mm isn't counted there."
        return _row(f"joint-{self.at + 1}", f"{self.bends['label']} moves", not said, " ".join(said) or free)


class _Together:
    """Several joints at once. An arm that is free all the way while the lift is down may run into something once it is up."""

    def __init__(self, parts: Sequence[Part], pieces: Sequence[Piece], exact: _Exact, first: dict[int, float], here: Pairs, alone: set[tuple[int, int]]) -> None:
        self.parts, self.pieces, self.exact, self.first, self.here, self.alone = parts, pieces, exact, first, here, alone
        groups: dict[frozenset[int], list[tuple[int, int]]] = defaultdict(list)
        for pair, joints in poses.between(parts).items():
            if len(joints) > 1:
                groups[joints].append(pair)
        self.groups = [(sorted(joints), pairs) for joints, pairs in sorted(groups.items(), key=lambda one: (len(one[0]), sorted(one[0])))]
        self.boxes = {at: (np.min([low for low, _ in some], axis=0), np.max([high for _, high in some], axis=0)) for at in range(len(parts)) if (some := [_box_as_drawn(piece) for piece in pieces if piece.whose == at])}
        self.looked = 0

    def rows(self) -> list[dict[str, str]]:
        if not self.groups:
            return []
        places = [poses.together(self.parts, joints) for joints, _ in self.groups]
        self.looked = sum(map(len, places))
        met = iter(self._met([(joints, there, pairs) for (joints, pairs), some in zip(self.groups, places, strict=True) for there in some]))
        found, new = [], 0
        for (joints, pairs), some in zip(self.groups, places, strict=True):
            hits = [(there, next(met)) for there in some]
            if not any(its for _, its in hits):
                continue
            row = self._two(joints, pairs, hits) if len(joints) == 2 else self._many(joints, hits)
            if row:
                found.append(row)
                new += 1
        names = {self.parts[at].bends["label"] for joints, _ in self.groups for at in joints}  # type: ignore[index]
        begins = f"{len(names)} joints, two and more of them at a time wherever they matter to the same two parts: {len(self.groups)} such groups in {self.looked} places."
        ends = "Nothing runs into anything that wouldn't also do so when one joint moves by itself." if not new else f"In {new} of the groups what one joint may do depends on how the others stand. They follow, each by itself."
        return [_row("together", "Joints moving together", not new, f"{begins} {ends} Between these places nobody looked."), *found]

    def _met(self, looks: Sequence[tuple[Sequence[int], poses.Places, Sequence[tuple[int, int]]]]) -> list[Pairs]:
        """What runs into what at each of these places, and doesn't as it stands now."""

        asked = []
        for _, there, pairs in looks:
            look = _look(self.parts, self.first, there)
            stands = look(0.0)
            asked.append((look, [pair for pair in pairs if self._come_near(stands, *pair)]))
        return [_Way._new(its, self.here) for its in self.exact.each_of(asked)]

    def _come_near(self, stands: np.ndarray, one: int, other: int) -> bool:
        if one not in self.boxes or other not in self.boxes:
            return False
        for a, b in ((one, other), (other, one)):
            way = np.linalg.inv(stands[a]) @ stands[b]
            (low, high), (its_low, its_high) = self.boxes[a], self.boxes[b]
            middle = way[:3, :3] @ ((its_low + its_high) / 2) + way[:3, 3]
            if (np.abs(middle - (low + high) / 2) > (high - low) / 2 + np.abs(way[:3, :3]) @ ((its_high - its_low) / 2)).any():
                return False
        return True

    def _two(self, joints: list[int], pairs: Sequence[tuple[int, int]], hits: Sequence[tuple[poses.Places, Pairs]]) -> dict[str, str] | None:
        """How far the one may go, for each place of the other."""

        keeps, goes = joints if poses.turns_round(self.parts[joints[1]]) <= poses.turns_round(self.parts[joints[0]]) else joints[::-1]
        by_place: dict[float, list[tuple[float, Pairs]]] = defaultdict(list)
        for there, its in hits:
            by_place[there[keeps]].append((there[goes], its))
        begin, table = self.first[goes], []
        for far, some in sorted(by_place.items()):
            some.sort(key=lambda one: one[0])
            at = next(number for number, one in enumerate(some) if one[0] == begin)
            ends: list[list[Any]] = []
            for way in (some[at::-1], some[at:]):
                free = next((number for number, one in enumerate(way) if one[1]), None)
                ends.append([way[-1][0], way[-1][0], {}] if free is None else [None if free == 0 else way[free - 1][0], way[free][0], way[free][1]])
            table.append((far, ends))
        if len({tuple((free, hit) for free, hit, _ in ends) for _, ends in table}) == 1 and not {pair for _, its in hits for pair in its} - self.alone:
            return None  # the same as when it moves by itself
        for _ in range(NEARER - 1):
            open_ends = [(far, end) for far, ends in table for end in ends if end[0] is not None and end[0] != end[1]]
            for (_, end), its in zip(open_ends, self._met([(joints, {keeps: far, goes: (end[0] + end[1]) / 2}, pairs) for far, end in open_ends]), strict=True):
                middle = (end[0] + end[1]) / 2
                end[:] = [end[0], middle, its] if its else [middle, end[1], end[2]]
        (still, moves), said = (self.parts[keeps], self.parts[goes]), []
        for far, (low, high) in table:
            where = f"at {far:.4g}{poses.unit(still)}"
            if low[0] is None:
                said.append(f"{where} it can't stand as it does now: {_said(self.parts, self.pieces, low[2], most=2)}")
                continue
            why = {**low[2], **high[2]}
            said.append(f"{where} from {low[0]:.4g} to {high[0]:.4g}{poses.unit(moves)}" + (f" ({_said(self.parts, self.pieces, why, most=2)})" if why else ""))
        labels = [part.bends["label"] for part in (moves, still)]  # type: ignore[index]
        return _row(f"together-{joints[0] + 1}-{joints[1] + 1}", f"{labels[0]}, with {labels[1]}", False, f"How far “{labels[0]}” is free depends on “{labels[1]}”: {'; '.join(said)}.")

    def _many(self, joints: list[int], hits: Sequence[tuple[poses.Places, Pairs]]) -> dict[str, str] | None:
        """The fewest joints that have to stand otherwise than now for each two that meet."""

        easiest: dict[tuple[int, int], tuple[int, float, poses.Places, float]] = {}
        for there, its in hits:
            moved = sum(abs(self.first[at] - far) > 1e-6 for at, far in there.items())
            for pair, mm3 in its.items():
                if pair not in self.alone:
                    easiest[pair] = min(easiest.get(pair, (99, 0.0, there, 0.0)), (moved, -mm3, there, mm3), key=lambda one: one[:2])
        if not easiest:
            return None
        by_place: dict[str, Pairs] = defaultdict(dict)
        for pair, (_, _, there, mm3) in easiest.items():
            by_place[poses.said(self.parts, there, self.first)][pair] = mm3
        some = sorted(by_place.items(), key=lambda one: -max(one[1].values()))
        labels = [self.parts[at].bends["label"] for at in joints]  # type: ignore[index]
        often = sum(any(pair in easiest for pair in its) for _, its in hits)
        says = "; ".join(f"with {where}: {_said(self.parts, self.pieces, its, most=3)}" for where, its in some[:4])
        return _row(f"together-{'-'.join(str(at + 1) for at in joints)}", f"{', '.join(labels[:-1])} and {labels[-1]}", False, f"In {often} of {len(hits)} places something meets that is free when each moves by itself. The largest: {says}{f'; and {len(some) - 4} other places' if len(some) > 4 else ''}.")


def _box_as_drawn(piece: Piece) -> tuple[np.ndarray, np.ndarray]:
    ends = np.array([[(piece.low, piece.high)[number >> axis & 1][axis] for axis in range(3)] for number in range(8)]) @ piece.at[:3, :3].T + piece.at[:3, 3]
    return ends.min(axis=0), ends.max(axis=0)


def _stand(parts: Sequence[Part], angles: dict[int, float]) -> np.ndarray:
    return apart.places(parts, apart.together_with(parts, angles))


def _look(parts: Sequence[Part], first: dict[int, float], there: dict[int, float]) -> Look:
    return lambda by: _stand(parts, {**first, **{at: far + by for at, far in there.items()}})


def _in_the_way_of_cords(parts: Sequence[Part], pieces: Sequence[Piece], first: dict[int, float]) -> list[dict[str, str]]:
    """Where the middle of a cord goes through a part, somewhere on the way of the joints, and doesn't as it stands now."""

    found = []
    ways = _Cross(pieces)
    for at, part in enumerate(parts):
        if not part.cord:
            continue
        corners = np.asarray(part.triangles, dtype=np.float64).reshape(-1, 3)
        ends = np.array([point for _, point in part.cord["through"]])
        whose = cords.nearest(part.cord, corners)
        along = (ends[1:] - ends[:-1])[whose]
        thick = 2 * float(np.median(np.linalg.norm(np.cross(corners - ends[:-1][whose], along), axis=1) / np.linalg.norm(along, axis=1)))
        joints = poses.of_a_cord(parts, part.cord)
        if not joints:
            continue

        def crossed(places: poses.Places, cord: dict[str, Any] = part.cord, room: float = 1 + 1.5 * thick) -> set[int]:
            stands = _stand(parts, {**first, **places})
            line = cords.line(cord, {one.name: place for one, place in zip(parts, stands, strict=True)})
            free = [number for number, (one, other) in enumerate(itertools.pairwise(cord["through"])) if one[0] != other[0]]
            return {piece for number in free for piece in ways.through(line[number], line[number + 1], room, stands)}

        before, met = crossed({}), {}
        for places in poses.together(parts, joints):
            for piece in crossed(places) - before:
                met.setdefault(piece, poses.said(parts, places))
        if met:
            some = [f"“{pieces[piece].name}” in {parts[pieces[piece].whose].name}, for example at {where}" for piece, where in met.items()]
            says = "; ".join(some[:6]) + (f"; and {len(some) - 6} more" if len(some) > 6 else "")
        found.append(_row(f"through-{at + 1}", f"{part.name}: the way is free", not met, f"Drawn straight between its points it goes through: {says}. It has to go round there, or needs another point." if met else "Straight between its points it goes through nothing, wherever the joints stand."))
    return found


class _Cross:
    """Which pieces a straight line goes through."""

    def __init__(self, pieces: Sequence[Piece]) -> None:
        self.pieces = pieces
        self._whose = np.array([piece.whose for piece in pieces])
        self._at = np.array([piece.at for piece in pieces])
        self._low, self._high = (np.array([getattr(piece, end) for piece in pieces]) for end in ("low", "high"))

    def through(self, begin: np.ndarray, end: np.ndarray, room: float, stands: np.ndarray) -> list[int]:
        """``room``: so much at both ends isn't looked at, since there it is fastened, or lies on something."""

        long = float(np.linalg.norm(end - begin))
        if long <= 2 * room:
            return []
        begin, end = begin + (end - begin) * room / long, end - (end - begin) * room / long
        back = np.linalg.inv(stands[self._whose] @ self._at)
        a, b = (back[:, :3, :3] @ point + back[:, :3, 3] for point in (begin, end))
        way = np.where(np.abs(b - a) < 1e-9, 1e-9, b - a)
        ends = np.stack([(self._low - a) / way, (self._high - a) / way])
        near = np.maximum(ends.min(axis=0).max(axis=1), 0) <= np.minimum(ends.max(axis=0).min(axis=1), 1)
        return [int(at) for at in np.flatnonzero(near) if _goes_through(self.pieces[at].corners, a[at], b[at])]


def _goes_through(triangles: np.ndarray, begin: np.ndarray, end: np.ndarray) -> bool:
    way, one, other = end - begin, triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    across = np.cross(way, other)
    size = np.einsum("ij,ij->i", one, across)
    good = np.abs(size) > 1e-12
    size = np.where(good, size, 1.0)
    from_there = begin - triangles[:, 0]
    u = np.einsum("ij,ij->i", from_there, across) / size
    turned = np.cross(from_there, one)
    v, far = turned @ way / size, np.einsum("ij,ij->i", other, turned) / size
    return bool((good & (u >= 0) & (v >= 0) & (u + v <= 1) & (far >= 0) & (far <= 1)).any())


def _row(name: str, label: str, good: bool, sentence: str) -> dict[str, str]:
    return {"id": name, "label": label, "status": "good" if good else "look", "says": sentence}
