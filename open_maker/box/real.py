"""The parts of a STEP file, as a design's program gets them from ``step("Robot.step")``.

They are taken as they are: their triangles were made when the file was read (``box_reading/exact.py``), and are only put in their places.
So an assembly of a thousand parts is drawn in a second. The exact shape of a part is there as well, for whoever cuts something out of it.

A part may get another shape and stay the part it is, with its name, its colour and its place: wider holes, another length, another
thickness (``reshape.py``). Such a one is kept as a part of its own beside those of the file, and whatever is asked of a part later, its
weight, whether it collides, whether it holds, gets the new shape.

This runs in the box, with the program of a design. It reads what ``exact.py`` left, which came out of a box itself.
"""

from __future__ import annotations

import difflib
import io
import itertools
import json
import math
import zipfile
from fnmatch import fnmatchcase
from functools import cached_property
from pathlib import Path

import numpy as np

AS_IT_IS = np.eye(4)[:3]
CHANGED = "changed/"  # in place of the file's name, for a part with another shape. Open Maker puts the checksum of what was kept behind it
MOST_CHANGED = 60  # shapes that stay ready while somebody moves a slider
_NUMBERS = itertools.count(1_000_000)  # of changed parts: none that a file has, and none twice among several files
AXES = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


class File:
    """One STEP file. Opened once, however often the program asks for it."""

    def __init__(self, name: str, packed: str) -> None:
        self.name, self._packed = name, packed
        with zipfile.ZipFile(packed) as inside:
            about = json.loads(inside.read("index.json"))
            with inside.open("points.npy") as some:
                points = np.load(some, allow_pickle=False).astype(np.float64)
            with inside.open("corners.npy") as some:
                corners = np.load(some, allow_pickle=False).astype(np.int64)
        self.parts, self.meshes, a, b = {}, {}, 0, 0
        for part in about["parts"]:
            self.parts[part["part"]] = part
            self.meshes[part["part"]] = points[a : a + part["points"]][corners[b : b + part["corners"]]]
            a, b = a + part["points"], b + part["corners"]
        self.places = about["places"]
        self.at = [np.array(place["at"], dtype=np.float64) for place in self.places]
        self._shapes: dict = {}
        self.used: dict[int, int] = {}
        self.count = len(self.places)  # what the file itself has. Behind them come the places of parts with another shape
        self.changed: dict = {}  # (the part it was, what was done with it): the number of what it is now
        self.drawn: set = set()  # those that this drawing has in it
        self._exact: dict = {}
        self._rounds: dict = {}
        self._again: dict = {}

    def shape(self, number: int):  # noqa: ANN201
        if number not in self._shapes:
            from OCP.BinTools import BinTools
            from OCP.TopoDS import TopoDS_Shape

            alone = Path(self._packed).with_name("shape")
            with zipfile.ZipFile(self._packed) as inside:
                alone.write_bytes(inside.read(f"shapes/{number}.bin"))
            self._shapes[number] = TopoDS_Shape()
            BinTools.Read_s(self._shapes[number], str(alone))
            alone.unlink()
        return self._shapes[number]

    def root(self, at: int) -> int:
        """The place in the file, also of a part with another shape."""

        return self.places[at].get("of", at)

    def rounds(self, number: int) -> list:
        if number not in self._rounds:
            import reshape

            self._rounds[number] = reshape.rounds(self.shape(number))
        return self._rounds[number]

    def reshaped(self, number: int, key: tuple, change, words: str) -> int:  # noqa: ANN001
        """The number of the part that ``change`` makes of this one. It is made once, however many copies there are and however often the program is drawn."""

        if (number, key) not in self.changed:
            import reshape

            about, before = self.parts[number], self.shape(number)
            was = reshape.weighed(before)
            if was[0] != 1:
                raise ValueError(f'"{about["name"]}" is {"only surfaces" if not was[0] else f"{was[0]} solids"} in the file, and only one solid can be given another shape')
            try:
                after = change(before)
                if after is before:
                    self.changed[number, key] = number
                    return number
                after = reshape.sound(after, was, words)
                points, corners = reshape.mesh(after)
            except ValueError as wrong:
                raise ValueError(f'"{about["name"]}": {wrong}') from None
            except Exception as wrong:  # noqa: BLE001 - the CAD kernel has many
                raise ValueError(f'"{about["name"]}": the CAD kernel could not do this ({words}): {type(wrong).__name__}') from None
            new, (solids, volume, valid) = next(_NUMBERS), reshape.weighed(after)
            found = sorted(reshape.rounds(after), key=lambda one: -one.d * one.long)
            self._rounds[new] = found
            rounds = [[one.hole, round(one.d, 4), np.round(one.at, 5).tolist(), np.round(one.along, 9).tolist(), round(one.long, 4)] for one in found[:200]]
            self.parts[new] = {
                **about, "part": new, "points": len(points), "corners": len(corners), "low": points.min(axis=0).tolist(), "high": points.max(axis=0).tolist(),
                "solids": solids, "mm3": volume, "valid": valid, "rounds": rounds, "of": about.get("of", number), "what": [*about.get("what", []), words], "was_mm3": about.get("was_mm3", about["mm3"]),
            }  # fmt: skip
            self.meshes[new], self._shapes[new], self._exact[new] = points[corners], after, (points, corners)
            self.changed[number, key] = new
        return self.changed[number, key]

    def place_for(self, at: int, number: int) -> int:
        """A place like this one, with another part in it."""

        if number == self.places[at]["part"]:
            return at
        if (self.root(at), number) not in self._again:
            self.places.append({**self.places[at], "part": number, "of": self.root(at)})
            self.at.append(self.at[at])
            self._again[self.root(at), number] = len(self.places) - 1
        return self._again[self.root(at), number]

    def begin(self) -> None:
        """Before each drawing. While somebody moves a slider every stop of it is a shape of its own, and they don't all stay."""

        self.used, self.drawn = {}, set()
        if len(self._exact) > MOST_CHANGED:
            for number in self._exact:
                for some in (self.parts, self.meshes, self._shapes, self._rounds):
                    some.pop(number, None)
            del self.places[self.count :], self.at[self.count :]
            self.changed, self._exact, self._again = {}, {}, {}


class Real:
    """Some parts of a file, each in its place. It is never changed: whatever is done with it gives a new one."""

    def __init__(self, file: File, which: tuple, whose: dict | None = None) -> None:
        self._file, self._which, self._whose = file, which, whose or {}  # which: (number of the place, how it was moved)

    # Choosing

    def only(self, *words) -> Real:  # noqa: ANN002
        """Those with these names. The name of an assembly stands for all that is in it."""

        found, whose = {}, {}
        for word in words:
            some = self._called(word)
            if not some:
                raise ValueError(f'Nothing in {self._where()} is called "{word}". {self._near(word)}')
            whose |= some
            found |= dict.fromkeys(some)
        return Real(self._file, tuple(one for one in self._which if one[0] in found), whose)

    def without(self, *words) -> Real:  # noqa: ANN002
        """All but these: names, or parts that were chosen before."""

        gone: set = set()
        for word in words:
            if isinstance(word, Real):
                gone |= {self._file.root(at) for at, _ in word._which}
            elif some := self._called(word):
                gone |= set(some)
            else:
                raise ValueError(f'Nothing in {self._where()} is called "{word}". {self._near(word)}')
        return Real(self._file, tuple(one for one in self._which if self._file.root(one[0]) not in gone and one[0] not in gone), self._whose)

    def inside(self, low, high) -> Real:  # noqa: ANN001
        """Those whose middle lies between two corners. None in a corner: as far as it goes."""

        low = [-np.inf if one is None else one for one in low]
        high = [np.inf if one is None else one for one in high]
        return Real(self._file, tuple(one for one in self._which if all(a <= at <= b for a, at, b in zip(low, self._middle(one), high, strict=True))), self._whose)

    def copies(self) -> list:
        """After ``only``: each copy of what was chosen by itself, in the order of the file. A part or an assembly may be there several times."""

        some: dict = {}
        for one in self._which:
            some.setdefault(self._whose.get(one[0], self._file.places[one[0]]["path"][-1][1]), []).append(one)
        return [Real(self._file, tuple(which)) for which in some.values()]

    def _called(self, word) -> dict:  # noqa: ANN001
        """The places with this name, and the number of the thing that has it."""

        if not isinstance(word, str) or not word.strip():
            raise ValueError("Name the parts with words, as they stand in the file.")
        wanted = " ".join(word.split()).casefold()
        number = int(wanted[1:]) if wanted[:1] == "p" and wanted[1:].isdigit() else None

        def fits(name: str) -> bool:
            name = name.casefold()
            return name == wanted or ("*" in wanted and fnmatchcase(name.replace("[", "("), wanted.replace("[", "(")))

        found = {}
        for at, _ in self._which:
            place = self._file.places[at]
            its = next((one for name, one in place["path"] if fits(name)), place["path"][-1][1] if fits(place["name"]) or number == place["part"] else None)
            if its is not None:
                found[at] = its
        return found

    def _near(self, word: str) -> str:
        names = list(dict.fromkeys(name for at, _ in self._which for name, _ in self._file.places[at]["path"]))
        low = {name.casefold(): name for name in names}
        close = [low[one] for one in difflib.get_close_matches(word.casefold(), list(low), 4, 0.5)] or [name for name in names if any(part in name.casefold() for part in word.casefold().split() if len(part) > 3)][:4]
        return f"Close to it: {', '.join(repr(one) for one in close)}." if close else f"In it are, among others: {', '.join(repr(one) for one in names[:8])}."

    def _where(self) -> str:
        return f'"{self._file.name}"' if len(self._which) == self._file.count else f'what was chosen from "{self._file.name}"'

    # Moving

    def moved(self, by) -> Real:  # noqa: ANN001
        """By a Location of build123d, such as Pos(0, 0, 5) or Rot(0, 0, 90). The same as ``Pos(0, 0, 5) * parts``."""

        go = _matrix(by)
        return Real(self._file, tuple((at, _after(go, before)) for at, before in self._which), self._whose)

    __rmul__ = moved

    def __add__(self, other) -> Real:  # noqa: ANN001
        if not isinstance(other, Real) or other._file is not self._file:
            raise ValueError("Only parts of the same file go together with +. A list takes parts of several files, and shapes of your own: [these, those, Box(1, 2, 3)]")
        mine = {self._file.root(at) for at, _ in self._which}
        return Real(self._file, (*self._which, *(one for one in other._which if self._file.root(one[0]) not in mine)), {**self._whose, **other._whose})

    # What one can ask

    def __len__(self) -> int:
        return len(self._which)

    def __iter__(self):  # noqa: ANN204
        return (Real(self._file, (one,)) for one in self._which)

    @property
    def names(self) -> list:
        return [self._file.places[at]["name"] for at, _ in self._which]

    @property
    def low(self) -> tuple:
        return tuple(float(one) for one in self.triangles().reshape(-1, 3).min(axis=0))

    @property
    def high(self) -> tuple:
        return tuple(float(one) for one in self.triangles().reshape(-1, 3).max(axis=0))

    @property
    def middle(self) -> tuple:
        return tuple((a + b) / 2 for a, b in zip(self.low, self.high, strict=True))

    @property
    def colour(self) -> str:
        """The one that most of it has in the file."""

        much: dict = {}
        for at, _ in self._which:
            place = self._file.places[at]
            much[place["colour"]] = much.get(place["colour"], 0) + abs(self._file.parts[place["part"]]["mm3"]) + 1
        return max(much, key=lambda one: (one != "", much[one])) if much else ""

    def axis(self, diameter=None) -> tuple:  # noqa: ANN001
        """The line on which most of its round holes and round outsides lie, as two points on it: what a joint turns round.

        ``diameter``: only those with this one, in millimetres.
        """

        lines: dict = {}
        for one in self._which:
            place = self._place(one)
            for _hole, d, at, along, long in self._file.parts[self._file.places[one[0]]["part"]]["rounds"]:
                if diameter is not None and abs(d - diameter) > 0.02:
                    continue
                way, on = place[:, :3] @ np.array(along), place[:, :3] @ np.array(at) + place[:, 3]
                way = -way if next((value for value in way if abs(value) > 1e-6), 1.0) < 0 else way
                key = (*(round(float(value), 3) + 0.0 for value in way), *(round(float(value), 1) + 0.0 for value in on - way * float(on @ way)))
                lines.setdefault(key, []).append((d * long, on, way, long))
        if not lines:
            raise ValueError(f"{self._few()} has no {'round hole or round outside' if diameter is None else f'round hole or outside of {diameter} mm'}, so there is no axis.")
        best = max(lines.values(), key=lambda some: sum(one[0] for one in some))
        way = best[0][2]
        ends = [float(on @ way) + sign * long / 2 for _, on, _, long in best for sign in (-1, 1)]
        foot = best[0][1] - way * float(best[0][1] @ way)
        begin, end = foot + way * min(ends), foot + way * max(ends)
        return tuple(round(float(one), 4) for one in begin), tuple(round(float(one), 4) for one in end)

    def line(self) -> list:
        """The middle of a cord, a cable or a hose that is made of straight round pieces: the points that it goes through, from its one end to its other. For ``cord``."""

        left = []
        for one in self._which:
            place = self._place(one)
            for hole, d, at, along, long in self._file.parts[self._file.places[one[0]]["part"]]["rounds"]:
                if not hole:
                    on, way = place[:, :3] @ np.array(at) + place[:, 3], place[:, :3] @ np.array(along) * long / 2
                    left.append((on - way, on + way, d))
        if not left:
            raise ValueError(f"{self._few()} has no round pieces that a line could go through. Give the points yourself, out of low, high and middle.")
        thick = max(d for *_, d in left)

        def alone(at: int, end: int) -> float:
            return min((float(np.linalg.norm(left[at][end] - left[other][its])) for other in range(len(left)) if other != at for its in (0, 1)), default=0.0)

        # An end of the whole is an end of a piece with nothing near it.
        at, end = max(((at, end) for at in range(len(left)) for end in (0, 1)), key=lambda one: alone(*one))
        points = [left[at][end], left[at][1 - end]]
        left.pop(at)
        while left:
            at, end = min(((at, end) for at in range(len(left)) for end in (0, 1)), key=lambda one: float(np.linalg.norm(left[one[0]][one[1]] - points[-1])))
            begin, far, _ = left.pop(at)
            points += [far, begin] if end else [begin, far]
        kept = [points[0]]
        for point in points[1:]:
            if np.linalg.norm(point - kept[-1]) > thick / 2:
                kept.append(point)
        return [tuple(round(float(one), 4) for one in point) for point in kept]

    def _few(self) -> str:
        names = list(dict.fromkeys(self.names))
        return ", ".join(f'"{one}"' for one in names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")

    @cached_property
    def shape(self):  # noqa: ANN201
        """Its exact surfaces, as a Part of build123d. For cutting something out of it, or putting something on."""

        from build123d import Part
        from OCP.BRep import BRep_Builder
        from OCP.TopoDS import TopoDS_Compound

        whole, builder = TopoDS_Compound(), BRep_Builder()
        builder.MakeCompound(whole)
        for at, _ in self._which:
            self._file.used.setdefault(self._file.root(at), 1)  # whatever the program makes of it now, it wasn't forgotten
        for _, _, _, shape, where in self.placed():
            builder.Add(whole, shape.Located(where, False))
        return Part(whole)

    # Another shape

    def with_holes(self, to, of=None, at=None) -> Real:  # noqa: ANN001
        """Its round holes with another diameter. ``of``: those that are so wide now. ``at``: the one nearest to a point, or to each of several. 0 closes them."""

        import reshape

        to = _mm(to, "to", 0, 2000)
        if of is None and at is None:
            raise ValueError("Say which holes: of=6.35 for all of that diameter, at=(x, y, z) for the one nearest to a point, or both.")
        of = None if of is None else _mm(of, "of", 0.01, 2000)
        points = None if at is None else [np.array(point) for point in _points(at)]
        met, nearest = [False] * len(points or ()), [None] * len(points or ())

        def how(one: tuple, part: int):  # noqa: ANN202
            some = [hole for hole in self._file.rounds(part) if hole.hole and (of is None or abs(hole.d - of) <= reshape.SAME_MM)]
            if points is not None:
                back, chosen = self._back(one), []
                for number, point in enumerate(points):
                    near = min(some, key=lambda hole: hole.far(back[:, :3] @ point + back[:, 3]), default=None)
                    if near is None:
                        continue
                    far = near.far(back[:, :3] @ point + back[:, 3])
                    if nearest[number] is None or far < nearest[number][0]:
                        nearest[number] = (far, near.d)
                    if far <= near.d / 2 + reshape.NEAR_MM and not any(near is other for other in chosen):
                        chosen.append(near)
                        met[number] = True
                some = chosen
            some = [hole for hole in some if abs(hole.d - to) > 1e-6]
            if not some:
                return None
            sizes = sorted({round(hole.d, 3) for hole in some})
            words = f"{len(some)} hole{'s' if len(some) > 1 else ''} of {' and '.join(f'{size:g}' for size in sizes)} mm {'closed' if to == 0 else f'now {to:g} mm'}"
            key = ("holes", round(to, 4), tuple(sorted((round(hole.d, 3), *(round(float(value), 2) + 0.0 for value in hole.at), *(round(float(value), 3) + 0.0 for value in hole.along)) for hole in some)))
            return key, lambda shape: reshape.bored(shape, some, to), words

        found, changed = self._reshaped(how)
        if points is not None and not all(met):
            number = met.index(False)
            raise ValueError(f"No round hole{f' of {of:g} mm' if of is not None else ''} is at {_at(points[number])} in {self._few()}." + (f" The nearest one, of {nearest[number][1]:g} mm, has its middle line {nearest[number][0]:.1f} mm from there." if nearest[number] else ""))
        if not changed and not any(hole.hole and (of is None or abs(hole.d - of) <= reshape.SAME_MM) for at, _ in self._which for hole in self._file.rounds(self._file.places[at]["part"])):
            there = sorted({round(hole.d, 2) for at, _ in self._which for hole in self._file.rounds(self._file.places[at]["part"]) if hole.hole})
            raise ValueError(f"{self._few()} has no round hole of {of:g} mm. " + (f"It has holes of {', '.join(f'{size:g}' for size in there[:20])} mm." if there else "It has no round hole at all."))
        return found

    def longer(self, by, at, along) -> Real:  # noqa: ANN001
        """Cut across at a point, and the side that ``along`` points to moved away by so many millimetres, with what lies in the cut drawn on in between. Less than 0 makes it shorter: a slice of that length goes, from the point on.

        ``along``: "x", "y", "z", "-x", or a direction (x, y, z). Holes and everything else on the side that moves go along with it.
        """

        import reshape

        by, here, way = _mm(by, "by", -5000, 5000), np.array(_points(at, one=True)[0]), _way(along)
        one = self._alone("longer")
        back = self._back(one)
        local, across = back[:, :3] @ here + back[:, 3], back[:, :3] @ way
        across /= np.linalg.norm(across)
        key = ("longer", round(by, 4), *(round(float(value), 3) + 0.0 for value in local), *(round(float(value), 5) + 0.0 for value in across))
        return self._reshaped(lambda _one, _part: (key, lambda shape: reshape.stretched(shape, local, across, by), f"{abs(by):g} mm {'longer' if by > 0 else 'shorter'} at {_at(here)}"))[0] if by else self

    def pushed(self, at, by) -> Real:  # noqa: ANN001
        """The flat side nearest to a point moved outwards by so many millimetres, or inwards if less than 0. Only that side moves: what stands on its rim is drawn on straight."""

        import reshape

        by, here = _mm(by, "by", -5000, 5000), np.array(_points(at, one=True)[0])
        one = self._alone("pushed")
        back = self._back(one)
        local = back[:, :3] @ here + back[:, 3]
        key = ("pushed", round(by, 4), *(round(float(value), 3) + 0.0 for value in local))
        return self._reshaped(lambda _one, _part: (key, lambda shape: reshape.pushed(shape, local, by), f"the flat side at {_at(here)} moved {abs(by):g} mm {'outwards' if by > 0 else 'inwards'}"))[0] if by else self

    def thick(self, to, towards=None) -> Real:  # noqa: ANN001
        """A plate, a sheet or a flat bar with another thickness, in millimetres. Its holes and its outline stay.

        ``towards``: "x", "-z" or a direction: the side that looks there moves, and the other one stays where it is. Without it both move by half.
        """

        import reshape

        to, way = _mm(to, "to", 0.05, 2000), None if towards is None else _way(towards)

        def how(one: tuple, part: int):  # noqa: ANN202
            across, low, high = self._plate(part)
            there = None if way is None else self._back(one)[:, :3] @ way
            side = 0 if there is None else -1 if float(across @ there) < 0 else 1  # which of its two sides moves, as the part itself sees them
            if side < 0:
                across, low, high = -across, -high, -low
            if there is not None and abs(float(across @ there)) < 0.5 * float(np.linalg.norm(there)):
                raise ValueError(f"it is thick along {_at(self._place(one)[:, :3] @ across)}, and towards {towards!r} is another way")
            more = to - (high - low)
            if abs(more) < 1e-6:
                return None

            def change(shape):  # noqa: ANN001, ANN202
                middle = (low + high) / 2 + min(more, 0) / 2  # what is taken out lies in the middle, where holes and outline are as on both sides
                new = reshape.stretched(shape, across * middle, across, more)
                return new if there is not None else reshape.moved(new, -across * more / 2)

            return ("thick", round(to, 4), side), change, f"{high - low:.3g} mm thick, now {to:g} mm"

        return self._reshaped(how)[0]

    @property
    def thickness(self) -> float:
        """Of one plate, sheet or flat bar, in millimetres: between its two outermost flat sides, across the way in which most of its flat surface looks."""

        _, low, high = self._plate(self._file.places[self._alone("thickness")[0]]["part"])
        return round(high - low, 4)

    def holes(self, of=None) -> list:  # noqa: ANN001
        """Its round holes, each as {"d", "at", "along", "long"}: the diameter, the middle of its middle line, which way it goes and how long its round wall is. ``of``: only those of this diameter."""

        import reshape

        found = []
        for one in self._which:
            place = self._place(one)
            for hole in self._file.rounds(self._file.places[one[0]]["part"]):
                if hole.hole and (of is None or abs(hole.d - of) <= reshape.SAME_MM):
                    found.append({"d": round(hole.d, 4), "at": tuple(round(float(value), 4) for value in place[:, :3] @ hole.at + place[:, 3]), "along": tuple(round(float(value), 6) for value in place[:, :3] @ hole.along), "long": round(hole.long, 4)})
        return found

    def _plate(self, part: int) -> tuple:
        import reshape

        try:
            return reshape.plate(self._file.shape(part))
        except ValueError as wrong:
            raise ValueError(f'"{self._file.parts[part]["name"]}": {wrong}') from None

    def _alone(self, what: str) -> tuple:
        if len(self._which) != 1:
            raise ValueError(f"{what} is for one part at one place, and {'nothing' if not self._which else f'{len(self._which)} parts'} were chosen ({self._few()}). Choose it with only() or inside(), or go through copies().")
        return self._which[0]

    def _back(self, one: tuple) -> np.ndarray:
        """From where the design has it to the part's own axes."""

        return np.linalg.inv(np.vstack([self._place(one), [0.0, 0.0, 0.0, 1.0]]))[:3]

    def _reshaped(self, how) -> tuple:  # noqa: ANN001
        """``how`` says for each part what becomes of it, or None if it stays: a name for the change, the change, and words for it."""

        which, whose, changed = [], dict(self._whose), 0
        for one in self._which:
            part = self._file.places[one[0]]["part"]
            asked = how(one, part)
            new = part if asked is None else self._file.reshaped(part, *asked)
            at = self._file.place_for(one[0], new)
            changed += at != one[0]
            if one[0] in whose:
                whose[at] = whose[one[0]]
            which.append((at, one[1]))
        return Real(self._file, tuple(which), whose), changed

    # For the runner

    def placed(self):  # noqa: ANN201
        """Each part by itself: what it is, its name, its colour, its exact shape as it lies in the file, and where it goes."""

        from OCP.gp import gp_Trsf
        from OCP.TopLoc import TopLoc_Location

        for one in self._which:
            place, go = self._file.places[one[0]], gp_Trsf()
            go.SetValues(*(float(value) for value in self._place(one).reshape(-1)))
            yield (self._file.name, place["part"]), place["name"], place["colour"], self._file.shape(place["part"]), TopLoc_Location(go)

    def triangles(self) -> np.ndarray:
        found = []
        for one in self._which:
            place = self._place(one)
            mesh = self._file.meshes[self._file.places[one[0]]["part"]]
            there = mesh @ place[:, :3].T + place[:, 3]
            found.append(there[:, ::-1] if np.linalg.det(place[:, :3]) < 0 else there)
        return np.concatenate(found) if found else np.zeros((0, 3, 3))

    def runs(self) -> list:
        """For each part of the file: its name, its number, the number of its place, its triangles, its colour and where it is."""

        said = []
        for one in self._which:
            place, at = self._file.places[one[0]], self._file.root(one[0])
            self._file.used[at] = self._file.used.get(at, 0) + 1
            if "of" in place:
                self._file.drawn.add(place["part"])
            said.append({"file": CHANGED if "of" in place else self._file.name, "place": at, "part": place["part"], "name": place["name"], "triangles": len(self._file.meshes[place["part"]]), "colour": place["colour"], "at": np.round(self._place(one), 7).tolist(), "mm3": round(abs(self._file.parts[place["part"]]["mm3"]), 3)})
        return said

    def _place(self, one: tuple) -> np.ndarray:
        at, by = one
        return self._file.at[at] if by is None else _after(by, self._file.at[at])

    def _middle(self, one: tuple) -> np.ndarray:
        about, place = self._file.parts[self._file.places[one[0]]["part"]], self._place(one)
        return place[:, :3] @ ((np.array(about["low"]) + np.array(about["high"])) / 2) + place[:, 3]


def _after(go: np.ndarray, before) -> np.ndarray:  # noqa: ANN001
    before = AS_IT_IS if before is None else before
    return np.hstack([go[:, :3] @ before[:, :3], go[:, :3] @ before[:, 3:] + go[:, 3:]])


def _matrix(by) -> np.ndarray:  # noqa: ANN001
    from build123d import Location

    if not isinstance(by, Location):
        raise ValueError(f"Parts are moved by a Location, such as Pos(0, 0, 5), not by {type(by).__name__}")
    move = by.wrapped.Transformation()
    return np.array([[move.Value(row, column) for column in range(1, 5)] for row in range(1, 4)])


def _mm(value, name: str, least: float, most: float) -> float:  # noqa: ANN001
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not least <= value <= most:
        raise ValueError(f"{name} is a number of millimetres from {least:g} to {most:g}, not {value!r}")
    return float(value)


def _points(given, one: bool = False) -> list:  # noqa: ANN001
    def is_point(some) -> bool:  # noqa: ANN001
        return isinstance(some, (tuple, list)) and len(some) == 3 and all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in some)

    if is_point(given):
        return [tuple(float(value) for value in given)]
    if not one and isinstance(given, (tuple, list)) and given and len(given) <= 500 and all(is_point(some) for some in given):
        return [tuple(float(value) for value in some) for some in given]
    raise ValueError(f"at is a point (x, y, z) in millimetres{'' if one else ', or a list of them'}, not {str(given)[:80]!r}")


def _way(given) -> np.ndarray:  # noqa: ANN001
    if isinstance(given, str) and given.strip().lstrip("+-").lower() in AXES:
        return np.array(AXES[given.strip().lstrip("+-").lower()]) * (-1 if given.strip().startswith("-") else 1)
    if isinstance(given, (tuple, list)) and len(given) == 3 and all(isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) for value in given) and any(given):
        return np.array(given, dtype=np.float64) / float(np.linalg.norm(given))
    raise ValueError(f'A direction is "x", "y", "z", "-x" and so on, or (x, y, z), not {str(given)[:80]!r}')


def _at(point) -> str:  # noqa: ANN001
    return "(" + ", ".join(f"{round(float(value), 2) + 0.0:g}" for value in point) + ")"


def _cm3(mm3: float) -> str:
    return f"{abs(mm3) / 1000:.4g}"


class Files:
    """What ``step`` is in a program."""

    def __init__(self, given: dict) -> None:
        self._given, self.open = given, {}

    def __call__(self, name) -> Real:  # noqa: ANN001
        if not isinstance(name, str) or name not in self._given:
            raise ValueError(f"step takes the name of a STEP file or a mesh of this design, written out: {', '.join(repr(one) for one in self._given) or 'there is none'}")
        if name not in self.open:
            self.open[name] = File(name, self._given[name])
        file = self.open[name]
        return Real(file, tuple((at, None) for at in range(file.count)))

    def begin(self) -> None:
        for file in self.open.values():
            file.begin()

    def keep(self, path: str) -> bool:
        """The parts with another shape that this drawing has in it, kept as the parts of a file are (``box_reading/exact.py``). Whoever weighs, cuts or loads one finds it there."""

        from OCP.BinTools import BinTools
        from OCP.BRepTools import BRepTools

        some = [(file, number) for file in self.open.values() for number in sorted(file.drawn)]
        if not some:
            return False
        about = [{key: value for key, value in file.parts[number].items() if key not in ("what", "was_mm3")} for file, number in some]
        with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as packed:
            packed.writestr("index.json", json.dumps({"format": 1, "parts": about, "places": []}, ensure_ascii=False))
            for name, each in (("points", [file._exact[number][0] for file, number in some]), ("corners", [file._exact[number][1] for file, number in some])):
                with io.BytesIO() as written:
                    np.save(written, np.concatenate(each).astype("<f4" if name == "points" else "<i4"), allow_pickle=False)
                    packed.writestr(f"{name}.npy", written.getvalue())
            alone = Path(path).with_name("shape")
            for file, number in some:
                BRepTools.Clean_s(file._shapes[number])
                BinTools.Write_s(file._shapes[number], str(alone))
                packed.write(alone, f"shapes/{number}.bin")
            alone.unlink(missing_ok=True)
        return True

    def notes(self) -> list:
        """What of the files is not in the design, and what is in it twice. Either is easily overlooked among a thousand parts."""

        said = []
        for file in self.open.values():
            if file.drawn:
                each = [f'"{file.parts[number]["name"]}": {", ".join(file.parts[number]["what"])} ({_cm3(file.parts[number]["was_mm3"])} → {_cm3(file.parts[number]["mm3"])} cm³)' for number in sorted(file.drawn)]
                said.append(f"{len(each)} part{'s' if len(each) > 1 else ''} of {file.name} got another shape: {'; '.join(each[:12])}{f' and {len(each) - 12} more' if len(each) > 12 else ''}.")
            left = [place["name"] for at, place in enumerate(file.places[: file.count]) if at not in file.used]
            twice = [file.places[at]["name"] for at, many in file.used.items() if many > 1]
            for what, names in ((f"{len(left)} of the {len(file.places)} parts in {file.name} are not in this design", left), (f"{len(twice)} parts of {file.name} are in it more than once", twice)):
                if names:
                    each = list(dict.fromkeys(names))
                    said.append(f"{what}: {', '.join(each[:12])}{f' and {len(each) - 12} more names' if len(each) > 12 else ''}.")
        return said
