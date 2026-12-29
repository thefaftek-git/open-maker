"""Reads a STEP file for what it is: an assembly of named parts, each with its place and its exact surfaces.

It runs in the box, beside ``model.py``. It gives back triangles for the picture, and writes ``report``: plain text for the AI with the
tree of parts, where each copy sits, and for each part its size, volume, round holes and round outsides, taken from the
surfaces of the file and not from a picture. All numbers are millimetres, in the coordinates of the whole file.

And it writes ``real``: the parts themselves, so that a design can take them as they are (``step(...)`` in ``box/real.py``). That is a zip
without compression, with ``index.json``, the triangles of each part in ``points.npy`` and ``corners.npy``, and its exact shape in ``shapes/``.
"""

from __future__ import annotations

import io
import itertools
import json
import math
import re
import sys
import time
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.append(str(Path(__file__).resolve().parent))
import turning  # noqa: E402 - it lies beside this one, in the box as well

FINE, COARSE_ANGLE = (0.1, 0.35), 0.9
MOST_PLACES = 24  # of one part's copies, or of one kind of hole, before the rest is only counted
MOST_KINDS = 40  # of holes in one part
MOST_AXES = 150
COUNT_SECONDS = 90.0  # and for counting teeth
LOOK_SECONDS = 20.0  # for finding out which holes go through, over all parts
_NO_NAME = re.compile(r"(\d+|solid|compound|shell|part|product|assembly|open cascade.*|unnamed)?\s*\d*\Z", re.IGNORECASE)
FULL = 0.95  # of a turn: less is a rounded corner or the end of a slot
# How finely the parts are drawn that a design takes from the file: the best first. All copies together stay below ALL_COPIES, which is
# what a browser turns smoothly. What is too much is taken from the small parts first.
LEVELS = ((0.05, 0.35), (0.1, 0.55), (0.2, 0.8), (0.4, 1.1))
ALL_COPIES = 900_000
KINDS = ("flat", "cylinder", "cone", "sphere", "torus")


@dataclass
class Round:
    """One round hole, or one round outside, in the part's own coordinates."""

    hole: bool
    d: float
    at: np.ndarray  # the middle of its axis
    along: np.ndarray
    long: float
    through: bool | None = None


@dataclass
class Part:
    number: int
    name: str
    shape: object
    points: np.ndarray = field(default_factory=lambda: np.zeros((0, 3)))
    corners: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), dtype=np.int64))
    places: list = field(default_factory=list)  # 3 x 4, one for each copy
    bodies: list = field(default_factory=list)  # the names of what it is made of, when the file gives them
    colour: str = ""

    @property
    def middle(self) -> np.ndarray:
        return (self.points.min(axis=0) + self.points.max(axis=0)) / 2


@dataclass
class Node:
    """An assembly, or one copy of a part, where it sits."""

    name: str
    part: Part | None
    place: np.ndarray
    of: str  # the same for every copy of the same thing
    inside: list = field(default_factory=list)
    number: int = 0  # its own
    colour: str = ""


def read(file: Path, report: Path, most: int) -> tuple[np.ndarray, str]:
    roots, parts = _tree(file)
    parts = [part for part in parts if _mesh(part, *FINE)]
    if not parts:
        raise ValueError("no surfaces")
    low, high = _limits([_moved(part.points, place) for part in parts for place in part.places])
    features: dict[int, list[Round]] = {}
    weights: dict[int, tuple[int, float, bool]] = {}
    report.write_text(_told(file, roots, parts, low, high, features, weights), encoding="utf-8")
    _keep(report.with_name("real"), roots, parts, features, weights)
    says = f"{len(parts)} different parts, {sum(len(part.places) for part in parts)} with all copies."
    count = sum(len(part.corners) * len(part.places) for part in parts)
    if count > most:  # for the picture a rougher shape is enough. The numbers were taken before
        for part in parts:
            _mesh(part, float(np.linalg.norm(high - low)) / 1500, COARSE_ANGLE)
        parts.sort(key=lambda part: -float(np.linalg.norm(np.ptp(part.points, axis=0))))
        drawn, count = [], 0
        for part in parts:
            if count + len(part.corners) * len(part.places) <= most:
                count += len(part.corners) * len(part.places)
                drawn.append(part)
        if len(drawn) < len(parts):
            says += f" The picture leaves out {len(parts) - len(drawn)} of them, mostly small ones."
        parts = drawn
    pieces = []
    for part in parts:
        for place in part.places:
            around = part.corners if np.linalg.det(place[:, :3]) > 0 else part.corners[:, ::-1]
            pieces.append(_moved(part.points, place)[around])
    # The outer sizes come from the fine shape, also when the picture is rough: two corners without a surface carry them.
    return np.concatenate([*pieces, np.array([[low, low, low], [high, high, high]])]), says


# The parts themselves


def _keep(real: Path, roots: list[Node], parts: list[Part], features: dict[int, list[Round]], weights: dict[int, tuple[int, float, bool]]) -> None:
    from OCP.BinTools import BinTools
    from OCP.BRepTools import BRepTools

    _finely_enough(parts)
    kept = {id(part) for part in parts}
    places = [
        {"part": leaf.part.number, "name": leaf.name, "colour": leaf.colour or leaf.part.colour, "path": [[one.name, one.number] for one in above], "at": np.round(leaf.place, 9).tolist()}
        for above, leaf in _with_what_is_above(roots, [])
        if leaf.part and id(leaf.part) in kept
    ]
    about = []
    for part in parts:
        solids, volume, valid = weights[part.number]
        low, high = part.points.min(axis=0), part.points.max(axis=0)
        rounds = [[one.hole, round(one.d, 4), np.round(one.at, 5).tolist(), np.round(one.along, 9).tolist(), round(one.long, 4)] for one in sorted(features[part.number], key=lambda one: -one.d * one.long)[:200]]
        about.append({"part": part.number, "name": part.name, "points": len(part.points), "corners": len(part.corners), "low": low.tolist(), "high": high.tolist(), "solids": solids, "mm3": volume, "valid": valid, "rounds": rounds})
    with zipfile.ZipFile(real, "w", zipfile.ZIP_STORED) as packed:
        packed.writestr("index.json", json.dumps({"format": 1, "parts": about, "places": places}, ensure_ascii=False))
        for name, some in (("points", np.concatenate([part.points for part in parts]).astype("<f4")), ("corners", np.concatenate([part.corners for part in parts]).astype("<i4"))):
            with io.BytesIO() as written:
                np.save(written, some, allow_pickle=False)
                packed.writestr(f"{name}.npy", written.getvalue())
        alone = real.with_name("shape")
        for part in parts:
            BRepTools.Clean_s(part.shape)  # without its triangles, which stand beside it
            BinTools.Write_s(part.shape, str(alone))
            packed.write(alone, f"shapes/{part.number}.bin")
        alone.unlink(missing_ok=True)


def _finely_enough(parts: list[Part]) -> None:
    """Each part as finely as all of them together allow. The large ones are what one looks at."""

    drawn = []
    for deviation, angle in LEVELS:
        at_this = {}
        for part in parts:
            if _mesh(part, deviation, angle):
                at_this[part.number] = (part.points, part.corners)
        drawn.append(at_this)
        if sum(len(part.corners) * len(part.places) for part in parts) <= ALL_COPIES:
            break
    level = {part.number: 0 for part in parts}

    def many(part: Part, at: int) -> int:
        return len(drawn[at].get(part.number, drawn[0][part.number])[1]) * len(part.places)

    total = sum(many(part, 0) for part in parts)
    for coarser in range(1, len(drawn)):
        for part in sorted(parts, key=lambda part: float(np.linalg.norm(np.ptp(part.points, axis=0)))):
            if total <= ALL_COPIES:
                break
            total += many(part, coarser) - many(part, coarser - 1)
            level[part.number] = coarser
    for part in parts:
        part.points, part.corners = drawn[level[part.number]].get(part.number, drawn[0][part.number])


def _with_what_is_above(nodes: list[Node], above: list[Node]) -> list[tuple[list[Node], Node]]:
    found = []
    for node in nodes:
        found += [([*above, node], node)] if node.part else _with_what_is_above(node.inside, [*above, node])
    return found


# The tree


def _tree(file: Path) -> tuple[list[Node], list[Part]]:
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TCollection import TCollection_AsciiString, TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDF import TDF_ChildIterator, TDF_Label, TDF_LabelSequence, TDF_Tool
    from OCP.TDocStd import TDocStd_Document
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_ColorGen, XCAFDoc_ColorSurf, XCAFDoc_ColorTool, XCAFDoc_DocumentTool, XCAFDoc_ShapeTool

    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    reader.SetColorMode(True)
    if reader.ReadFile(str(file)) != IFSelect_RetDone:
        raise ValueError("no STEP file")
    document = TDocStd_Document(TCollection_ExtendedString("read"))
    XCAFApp_Application.GetApplication_s().NewDocument(TCollection_ExtendedString("MDTV-XCAF"), document)
    if not reader.Transfer(document):
        raise ValueError("nothing in it could be read")
    tool = XCAFDoc_DocumentTool.ShapeTool_s(document.Main())
    parts: dict[str, Part] = {}
    count = itertools.count(1)

    def colour(*labels) -> str:  # noqa: ANN002
        for label in labels:
            for kind in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
                found = Quantity_Color()
                if XCAFDoc_ColorTool.GetColor_s(label, kind, found):
                    return "#" + "".join(f"{round(255 * min(1.0, max(0.0, one))):02x}" for one in found.Values(Quantity_TOC_sRGB))
        return ""

    def name(label) -> str:  # noqa: ANN001
        found, said = TDataStd_Name(), ""
        if label.IsAttribute(TDataStd_Name.GetID_s()) and label.FindAttribute(TDataStd_Name.GetID_s(), found):  # without the first question, one that has no name ends the program
            said = found.Get().ToExtString()
        return " ".join("".join(one if one.isprintable() else " " for one in said).split())[:80]

    def node(label, place: np.ndarray, deep: int, above: str = "") -> Node | None:  # noqa: ANN001
        thing, called, own = label, name(label), next(count)
        if XCAFDoc_ShapeTool.IsReference_s(label):
            thing = TDF_Label()
            XCAFDoc_ShapeTool.GetReferredShape_s(label, thing)
            place = _after(place, XCAFDoc_ShapeTool.GetLocation_s(label).Transformation())
        entry = TCollection_AsciiString()  # one for each thing, however often it is there
        TDF_Tool.Entry_s(thing, entry)
        key, its = entry.ToCString(), name(thing)
        # Some programs (Onshape's export among them) call every product "0" and write its real name beside each copy.
        copy = "" if called.startswith("=>[") else re.sub(r" <\d+>$", "", called)
        called = copy if copy and (not its or _NO_NAME.match(its)) else its or "without a name"
        if _NO_NAME.match(called) and above:
            called = f"{above}, a part without a name"
        if XCAFDoc_ShapeTool.IsAssembly_s(thing) and deep < 40:
            its_parts = TDF_LabelSequence()
            XCAFDoc_ShapeTool.GetComponents_s(thing, its_parts, False)
            inside = [node(its_parts.Value(at), place, deep + 1, called.removesuffix(", a part without a name")) for at in range(1, its_parts.Length() + 1)]
            return Node(called, None, place, key, [one for one in inside if one], own)
        shape = XCAFDoc_ShapeTool.GetShape_s(thing)
        if shape is None or shape.IsNull():
            return None
        if key not in parts:
            bodies, below, painted = [], TDF_ChildIterator(thing, False), []
            while below.More():
                said = name(below.Value())
                bodies += [said] if said and not _NO_NAME.match(said) else []
                painted.append(below.Value())
                below.Next()
            parts[key] = Part(len(parts) + 1, called, shape, bodies=bodies, colour=colour(thing, *painted[:50]))
        part = parts[key]
        part.places.append(place)
        return Node(called, part, place, key, number=own, colour=colour(label))

    free = TDF_LabelSequence()
    tool.GetFreeShapes(free)
    whole = [node(free.Value(at), np.eye(4)[:3], 0) for at in range(1, free.Length() + 1)]
    return [one for one in whole if one], list(parts.values())


def _after(place: np.ndarray, move) -> np.ndarray:  # noqa: ANN001
    then = np.array([[move.Value(row, column) for column in range(1, 5)] for row in range(1, 4)])
    return np.hstack([place[:, :3] @ then[:, :3], place[:, :3] @ then[:, 3:] + place[:, 3:]])


def _moved(points: np.ndarray, place: np.ndarray) -> np.ndarray:
    return points @ place[:, :3].T + place[:, 3]


def _limits(clouds: list) -> tuple[np.ndarray, np.ndarray]:
    return np.min([one.min(axis=0) for one in clouds], axis=0), np.max([one.max(axis=0) for one in clouds], axis=0)


def _mesh(part: Part, deviation: float, angle: float) -> bool:
    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location

    BRepTools.Clean_s(part.shape)
    BRepMesh_IncrementalMesh(part.shape, deviation, False, angle, True)
    points, corners, count = [], [], 0
    for face in _faces(part.shape):
        where = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, where)
        if mesh is None:
            continue
        nodes = np.array([mesh.Node(at).Coord() for at in range(1, mesh.NbNodes() + 1)])
        around = np.array([mesh.Triangle(at).Get() for at in range(1, mesh.NbTriangles() + 1)], dtype=np.int64) - 1 + count
        points.append(nodes if where.IsIdentity() else _moved(nodes, _after(np.eye(4)[:3], where.Transformation())))
        corners.append(around[:, ::-1] if face.Orientation() == TopAbs_REVERSED else around)
        count += len(nodes)
    if corners:
        part.points, part.corners = np.concatenate(points), np.concatenate(corners)
    return bool(corners)


def _faces(shape) -> list:  # noqa: ANN001
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    found, each = [], TopExp_Explorer(shape, TopAbs_FACE)
    while each.More():
        found.append(TopoDS.Face_s(each.Current()))
        each.Next()
    return found


# One part


def _rounds(shape) -> tuple[Counter, list[Round], Counter]:  # noqa: ANN001
    """How many surfaces of each kind it has, its whole round ones, and the radii of those that are only part of a turn."""

    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane, GeomAbs_Sphere, GeomAbs_Torus
    from OCP.TopAbs import TopAbs_REVERSED

    names = dict(zip((GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus), KINDS, strict=True))
    kinds: Counter = Counter()
    lines = defaultdict(list)
    for face in _faces(shape):
        surface = BRepAdaptor_Surface(face, True)
        kind = names.get(surface.GetType(), "free-form")
        kinds[kind] += 1
        if kind != "cylinder":
            continue
        tube = surface.Cylinder()
        along, on = np.array(tube.Axis().Direction().Coord()), np.array(tube.Axis().Location().Coord())
        ends = [surface.FirstVParameter(), surface.LastVParameter()]
        first = next((one for one in along if abs(one) > 1e-6), 1.0)
        start = float(on @ along)
        ends = sorted(start + one for one in ends)
        if first < 0:  # the same line whichever way it was drawn
            along, ends = -along, sorted(-one for one in ends)
        foot = on - along * float(on @ along)
        # The surface looks away from its axis when its own axes are right-handed. Turned over, there is air inside.
        hole = tube.Position().Direct() == (face.Orientation() == TopAbs_REVERSED)
        key = (hole, round(tube.Radius(), 3), *(round(float(one), 4) + 0.0 for one in along), *(round(float(one), 2) + 0.0 for one in foot))
        lines[key].append((ends[0], ends[1], surface.LastUParameter() - surface.FirstUParameter(), along, foot, tube.Radius()))
    whole, partly = [], Counter()
    for (hole, *_), faces in lines.items():
        faces.sort(key=lambda one: one[0])
        groups = [[faces[0]]]
        for one in faces[1:]:  # those that touch belong to the same hole
            (groups[-1].append(one) if one[0] <= max(other[1] for other in groups[-1]) + 0.01 else groups.append([one]))
        for group in groups:
            begin, end = group[0][0], max(one[1] for one in group)
            long, (_, _, _, along, foot, radius) = end - begin, group[0]
            if long < 1e-4:
                continue
            if sum((one[1] - one[0]) * one[2] for one in group) >= FULL * long * 2 * math.pi:
                whole.append(Round(hole, 2 * radius, foot + along * (begin + end) / 2, along, long))
            else:
                partly[(hole, round(radius, 2))] += 1
    return kinds, whole, partly


def _goes_through(shape, holes: list[Round], until: float) -> None:  # noqa: ANN001
    """Air beyond both of its ends, or material? The tip of a drill reaches a little further than the round wall."""

    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    if not holes or time.monotonic() > until:
        return
    looks = BRepClass3d_SolidClassifier(shape)
    for hole in holes:
        if time.monotonic() > until:
            return
        shut = False
        for way in (-1, 1):
            for beyond in (0.02, 0.33 * hole.d):
                looks.Perform(gp_Pnt(*(float(one) for one in hole.at + way * hole.along * (hole.long / 2 + beyond))), 1e-6)
                shut = shut or looks.State() == TopAbs_IN
        hole.through = not shut


def _weighed(shape) -> tuple[int, float, bool]:  # noqa: ANN001
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer

    solids, each = 0, TopExp_Explorer(shape, TopAbs_SOLID)
    while each.More():
        solids += 1
        each.Next()
    mass = GProp_GProps()
    if solids:
        BRepGProp.VolumeProperties_s(shape, mass)
    return solids, mass.Mass(), BRepCheck_Analyzer(shape, True, True).IsValid()


# In words


def _n(value: float) -> str:
    return f"{round(float(value), 2) + 0.0:g}" if abs(value) < 1e5 else f"{value:.0f}"


def _at(point) -> str:  # noqa: ANN001
    return f"({', '.join(_n(one) for one in point)})"


def _way(along: np.ndarray) -> str:
    for at, axis in enumerate("XYZ"):
        if abs(along[at]) > 0.99999:
            return f"along {axis}"
    return f"along ({', '.join(f'{one + 0.0:.4f}' for one in along)})"


def _few(said: list[str], most: int = MOST_PLACES) -> str:
    return ", ".join(said[:most]) + (f" and {len(said) - most} more" if len(said) > most else "")


def _turned(place: np.ndarray, first: np.ndarray) -> str:
    """How a copy is turned against the first one."""

    turn = place[:, :3] @ np.linalg.inv(first[:, :3])
    if np.linalg.det(turn) < 0:
        return ", mirrored"
    angle = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(turn) - 1) / 2))))
    if angle < 0.01:
        return ""
    if angle > 179.99:
        about = (turn + np.eye(3))[:, int(np.argmax(np.diag(turn)))]
    else:
        about = np.array([turn[2, 1] - turn[1, 2], turn[0, 2] - turn[2, 0], turn[1, 0] - turn[0, 1]])
    about = about / np.linalg.norm(about)
    if next((one for one in about if abs(one) > 1e-6), 1.0) < 0:
        about, angle = -about, -angle
    return f", turned {_n(angle)}° about {_way(about).removeprefix('along ')}"


def _told(file: Path, roots: list[Node], parts: list[Part], low: np.ndarray, high: np.ndarray, features: dict[int, list[Round]], weights: dict[int, tuple[int, float, bool]]) -> str:
    until, counts_until = (time.monotonic() + some for some in (LOOK_SECONDS, COUNT_SECONDS))
    kept = {id(part) for part in parts}
    detail, invalid, wheels = [], [], {}
    for part in parts:
        kinds, rounds, partly = _rounds(part.shape)
        _goes_through(part.shape, [one for one in rounds if one.hole], until)
        features[part.number] = rounds
        solids, volume, valid = weights[part.number] = _weighed(part.shape)
        if time.monotonic() < counts_until and (wheel := turning.wheel_of(part.shape, part.points)):
            wheels[part.number] = wheel
        if not valid:
            invalid.append(f"P{part.number}")
        detail.append(_one(part, kinds, rounds, partly, solids, volume, valid))
    data = file.read_bytes()
    joints = b"KINEMATIC_JOINT" in data or b"KINEMATIC_PAIR" in data or b"REVOLUTE_PAIR" in data
    head = [
        "Read from the file's own exact surfaces, not from a picture. All numbers are millimetres, in the coordinates of the whole file.",
        f"The whole: {_at(high - low)} from {_at(low)} to {_at(high)}. {len(parts)} different parts, {sum(len(part.places) for part in parts)} with all copies.",
        "The file describes joints, which are not read here. Work them out from the shared axes below." if joints else "The file holds no joints, as is usual for STEP. What turns or slides has to be worked out from the shared axes below, the names and the shapes.",
        f"The CAD kernel finds a fault in the surfaces of {_few(invalid, 60)}. Their numbers may be a little off." if invalid else "The CAD kernel finds no fault in the surfaces of any part.",
        "It was not checked whether parts are inside each other.",
        "Order: 1. the tree, 2. the axes that parts share, 2b. what probably turns, with teeth and ratios, 3. each part (P1, P2 ...).",
    ]
    return "\n".join([*head, "", "1. THE TREE. After each part: the middle of its box, one for each copy.", *_lines(roots, kept), "", *_axes(parts, features), "", *turning.told(parts, features, wheels), "", "3. THE PARTS. Holes and round outsides are given where the first copy sits.", "", "\n\n".join(detail)]) + "\n"


def _lines(nodes: list[Node], kept: set[int], deep: int = 0, shown: dict | None = None) -> list[str]:
    shown = {} if shown is None else shown
    said, copies = [], defaultdict(list)
    for node in nodes:
        if node.part is None or id(node.part) in kept:
            copies[node.of].append(node)
    for same in copies.values():
        first, indent = same[0], "  " * deep
        if first.part:
            middle, base = first.part.middle, first.part.places[0]
            where = [_at(_moved(middle[None], one.place)[0]) + _turned(one.place, base) for one in same]
            said.append(f"{indent}- P{first.part.number} “{first.name}”{f' × {len(same)}' if len(same) > 1 else ''}: {_few(where)}")
            continue
        clouds = [[_corners(leaf) for leaf in _leaves(one, kept)] for one in same]
        for one, cloud in zip(same, clouds, strict=True):
            if not cloud:
                continue
            low, high = _limits(cloud)
            again = shown.get(one.of)
            said.append(f"{indent}- “{one.name}”, assembly, from {_at(low)} to {_at(high)}{f'. The same parts as in the one above{_turned(one.place, again)}' if again is not None else ''}")
            if again is None:
                shown[one.of] = one.place
                said += _lines(one.inside, kept, deep + 1, shown)
    return said


def _leaves(node: Node, kept: set[int]) -> list[Node]:
    if node.part:
        return [node] if id(node.part) in kept else []
    return [leaf for one in node.inside for leaf in _leaves(one, kept)]


def _corners(leaf: Node) -> np.ndarray:
    return _moved(leaf.part.points, leaf.place)  # type: ignore[union-attr]


def _one(part: Part, kinds: Counter, rounds: list[Round], partly: Counter, solids: int, volume: float, valid: bool) -> str:
    place = part.places[0]
    low, high = _limits([_moved(part.points, place)])
    own = np.ptp(part.points, axis=0)
    body = f"{solids} solid{'s' if solids != 1 else ''}, {_n(volume)} mm³" if solids else "only surfaces, no solid"
    said = [
        f"P{part.number} “{part.name}”{f' × {len(part.places)}' if len(part.places) > 1 else ''}: from {_at(low)} to {_at(high)}; {' × '.join(_n(one) for one in own)} along its own axes; {body}{'' if valid else '; faulty surfaces'}{f'; colour {part.colour}' if part.colour else ''}",
        "  surfaces: " + ", ".join(f"{count} {kind}" for kind, count in kinds.most_common()),
    ]
    if part.bodies and set(part.bodies) != {part.name}:
        said.append("  its bodies: " + _few([f"“{one}”" for one in part.bodies], 40))
    alike = defaultdict(list)
    for one in rounds:
        along = place[:, :3] @ one.along
        if next((value for value in along if abs(value) > 1e-6), 1.0) < 0:
            along = -along
        ends = "" if not one.hole or one.through is None else ", through" if one.through else ", shut at one end or both"
        alike[(one.hole, f"⌀{_n(one.d)}, {_n(one.long)} long, {_way(along)}{ends}")].append(_moved(one.at[None], place)[0])
    for hole, title in ((True, "round holes"), (False, "round outsides")):
        some = sorted(((what, where) for (is_hole, what), where in alike.items() if is_hole == hole), key=lambda one: -len(one[1]))
        if some:
            said.append(f"  {title}, middle of each:")
            said += [f"    {len(where)} × {what}: {_few([_at(one) for one in where])}" for what, where in some[:MOST_KINDS]]
            if len(some) > MOST_KINDS:
                said.append(f"    and {len(some) - MOST_KINDS} kinds more")
    if partly:
        said.append("  part of a turn (rounded corners, slot ends): " + _few([f"{count} × R{_n(radius)} {'inside' if hole else 'outside'}" for (hole, radius), count in partly.most_common()], 12))
    return "\n".join(said)


def _axes(parts: list[Part], features: dict[int, list[Round]]) -> list[str]:
    """Lines on which a round outside of one part and a round hole of another lie: shafts, pivots, rollers, and screws."""

    names = {part.number: part.name if len(part.name) <= 40 else part.name[:39] + "…" for part in parts}
    lines = defaultdict(list)
    for part in parts:
        for place in part.places:
            for one in features[part.number]:
                along, at = place[:, :3] @ one.along, _moved(one.at[None], place)[0]
                if next((value for value in along if abs(value) > 1e-6), 1.0) < 0:
                    along = -along
                foot = at - along * float(at @ along)
                key = (*(round(float(value), 3) + 0.0 for value in along), *(round(float(value), 1) + 0.0 for value in foot))
                lines[key].append((part.number, one.hole, one.d, float(at @ along) - one.long / 2, float(at @ along) + one.long / 2, along, foot))
    found = []
    for some in lines.values():
        holes, outsides = {one[0] for one in some if one[1]}, {one[0] for one in some if not one[1]}
        if len(holes | outsides) > 1 and holes and outsides:
            found.append((len(holes | outsides), max(one[4] for one in some) - min(one[3] for one in some), some))
    found.sort(key=lambda one: (-one[0], -one[1]))
    said = [f"2. AXES THAT PARTS SHARE, those with the most parts first{f' ({MOST_AXES} of {len(found)})' if len(found) > MOST_AXES else ''}. A shaft, a pivot or a roller is among them, and so are screws."]
    for _, _, some in found[:MOST_AXES]:
        along, foot = some[0][5], some[0][6]
        begin, end = min(one[3] for one in some), max(one[4] for one in some)
        which: dict[int, set] = defaultdict(set)
        for number, hole, d, *_ in some:
            which[number].add(f"{'hole' if hole else 'outside'} ⌀{_n(d)}")
        said.append(f"- {_way(along)}, from {_at(foot + along * begin)} to {_at(foot + along * end)}: " + _few([f"P{number} “{names[number]}” ({_few(sorted(what), 4)})" for number, what in which.items()], 14))
    return said if found else ["2. AXES THAT PARTS SHARE: none."]
