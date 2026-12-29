"""The parts of a STEP file, as a design's program gets them from ``step("Robot.step")``.

They are taken as they are: their triangles were made when the file was read (``box_reading/exact.py``), and are only put in their places.
So an assembly of a thousand parts is drawn in a second. The exact shape of a part is there as well, for whoever cuts something out of it.

This runs in the box, with the program of a design. It reads what ``exact.py`` left, which came out of a box itself.
"""

from __future__ import annotations

import difflib
import json
import zipfile
from fnmatch import fnmatchcase
from functools import cached_property
from pathlib import Path

import numpy as np

AS_IT_IS = np.eye(4)[:3]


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
                gone |= {at for at, _ in word._which}
            elif some := self._called(word):
                gone |= set(some)
            else:
                raise ValueError(f'Nothing in {self._where()} is called "{word}". {self._near(word)}')
        return Real(self._file, tuple(one for one in self._which if one[0] not in gone), self._whose)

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
        return f'"{self._file.name}"' if len(self._which) == len(self._file.places) else f'what was chosen from "{self._file.name}"'

    # Moving

    def moved(self, by) -> Real:  # noqa: ANN001
        """By a Location of build123d, such as Pos(0, 0, 5) or Rot(0, 0, 90). The same as ``Pos(0, 0, 5) * parts``."""

        go = _matrix(by)
        return Real(self._file, tuple((at, _after(go, before)) for at, before in self._which), self._whose)

    __rmul__ = moved

    def __add__(self, other) -> Real:  # noqa: ANN001
        if not isinstance(other, Real) or other._file is not self._file:
            raise ValueError("Only parts of the same file go together with +. A list takes parts of several files, and shapes of your own: [these, those, Box(1, 2, 3)]")
        mine = {at for at, _ in self._which}
        return Real(self._file, (*self._which, *(one for one in other._which if one[0] not in mine)), {**self._whose, **other._whose})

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
            self._file.used.setdefault(at, 1)  # whatever the program makes of it now, it wasn't forgotten
        for _, _, _, shape, where in self.placed():
            builder.Add(whole, shape.Located(where, False))
        return Part(whole)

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
            place = self._file.places[one[0]]
            self._file.used[one[0]] = self._file.used.get(one[0], 0) + 1
            said.append({"file": self._file.name, "place": one[0], "part": place["part"], "name": place["name"], "triangles": len(self._file.meshes[place["part"]]), "colour": place["colour"], "at": np.round(self._place(one), 7).tolist(), "mm3": round(abs(self._file.parts[place["part"]]["mm3"]), 3)})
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


class Files:
    """What ``step`` is in a program."""

    def __init__(self, given: dict) -> None:
        self._given, self.open = given, {}

    def __call__(self, name) -> Real:  # noqa: ANN001
        if not isinstance(name, str) or name not in self._given:
            raise ValueError(f"step takes the name of a STEP file of this design, written out: {', '.join(repr(one) for one in self._given) or 'there is none'}")
        if name not in self.open:
            self.open[name] = File(name, self._given[name])
        file = self.open[name]
        return Real(file, tuple((at, None) for at in range(len(file.places))))

    def begin(self) -> None:
        for file in self.open.values():
            file.used = {}

    def notes(self) -> list:
        """What of the files is not in the design, and what is in it twice. Either is easily overlooked among a thousand parts."""

        said = []
        for file in self.open.values():
            left = [place["name"] for at, place in enumerate(file.places) if at not in file.used]
            twice = [file.places[at]["name"] for at, many in file.used.items() if many > 1]
            for what, names in ((f"{len(left)} of the {len(file.places)} parts in {file.name} are not in this design", left), (f"{len(twice)} parts of {file.name} are in it more than once", twice)):
                if names:
                    each = list(dict.fromkeys(names))
                    said.append(f"{what}: {', '.join(each[:12])}{f' and {len(each) - 12} more names' if len(each) > 12 else ''}.")
        return said
