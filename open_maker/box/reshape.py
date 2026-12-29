"""A real part with another shape: wider or closed holes, longer or shorter, a flat side moved, a plate thicker.

A STEP file has no history: nobody can open the sketch of a hole in it. So what a part is made of is found again in its surfaces, and
changed there: a round hole is a full turn of a cylinder with air inside, a plate is thick between its two largest flat sides.
Everything here takes the exact shape of one part as it lies in its file, in its own axes, and gives a new one.

Nothing of it is believed: after each change the shape has to be one valid solid still, or the program is told what went wrong.

In the box, beside ``real.py``, which is the only one that asks.
"""

from __future__ import annotations

import math

import numpy as np

FULL = 0.95  # of a turn: less is a rounded corner or the end of a slot
SAME_MM = 0.02  # two diameters are the same hole size
NEAR_MM = 2.0  # so far from a point that was given something may be, and still be meant


class Round:
    """A full turn of a cylinder: a hole, or a round outside."""

    def __init__(self, hole: bool, d: float, at: np.ndarray, along: np.ndarray, long: float, faces: list) -> None:
        self.hole, self.d, self.at, self.along, self.long, self.faces = hole, d, at, along, long, faces

    def far(self, point: np.ndarray) -> float:
        """From a point to its middle line, between its ends."""

        to = point - self.at
        on = float(np.clip(to @ self.along, -self.long / 2, self.long / 2))
        return float(np.linalg.norm(to - on * self.along))


def faces(shape) -> list:  # noqa: ANN001
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS

    found, each = [], TopExp_Explorer(shape, TopAbs_FACE)
    while each.More():
        found.append(TopoDS.Face_s(each.Current()))
        each.Next()
    return found


def rounds(shape) -> list[Round]:  # noqa: ANN001
    """Its round holes and round outsides. As ``box_reading/exact.py`` finds them when a file is read, and with their surfaces."""

    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder
    from OCP.TopAbs import TopAbs_REVERSED

    lines: dict = {}
    for face in faces(shape):
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        tube = surface.Cylinder()
        along, on = np.array(tube.Axis().Direction().Coord()), np.array(tube.Axis().Location().Coord())
        start = float(on @ along)
        ends = sorted(start + one for one in (surface.FirstVParameter(), surface.LastVParameter()))
        if next((one for one in along if abs(one) > 1e-6), 1.0) < 0:  # the same line whichever way it was drawn
            along, ends = -along, sorted(-one for one in ends)
        foot = on - along * float(on @ along)
        hole = tube.Position().Direct() == (face.Orientation() == TopAbs_REVERSED)
        key = (hole, round(tube.Radius(), 3), *(round(float(one), 4) + 0.0 for one in along), *(round(float(one), 2) + 0.0 for one in foot))
        lines.setdefault(key, []).append((ends[0], ends[1], surface.LastUParameter() - surface.FirstUParameter(), along, foot, tube.Radius(), face))
    found = []
    for (hole, *_), some in lines.items():
        some.sort(key=lambda one: one[0])
        groups = [[some[0]]]
        for one in some[1:]:  # those that touch belong to the same hole
            (groups[-1].append(one) if one[0] <= max(other[1] for other in groups[-1]) + 0.01 else groups.append([one]))
        for group in groups:
            begin, end = group[0][0], max(one[1] for one in group)
            long, (_, _, _, along, foot, radius, _) = end - begin, group[0]
            if long >= 1e-4 and sum((one[1] - one[0]) * one[2] for one in group) >= FULL * long * 2 * math.pi:
                found.append(Round(hole, 2 * radius, foot + along * (begin + end) / 2, along, long, [one[6] for one in group]))
    return found


def weighed(shape) -> tuple[int, float, bool]:  # noqa: ANN001
    """How many solids it is, its volume, and whether its surfaces are sound."""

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


def limits(shape) -> tuple[np.ndarray, np.ndarray]:  # noqa: ANN001
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib

    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    low_x, low_y, low_z, high_x, high_y, high_z = box.Get()
    return np.array([low_x, low_y, low_z]), np.array([high_x, high_y, high_z])


def mesh(shape, deviation: float = 0.05, angle: float = 0.35) -> tuple[np.ndarray, np.ndarray]:  # noqa: ANN001
    """Its triangles: the points, and for each triangle its three. As finely as the best level of a file that is read."""

    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_REVERSED
    from OCP.TopLoc import TopLoc_Location

    BRepTools.Clean_s(shape)
    BRepMesh_IncrementalMesh(shape, deviation, False, angle, True)
    points, corners, count = [], [], 0
    for face in faces(shape):
        where = TopLoc_Location()
        drawn = BRep_Tool.Triangulation_s(face, where)
        if drawn is None:
            continue
        nodes = np.array([drawn.Node(at).Coord() for at in range(1, drawn.NbNodes() + 1)])
        around = np.array([drawn.Triangle(at).Get() for at in range(1, drawn.NbTriangles() + 1)], dtype=np.int64) - 1 + count
        if not where.IsIdentity():
            move = where.Transformation()
            turn = np.array([[move.Value(row, column) for column in range(1, 5)] for row in range(1, 4)])
            nodes = nodes @ turn[:, :3].T + turn[:, 3]
        points.append(nodes)
        corners.append(around[:, ::-1] if face.Orientation() == TopAbs_REVERSED else around)
        count += len(nodes)
    if not corners:
        raise ValueError("it has no surface that could be drawn")
    return np.concatenate(points), np.concatenate(corners)


# The changes. Each takes a shape and gives a new one.


def bored(shape, which: list[Round], to: float):  # noqa: ANN001, ANN201
    """These holes with another diameter. 0 closes them."""

    for one in which:
        if to < one.d - 1e-6:
            shape = _filled(shape, one, mouth(shape, one) if to <= 1e-6 else [])
        if to > 1e-6:
            low, high = (_reach(shape, one, way, to / 2) for way in (-1, 1))
            begin = one.at - one.along * (one.long / 2 + low)
            shape = _cut(shape, _cylinder(begin, one.along, to / 2, one.long + low + high))
    return shape


def stretched(shape, at: np.ndarray, along: np.ndarray, by: float):  # noqa: ANN001, ANN201
    """Cut across at a point, and the side that ``along`` points to moved away by so much, with what lies in the cut drawn on between them. Less than 0 takes a slice out."""

    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec

    if abs(by) < 1e-9:
        return shape
    along = along / np.linalg.norm(along)
    low, high = limits(shape)
    far = 4 * float(np.linalg.norm(high - low)) + 10
    at = (low + high) / 2 - along * float(((low + high) / 2 - at) @ along)  # the same cut, with its middle where the part is
    stays = _common(shape, _block(at, -along, far))
    if by > 0:
        goes = _common(shape, _block(at, along, far))
        if _nothing(stays) or _nothing(goes):
            raise ValueError("the cut doesn't go through it: give a point inside it")
        between = BRepPrimAPI_MakePrism(_common(shape, _sheet(at, along, far)), gp_Vec(*(along * by)))
        return _joined(_joined(stays, between.Shape()), moved(goes, along * by))
    goes = _common(shape, _block(at - along * by, along, far))
    if _nothing(stays) or _nothing(goes):
        raise ValueError("nothing would be left on one side: the slice to take out is longer than what is there, or the point is not inside it")
    return _joined(stays, moved(goes, along * by))


def pushed(shape, at: np.ndarray, by: float):  # noqa: ANN001, ANN201
    """The flat side nearest to a point moved outwards by so much, or inwards if less than 0. What stands on its rim is drawn on straight."""

    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec

    side, away, far = flat_side(shape, at)
    if far > NEAR_MM:
        raise ValueError(f"no flat side is there: the nearest one is {far:.1f} mm away")
    if abs(by) < 1e-9:
        return shape
    more = BRepPrimAPI_MakePrism(side, gp_Vec(*(away * by))).Shape()
    return _joined(shape, more) if by > 0 else _cut(shape, more)


def flat_side(shape, at: np.ndarray) -> tuple:  # noqa: ANN001
    """The flat surface nearest to a point, which way it looks, and how far it is from the point."""

    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_REVERSED

    point, best = BRepBuilderAPI_MakeVertex(gp_Pnt(*(float(one) for one in at))).Vertex(), None
    for face in faces(shape):
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Plane:
            continue
        plane = surface.Plane()
        away = np.array(plane.Axis().Direction().Coord()) * (1 if plane.Position().Direct() else -1) * (-1 if face.Orientation() == TopAbs_REVERSED else 1)
        if abs(float((at - np.array(plane.Location().Coord())) @ away)) > (best[2] if best else math.inf):
            continue  # its plane alone is further than the best so far
        between = BRepExtrema_DistShapeShape(point, face)
        if between.IsDone() and (best is None or between.Value() < best[2]):
            best = (face, away, between.Value())
    if best is None:
        raise ValueError("it has no flat side")
    return best


def plate(shape) -> tuple[np.ndarray, float, float]:  # noqa: ANN001
    """Across which way it is a plate, and from where to where: the way in which most of its flat surface looks, and its two outermost flat sides there."""

    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.GProp import GProp_GProps

    ways: list = []
    for face in faces(shape):
        surface = BRepAdaptor_Surface(face, True)
        if surface.GetType() != GeomAbs_Plane:
            continue
        way = np.array(surface.Plane().Axis().Direction().Coord())
        way = -way if next((one for one in way if abs(one) > 1e-6), 1.0) < 0 else way
        much = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, much)
        height = float(np.array(surface.Plane().Location().Coord()) @ way)
        for known in ways:
            if abs(float(known[0] @ way)) > 1 - 1e-6:
                known[1] += much.Mass()
                known[2].append((height, much.Mass()))
                break
        else:
            ways.append([way, much.Mass(), [(height, much.Mass())]])
    if not ways:
        raise ValueError("it has no flat side, so it is no plate")
    way, _, sides = max(ways, key=lambda one: one[1])
    largest = max(area for _, area in sides)
    real = [height for height, area in sides if area > 0.02 * largest]  # a chamfer's edge or a tiny step is no side of the plate
    low, high = min(real), max(real)
    if high - low < 1e-6:
        raise ValueError("its flat sides all lie in one plane, so it is no plate")
    return way, low, high


# With the kernel


def mouth(shape, one: Round) -> list:  # noqa: ANN001
    """What belongs to a hole besides its round wall: a countersink, and a wider step with its floor. They go when the hole is closed."""

    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane
    from OCP.TopAbs import TopAbs_REVERSED

    def on_the_line(axis) -> bool:  # noqa: ANN001
        way, on = np.array(axis.Direction().Coord()), np.array(axis.Location().Coord())
        to = on - one.at
        return abs(float(way @ one.along)) > 1 - 1e-6 and float(np.linalg.norm(to - one.along * float(to @ one.along))) < 1e-3

    ends = [-one.long / 2, one.long / 2]
    found, left = [], []
    for face in faces(shape):
        surface = BRepAdaptor_Surface(face, True)
        kind = surface.GetType()
        if kind == GeomAbs_Cone and on_the_line(surface.Cone().Axis()):
            what = "cone"
        elif kind == GeomAbs_Cylinder and on_the_line(surface.Cylinder().Axis()) and surface.Cylinder().Radius() > one.d / 2 + 1e-6 and surface.Cylinder().Position().Direct() == (face.Orientation() == TopAbs_REVERSED):
            what = "step"
        elif kind == GeomAbs_Plane and abs(float(np.array(surface.Plane().Axis().Direction().Coord()) @ one.along)) > 1 - 1e-6:
            what = "floor"
        else:
            continue
        low, high = limits(face)
        along = (np.array([[x, y, z] for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]) - one.at) @ one.along
        left.append((float(along.min()), float(along.max()), what, face))
    grew = True
    while grew:  # from the hole outwards: what begins where the last one ended
        grew = False
        for some in list(left):
            begin, end, what, face = some
            if what == "floor":
                continue
            at = ends[1] if abs(begin - ends[1]) < 1e-3 else ends[0] if abs(end - ends[0]) < 1e-3 else None
            floors = [other for other in left if other[2] == "floor" and at is not None and abs(other[0] - at) < 1e-3 and abs(other[1] - at) < 1e-3]
            if at is None or (what == "step" and not floors):  # a wider hole on the same line without a floor between is another hole
                continue
            for taken in (some, *(floors if what == "step" else ())):
                found.append(taken[3])
                left.remove(taken)
            ends = [min(ends[0], begin), max(ends[1], end)]
            grew = True
            break
    return found


def _filled(shape, one: Round, more: list | None = None):  # noqa: ANN001, ANN202
    """Without this hole. The kernel takes the surfaces away and closes what is left; where it can't, the hole is filled with a plug.

    ``more``: its countersink or step, to go as well. If the kernel can't close that, only the round wall goes.
    """

    from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
    from OCP.TopTools import TopTools_ListOfShape

    before = weighed(shape)[1]
    least = 0.5 * math.pi * (one.d / 2) ** 2 * one.long
    for some in ([*one.faces, *more], one.faces) if more else (one.faces,):
        try:
            gone, away = BRepAlgoAPI_Defeaturing(), TopTools_ListOfShape()
            gone.SetShape(shape)
            for face in some:
                away.Append(face)
            gone.AddFacesToRemove(away)
            gone.Build()
            if gone.IsDone() and not gone.Shape().IsNull():
                solids, volume, valid = weighed(gone.Shape())
                if solids != 1 or not valid or not before < volume < before + (40 if len(some) > len(one.faces) else 4) * least + 1e-6:
                    continue
                if _is_shut(gone.Shape(), one):
                    return gone.Shape()
                # The kernel may close a countersink by drawing the hole on through it. Then the hole is plain, and goes next.
                plain = [other for other in rounds(gone.Shape()) if other.hole and abs(other.d - one.d) < 1e-3 and other.far(one.at) < 1e-3] if len(some) > len(one.faces) else []
                if plain:
                    return _filled(gone.Shape(), plain[0])
        except Exception:  # noqa: BLE001, S110 - the CAD kernel has many, and the plug is as good
            pass
    return _joined(shape, _cylinder(one.at - one.along * one.long / 2, one.along, one.d / 2, one.long))


def _is_shut(shape, one: Round) -> bool:  # noqa: ANN001
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    looks = BRepClass3d_SolidClassifier(shape)
    looks.Perform(gp_Pnt(*(float(value) for value in one.at)), 1e-7)
    return looks.State() == TopAbs_IN


def _reach(shape, one: Round, way: int, radius: float) -> float:  # noqa: ANN001
    """How far beyond this end of the hole the new one has to go: nothing where the old one is shut, and otherwise until it is out in the air, through a countersink or a step that is narrower than it."""

    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN

    looks = BRepClass3d_SolidClassifier(shape)

    def inside(point: np.ndarray) -> bool:
        looks.Perform(gp_Pnt(*(float(value) for value in point)), 1e-7)
        return looks.State() == TopAbs_IN

    end = one.at + way * one.along * one.long / 2
    if radius >= one.d / 2 and any(inside(end + way * one.along * beyond) for beyond in (0.02, 0.33 * one.d)):
        return 0.0  # shut: the tip of a drill reaches a little further than the round wall, and stays as it is
    across = np.cross(one.along, [1.0, 0, 0] if abs(one.along[0]) < 0.9 else [0, 1.0, 0])
    across /= np.linalg.norm(across)
    other = np.cross(one.along, across)
    around = [across * math.cos(turn) + other * math.sin(turn) for turn in np.linspace(0, 2 * math.pi, 8, endpoint=False)]
    most = max(1.0, 2 * radius, one.d)
    steps = np.linspace(most / 40, most, 40)
    still: list[bool] = []
    for beyond in steps:
        here = end + way * one.along * beyond
        if any(inside(here + out * one.d / 2 * 0.97) for out in around):
            break  # material inside the old wall: a floor, or a narrower hole goes on from here. That stays as it is
        still.append(any(inside(here + out * radius * 0.999) for out in around))
    if not any(still) or len(still) == len(steps) and all(still):
        return 0.01  # air at once, or material all the way: then something else begins there, which stays
    last = max(at for at, there in enumerate(still) if there)
    return float(steps[min(last + 1, len(still) - 1)]) + 0.01  # to the first step that is all air, so that no rim is left standing


def _cylinder(begin: np.ndarray, along: np.ndarray, radius: float, long: float):  # noqa: ANN001, ANN202
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(*(float(one) for one in begin)), gp_Dir(*(float(one) for one in along))), radius, long).Shape()


def _sheet(at: np.ndarray, along: np.ndarray, far: float):  # noqa: ANN001, ANN202
    """A flat surface through a point, across a direction, larger than the part."""

    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.gp import gp_Dir, gp_Pln, gp_Pnt

    return BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(*(float(one) for one in at)), gp_Dir(*(float(one) for one in along))), -far, far, -far, far).Face()


def _block(at: np.ndarray, along: np.ndarray, far: float):  # noqa: ANN001, ANN202
    """All the room on one side of that surface."""

    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec

    return BRepPrimAPI_MakePrism(_sheet(at, along, far), gp_Vec(*(float(one) for one in along * far))).Shape()


def moved(shape, by: np.ndarray):  # noqa: ANN001, ANN202
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.gp import gp_Trsf, gp_Vec

    go = gp_Trsf()
    go.SetTranslation(gp_Vec(*(float(one) for one in by)))
    return BRepBuilderAPI_Transform(shape, go, True).Shape()


def _nothing(shape) -> bool:  # noqa: ANN001
    return shape.IsNull() or weighed(shape)[1] < 1e-9


def _done(work, what: str):  # noqa: ANN001, ANN202
    work.SetFuzzyValue(1e-5)
    work.Build()
    if not work.IsDone() or work.Shape().IsNull():
        raise ValueError(f"the CAD kernel could not {what}")
    return work.Shape()


def _two(work, one, other, what: str):  # noqa: ANN001, ANN202
    from OCP.TopTools import TopTools_ListOfShape

    first, second = TopTools_ListOfShape(), TopTools_ListOfShape()
    first.Append(one)
    second.Append(other)
    work.SetArguments(first)
    work.SetTools(second)
    return _done(work, what)


def _common(one, other):  # noqa: ANN001, ANN202
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common

    return _two(BRepAlgoAPI_Common(), one, other, "cut it across")


def _cut(one, other):  # noqa: ANN001, ANN202
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut

    return _plain(_two(BRepAlgoAPI_Cut(), one, other, "take that away"))


def _joined(one, other):  # noqa: ANN001, ANN202
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse

    return _plain(_two(BRepAlgoAPI_Fuse(), one, other, "join that on"))


def _plain(shape):  # noqa: ANN001, ANN202
    """Surfaces that go on in each other are one again, as they were before the cut."""

    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain

    try:
        tidy = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
        tidy.Build()
        return shape if tidy.Shape().IsNull() else tidy.Shape()
    except Exception:  # noqa: BLE001 - it is as right without
        return shape


def sound(shape, before, what: str):  # noqa: ANN001, ANN201
    """What a change made, if it is one valid solid still. ``before``: what it was, as ``weighed`` says it."""

    from OCP.ShapeFix import ShapeFix_Shape

    solids, volume, valid = weighed(shape)
    if not valid and solids:
        mend = ShapeFix_Shape(shape)
        mend.Perform()
        if weighed(mend.Shape())[2]:
            shape = mend.Shape()
            solids, volume, valid = weighed(shape)
    if solids != before[0] or volume <= 1e-9:
        raise ValueError(f"{what} would leave {solids} solid pieces where there {'was one' if before[0] == 1 else f'were {before[0]}'}")
    if not valid and before[2]:
        raise ValueError(f"{what} gave faulty surfaces: the CAD kernel could not do it on this shape")
    return shape
