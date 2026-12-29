"""Which parts of a STEP file are flat plates, tubes or bars, and what has to be cut for them. In the box.

    python flat.py <job>

``job`` says which files there are and which of their parts to look at. For each one a line goes into ``lines``, with numbers only. Whoever
started this watches the lines: on a faulty surface the kernel may never end.

A part is laid flat and cut through at each height where something begins or ends. All these sections on top of each other are what a cut
straight through has to leave: its outline, and of each hole the narrowest place. What the part has besides that is ``work`` for afterwards.
In the end the same is asked of the triangles of the part, which were made another way: no corner may lie outside, and none in a hole.

How a drawing is written stands in ``parts/drawing.py``, which has to lie beside this one. Curves are never further from the real ones than ``FINE``.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import math
import os
import sys
import time
import zipfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # several of these boxes run at the same time
import numpy as np  # noqa: E402

sys.path.append(str(Path(__file__).resolve().parent))
import drawing  # noqa: E402 - it lies beside this one, in the box as well
from drawing import SAME, Lay, Region, Unsure  # noqa: E402

FINE = 0.003
HAIR = 1e-4  # beside the height where something begins or ends
STRAIGHT = 1e-3  # radians
FULL = 0.95 * 2 * math.pi
PART_SECONDS = 20.0
MOST_FACES, MOST_HEIGHTS, MOST_SECTIONS, MOST_POINTS = 6000, 160, 40, 60_000
COARSE = 0.45  # so far a triangle may be from the round surface that it stands for
WIDE_BAR = 8  # times its thickness: what is wider comes from a sheet and not from a bar
EVEN = 0.03  # of its thickness: a sheet is nowhere thicker or thinner by more


@dataclass
class Edge:
    points: np.ndarray  # some along it, both ends among them
    curve: Any
    begin: float
    end: float


@dataclass
class Face:
    kind: str  # plane, cylinder, cone, sphere, torus or free
    area: float
    edges: list[int]
    way: np.ndarray  # its normal, or its axis
    on: np.ndarray  # a point of the axis
    r: float = 0.0
    turn: float = 0.0  # how far around it goes
    half: float = 0.0  # of a cone: the angle between its side and its axis
    hollow: bool = False
    upright: bool = False  # a wall that stands straight on the sheet
    low: float = 0.0
    high: float = 0.0


@dataclass
class Solid:
    faces: list[Face]
    edges: list[Edge]
    long: float
    points: np.ndarray
    turn: np.ndarray  # how it was turned and moved from where the file has it
    by: np.ndarray


def main(job: str) -> None:
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape

    asked = json.loads(Path(job).read_text(encoding="utf-8"))
    files = {name: zipfile.ZipFile(where) for name, where in asked["files"].items()}
    parts = {name: _parts(inside) for name, inside in files.items()}
    alone = Path(job).with_name("shape")
    with Path(job).with_name("lines").open("a", encoding="utf-8") as said:
        for at, (file, number) in asked["parts"]:
            said.write(json.dumps({"begins": at}) + "\n")
            said.flush()
            try:
                about, triangles = parts[file][number]
                alone.write_bytes(files[file].read(f"shapes/{number}.bin"))
                shape = TopoDS_Shape()
                BinTools.Read_s(shape, str(alone))
                what = look(shape, triangles, about)
            except Exception as exc:  # noqa: BLE001 - the CAD kernel has many
                what = {"kind": "unsure", "why": str(exc)[:200] if isinstance(exc, Unsure) else type(exc).__name__}
            said.write(json.dumps({"number": at, "what": what}) + "\n")
            said.flush()


def _parts(inside: zipfile.ZipFile) -> dict[int, tuple[dict, np.ndarray]]:
    with inside.open("points.npy") as some:
        points = np.load(some, allow_pickle=False).astype(np.float64)
    with inside.open("corners.npy") as some:
        corners = np.load(some, allow_pickle=False).astype(np.int64)
    found, a, b = {}, 0, 0
    for part in json.loads(inside.read("index.json"))["parts"]:
        found[part["part"]] = (part, points[a : a + part["points"]][corners[b : b + part["corners"]]])
        a, b = a + part["points"], b + part["corners"]
    return found


def look(shape: Any, triangles: np.ndarray, about: dict) -> dict[str, Any]:
    """What a part is: ``flat`` when it is a plate, ``long`` when it has the same section all along, both when it may be made either way."""

    until = time.monotonic() + PART_SECONDS
    solids, mm3 = int(about["solids"]), abs(float(about["mm3"]))
    size = [high - low for low, high in zip(about["low"], about["high"], strict=True)]
    if solids != 1 or mm3 <= 0:
        return {"kind": "other", "why": "bodies" if solids > 1 else "open", "many": solids}
    plain = _solid(shape, np.eye(3))
    if plain is None:
        return {"kind": "other", "why": "intricate"}
    seen = float((np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]) * triangles[:, 0]).sum() / 6)
    what: dict[str, Any] = {"kind": "other", "why": "shape", "mm3": mm3, "size": size}
    if abs(abs(seen) - mm3) > 0.15 * mm3 + 1:  # triangles are a little less in round things
        raise Unsure("the CAD kernel and its triangles don't agree how large it is")
    failed = None
    flat_ways = _flat_ways(plain, triangles)
    for find in ("flat", "long"):
        if find == "long" and "flat" in what and what["flat"]["thick"] * WIDE_BAR < min(what["flat"]["size"]) and what["flat"]["thick"] < what["flat"]["wide"]:
            continue
        for way in flat_ways if find == "flat" else _long_ways(plain, triangles):
            if time.monotonic() > until:
                raise Unsure("it took too long")
            try:
                got = (_plate if find == "flat" else _stock)(shape, triangles, way, mm3, until)
            except Unsure as exc:
                failed = failed or str(exc)
                continue
            if got:
                what[find] = got
                break
    if "flat" not in what and ("long" not in what or what["long"]["form"] in ("profile", "angle")):
        thick = _even(triangles, mm3)
        if thick and all(float(np.ptp(triangles.reshape(-1, 3) @ way)) > 1.05 * thick for way in flat_ways):
            what |= {"why": "bent", "thick": thick}
    if "flat" in what or "long" in what:
        what["kind"] = "cut"
    elif "thick" in what:
        pass
    elif failed:
        what |= {"kind": "unsure", "why": failed}
    return what


# The shape as it lies before us


def _solid(shape: Any, turn: np.ndarray) -> Solid | None:
    """Its surfaces and edges, turned: the rows of ``turn`` are the new x, y and z as the file sees them."""

    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_IndexedMapOfShape

    lines, sides = TopTools_IndexedMapOfShape(), TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_EDGE, lines)
    TopExp.MapShapes_s(shape, TopAbs_FACE, sides)
    if not 0 < sides.Extent() <= MOST_FACES:
        return None
    edges, where = [], {}
    for at in range(1, lines.Extent() + 1):
        edge = TopoDS.Edge_s(lines.FindKey(at))
        if BRep_Tool.Degenerated_s(edge):
            continue
        curve = BRepAdaptor_Curve(edge)
        where[at] = len(edges)
        begin, end = curve.FirstParameter(), curve.LastParameter()
        edges.append(Edge(_along(curve, begin, end, 3 if _is_line(curve) else 17) @ turn.T, curve, begin, end))
    faces = [_face(TopoDS.Face_s(sides.FindKey(at)), lines, where, edges, turn) for at in range(1, sides.Extent() + 1)]
    everything = np.concatenate([edge.points for edge in edges]) if edges else np.zeros((1, 3))
    return Solid(faces, edges, float(np.ptp(everything[:, 2])), everything, turn, np.zeros(3))


def _is_line(curve: Any) -> bool:
    from OCP.GeomAbs import GeomAbs_Line

    return curve.GetType() == GeomAbs_Line


def _along(curve: Any, begin: float, end: float, many: int) -> np.ndarray:
    return np.array([curve.Value(float(at)).Coord() for at in np.linspace(begin, end, many)])


def _face(face: Any, lines: Any, where: dict[int, int], edges: list[Edge], turn: np.ndarray) -> Face:
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
    from OCP.gp import gp_Pnt, gp_Vec
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_EDGE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer

    mass = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, mass)
    mine, each = [], TopExp_Explorer(face, TopAbs_EDGE)
    while each.More():
        number = where.get(lines.FindIndex(each.Current()))
        if number is not None and number not in mine:
            mine.append(number)
        each.Next()
    surface = BRepAdaptor_Surface(face, True)
    kind, back = surface.GetType(), face.Orientation() == TopAbs_REVERSED
    found = Face("free", abs(mass.Mass()), mine, np.zeros(3), np.zeros(3))
    around = surface.LastUParameter() - surface.FirstUParameter()
    if kind == GeomAbs_Plane:
        plane = surface.Plane()
        found.kind, found.way = "plane", np.array(plane.Axis().Direction().Coord()) * (1 if plane.Position().Direct() != back else -1)
    elif kind in (GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Torus, GeomAbs_Sphere):
        its = {GeomAbs_Cylinder: surface.Cylinder, GeomAbs_Cone: surface.Cone, GeomAbs_Torus: surface.Torus, GeomAbs_Sphere: surface.Sphere}[kind]()
        place = its.Position()
        found.way, found.on, found.turn = np.array(place.Direction().Coord()), np.array(place.Location().Coord()), around
        if kind == GeomAbs_Cylinder:
            # The surface looks away from its axis when its own axes are right-handed. Turned over, there is air inside.
            found.kind, found.r, found.hollow = "cylinder", its.Radius(), place.Direct() == back
        elif kind == GeomAbs_Cone:
            found.kind, found.half, found.hollow = "cone", abs(its.SemiAngle()), place.Direct() == back
        elif kind == GeomAbs_Torus:
            found.kind, found.r = "torus", its.MinorRadius()
        else:
            found.kind, found.r = "sphere", its.Radius()
    found.way, found.on = turn @ found.way, turn @ found.on
    if found.kind in ("plane", "cylinder"):
        found.upright = abs(found.way[2]) < STRAIGHT if found.kind == "plane" else abs(found.way[2]) > 1 - STRAIGHT**2
    elif found.kind == "free":
        point, by_u, by_v, normals = gp_Pnt(), gp_Vec(), gp_Vec(), []
        for u, v in itertools.product(np.linspace(surface.FirstUParameter(), surface.LastUParameter(), 7)[1:-1], np.linspace(surface.FirstVParameter(), surface.LastVParameter(), 5)[1:-1]):
            surface.D1(float(u), float(v), point, by_u, by_v)
            normal = np.cross(by_u.Coord(), by_v.Coord())
            if (much := float(np.linalg.norm(normal))) > 1e-12:
                normals.append(turn[2] @ normal / much)
        found.upright = bool(normals) and max(map(abs, normals)) < STRAIGHT
        found.way = np.array([0.0, 0.0, float(np.mean(np.abs(normals))) if normals else 0.0])
    if mine:
        heights = np.concatenate([edges[one].points[:, 2] for one in mine])
        found.low, found.high = float(heights.min()), float(heights.max())
    return found


def _turn_to(way: np.ndarray) -> np.ndarray:
    """Axes with ``way`` upwards, and x along one of the file's own."""

    way = way / np.linalg.norm(way)
    across = np.eye(3)[int(np.argmin(np.abs(np.round(way, 6))))]
    x = across - way * float(across @ way)
    x /= np.linalg.norm(x)
    return np.array([x, np.cross(way, x), way])


def _one_way(way: np.ndarray) -> np.ndarray:
    return -way if next((one for one in way if abs(one) > 1e-6), 1.0) < 0 else way


def _ranked(weights: list[tuple[np.ndarray, float]]) -> list[tuple[np.ndarray, float]]:
    """Directions that are the same are added up. The one with the most comes first."""

    found: list[list[Any]] = []
    for way, much in sorted(weights, key=lambda one: -one[1]):
        way = _one_way(way)
        same = next((one for one in found if abs(float(one[0] @ way)) > 1 - STRAIGHT**2), None)
        if same:
            same[1] += much
        else:
            found.append([way, much])
    return sorted(((way, much) for way, much in found), key=lambda one: -one[1])


def _flat_ways(solid: Solid, triangles: np.ndarray) -> list[np.ndarray]:
    """In which directions it could be a plate: it ends in a flat face both ways, and is thinner than it is wide."""

    corners, found = triangles.reshape(-1, 3), []
    planes = [face for face in solid.faces if face.kind == "plane"]
    for way, _much in _ranked([(face.way, face.area) for face in planes])[:12]:
        heights = solid.points @ way
        low, high = heights.min(), heights.max()
        ends = [0.0, 0.0]
        for face in planes:
            if abs(float(face.way @ way)) > 1 - STRAIGHT**2 and face.edges:
                at = float(np.mean(np.concatenate([solid.edges[one].points for one in face.edges]) @ way))
                for end, height in enumerate((low, high)):
                    ends[end] += face.area * (abs(at - height) < SAME)
        x, y, _ = _turn_to(way)
        wide = min(float(np.ptp(corners @ x)), float(np.ptp(corners @ y)))
        if min(ends) > 0 and high - low <= wide * 1.5:
            found.append((min(ends), way))
    return [way for _, way in sorted(found, key=lambda one: -one[0])[:3]]


def _long_ways(solid: Solid, triangles: np.ndarray) -> list[np.ndarray]:
    """In which directions it could have the same section all along: most of its surface goes that way."""

    some = [(face.way, face.area) for face in solid.faces if face.kind == "cylinder"]
    planes = _ranked([(face.way, face.area) for face in solid.faces if face.kind == "plane"])[:8]
    some += [(np.cross(a, b) / np.linalg.norm(np.cross(a, b)), min(much, other)) for (a, much), (b, other) in itertools.combinations(planes, 2) if np.linalg.norm(np.cross(a, b)) > 0.5]
    some += [(way, 0.0) for way, _ in planes]
    corners, total, found = triangles.reshape(-1, 3), sum(face.area for face in solid.faces), []
    for way, _much in _ranked(some)[:12]:
        beside = sum(face.area for face in solid.faces if (face.kind == "plane" and abs(float(face.way @ way)) < STRAIGHT) or (face.kind == "cylinder" and abs(float(face.way @ way)) > 1 - STRAIGHT**2))
        if beside >= 0.4 * total:
            found.append((round(beside / total, 1) if beside < 0.7 * total else 1.0, float(np.ptp(corners @ way)), way))
    return [way for *_, way in sorted(found, key=lambda one: (-one[0], -one[1]))[:3]]


# Drawings: loops of lines, arcs and other curves


def _piece(curve: Any, begin: float, end: float, turn: np.ndarray) -> list:
    """An edge as it is seen from above. Many files write circles and lines as free curves: those are found out."""

    from OCP.GeomAbs import GeomAbs_Circle, GeomAbs_Line

    kind = curve.GetType()
    if kind == GeomAbs_Line:
        a, b = _along(curve, begin, end, 2) @ turn[:2].T
        return ["l", *a, *b]
    if kind == GeomAbs_Circle:
        circle = curve.Circle()
        way = turn @ np.array(circle.Axis().Direction().Coord())
        if abs(way[2]) > 1 - STRAIGHT**2:
            middle, first = turn[:2] @ np.array(circle.Location().Coord()), turn[:2] @ np.array(curve.Value(begin).Coord())
            next_one = turn[:2] @ np.array(curve.Value(begin + min(0.5, (end - begin) / 2)).Coord())
            around = np.cross([*(first - middle), 0], [*(next_one - middle), 0])[2]
            return ["a", *middle, circle.Radius(), math.atan2(*(first - middle)[::-1]), math.copysign(end - begin, around)]
    many = 33
    points = _along(curve, begin, end, many) @ turn[:2].T
    if fitted := drawing.line_or_arc(points):
        return fitted
    while (off := drawing.off_chords(points)) > 3 * FINE:  # what lies between two of them is a quarter of that away
        many = 2 * many - 1
        if many > 5000:
            raise Unsure("a curve of it is too long")
        points = _along(curve, begin, end, many) @ turn[:2].T
    while len(points) > 5 and drawing.off_chords(points[::2]) + off / 4 < FINE:
        points = points[::2]
    return ["p", *points.reshape(-1).tolist()]


# Cutting through


class Cutter:
    def __init__(self, shape: Any, turn: np.ndarray, solid: Solid, until: float) -> None:
        self.turn, self.solid, self.until = turn, solid, until
        self.shape, self.low = shape, float(solid.points[:, 2].min())

    def at(self, height: float, again: bool = True) -> Region | None:
        """The section at this height above its lowest point, or None when nothing is there. Right beside the end of something the kernel now and then leaves a gap: then a little further on."""

        if time.monotonic() > self.until:
            raise Unsure("it took too long")
        for beside in (0.0, 3 * HAIR, -3 * HAIR, 10 * HAIR, -10 * HAIR) if again else (0.0,):
            with contextlib.suppress(Unsure):
                return self._cut(self.low + height + beside)
        return None

    def _cut(self, height: float) -> Region | None:
        from OCP.BRepAdaptor import BRepAdaptor_Curve
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
        from OCP.gp import gp_Dir, gp_Pln, gp_Pnt
        from OCP.TopAbs import TopAbs_EDGE
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopoDS import TopoDS

        way = self.turn[2]
        cut = BRepAlgoAPI_Section(self.shape, gp_Pln(gp_Pnt(*map(float, way * height)), gp_Dir(*map(float, way))), False)
        cut.Approximation(True)
        cut.Build()
        if not cut.IsDone():
            raise Unsure("the CAD kernel could not cut it")
        pieces, each = [], TopExp_Explorer(cut.Shape(), TopAbs_EDGE)
        while each.More():
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(each.Current()))
            pieces.append(_piece(curve, curve.FirstParameter(), curve.LastParameter(), self.turn))
            each.Next()
        return drawing.Region(drawing.loops_of(pieces, SAME)) if pieces else None

    def shadow(self, triangles: np.ndarray) -> Region | None:
        """All that is in any of its sections. One after the other is laid on top until nothing of the part is outside,
        neither its edges nor its triangles. Often the first one is enough."""

        heights = self.heights()
        if len(heights) > MOST_HEIGHTS:
            return None
        points = np.concatenate([self.solid.points, np.unique(np.round(triangles.reshape(-1, 3), 5), axis=0)])
        whole, tried = None, []
        for height in [*self.clear(), *heights]:
            tried.append(height)
            if whole := self.at(height):
                break
        bar, levels = 2 * SAME, self._levels()
        while whole and len(tried) < MOST_SECTIONS:
            points = points[~whole.has(points[:, :2])]
            points = points[whole.off(points[:, :2]) > bar]
            over = points
            if not len(over):  # a thin floor has no edge inside of a hole
                holes = whole.holes()
                over = _above(triangles, holes[whole.off(holes) > COARSE])
            over = over[~np.isnan(over[:, 2])]
            if not len(over):
                break
            off = np.minimum(whole.off(over[:, :2]), COARSE)
            worst = float(over[int(np.argmax(off)), 2]) - self.low
            height = next((one for one in self._near(worst, levels, heights) if min(abs(one - other) for other in tried) > HAIR / 2), None)
            if height is None:  # the kernel's own edges are no closer to its surfaces
                if off.max() >= COARSE:
                    break
                bar = float(off.max())
                continue
            tried.append(height)
            if one := self.at(height):
                with contextlib.suppress(Unsure):  # what is missing then is seen in the second look
                    whole = drawing.together(whole, one)
        return whole

    def _near(self, height: float, levels: list[float], heights: list[float]) -> list[float]:
        """Where to cut to have what is at this height. Never where a flat side lies in the cut: there the kernel can't say what is inside."""

        level = min(levels, key=lambda one: abs(one - height))
        if abs(level - height) > 3 * HAIR:
            return [height]
        return sorted(heights, key=lambda one: abs(one - height))[:4]

    def clear(self) -> list[float]:
        """Where a bar shows its section best: the longest stretches between two places where something begins or ends."""

        levels = self._levels()
        stretches = sorted(itertools.pairwise(levels), key=lambda one: one[0] - one[1])
        return [(a + b) / 2 for a, b in stretches[:8]]

    def heights(self) -> list[float]:
        """Where to cut: between any two places where something begins or ends, and where a wall leans, also right beside them."""

        solid, low, levels = self.solid, self.low, self._levels()
        leaning = [face for face in solid.faces if not face.upright and face.high - face.low > 5 * HAIR]
        found = []
        for a, b in itertools.pairwise(levels):
            found.append((a + b) / 2)
            there = [face for face in leaning if face.low - low < b - HAIR and face.high - low > a + HAIR]
            if there:
                found += [a + HAIR, b - HAIR]
            if any(face.kind not in ("plane", "cone") for face in there):
                found += [a + (b - a) / 4, b - (b - a) / 4]
        return found

    def _levels(self) -> list[float]:
        solid, low = self.solid, self.low
        some = [0.0, solid.long]
        for face in solid.faces:
            some += [face.low - low, face.high - low]
            if not face.upright and face.kind in ("cylinder", "torus", "sphere") and face.low < face.on[2] < face.high:
                some.append(float(face.on[2]) - low)
        for edge in solid.edges:
            some += [float(edge.points[at, 2]) - low for at in (0, -1)]
        levels = [0.0]
        for one in sorted(some):
            if one - levels[-1] > 5 * HAIR and one <= solid.long:
                levels.append(one)
        return levels


# Plates


def _plate(shape: Any, triangles: np.ndarray, way: np.ndarray, mm3: float, until: float) -> dict[str, Any] | None:
    turn = _turn_to(way)
    solid = _solid(shape, turn)
    cutter = Cutter(shape, turn, solid, until)
    thick, low = solid.long, cutter.low
    region = cutter.shadow(triangles @ turn.T)
    if region is None or region.outlines != 1:
        return None
    ends = [sum(face.area for face in solid.faces if _is_floor(face) and abs(face.low - at) < SAME) for at in (low, low + thick)]
    leaning = sum(face.area * abs(float(face.way[2])) for face in solid.faces if face.kind in ("plane", "free") and not face.upright and not _is_floor(face))
    fill = mm3 / (region.area * thick)
    if fill < 0.5 or min(ends) < 0.15 * region.area or leaning > 0.4 * region.area:
        return None
    if fill > 1.0003:
        raise Unsure("its outline is smaller than the part")
    round_it = sum(drawing.length_of(loop) for loop in region.loops)
    wide = 2 * region.area / round_it  # on average, of what is left between holes and outline
    _confirmed(region, triangles @ turn.T)
    lay = _laid(region)
    region, solid = drawing.moved_all(region, lay), _solid_moved(solid, lay, low)
    size = np.ptp(np.concatenate(region.drawn), axis=0)
    work = _work(solid, region, shape)
    if sum(one["much"] for one in work if one["side"] == "B") > sum(one["much"] for one in work if one["side"] == "A") + 1e-6:
        over = (np.array([[1.0, 0.0], [0.0, -1.0]]), np.array([0.0, float(size[1])]))
        region = drawing.moved_all(region, over)
        solid = _solid_moved(solid, over, 0.0, over=True)
        work = _work(solid, region, shape)
    return {
        "thick": thick, "area": region.area, "size": _bounds(region), "wide": wide,
        "cut": [loop for _, loop in sorted(zip(region.sizes, region.loops, strict=True), key=lambda one: -one[0])],
        "other": _others(solid, region, work), "work": [{key: value for key, value in one.items() if key not in ("much", "line")} for one in work],
        "gone": region.area * thick - mm3,
    }  # fmt: skip


def _is_floor(face: Face) -> bool:
    return face.kind == "plane" and abs(face.way[2]) > 1 - STRAIGHT**2


def _bounds(region: Region) -> list[float]:
    low, high = drawing.limits_of(region)
    return (high - low).tolist()


def _confirmed(region: Region, triangles: np.ndarray) -> None:
    """The triangles know nothing of the sections. All their corners have to lie in the drawing, and all of the drawing under some triangle."""

    corners = np.unique(np.round(triangles[..., :2].reshape(-1, 2), 5), axis=0)[:MOST_POINTS]
    outside = corners[~region.has(corners)]
    if len(outside) and region.off(outside).max() > 0.02:
        raise Unsure("a second look at its outline found something else")
    low, high = drawing.limits_of(region)
    dice = np.random.default_rng(1)
    points = np.concatenate([low + dice.random((600, 2)) * (high - low), region.holes()])
    points = points[region.off(points) > COARSE]
    if (~np.isnan(_above(triangles, points)[:, 2]) != region.has(points)).any():
        raise Unsure("a second look at its outline found something else")


def _above(triangles: np.ndarray, points: np.ndarray) -> np.ndarray:
    """These points with a height at which a triangle is there, or without a number."""

    a, b, c = (triangles[:, at, :2] for at in range(3))
    size = (b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]
    some = np.abs(size) > 1e-9
    a, b, c, size, triangles = a[some], b[some], c[some], size[some], triangles[some]
    found = np.c_[points, np.full(len(points), np.nan)]
    for at, point in enumerate(points):
        u = ((b - point)[:, 0] * (c - point)[:, 1] - (b - point)[:, 1] * (c - point)[:, 0]) / size
        v = ((c - point)[:, 0] * (a - point)[:, 1] - (c - point)[:, 1] * (a - point)[:, 0]) / size
        here = np.flatnonzero((u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9))
        if len(here):
            one = here[0]
            found[at, 2] = u[one] * triangles[one, 0, 2] + v[one] * triangles[one, 1, 2] + (1 - u[one] - v[one]) * triangles[one, 2, 2]
    return found


def _laid(region: Region) -> Lay:
    """How to turn it so that it needs the smallest sheet, with straight edges along x and y, wider than high, its lower left corner at 0,0."""

    lines = region.lines
    long = np.linalg.norm(lines[:, 2:] - lines[:, :2], axis=1) if len(lines) else np.zeros(0)
    straight = [piece for loop in region.loops for piece in loop if piece[0] == "l"]
    straight.sort(key=lambda one: -math.dist(one[1:3], one[3:5]))
    angles = [0.0, *(math.atan2(one[4] - one[2], one[3] - one[1]) for one in straight[:12])]
    if not straight or math.dist(straight[0][1:3], straight[0][3:5]) < 0.1 * long.sum():
        angles += np.linspace(0, math.pi / 2, 90, endpoint=False).tolist()
    points, best = np.concatenate(region.drawn), None
    for angle in angles:
        wide, high = np.ptp(points @ drawing.rotation(-angle).T, axis=0)
        if best is None or wide * high < best[0] * (1 - 1e-3):
            best = (wide * high, -angle + (math.pi / 2 if high > wide * (1 + 1e-6) else 0.0))
    turn = drawing.rotation(best[1])
    return turn, -drawing.limits_of(drawing.moved_all(region, (turn, np.zeros(2))))[0]


def _solid_moved(solid: Solid, lay: Lay, low: float, over: bool = False) -> Solid:
    """Laid as in the drawing, with its lower side at z = 0. ``over``: turned upside down on the way."""

    turn, by = np.eye(3), np.array([*lay[1], -low])
    turn[:2, :2] = lay[0]
    if over:
        turn[2, 2], by[2] = -1.0, solid.long
    faces = []
    for face in solid.faces:
        low_, high_ = sorted(turn[2, 2] * one + by[2] for one in (face.low, face.high))
        faces.append(Face(face.kind, face.area, face.edges, turn @ face.way, turn @ face.on + by, face.r, face.turn, face.half, face.hollow, face.upright, low_, high_))
    edges = [Edge(edge.points @ turn.T + by, edge.curve, edge.begin, edge.end) for edge in solid.edges]
    return Solid(faces, edges, solid.long, solid.points @ turn.T + by, turn @ solid.turn, turn @ solid.by + by)


# What a cut straight through doesn't make


@dataclass
class _Rest:
    """The surfaces that are left to be explained."""

    solid: Solid
    left: list[Face]
    on: list[bool]  # which edges lie on the lines of the drawing

    def points(self, faces: list[Face]) -> np.ndarray:
        return np.concatenate([self.solid.edges[one].points for one in dict.fromkeys(one for face in faces for one in face.edges)] or [np.zeros((1, 3))])

    def take(self, faces: list[Face]) -> None:
        gone = {id(face) for face in faces}
        self.left = [face for face in self.left if id(face) not in gone]

    def groups(self, faces: list[Face]) -> list[list[Face]]:
        """Those that share an edge belong together."""

        whose: dict[int, int] = {}
        root = list(range(len(faces)))

        def top(at: int) -> int:
            while root[at] != at:
                root[at] = root[root[at]]
                at = root[at]
            return at

        for at, face in enumerate(faces):
            for edge in face.edges:
                root[top(at)] = top(whose.setdefault(edge, at))
        found: dict[int, list[Face]] = {}
        for at, face in enumerate(faces):
            found.setdefault(top(at), []).append(face)
        return list(found.values())


def _left_over(solid: Solid, region: Region) -> _Rest:
    many = [len(edge.points) for edge in solid.edges]
    off = region.off(np.concatenate([edge.points[:, :2] for edge in solid.edges]))
    on = [bool(some.max() < SAME) for some in np.split(off, np.cumsum(many)[:-1])]

    def made(face: Face) -> bool:
        if _is_floor(face):
            return min(abs(face.low), abs(face.high - solid.long)) < SAME
        return face.upright and all(on[one] for one in face.edges)

    return _Rest(solid, [face for face in solid.faces if not made(face)], on)


def _work(solid: Solid, region: Region, shape: Any, long: bool = False) -> list[dict[str, Any]]:
    """Every surface that the cut doesn't make belongs to one of these. ``A`` is the side above, or of a bar the end where z is highest."""

    rest = _left_over(solid, region)
    found = _across(rest, shape) + _around(rest, region, long)
    for group in rest.groups(rest.left):
        found.append(_other_work(rest, group, region, long))
    return found


def _record(rest: _Rest, what: str, faces: list[Face], **more: Any) -> dict[str, Any]:
    points, thick = rest.points(faces), rest.solid.long
    low, high = points.min(axis=0), points.max(axis=0)
    up, down = high[2] > thick - SAME, low[2] < SAME
    side = "AB" if up and down else "A" if up else "B" if down else ""
    deep = thick - low[2] if side == "A" else high[2] - low[2]
    return {"what": what, "side": side, "deep": float(deep), "at": ((low + high) / 2)[:2].tolist(), "size": (high - low)[:2].tolist(), "low": float(low[2]), "high": float(high[2]), "much": sum(face.area for face in faces), "faces": len(faces), **more}


def _across(rest: _Rest, shape: Any) -> list[dict[str, Any]]:
    """Round holes that come from the side."""

    lines: list[list[Face]] = []
    for face in rest.left:
        if face.kind == "cylinder" and face.hollow and abs(face.way[2]) < 1 - STRAIGHT**2:
            same = next((some for some in lines if abs(some[0].r - face.r) < 2e-3 and _same_line(some[0], face)), None)
            lines.append([face]) if same is None else same.append(face)
    found = []
    for some in lines:
        way = some[0].way
        spans: list[list[Any]] = []  # where it begins and ends, how far around, its surfaces
        for low, high, face in sorted(((float((at := rest.points([face]) @ way).min()), float(at.max()), face) for face in some), key=lambda one: one[0]):
            if spans and low <= spans[-1][1] + SAME:
                spans[-1][1:] = [max(high, spans[-1][1]), spans[-1][2] + face.turn, [*spans[-1][3], face]]
            else:
                spans.append([low, high, face.turn, [face]])
        spans = [one for one in spans if one[2] >= FULL]
        if not spans:
            continue
        faces = [face for one in spans for face in one[3]]
        ends = [some[0].on + way * (at - float(some[0].on @ way)) for at in (spans[0][0] - 0.02, spans[-1][1] + 0.02)]
        walls = rest.points(faces) @ way
        mine = {edge for face in faces for edge in face.edges}
        wide = 2 * some[0].r
        for face in rest.left:  # the tip of the drill, its flat end, a countersink
            if face in faces or not (face.kind == "cone" and _same_line(face, some[0]) or face.edges and all(edge in mine for edge in face.edges)):
                continue
            if mine.intersection(face.edges):
                faces.append(face)
                points = rest.points([face])
                wide = max(wide, 2 * float(np.linalg.norm(np.cross(points - some[0].on, way), axis=1).max()))
        blind = [_solid_at(shape, rest.solid, end) for end in ends]
        record = _record(rest, "across", faces, d=2 * some[0].r, walls=len(spans), long=float(walls.max() - walls.min()), through=not any(blind), slant=math.degrees(math.asin(min(1.0, abs(float(way[2]))))))
        if wide > 2 * some[0].r + 0.02:
            record["to"] = wide
        rest.take(faces)
        found.append(record | {"line": [*ends[0][:2].tolist(), *ends[1][:2].tolist()]})
    return found


def _same_line(one: Face, other: Face) -> bool:
    return abs(float(one.way @ other.way)) > 1 - STRAIGHT**2 and float(np.linalg.norm(np.cross(other.on - one.on, one.way))) < 0.01


def _solid_at(shape: Any, solid: Solid, point: np.ndarray) -> bool:
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    return BRepClass3d_SolidClassifier(shape, gp_Pnt(*map(float, solid.turn.T @ (point - solid.by))), 1e-6).State() == TopAbs_IN


def _around(rest: _Rest, region: Region, long: bool) -> list[dict[str, Any]]:
    """What is round about a line that stands upright: countersinks, counterbores, blind holes, and where a shaft is turned down."""

    lines: list[list[Face]] = []
    for face in rest.left:
        if face.kind in ("cylinder", "cone", "torus") and abs(face.way[2]) > 1 - STRAIGHT**2 or face.kind == "sphere":
            same = next((some for some in lines if np.linalg.norm(some[0].on[:2] - face.on[:2]) < 0.01), None)
            lines.append([face]) if same is None else same.append(face)
    found = []
    for some in lines:
        middle = some[0].on[:2]

        def ringed(face: Face, middle: np.ndarray = middle) -> bool:
            return all(np.ptp(np.linalg.norm(rest.solid.edges[one].points[:, :2] - middle, axis=1)) < 2e-3 for one in face.edges)

        floors = [face for face in rest.left if _is_floor(face) and face.edges and ringed(face)]
        for hollow in (True, False):
            if not hollow and not long:
                continue
            here = [face for face in some if face.kind in ("torus", "sphere") or face.hollow == hollow]
            still = {id(face) for face in rest.left}
            for group in itertools.chain(*(_both_ways(rest, one, middle) for one in rest.groups([face for face in (*here, *floors) if id(face) in still]))):
                walls = [face for face in group if face.kind in ("cylinder", "cone")]
                if not walls or any(sum(face.turn for face in walls if abs(face.low - one.low) < SAME and abs(face.high - one.high) < SAME and face.kind == one.kind) < FULL for one in walls):
                    continue
                if record := _round_work(rest, group, walls, middle, region, hollow):
                    rest.take(group)
                    found.append(record)
    return found


def _both_ways(rest: _Rest, group: list[Face], middle: np.ndarray) -> list[list[Face]]:
    """A hole that gets wider to both sides is worked from both. It is parted where it is narrowest."""

    points = rest.points(group)
    if points[:, 2].min() > SAME or points[:, 2].max() < rest.solid.long - SAME:
        return [group]
    away = np.linalg.norm(points[:, :2] - middle, axis=1)
    height = float(points[int(np.argmin(away)), 2])
    above, below = [face for face in group if face.low > height - SAME], [face for face in group if face.high < height + SAME]
    return [above, below] if above and below and len(above) + len(below) == len(group) else [group]


def _round_work(rest: _Rest, group: list[Face], walls: list[Face], middle: np.ndarray, region: Region, hollow: bool) -> dict[str, Any] | None:
    points = rest.points(group)
    away = np.linalg.norm(points[:, :2] - middle, axis=1)
    record = _record(rest, "", group, d=2 * float(away.max()))
    record["at"] = middle.tolist()
    straight = [face for face in walls if face.kind == "cylinder"]
    if not hollow:
        if not straight:
            return None  # the edge all around is broken: that is a chamfer
        record |= {"what": "turned", "d": 2 * min(face.r for face in straight), "long": max(face.high for face in straight) - min(face.low for face in straight)}
        return record
    through = [2 * r for x, y, r, _, sweep in region.arcs if math.hypot(x - middle[0], y - middle[1]) < 0.01 and abs(sweep) > FULL]
    slope = [face for face in walls if face.kind == "cone"]
    open_at = [float(away[np.abs(points[:, 2] - end) < SAME].max(initial=0.0)) for end in (0.0, rest.solid.long)]
    if record["side"] == "AB":  # it goes all the way, and is worked from where it is wider
        record["side"] = "A" if open_at[1] >= open_at[0] else "B"
    if not max(open_at):
        record["what"] = "groove"
        return record
    record["d"] = 2 * max(open_at)
    steps = sorted({(round(2 * face.r, 4), round(rest.solid.long - face.low if record["side"] == "A" else face.high, 4)) for face in straight}, reverse=True)
    record["steps"] = [list(one) for one in steps]
    if through:
        record["to"] = min(through)
        high = sum(face.high - face.low for face in slope[:1])
        record["what"] = "countersink" if slope and (not straight or high >= sum(face.high - face.low for face in straight[:1])) else "counterbore"
        if record["what"] == "countersink":
            record["angle"] = 2 * math.degrees(max(face.half for face in slope))
    elif straight:
        record |= {"what": "blind", "d": steps[-1][0], "deep": max(deep for _, deep in steps)}
        if 2 * max(open_at) > steps[-1][0] + 0.02:
            record["to"] = 2 * max(open_at)
    else:
        record["what"] = "dimple"
    return record


def _other_work(rest: _Rest, group: list[Face], region: Region, long: bool) -> dict[str, Any]:
    record = _record(rest, "other", group)
    floors = [face for face in group if _is_floor(face)]
    if long:
        for face in group:
            if face.kind == "plane" and not face.upright and not _is_floor(face) and face.area * abs(face.way[2]) > 0.9 * region.area and record["side"]:
                return record | {"what": "mitre", "angle": math.degrees(math.acos(min(1.0, abs(float(face.way[2]))))), "faces": 1} if len(group) == 1 else record
    if floors:
        at_edge = any(all(rest.on[one] for one in [edge]) for face in floors for edge in face.edges) and not _around_hole(rest, floors, region)
        return record | {"what": "step" if at_edge else "pocket"}
    slopes = [face for face in group if face.kind in ("plane", "cone") and not face.upright]
    high = record["high"] - record["low"]
    if len(slopes) == len(group) and record["side"] in ("A", "B"):
        steep = [math.sqrt(1 - face.way[2] ** 2) if face.kind == "plane" else math.cos(face.half) for face in slopes]  # its height against its width along the slope
        aside = max(high * math.sqrt(1 - one * one) / one for one in steep if one > 1e-3)
        if aside <= 1.5 * rest.solid.long or long:
            return record | {"what": "chamfer", "to": aside, "deep": high, "long": sum(face.area * one / high for face, one in zip(slopes, steep, strict=True))}
        return record | {"what": "slope"}
    bent = [face for face in group if face.kind in ("cylinder", "torus") and not face.upright]
    if bent and len(bent) == len(group) and np.ptp([face.r for face in bent]) < 0.01:
        return record | {"what": "rounded", "d": 2 * bent[0].r}
    return record


def _around_hole(rest: _Rest, floors: list[Face], region: Region) -> bool:
    """Whether the lines of the drawing that these floors touch belong to holes only."""

    outline = drawing.Region([region.loops[int(np.argmax(region.sizes))]])
    points = np.concatenate([rest.solid.edges[one].points[:, :2] for face in floors for one in face.edges if rest.on[one]])
    return bool(outline.off(points).min() > SAME)


def _others(solid: Solid, region: Region, work: list[dict[str, Any]]) -> list[list]:
    """The edges of all that, as they are seen from above."""

    rest = _left_over(solid, region)
    sides = Counter(edge for face in solid.faces for edge in face.edges)  # where a round surface meets itself there is no edge to see
    pieces: dict[tuple, list] = {}
    for one in dict.fromkeys(edge for face in rest.left for edge in face.edges):
        edge = solid.edges[one]
        if sides[one] < 2 or rest.on[one] or np.ptp(edge.points[:, :2], axis=0).max() < SAME:
            continue
        piece = drawing.moved_piece(_piece(edge.curve, edge.begin, edge.end, solid.turn), (np.eye(2), solid.by[:2]))
        if piece[0] == "a" and abs(piece[5]) > 2 * math.pi - 1e-3:
            piece = ["c", *piece[1:4]]
        a, b = drawing.ends_of(piece)
        middle = edge.points[len(edge.points) // 2, :2]
        key = (piece[0], *sorted([tuple(np.round(a, 2)), tuple(np.round(b, 2))]), *np.round(middle, 1)) if piece[0] != "c" else ("c", *np.round(piece[1:], 2))
        pieces.setdefault(tuple(map(str, key)), piece)
    found = list(pieces.values())
    at = 0
    while at < len(found):  # halves of circles
        for to in range(at + 1, len(found)):
            one, other = found[at], found[to]
            if one[0] == other[0] == "a" and np.abs(np.array(one[1:4]) - np.array(other[1:4])).max() < 1e-3:
                both = next((some for a, b in itertools.product((one, drawing.turned(one)), (other, drawing.turned(other))) if np.linalg.norm(drawing.ends_of(a)[1] - drawing.ends_of(b)[0]) < SAME and (some := drawing.as_one(a, b))), None)
                if both:
                    found[at] = ["c", *both[1:4]] if abs(both[5]) > 2 * math.pi - 1e-3 else both
                    del found[to]
                    at -= 1
                    break
        at += 1
    for one in work:
        if one["what"] == "across" and one["slant"] < 1:
            a, b = np.array(one["line"][:2]), np.array(one["line"][2:])
            aside = np.array([a[1] - b[1], b[0] - a[0]]) / max(1e-9, np.linalg.norm(b - a)) * one["d"] / 2
            found += [["l", *(a + way * aside), *(b + way * aside)] for way in (1, -1)]
    return found


# Tubes and bars


def _stock(shape: Any, triangles: np.ndarray, way: np.ndarray, mm3: float, until: float) -> dict[str, Any] | None:
    turn = _turn_to(way)
    solid = _solid(shape, turn)
    cutter = Cutter(shape, turn, solid, until)
    region = None
    for height in cutter.clear():
        some = cutter.at(height, again=False)
        if some and some.outlines == 1 and (region is None or some.area > region.area * (1 + 1e-6)):
            region = some
    if region is None:
        return None
    fill = mm3 / (region.area * solid.long)
    corners = np.unique(np.round((triangles @ turn.T)[..., :2].reshape(-1, 2), 5), axis=0)[:MOST_POINTS]
    outside = corners[~region.has(corners)]
    if not 0.45 < fill < 1.002 or len(outside) and region.off(outside).max() > 0.02:
        return None
    lay = _laid(region)
    region, solid = drawing.moved_all(region, lay), _solid_moved(solid, lay, cutter.low)
    rest = _left_over(solid, region)
    walls = sum(face.area for face in solid.faces if face.upright) - sum(face.area for face in rest.left if face.upright)
    share = walls / (sum(map(drawing.length_of, region.loops)) * solid.long)
    if share < 0.4:
        return None
    work = _work(solid, region, shape, long=True)
    return {"long": solid.long, "area": region.area, "share": share, **_form(region), "work": [{key: value for key, value in one.items() if key not in ("much", "line")} for one in work], "gone": region.area * solid.long - mm3}


def _form(region: Region) -> dict[str, Any]:
    """The section in the words of a shop."""

    order = sorted(range(len(region.loops)), key=lambda at: -region.sizes[at])
    outer, *inner = (_one_form(region.loops[at]) for at in order)
    found: dict[str, Any] = {"form": outer[0], "across": outer[1], "corner": outer[2], "wall": 0.0, "bores": [], "hollows": 0}
    if len(inner) == 1 and inner[0][0] == outer[0] and outer[0] in ("round", "rectangular") and np.linalg.norm(inner[0][3] - outer[3]) < 0.02:
        walls = [(a - b) / 2 for a, b in zip(outer[1], inner[0][1], strict=True)]
        if max(walls) - min(walls) < 0.02:
            return found | {"wall": min(walls)}
    found["bores"] = [one[1][0] for one in inner if one[0] == "round"]
    return found | {"hollows": len(inner) - len(found["bores"])}


def _one_form(loop: list[list]) -> tuple[str, list[float], float, np.ndarray]:
    if loop[0][0] == "c":
        return "round", [2 * loop[0][3]], 0.0, np.array(loop[0][1:3])
    region = drawing.Region([loop])
    low, high = drawing.limits_of(region)
    size, middle, (w, h) = high - low, (low + high) / 2, high - low
    corner = max((piece[3] for piece in loop if piece[0] == "a"), default=0.0)
    lines = [np.array(piece[1:]).reshape(2, 2) for piece in loop if piece[0] == "l"]
    at = [{round(float(line[0, axis]), 2) for line in lines if abs(line[0, axis] - line[1, axis]) < 2e-3 and math.dist(*line) > 0.3 * min(w, h)} for axis in (0, 1)]
    if region.area > 0.85 * w * h and all(len(some) == 2 and max(some) - min(some) > size[axis] - 0.02 for axis, some in enumerate(at)):
        return "rectangular", [float(w), float(h)], corner, middle
    if len(lines) >= 6:
        six = sorted(lines, key=lambda one: -math.dist(*one))[:6]
        away = [abs(float(np.cross([*(line[1] - line[0]), 0], [*(middle - line[0]), 0])[2])) / math.dist(*line) for line in six]
        turns = sorted(math.degrees(math.atan2(*(line.mean(axis=0) - middle)[::-1])) % 360 for line in six)
        if np.ptp(away) < 0.02 and max(abs(b - a - 60) for a, b in itertools.pairwise(turns)) < 0.5:
            return "hex", [2 * float(np.mean(away))], corner, middle
    at = [{round(float(line[0, axis]), 4) for line in lines if abs(line[0, axis] - line[1, axis]) < 2e-3} for axis in (0, 1)]
    if all(len(some) == 3 for some in at):
        thick = [min(one - min(some), max(some) - one) for some in at for one in [sorted(some)[1]]]
        plain = w * h - (w - thick[0]) * (h - thick[1])
        corners = np.array(list(itertools.product(*zip(low, high, strict=True))))
        if abs(region.area - plain) < 0.05 * plain and (region.off(corners, near=float(w + h)) < 0.2 * max(thick)).sum() >= 3:  # a bent sheet is round outside
            return "angle", [float(w), float(h), float(max(thick))], corner, middle
    return "profile", [float(w), float(h)], corner, middle


def _even(triangles: np.ndarray, mm3: float) -> float | None:
    """Its thickness, when it is nearly everywhere the same: a bent sheet, or cloth."""

    normal = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    size = np.linalg.norm(normal, axis=1)
    triangles, normal, size = (some[size > 1e-9] for some in (triangles, normal, size))
    if not len(triangles) or len(triangles) > 40_000:
        return None
    guess = 2 * mm3 / (size.sum() / 2)
    inwards = -normal / size[:, None] * math.copysign(1, float((normal * triangles[:, 0]).sum()))
    dice = np.random.default_rng(1)
    found = []
    for at in dice.choice(len(triangles), 200, p=size / size.sum()):
        a, b = sorted(dice.random(2))
        way, start = inwards[at], a * triangles[at, 0] + (b - a) * triangles[at, 1] + (1 - b) * triangles[at, 2]
        one, other, to = triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0], start - triangles[:, 0]
        across = np.cross(way, other)
        with np.errstate(divide="ignore", invalid="ignore"):
            by = 1 / (one * across).sum(axis=1)
            u, q = (to * across).sum(axis=1) * by, np.cross(to, one)
            v, far = (q @ way) * by, (other * q).sum(axis=1) * by
            hit = far[(u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (far > 1e-6)]
        if len(hit):
            found.append(float(hit.min()))
    if len(found) < 150:
        return None
    thick = float(np.median(found))
    return thick if np.mean(np.abs(np.array(found) - thick) < EVEN * thick) > 0.75 and abs(guess - thick) < 0.25 * thick else None


if __name__ == "__main__":
    main(sys.argv[1])
