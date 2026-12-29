"""Drawings made of lines, arcs and other curves: how large they are, what lies in them, and two of them on top of each other.

A piece of a drawing is ``["l", x, y, x, y]`` for a line, ``["a", x, y, r, begin, sweep]`` for an arc, in radians, ``["c", x, y, r]`` for a
circle, and ``["p", x, y, x, y, ...]`` for any other curve, as short straight steps. Several of them, one after the other, close a loop.

It needs nothing but NumPy: ``box_reading/flat.py`` takes it along into the box, where the drawings are made, and ``cutting.py`` compares them.
"""

from __future__ import annotations

import contextlib
import itertools
import math

import numpy as np

SAME = 0.004  # millimetres. What is so close to a line is on it


class Unsure(Exception):
    """Nothing certain came out, so nothing is said."""


def ends_of(piece: list) -> tuple[np.ndarray, np.ndarray]:
    if piece[0] == "a":
        _, x, y, r, begin, sweep = piece
        return np.array([x + r * math.cos(begin), y + r * math.sin(begin)]), np.array([x + r * math.cos(begin + sweep), y + r * math.sin(begin + sweep)])
    if piece[0] == "c":
        there = np.array([piece[1] + piece[3], piece[2]])
        return there, there
    return np.array(piece[1:3]), np.array(piece[-2:])


def turned(piece: list) -> list:
    if piece[0] == "a":
        return ["a", *piece[1:4], piece[4] + piece[5], -piece[5]]
    if piece[0] == "c":
        return piece
    return [piece[0], *np.array(piece[1:]).reshape(-1, 2)[::-1].reshape(-1).tolist()]


def loops_of(pieces: list[list], gap: float) -> list[list[list]]:
    """Closed loops out of their pieces, each in its order. No two ends that belong together are further than ``gap`` apart."""

    pieces = [one for one in pieces if (length_of([one]) if one[0] in "ac" else np.ptp(np.array(one[1:]).reshape(-1, 2), axis=0).max()) > 1e-5]
    ends = [tuple(tuple(map(float, end)) for end in ends_of(one)) for one in pieces]
    cells: dict[tuple[int, int], list[tuple[int, int]]] = {}
    for at, both in enumerate(ends):
        for back, (x, y) in enumerate(both):
            cells.setdefault((math.floor(x / 0.1), math.floor(y / 0.1)), []).append((at, back))
    used, found = set(), []
    for begin in range(len(pieces)):
        if begin in used:
            continue
        used.add(begin)
        loop, here = [pieces[begin]], ends[begin][1]
        while pieces[begin][0] != "c" and (math.dist(here, ends[begin][0]) > gap or (len(loop) == 1 and length_of(loop) < 4 * gap)):
            x, y = (math.floor(one / 0.1) for one in here)
            near = [(math.dist(ends[at][back], here), at, back) for i in (-1, 0, 1) for j in (-1, 0, 1) for at, back in cells.get((x + i, y + j), ()) if at not in used]
            if not near or min(near)[0] > gap:
                raise Unsure("its outline is not closed")
            _, at, back = min(near)
            used.add(at)
            loop.append(turned(pieces[at]) if back else pieces[at])
            here = ends[at][1 - back]
        found.append(_tidy(loop))
    return [loop for loop in found if loop]


def _tidy(loop: list[list]) -> list[list]:
    """Pieces that go on in the same line or on the same circle become one, and all ends meet."""

    at = 0
    while len(loop) > 1 and at < len(loop):  # the last one goes on in the first
        both = as_one(loop[at - 1], loop[at])
        if both is None:
            at += 1
            continue
        loop[at] = both
        del loop[at - 1]
        at = max(0, at - 1)
    if len(loop) == 1 and loop[0][0] == "a" and abs(abs(loop[0][5]) - 2 * math.pi) < 1e-2:
        return [["c", *loop[0][1:4]]]
    if len(loop) == 1 and loop[0][0] in "al" or len(loop) == 2 and all(one[0] == "l" for one in loop):
        if length_of(loop) < 0.1:
            return []
        raise Unsure("its outline is not closed")
    whole = []
    for at, one in enumerate(loop):
        before, one = loop[at - 1], list(one)
        end, begin = ends_of(before)[1], ends_of(one)[0]
        if one[0] != "c" and math.dist(end, begin) > 1e-9:
            if one[0] in "lp":
                one[1:3] = map(float, end)
                loop[at] = one
            elif before[0] in "lp":
                before[-2:] = map(float, begin)
            else:
                whole.append(["l", *map(float, end), *map(float, begin)])
        whole.append(one)
    return whole


def as_one(one: list, other: list) -> list | None:
    if one[0] == other[0] == "l":
        a, b, c, d = (np.array(some) for some in (one[1:3], one[3:5], other[1:3], other[3:5]))
        long = float(np.linalg.norm(d - a))
        if long > 1e-6 and (b - a) @ (d - c) > 0 and max(abs(float(np.cross([*(d - a), 0], [*(some - a), 0])[2])) / long for some in (b, c)) < 1e-4:
            return ["l", *a, *d]
    if one[0] == other[0] == "a" and one[5] * other[5] > 0 and np.abs(np.array(one[1:4]) - np.array(other[1:4])).max() < 1e-3 and abs(one[5] + other[5]) < 2 * math.pi + 1e-3:
        return ["a", *one[1:5], one[5] + other[5]]
    return None


def line_or_arc(points: np.ndarray, close: float = 2e-4) -> list | None:
    a, b = points[0], points[-1]
    long = float(np.linalg.norm(b - a))
    if long > 1e-6:
        off = np.abs(np.cross(np.append(b - a, 0) / long, np.c_[points - a, np.zeros(len(points))])[:, 2]).max()
        steps = (points[1:] - points[:-1]) @ (b - a)
        if off < close and steps.min() > -1e-9:
            return ["l", *a, *b]
    middle = points.mean(axis=0)
    some = points - middle
    (x, y, rest), *_ = np.linalg.lstsq(np.c_[2 * some, np.ones(len(some))], (some**2).sum(axis=1), rcond=None)
    if (square := rest + x * x + y * y) <= 0 or (r := math.sqrt(square)) > 1e4:
        return None
    middle = middle + np.array([x, y])
    if np.abs(np.linalg.norm(points - middle, axis=1) - r).max() > close:
        return None
    turns = np.diff(np.unwrap(np.arctan2(*(points - middle).T[::-1])))
    if not ((turns > 0).all() or (turns < 0).all()):
        return None
    return ["a", *middle, r, math.atan2(*(a - middle)[::-1]), float(turns.sum())]


def off_chords(points: np.ndarray) -> float:
    """How far every second point is from the line between its neighbours."""

    a, b, some = points[:-1:2], points[2::2], points[1::2]
    along = b - a
    at = np.clip(((some - a) * along).sum(axis=1) / np.maximum((along**2).sum(axis=1), 1e-18), 0, 1)
    return float(np.linalg.norm(some - a - at[:, None] * along, axis=1).max())


def length_of(loop: list[list]) -> float:
    total = 0.0
    for piece in loop:
        if piece[0] in "ac":
            total += piece[3] * (abs(piece[5]) if piece[0] == "a" else 2 * math.pi)
        else:
            total += float(np.linalg.norm(np.diff(np.array(piece[1:]).reshape(-1, 2), axis=0), axis=1).sum())
    return total


def area_of(loop: list[list]) -> float:
    """Exact, and more than nothing when it goes around against the clock."""

    total = 0.0
    for piece in loop:
        if piece[0] == "c":
            return math.pi * piece[3] ** 2
        if piece[0] == "a":
            _, x, y, r, begin, sweep = piece
            total += r * (x * (math.sin(begin + sweep) - math.sin(begin)) - y * (math.cos(begin + sweep) - math.cos(begin)) + r * sweep) / 2
        else:
            points = np.array(piece[1:]).reshape(-1, 2)
            total += float((points[:-1, 0] * points[1:, 1] - points[1:, 0] * points[:-1, 1]).sum()) / 2
    return total


def _drawn(loop: list[list]) -> np.ndarray:
    """A loop as corners, close enough to tell inside from outside."""

    some = []
    for piece in loop:
        if piece[0] in "ac":
            x, y, r = piece[1:4]
            begin, sweep = piece[4:] if piece[0] == "a" else (0.0, 2 * math.pi)
            step = math.sqrt(8 * 0.4 * SAME / r) if r > SAME else 1.0
            around = np.linspace(begin, begin + sweep, max(3, int(abs(sweep) / min(step, 0.5)) + 2))[:-1]
            some.append(np.c_[x + r * np.cos(around), y + r * np.sin(around)])
        else:
            some.append(np.array(piece[1:]).reshape(-1, 2)[:-1])
    return np.concatenate(some)


class Region:
    """What a cut straight through leaves: one or more outlines with holes in them."""

    def __init__(self, loops: list[list[list]]) -> None:
        self.loops = loops
        self.drawn = [_drawn(loop) for loop in loops]
        self.sizes = [abs(area_of(loop)) for loop in loops]
        self.depth = [sum(bool(inside(other, self.some(at))) for to, other in enumerate(self.drawn) if to != at) for at in range(len(loops))]
        self.area = float(sum(size * (-1 if deep % 2 else 1) for size, deep in zip(self.sizes, self.depth, strict=True)))
        self.lines, self.arcs = _measured(loops)

    def some(self, at: int) -> np.ndarray:
        """A point just inside of one of the loops."""

        points = self.drawn[at]
        for a, b in itertools.pairwise(np.concatenate([points, points[:1]])):
            if (long := float(np.linalg.norm(b - a))) > 0.02:
                aside = np.array([a[1] - b[1], b[0] - a[0]]) / long * 0.005
                for one in ((a + b) / 2 + aside, (a + b) / 2 - aside):
                    if inside(points, one[None])[0]:
                        return one[None]
        return points.mean(axis=0)[None]

    @property
    def outlines(self) -> int:
        return sum(deep % 2 == 0 for deep in self.depth)

    def has(self, points: np.ndarray) -> np.ndarray:
        return np.sum([inside(one, points) for one in self.drawn], axis=0) % 2 == 1

    def off(self, points: np.ndarray, near: float = 0.5) -> np.ndarray:
        """How far away its lines are, where that is less than ``near``. Else without end."""

        away = np.full(len(points), np.inf)
        for start in range(0, len(self.lines), 64):  # these lie beside each other
            some = self.lines[start : start + 64]
            low, high = np.minimum(some[:, :2], some[:, 2:]).min(axis=0) - near, np.maximum(some[:, :2], some[:, 2:]).max(axis=0) + near
            here = np.flatnonzero(((points >= low) & (points <= high)).all(axis=1))
            a, along = some[:, :2], some[:, 2:] - some[:, :2]
            long = np.maximum((along**2).sum(axis=1), 1e-18)
            for few in np.array_split(here, len(here) // 4000 + 1):
                out = points[few][:, None] - a
                at = np.clip((out * along).sum(axis=2) / long, 0, 1)
                away[few] = np.minimum(away[few], np.sqrt(((out - at[..., None] * along) ** 2).sum(axis=2)).min(axis=1))
        for x, y, r, begin, sweep in self.arcs:
            out = points - (x, y)
            there = np.abs(np.hypot(out[:, 0], out[:, 1]) - r)
            here = np.flatnonzero(there < near)
            if abs(sweep) < 2 * math.pi - 1e-6 and len(here):
                angle = np.arctan2(out[here, 1], out[here, 0]) - begin
                on = (angle * math.copysign(1, sweep)) % (2 * math.pi) <= abs(sweep)
                ends = np.min([np.hypot(out[here, 0] - r * math.cos(at), out[here, 1] - r * math.sin(at)) for at in (begin, begin + sweep)], axis=0)
                there[here] = np.where(on, there[here], ends)
            away[here] = np.minimum(away[here], there[here])
        return np.where(away < near, away, np.inf)

    def covers(self, other: Region) -> bool:
        """Whether nothing of the other one is outside of this one."""

        points = np.concatenate([(one + np.roll(one, 1, axis=0)) / 2 for one in other.drawn])
        points = points[~self.has(points)]
        if (self.off(points) > SAME).any():
            return False
        holes = np.array([self.some(at)[0] for at, deep in enumerate(self.depth) if deep % 2]).reshape(-1, 2)
        holes = holes[other.has(holes)]
        return not (other.off(holes) > SAME).any()

    def holes(self) -> np.ndarray:
        """For each hole a few points deep in it."""

        dice, found = np.random.default_rng(1), []
        for at, deep in enumerate(self.depth):
            if deep % 2:
                low, high = self.drawn[at].min(axis=0), self.drawn[at].max(axis=0)
                points = np.concatenate([(low + high)[None] / 2, low + dice.random((60, 2)) * (high - low)])
                points = points[inside(self.drawn[at], points) & ~self.has(points)]
                if len(points):
                    found.append(points[np.argsort(-np.minimum(self.off(points), 0.5), kind="stable")[:6]])
        return np.concatenate(found) if found else np.zeros((0, 2))


def _measured(loops: list[list[list]]) -> tuple[np.ndarray, list[tuple[float, ...]]]:
    lines, arcs = [], []
    for piece in itertools.chain(*loops):
        if piece[0] == "c":
            arcs.append((*piece[1:4], 0.0, 2 * math.pi))
        elif piece[0] == "a":
            arcs.append(tuple(piece[1:]))
        else:
            points = np.array(piece[1:]).reshape(-1, 2)
            lines.append(np.c_[points[:-1], points[1:]])
    return np.concatenate(lines) if lines else np.zeros((0, 4)), arcs


def inside(corners: np.ndarray, points: np.ndarray) -> np.ndarray:
    a, b, crossed = corners, np.roll(corners, -1, axis=0), np.zeros(len(points), dtype=np.int64)
    for start in range(0, len(a), 64):  # these lie beside each other
        one, other = a[start : start + 64], b[start : start + 64]
        low, high = min(one[:, 1].min(), other[:, 1].min()), max(one[:, 1].max(), other[:, 1].max())
        here = np.flatnonzero((points[:, 1] >= low) & (points[:, 1] <= high) & (points[:, 0] <= max(one[:, 0].max(), other[:, 0].max())))
        for few in np.array_split(here, len(here) // 4000 + 1):
            x, y = points[few, :1], points[few, 1:]
            with np.errstate(divide="ignore", invalid="ignore"):
                crossed[few] += (((one[:, 1] > y) != (other[:, 1] > y)) & (x < (other[:, 0] - one[:, 0]) * (y - one[:, 1]) / (other[:, 1] - one[:, 1]) + one[:, 0])).sum(axis=1)
    return crossed % 2 == 1


Lay = tuple[np.ndarray, np.ndarray]


def limits_of(region: Region) -> tuple[np.ndarray, np.ndarray]:
    """Exact, also where an arc reaches out."""

    some = [region.lines.reshape(-1, 2)] if len(region.lines) else []
    some += [np.array(_reach(["a", *arc])) for arc in region.arcs]
    points = np.concatenate(some)
    return points.min(axis=0), points.max(axis=0)


def _reach(piece: list) -> list[list[float]]:
    """The ends of an arc, and where it is farthest left, right, up and down."""

    x, y, r = piece[1:4]
    begin, sweep = piece[4:] if piece[0] == "a" else (0.0, 2 * math.pi)
    quarters = [at * math.pi / 2 for at in range(math.ceil(min(begin, begin + sweep) / (math.pi / 2)), math.floor(max(begin, begin + sweep) / (math.pi / 2)) + 1)]
    return [[x + r * math.cos(at), y + r * math.sin(at)] for at in (begin, begin + sweep, *quarters)]


def rotation(angle: float) -> np.ndarray:
    quarter = angle / (math.pi / 2)
    if abs(quarter - round(quarter)) < 1e-7:
        c, s = [(1, 0), (0, 1), (-1, 0), (0, -1)][round(quarter) % 4]
        return np.array([[c, -s], [s, c]], dtype=float)
    return np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])


def moved_piece(piece: list, lay: Lay) -> list:
    turn, by = lay
    if piece[0] in "ac":
        middle = turn @ np.array(piece[1:3]) + by
        if piece[0] == "c":
            return ["c", *middle, piece[3]]
        first = turn @ np.array([math.cos(piece[4]), math.sin(piece[4])])
        return ["a", *middle, piece[3], math.atan2(first[1], first[0]), piece[5] * math.copysign(1, np.linalg.det(turn))]
    return [piece[0], *(np.array(piece[1:]).reshape(-1, 2) @ turn.T + by).reshape(-1).tolist()]


def moved_all(region: Region, lay: Lay) -> Region:
    return Region([[moved_piece(piece, lay) for piece in loop] for loop in region.loops])


# Two drawings on top of each other


def together(one: Region, other: Region) -> Region:
    """What is in either of them."""

    if one.covers(other):
        return one
    if other.covers(one):
        return other
    parts, cuts = (list(itertools.chain(*one.loops)), list(itertools.chain(*other.loops))), _crossings(one, other)
    kept: list[list] = []
    for pieces, where, second in zip(parts, cuts, (False, True), strict=True):
        some = [_part(piece, a, b) for piece, at in zip(pieces, where, strict=True) for a, b in itertools.pairwise(_apart(piece, at))]
        if not some:
            continue
        its, to = (other, one) if second else (one, other)
        shares = (0.5, 0.25, 0.75, 0.05, 0.95)
        spots = np.array([[_spot(piece, share) for share in shares] for piece in some])
        off = to.off(spots.reshape(-1, 2)).reshape(-1, len(shares))
        far = np.argmax(off, axis=1)  # there it is clearest whether it lies in the other one
        clear = ~to.has(spots[np.arange(len(some)), far])
        ways = np.array([_spot(piece, 0.501) for piece in some]) - np.array([_spot(piece, 0.499) for piece in some])
        aside = np.c_[-ways[:, 1], ways[:, 0]] / np.maximum(np.linalg.norm(ways, axis=1), 1e-12)[:, None] * 3 * SAME
        left, right = (its.has(spots[:, 0] + way) | to.has(spots[:, 0] + way) for way in (aside, -aside))
        same = off.max(axis=1) <= SAME  # both have this line, so it is taken once, and only if there is nothing on one side of it
        kept += [piece for piece, stays in zip(some, np.where(same, (left != right) & (not second), clear), strict=True) if stays]
    for gap in (2 * SAME, 4 * SAME, 8 * SAME):  # where two lines cross at a small angle it is hard to say where
        with contextlib.suppress(Unsure):
            both = Region([loop for loop in loops_of(kept, gap) if 2 * abs(area_of(loop)) > 3 * SAME * length_of(loop)])  # and no gaps that are none
            if max(one.area, other.area) - 0.01 <= both.area <= one.area + other.area + 0.01 and both.covers(one) and both.covers(other):
                return both
    raise Unsure("its sections could not be laid on top of each other")


def _spot(piece: list, share: float) -> np.ndarray:
    """The point that lies so far along it, from 0 to 1."""

    if piece[0] in "ac":
        x, y, r = piece[1:4]
        begin, sweep = piece[4:] if piece[0] == "a" else (0.0, 2 * math.pi)
        return np.array([x + r * math.cos(begin + share * sweep), y + r * math.sin(begin + share * sweep)])
    points = np.array(piece[1:]).reshape(-1, 2)
    at = min(max(share, 0.0), 1.0) * (len(points) - 1)
    first = min(int(at), len(points) - 2)
    return points[first] + (at - first) * (points[first + 1] - points[first])


def _part(piece: list, a: float, b: float) -> list:
    if a <= 0 and b >= 1:
        return piece
    if piece[0] in "ac":
        begin, sweep = piece[4:] if piece[0] == "a" else (0.0, 2 * math.pi)
        return ["a", *piece[1:4], begin + a * sweep, (b - a) * sweep]
    points = np.array(piece[1:]).reshape(-1, 2)
    many = len(points) - 1
    between = points[[at for at in range(len(points)) if a * many + 1e-6 < at < b * many - 1e-6]]
    return [piece[0], *_spot(piece, a), *between.reshape(-1).tolist(), *_spot(piece, b)]


def _apart(piece: list, cuts: list[float]) -> list[float]:
    least = 0.25 * SAME / max(length_of([piece]), 1e-9)
    found = [0.0]
    for one in sorted(cuts):
        if found[-1] + least < one < 1 - least:
            found.append(one)
    return [*found, 1.0]


def _crossings(one: Region, other: Region) -> tuple[list[list[float]], list[list[float]]]:
    """For each piece of both drawings where a line of the other one meets it, or ends beside it."""

    sides = [_simple_pieces(region) for region in (one, other)]
    cuts: tuple[list[list[float]], list[list[float]]] = tuple([[] for _ in itertools.chain(*region.loops)] for region in (one, other))  # type: ignore[assignment]
    boxes = [(np.array([np.min(part[4], axis=0) for part in side]) - SAME, np.array([np.max(part[4], axis=0) for part in side]) + SAME) for side in sides]
    for at, part in enumerate(sides[0]):
        for to in np.flatnonzero(((boxes[0][0][at] <= boxes[1][1]) & (boxes[0][1][at] >= boxes[1][0])).all(axis=1)):
            its = sides[1][to]
            points = np.concatenate([_meet(part[3], its[3]), ends_of(part[3]), ends_of(its[3])])
            for which, (number, begin, share, piece, _) in enumerate((part, its)):
                cuts[which][number] += [begin + share * where for where in _where(piece, points)]
    return cuts


def _simple_pieces(region: Region) -> list[tuple[int, float, float, list, np.ndarray]]:
    """Only lines, arcs and circles: the number of the piece it is from, where in it it begins, how much of it it is, itself, and corners of a box around it."""

    found = []
    for number, piece in enumerate(itertools.chain(*region.loops)):
        if piece[0] == "p":
            points = np.array(piece[1:]).reshape(-1, 2)
            found += [(number, at / (len(points) - 1), 1 / (len(points) - 1), ["l", *a, *b], np.array([a, b])) for at, (a, b) in enumerate(itertools.pairwise(points))]
        elif piece[0] == "l":
            found.append((number, 0.0, 1.0, piece, np.array(piece[1:]).reshape(2, 2)))
        else:
            found.append((number, 0.0, 1.0, piece, np.array(_reach(piece))))
    return found


def _meet(one: list, other: list) -> np.ndarray:
    """Where the line or circle of one meets that of the other, also beyond their ends."""

    if one[0] == other[0] == "l":
        a, b, c, d = np.array(one[1:3]), np.array(one[3:5]), np.array(other[1:3]), np.array(other[3:5])
        (px, py), (qx, qy) = b - a, d - c
        across = px * qy - py * qx
        if abs(across) < 1e-9 * max(1e-9, math.hypot(px, py) * math.hypot(qx, qy)):
            return np.zeros((0, 2))
        return (a + (b - a) * ((c - a)[0] * qy - (c - a)[1] * qx) / across)[None]
    if one[0] != "l" and other[0] != "l":
        middle, r, to, s = np.array(one[1:3]), one[3], np.array(other[1:3]), other[3]
        far = math.dist(middle, to)
        if far < 1e-6:
            return np.zeros((0, 2))
        along, way = (far * far + r * r - s * s) / (2 * far), (to - middle) / far
    else:
        line, circle = (one, other) if one[0] == "l" else (other, one)
        a, b, middle, r = np.array(line[1:3]), np.array(line[3:5]), np.array(circle[1:3]), circle[3]
        long = math.dist(a, b)
        if long < 1e-9:
            return np.zeros((0, 2))
        way = np.array([a[1] - b[1], b[0] - a[0]]) / long
        along = float((a - middle) @ way)
    if abs(along) > r + SAME:
        return np.zeros((0, 2))
    aside = np.array([-way[1], way[0]]) * math.sqrt(max(0.0, r * r - along * along))
    return np.array([middle + along * way + aside, middle + along * way - aside])


def _where(piece: list, points: np.ndarray) -> list[float]:
    """How far along the piece these points lie, for those that lie on it."""

    if piece[0] == "l":
        a, along = np.array(piece[1:3]), np.array(piece[3:5]) - np.array(piece[1:3])
        share = np.clip((points - a) @ along / max(float(along @ along), 1e-18), 0, 1)
        return share[np.linalg.norm(points - a - share[:, None] * along, axis=1) < SAME].tolist()
    x, y, r = piece[1:4]
    begin, sweep = piece[4:] if piece[0] == "a" else (0.0, 2 * math.pi)
    out = points - np.array([x, y])
    share = (np.arctan2(out[:, 1], out[:, 0]) - begin) * math.copysign(1, sweep) % (2 * math.pi) / abs(sweep)
    return share[(np.abs(np.hypot(out[:, 0], out[:, 1]) - r) < SAME) & (share <= 1)].tolist()
