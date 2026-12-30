"""Reads one flat drawing inside its box: SVG or DXF. It writes what a design can take from it, and what the file says about itself.

    python outline.py <file> <kind> <corners> <answer>

Beside the file it writes ``outline``: a zip with ``index.json``, which lists the shapes, and ``shapes.bin``, the shapes themselves as the
CAD kernel keeps them, in the same order. A closed line is a flat face, with the closed lines inside it as its holes. A line that
doesn't close stays a line. All of it lies on the ground, at z = 0, in millimetres, with y upwards as on paper.

``corners`` holds triangles for a picture of it, as ``model.py`` writes them, ``report`` what is in it, in words for the AI, and
``answer`` a line of JSON.

Somebody else made the file, so nothing outside the box ever reads it.
"""

from __future__ import annotations

import io
import itertools
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np

MOST_SHAPES = 4000  # closed shapes and open lines together
MOST_PIECES = 400_000  # lines and curves in the file
MOST_TOLD = 60  # shapes that the AI is told one by one
JOIN = 2e-5  # of the whole size: ends nearer than this are one end
UNITS = {1: "inch", 2: "foot", 3: "mile", 5: "centimetre", 6: "metre", 7: "kilometre", 8: "microinch", 9: "mil", 10: "yard", 13: "micron", 14: "decimetre"}


class Unreadable(ValueError):
    pass


def point(x: float, y: float):  # noqa: ANN201
    from OCP.gp import gp_Pnt

    return gp_Pnt(float(x), float(y), 0.0)


def line(a, b):  # noqa: ANN001, ANN201
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge

    if math.dist(a[:2], b[:2]) < 1e-9:
        return None
    return BRepBuilderAPI_MakeEdge(point(*a[:2]), point(*b[:2])).Edge()


def arc(middle, radius: float, start: float | None = None, end: float | None = None):  # noqa: ANN001, ANN201
    """Part of a circle, counterclockwise from ``start`` to ``end`` in degrees. Without them the whole circle."""

    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.gp import gp_Ax2, gp_Circ, gp_Dir

    if not radius > 1e-9:
        return None
    circle = gp_Circ(gp_Ax2(point(*middle[:2]), gp_Dir(0, 0, 1)), float(radius))
    if start is None or end is None:
        return BRepBuilderAPI_MakeEdge(circle).Edge()
    a, b = math.radians(start), math.radians(end)
    while b <= a + 1e-12:
        b += 2 * math.pi
    return BRepBuilderAPI_MakeEdge(circle, a, b).Edge()


def curve(points):  # noqa: ANN001, ANN201
    """A Bézier curve through its control points."""

    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.Geom import Geom_BezierCurve
    from OCP.TColgp import TColgp_Array1OfPnt

    if max(math.dist(points[0][:2], one[:2]) for one in points[1:]) < 1e-9:
        return None
    poles = TColgp_Array1OfPnt(1, len(points))
    for at, one in enumerate(points, 1):
        poles.SetValue(at, point(*one[:2]))
    return BRepBuilderAPI_MakeEdge(Geom_BezierCurve(poles)).Edge()


def ends(wire) -> tuple[np.ndarray, np.ndarray]:  # noqa: ANN001
    from OCP.BRep import BRep_Tool
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS_Vertex

    first, last = TopoDS_Vertex(), TopoDS_Vertex()
    TopExp.Vertices_s(wire, first, last)
    return tuple(np.array(BRep_Tool.Pnt_s(one).Coord()) for one in (first, last))  # type: ignore[return-value]


def joined(edges: list, near: float) -> list:
    """Wires of the edges whose ends meet."""

    from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCP.TopoDS import TopoDS
    from OCP.TopTools import TopTools_HSequenceOfShape

    given, made = TopTools_HSequenceOfShape(), TopTools_HSequenceOfShape()
    for one in edges:
        given.Append(one)
    ShapeAnalysis_FreeBounds.ConnectEdgesToWires_s(given, near, False, made)
    return [TopoDS.Wire_s(made.Value(at)) for at in range(1, made.Length() + 1)]


def box_of(shape) -> tuple[np.ndarray, np.ndarray]:  # noqa: ANN001
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    around = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, around, False, False)
    x0, y0, _, x1, y1, _ = around.Get()
    return np.array([x0, y0]), np.array([x1, y1])


def area_of(face) -> float:  # noqa: ANN001
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    mass = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, mass)
    return abs(mass.Mass())


def length_of(wire) -> float:  # noqa: ANN001
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    mass = GProp_GProps()
    BRepGProp.LinearProperties_s(wire, mass)
    return mass.Mass()


def flat(wire):  # noqa: ANN001, ANN201
    """The face that a closed line goes around. None when the kernel makes none of it, as of a line that crosses itself."""

    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.gp import gp_Pln

    try:
        made = BRepBuilderAPI_MakeFace(gp_Pln(), wire, True)
        if not made.IsDone():
            return None
        face = made.Face()
        if not BRepCheck_Analyzer(face, True).IsValid():  # it went round the other way
            made = BRepBuilderAPI_MakeFace(gp_Pln(), _turned(wire), True)
            face = made.Face() if made.IsDone() else None
        return face if face is not None and BRepCheck_Analyzer(face, True).IsValid() and area_of(face) > 1e-9 else None
    except Exception:  # noqa: BLE001 - the CAD kernel has many
        return None


def _turned(wire):  # noqa: ANN001, ANN202
    from OCP.TopoDS import TopoDS

    return TopoDS.Wire_s(wire.Reversed())


def _is_in(face, spot: np.ndarray) -> bool:  # noqa: ANN001
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN

    return BRepClass_FaceClassifier(face, point(*spot[:2]), 1e-7).State() == TopAbs_IN


def nested(rings: list) -> list:
    """Faces of closed lines: one that lies inside another is its hole, one inside a hole is a face again, and so on."""

    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.ShapeFix import ShapeFix_Face

    known = [(ring, face, *box_of(face), area_of(face)) for ring in rings if (face := flat(ring)) is not None]
    known.sort(key=lambda one: -one[4])
    spots = [ends(ring)[0] for ring, *_ in known]
    around: list[list[int]] = []  # for each, those that it lies in
    for at, (_, _, low, high, _) in enumerate(known):
        around.append([other for other in range(at) if (known[other][2] <= low + 1e-9).all() and (known[other][3] >= high - 1e-9).all() and _is_in(known[other][1], spots[at])])
    faces = []
    for at, (_, face, *_rest) in enumerate(known):
        if len(around[at]) % 2:
            continue  # a hole
        holes = [other for other in range(at + 1, len(known)) if len(around[other]) == len(around[at]) + 1 and at in around[other]]
        if holes:
            made = BRepBuilderAPI_MakeFace(face)
            for hole in holes:
                made.Add(_turned(known[hole][0]))
            mended = ShapeFix_Face(made.Face())
            mended.Perform()
            mended.FixOrientation()
            with_holes = mended.Face()
            if area_of(with_holes) < area_of(face):  # else the holes went wrong, and the face stays whole
                face = with_holes
        faces.append((face, len(holes)))
    return faces


def sorted_out(wires: list, near: float) -> tuple[list, list]:
    """Closed lines, and those that stay open."""

    closed, loose = [], []
    for wire in wires:
        first, last = ends(wire)
        (closed if np.linalg.norm(first - last) <= near else loose).append(wire)
    return closed, loose


# SVG


def svg(file: Path) -> tuple[list, list, list[str]]:
    """Filled shapes are faces as they are. Lines without a fill are joined to faces when they close, as in a drawing for a laser."""

    import ocpsvg
    from OCP.TopoDS import TopoDS_Face

    try:
        read = ocpsvg.import_svg_document(str(file), flip_y=True, metadata=ocpsvg.ColorAndLabel.Label_by("id"))
        found = list(read)
        bottom = float(read.viewbox.y) if read.viewbox else 0.0
    except Exception as wrong:
        raise Unreadable(f"no SVG that can be read: {type(wrong).__name__}") from wrong
    if math.isfinite(bottom) and abs(bottom) > 1e-12:  # an SVG counts downwards from the top of its page. Here the bottom of the page is y = 0
        found = [(_lifted(shape, -bottom), about) for shape, about in found]
    if len(found) > MOST_PIECES:
        raise Unreadable("too many shapes")
    faces, wires = [], []
    for shape, about in found:
        label = str(getattr(about, "label", "") or "")[:60]
        if isinstance(shape, TopoDS_Face):
            if area_of(shape) > 1e-9:
                faces.append({"shape": shape, "holes": _holes(shape), "name": label})
        else:
            wires.append((shape, label))
    low, high = _limits([one["shape"] for one in faces] + [wire for wire, _ in wires])
    near = max(float((high - low).max()) * JOIN, 1e-6)
    closed, loose = sorted_out([wire for wire, _ in wires], near)
    names = {id(wire): label for wire, label in wires}
    faces += [{"shape": face, "holes": holes, "name": ""} for face, holes in nested(closed)]
    lines = [{"shape": wire, "name": names.get(id(wire), "")} for wire in loose]
    begins = file.read_bytes()[:20_000].decode("utf-8", "replace")
    tag = re.search(r"<svg\b[^>]*>", begins, re.DOTALL)
    sized = tag and re.search(r"""\b(?:width|height)\s*=\s*["'][^"']*?(mm|cm|in|pt|pc)\s*["']""", tag.group(0))
    says = [] if sized else ["It gives no size in millimetres or inches, so one of its units is taken as one millimetre. Scale it to the size that is meant."]
    return faces, lines, says


def _lifted(shape, by: float):  # noqa: ANN001, ANN202
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf, gp_Vec
    from OCP.TopoDS import TopoDS, TopoDS_Face

    move = gp_Trsf()
    move.SetTranslation(gp_Vec(0, by, 0))
    moved = BRepBuilderAPI_Transform(shape, move, True).Shape()
    return TopoDS.Face_s(moved) if isinstance(shape, TopoDS_Face) else TopoDS.Wire_s(moved)


def _holes(face) -> int:  # noqa: ANN001
    from OCP.TopAbs import TopAbs_WIRE
    from OCP.TopExp import TopExp_Explorer

    count, each = 0, TopExp_Explorer(face, TopAbs_WIRE)
    while each.More():
        count += 1
        each.Next()
    return max(0, count - 1)


# DXF


def dxf(file: Path) -> tuple[list, list, list[str]]:
    """Lines, arcs, circles and polylines exactly, splines and ellipses as the curves that ezdxf makes of them. Blocks are taken apart."""

    import ezdxf
    from ezdxf import path as paths
    from ezdxf import units
    from ezdxf.disassemble import recursive_decompose

    try:
        drawing = ezdxf.readfile(str(file))
    except Exception as wrong:
        raise Unreadable(f"no DXF that can be read: {type(wrong).__name__}") from wrong
    in_mm = units.conversion_factor(drawing.units, units.MM) if drawing.units else 1.0
    says = [] if drawing.units else ["It names no unit. Its numbers are taken as millimetres."]
    if drawing.units and not math.isclose(in_mm, 1.0):
        says.append(f"Its unit is the {UNITS.get(drawing.units, units.decode(drawing.units).lower())}, and this is worked out in millimetres.")
    by_layer: dict[str, list] = {}
    left_out: dict[str, int] = {}
    count, lifted = 0, False

    def add(layer: str, edge) -> None:  # noqa: ANN001
        nonlocal count
        if edge is not None:
            by_layer.setdefault(layer, []).append(edge)
            count += 1
            if count > MOST_PIECES:
                raise Unreadable("too many lines")

    def scaled(some) -> tuple[float, float]:  # noqa: ANN001
        nonlocal lifted
        lifted = lifted or (len(some) > 2 and abs(some[2]) > 1e-9)
        return float(some[0]) * in_mm, float(some[1]) * in_mm

    def upright(entity) -> bool:  # noqa: ANN001
        way = entity.dxf.get("extrusion", (0, 0, 1))
        return abs(way[0]) < 1e-9 and abs(way[1]) < 1e-9 and way[2] > 0

    def take(entity, layer: str) -> None:  # noqa: ANN001
        kind = entity.dxftype()
        if kind == "LINE":
            add(layer, line(scaled(entity.dxf.start), scaled(entity.dxf.end)))
        elif kind == "CIRCLE" and upright(entity):
            add(layer, arc(scaled(entity.dxf.center), entity.dxf.radius * in_mm))
        elif kind == "ARC" and upright(entity):
            add(layer, arc(scaled(entity.dxf.center), entity.dxf.radius * in_mm, entity.dxf.start_angle, entity.dxf.end_angle))
        elif kind in ("LWPOLYLINE", "POLYLINE") and upright(entity) and not (kind == "POLYLINE" and not entity.is_2d_polyline):
            for piece in entity.virtual_entities():
                take(piece, layer)
        else:
            try:
                made = paths.make_path(entity)
            except Exception:  # noqa: BLE001 - writing, dimensions, pictures and whatever else is no line
                left_out[kind] = left_out.get(kind, 0) + 1
                return
            for part in made.sub_paths():
                at = part.start
                for command in part.commands():
                    if command.type == paths.Command.LINE_TO:
                        add(layer, line(scaled(at), scaled(command.end)))
                    elif command.type == paths.Command.CURVE3_TO:
                        add(layer, curve([scaled(at), scaled(command.ctrl), scaled(command.end)]))
                    elif command.type == paths.Command.CURVE4_TO:
                        add(layer, curve([scaled(at), scaled(command.ctrl1), scaled(command.ctrl2), scaled(command.end)]))
                    at = command.end

    for entity in recursive_decompose(drawing.modelspace()):
        take(entity, str(entity.dxf.get("layer", "0"))[:60])
    if not by_layer:
        raise Unreadable("no lines in it")
    low, high = _limits([edge for edges in by_layer.values() for edge in edges])
    near = max(float((high - low).max()) * JOIN, 1e-6)
    faces, lines = [], []
    for layer, edges in by_layer.items():  # what belongs to one outline lies in one layer
        closed, loose = sorted_out(joined(edges, near), near)
        faces += [{"shape": face, "holes": holes, "layer": layer} for face, holes in nested(closed)]
        lines += [{"shape": wire, "layer": layer} for wire in loose]
    if lifted:
        says.append("Some of it lies above or below the ground of the drawing. It was laid flat.")
    if left_out:
        says.append("Left out, because it is no line: " + ", ".join(f"{many} {kind}" for kind, many in sorted(left_out.items())) + ".")
    return faces, lines, says


# What comes out


def _limits(shapes: list) -> tuple[np.ndarray, np.ndarray]:
    if not shapes:
        raise Unreadable("no shapes in it")
    boxes = [box_of(shape) for shape in shapes]
    return np.min([low for low, _ in boxes], axis=0), np.max([high for _, high in boxes], axis=0)


def _triangles(faces: list, lines: list, size: float) -> np.ndarray:
    """For a picture from above: the faces as they are, and each open line as a thin band."""

    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_CompCurve
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.GCPnts import GCPnts_QuasiUniformDeflection
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    found = []
    for one in faces:
        face = TopoDS.Face_s(one["shape"])
        BRepMesh_IncrementalMesh(face, size / 2000, False, 0.3, True)
        where = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, where)
        if mesh is None:
            continue
        move = where.Transformation()
        nodes = np.array([mesh.Node(at).Transformed(move).Coord() for at in range(1, mesh.NbNodes() + 1)])
        around = np.array([mesh.Triangle(at).Get() for at in range(1, mesh.NbTriangles() + 1)], dtype=np.int64) - 1
        corners = nodes[around]
        up = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])[:, 2] < 0
        corners[up] = corners[up][:, ::-1]
        found.append(corners)
    wide = size / 400
    for one in lines:
        along = BRepAdaptor_CompCurve(TopoDS.Wire_s(one["shape"]))
        cut = GCPnts_QuasiUniformDeflection(along, size / 2000)
        if not cut.IsDone() or cut.NbPoints() < 2:
            continue
        spots = np.array([cut.Value(at).Coord() for at in range(1, cut.NbPoints() + 1)])
        for a, b in itertools.pairwise(spots):
            way = b - a
            if not np.linalg.norm(way) > 0:
                continue
            side = np.array([-way[1], way[0], 0.0]) / np.linalg.norm(way) * wide / 2
            found.append(np.array([[a - side, b - side, b + side], [a - side, b + side, a + side]]))
    return np.concatenate(found) if found else np.zeros((0, 3, 3))


def _n(value: float) -> str:
    value = round(float(value), 3)
    return f"{value + 0.0:.4g}" if abs(value) < 1e4 else f"{value:.0f}"


def _told(kind: str, faces: list, lines: list, low: np.ndarray, high: np.ndarray, says: list[str]) -> str:
    wide, tall = high - low
    layers = sorted({one["layer"] for one in [*faces, *lines] if one.get("layer")})
    told = [
        f"A flat drawing ({kind.upper()}), {_n(wide)} × {_n(tall)} mm, from ({_n(low[0])}, {_n(low[1])}) to ({_n(high[0])}, {_n(high[1])}). x goes to the right and y upwards, as on paper.",
        f"{len(faces)} closed shape{'s' if len(faces) != 1 else ''} and {len(lines)} line{'s' if len(lines) != 1 else ''} that {'do' if len(lines) != 1 else 'does'}n't close.",
        *says,
        *([f"Its layers: {', '.join(json.dumps(one, ensure_ascii=False) for one in layers)}."] if layers else []),
        "",
        "THE CLOSED SHAPES, the largest first. A closed line inside another is its hole.",
    ]
    for at, one in enumerate(faces[:MOST_TOLD], 1):
        a, b = one["low"], one["high"]
        more = [f"{one['holes']} hole{'s' if one['holes'] != 1 else ''}" if one["holes"] else "", f"layer {json.dumps(one['layer'], ensure_ascii=False)}" if one.get("layer") else "", f"called {json.dumps(one['name'], ensure_ascii=False)}" if one.get("name") else ""]
        told.append(f"F{at}: {_n(b[0] - a[0])} × {_n(b[1] - a[1])} mm, from ({_n(a[0])}, {_n(a[1])}) to ({_n(b[0])}, {_n(b[1])}), {_n(one['area'])} mm²" + "".join(f", {some}" for some in more if some))
    if len(faces) > MOST_TOLD:
        told.append(f"and {len(faces) - MOST_TOLD} smaller ones.")
    if lines:
        told += ["", "THE LINES THAT DON'T CLOSE, the longest first. Nothing can be made solid from them alone. Something may be swept along one."]
        for at, one in enumerate(lines[:MOST_TOLD], 1):
            a, b = one["low"], one["high"]
            told.append(f"L{at}: {_n(one['long'])} mm long, from ({_n(a[0])}, {_n(a[1])}) to ({_n(b[0])}, {_n(b[1])})" + (f", layer {json.dumps(one['layer'], ensure_ascii=False)}" if one.get("layer") else ""))
        if len(lines) > MOST_TOLD:
            told.append(f"and {len(lines) - MOST_TOLD} shorter ones.")
    return "\n".join(told) + "\n"


def _keep(pack: Path, faces: list, lines: list) -> None:
    from OCP.BinTools import BinTools
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Compound

    all_of_it, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(all_of_it)
    index = []
    for kind, some in (("face", faces), ("line", lines)):
        for one in some:
            BRepTools.Clean_s(one["shape"])
            builder.Add(all_of_it, one["shape"])
            index.append({"kind": kind, **{name: value for name, value in one.items() if name != "shape"}})
    alone = pack.with_name("shapes")
    BinTools.Write_s(all_of_it, str(alone))
    with zipfile.ZipFile(pack, "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("index.json", json.dumps({"format": 1, "shapes": index}, ensure_ascii=False))
        packed.write(alone, "shapes.bin")
    alone.unlink(missing_ok=True)


def read(file: Path, kind: str) -> tuple[list, list, list[str], np.ndarray, np.ndarray]:
    faces, lines, says = {"svg": svg, "dxf": dxf}[kind](file)
    if not faces and not lines:
        raise Unreadable("no shapes in it")
    for one in faces:
        a, b = box_of(one["shape"])
        one.update(low=a.round(5).tolist(), high=b.round(5).tolist(), area=round(area_of(one["shape"]), 4))
    for one in lines:
        a, b = box_of(one["shape"])
        one.update(low=a.round(5).tolist(), high=b.round(5).tolist(), long=round(length_of(one["shape"]), 4))
    faces.sort(key=lambda one: -one["area"])
    lines.sort(key=lambda one: -one["long"])
    if len(faces) + len(lines) > MOST_SHAPES:
        says.append(f"It has {len(faces) + len(lines):,} shapes. Only the {MOST_SHAPES:,} largest are taken.")
        faces = faces[:MOST_SHAPES]
        lines = lines[: MOST_SHAPES - len(faces)]
    low, high = _limits([one["shape"] for one in [*faces, *lines]])
    return faces, lines, says, low, high


def main(file: str, kind: str, corners_file: str, answer_file: str) -> None:
    try:
        faces, lines, says, low, high = read(Path(file), kind)
        size = float((high - low).max())
        if not np.isfinite([low, high]).all() or np.abs([low, high]).max() > 1e6 or not size > 0:
            raise Unreadable("no size")
        Path(file).with_name("report").write_text(_told(kind, faces, lines, low, high, says), encoding="utf-8")
        with io.BytesIO() as written:
            written.write(_triangles(faces, lines, size).astype("<f4").tobytes())
            Path(corners_file).write_bytes(written.getvalue())
        _keep(Path(file).with_name("outline"), faces, lines)
        answer = {"ok": True, "low": low.tolist(), "high": high.tolist(), "faces": len(faces), "lines": len(lines), "says": " ".join(says)}
    except Unreadable as wrong:
        answer = {"ok": False, "why": str(wrong)[:300], "said": True}
    except Exception as wrong:  # noqa: BLE001 - whatever is wrong with it, it can't be read
        answer = {"ok": False, "why": f"{type(wrong).__name__}: {wrong}"[:300]}
    Path(answer_file).write_text(json.dumps(answer), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:5])
