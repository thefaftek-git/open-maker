"""Files for cutting, against shapes whose numbers are known: the written DXF files are read back and measured."""

from __future__ import annotations

import csv
import io
import json
import math
import sys
import types
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from open_maker.engine import box, cutting, reading
from open_maker.parts import cutting as lists
from open_maker.parts import drawing
from open_maker.parts.cutting import Piece

scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

pytestmark = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")
CLOSE = 0.01
ALUMINUM = "6061-T6 aluminum"
FORMULA = '=HYPERLINK("http://x")'


def make() -> tuple[dict[str, Any], float]:
    """The parts by their names, and the area of the one with a free curve around it, as the drawing library knows it."""

    from build123d import (
        Align,
        Axis,
        Box,
        Circle,
        Cone,
        Cylinder,
        Edge,
        Face,
        Plane,
        Polygon,
        Pos,
        RectangleRounded,
        Rot,
        Wire,
        chamfer,
        extrude,
        mirror,
    )

    low, base = (Align.MIN, Align.MIN, Align.MIN), (Align.CENTER, Align.CENTER, Align.MIN)

    def drill(d: float, x: float, y: float, z: float = -1, long: float = 100) -> Any:
        return Pos(x, y, z) * Cylinder(d / 2, long, align=base)

    def cone(below: float, above: float, x: float, y: float, z: float, long: float) -> Any:
        return Pos(x, y, z) * Cone(below / 2, above / 2, long, align=base)

    def shape(*corners: tuple[float, float]) -> Any:
        return Polygon(*corners, align=None)

    slab = Box(120, 80, 6, align=low)
    slot = Pos(60, 20, -1) * Box(20, 6, 20, align=base) + drill(6, 50, 20) + drill(6, 70, 20)
    tilted = Plane((5, 6, 7), x_dir=(2, 1, 0), z_dir=(1, -2, 3))
    curve = Edge.make_spline([(0, 0), (30, 12), (60, -5), (90, 20), (70, 60), (20, 50)])
    wavy = Face(Wire([curve, Edge.make_line(curve @ 1, curve @ 0)]))

    def hook() -> Any:
        return extrude(shape((0, 0), (80, 0), (80, 20), (25, 20), (10, 60), (0, 60)), 5) - drill(6, 70, 10) - cone(6, 10, 70, 10, 3, 2) - drill(4, 8, 45)

    bent = Box(40, 70, 2, align=low) + Pos(43, 0, 5) * Box(2, 70, 30, align=low) + Pos(40, 0, 5) * Rot(-90, 0, 0) * extrude(shape((0, 0), (5, 0), (5, 5), (0, 5)) & (Circle(5) - Circle(3)), 70)
    parts = {
        "Plate": slab - drill(8.2, 10, 10) - drill(8.2, 110, 10) - drill(5, 30, 60) - slot,
        "Tilted plate": extrude(tilted * (shape((0, 0), (90, 0), (90, 30), (40, 50), (0, 50)) - Pos(70, 15) * Circle(6)), 4),
        "Countersunk": slab - drill(5.1, 20, 20) - drill(5.1, 100, 20) - cone(5.1, 8.2, 20, 20, 4.45, 1.55) - cone(5.1, 8.2, 100, 20, 4.45, 1.55),
        "Two sides": slab - drill(4, 30, 30) - cone(4, 8, 30, 30, 4, 2) - cone(9, 3, 90, 40, 0, 3) - cone(3, 9, 90, 40, 3, 3),
        "Counterbored": slab - drill(5.5, 60, 40) - drill(10, 60, 40, 2),
        "Pocketed": slab - Pos(20, 20, 4) * Box(40, 30, 5, align=low) - drill(6, 90, 40, 2.5) - Pos(-1, 70, 3) * Rot(0, 90, 0) * Cylinder(1.5, 31, align=base),
        "Stepped": slab - Pos(100, -1, 2) * Box(30, 90, 10, align=low),
        "Skin left": slab - drill(6, 60, 40, 0.4),
        "Chamfered": chamfer(Box(60, 40, 5, align=low).edges().group_by(Axis.Z)[-1], 1),
        "Slanted hole": slab - Pos(60, 40, 3) * Rot(0, 30, 0) * Cylinder(4, 60),
        "Wavy": extrude(wavy, 3) - drill(6, 50, 30),
        "Hook left": hook(),
        "Hook right": mirror(hook(), Plane.YZ),
        "Hook again": Rot(0, 0, 37) * hook(),
        "Round tube": Cylinder(10, 200, align=base) - Cylinder(8, 200, align=base) - Pos(0, 0, 30) * Rot(0, 90, 0) * Cylinder(2.5, 50) - Pos(0, 0, 170) * Rot(0, 90, 0) * Cylinder(2.5, 50, align=base),
        "Square tube": extrude(RectangleRounded(25.4, 25.4, 3) - RectangleRounded(22.2, 22.2, 1.4), 300) - Pos(0, 0, 50) * Rot(90, 0, 0) * Cylinder(3, 50),
        "Flat bar": Box(200, 15, 5, align=low) - drill(5, 20, 7.5) - drill(5, 180, 7.5),
        "Mitred bar": Cylinder(6, 120, align=base) - Pos(0, 0, 100) * Rot(0, 45, 0) * Box(60, 60, 30, align=base),
        "Angle": Box(50, 50, 80, align=low) - Pos(5, 5, -1) * Box(50, 50, 100, align=low),
        "Short angle": Box(50, 50, 30, align=low) - Pos(5, 5, -1) * Box(50, 50, 100, align=low),
        "Block": Box(40, 30, 20, align=low),
        "Open box": Box(60, 40, 30, align=low) - Pos(2, 2, 2) * Box(56, 36, 30, align=low),
        "Wedge": extrude(shape((0, 0), (60, 0), (60, 15)), 60),
        "Bent sheet": bent,
        FORMULA: Box(33, 44, 2, align=low),
    }  # fmt: skip
    for name, part in parts.items():
        part.label = name
    return parts, wavy.area - math.pi * 9


class Rig:
    def __init__(self, folder: Path) -> None:
        from build123d import Compound, Pos, export_step

        parts, self.wavy = make()
        step, self.real = folder / "rig.step", folder / ".real"
        together = []
        for at, part in enumerate(parts.values()):
            moved = Pos(0, 0, 0) * part
            moved.label = part.label
            together.append(moved.moved(Pos(300 * at, 0, 0)))
            together[-1].label = part.label
        export_step(Compound(label="Rig", children=together), str(step))
        reading.model(step, "step", self.real)
        with zipfile.ZipFile(self.real) as inside:
            about = json.loads(inside.read("index.json"))["parts"]
        self.numbers = {part["name"]: part["part"] for part in about}
        self.mm3 = {part["name"]: part["mm3"] for part in about}
        self.shapes = lists.shapes_of({"rig": self.real}, [("rig", number) for number in self.numbers.values()])

    def shape(self, name: str) -> cutting.Shape:
        return self.shapes["rig", self.numbers[name]]

    def piece(self, name: str, how: str = "", copies: int = 1, material: str = ALUMINUM, group: str = "") -> Piece:
        return Piece("rig", self.numbers[name], name, group, copies, material, how)

    def rows(self, *pieces: Piece) -> list[dict[str, Any]]:
        return lists.cut_list(pieces, self.shapes)

    def drawn(self, name: str) -> Drawn:
        row = self.rows(self.piece(name, "sheet"))[0]
        with zipfile.ZipFile(io.BytesIO(lists.packed([self.piece(name, "sheet")], self.shapes, "x"))) as inside:
            return Drawn(inside.read(row["file"]))


@pytest.fixture(scope="module")
def rig(tmp_path_factory: pytest.TempPathFactory) -> Rig:
    return Rig(tmp_path_factory.mktemp("rig"))


class Drawn:
    """A DXF as another program reads it."""

    def __init__(self, content: bytes) -> None:
        import ezdxf

        doc = ezdxf.read(io.StringIO(content.decode("utf-8")))
        self.said = tuple(doc.header["$EXTMAX"])[:2]
        assert doc.header["$INSUNITS"] == 4 and not doc.audit().has_errors
        self.kinds = {layer: [one.dxftype() for one in doc.modelspace().query(f'*[layer=="{layer}"]')] for layer in ("CUT", "OTHER")}
        self.circles = {layer: sorted((round(one.dxf.center.x, 4), round(one.dxf.center.y, 4), round(2 * one.dxf.radius, 4)) for one in doc.modelspace().query(f'CIRCLE[layer=="{layer}"]')) for layer in ("CUT", "OTHER")}
        left = [self._points(one) for one in doc.modelspace().query('*[layer=="CUT"]')]
        self.loops = []
        while left:
            loop = left.pop(0)
            while math.dist(loop[0], loop[-1]) > 1e-3:
                at, back = next((at, back) for at, one in enumerate(left) for back in (False, True) if math.dist(loop[-1], one[-1 if back else 0]) < 1e-3)
                one = left.pop(at)
                loop = np.concatenate([loop, one[::-1] if back else one])
            self.loops.append(loop)
        self.loops.sort(key=lambda one: -self._area(one))
        self.area = self._area(self.loops[0]) - sum(map(self._area, self.loops[1:]))
        self.low, self.size = self.loops[0].min(axis=0), np.ptp(self.loops[0], axis=0)

    @staticmethod
    def _points(one: Any) -> np.ndarray:
        if one.dxftype() == "LINE":
            return np.array([one.dxf.start, one.dxf.end])[:, :2]
        if one.dxftype() == "LWPOLYLINE":
            points = np.array(one.get_points("xy"))
            return np.concatenate([points, points[:1]]) if one.closed else points
        begin, end = (one.dxf.start_angle, one.dxf.end_angle) if one.dxftype() == "ARC" else (0, 360)
        at = np.radians(np.linspace(begin, begin + ((end - begin) % 360 or 360), 2001))
        return np.array(one.dxf.center)[:2] + one.dxf.radius * np.c_[np.cos(at), np.sin(at)]

    @staticmethod
    def _area(loop: np.ndarray) -> float:
        x, y = loop.T
        return abs(float(x @ np.roll(y, -1) - y @ np.roll(x, -1))) / 2


def holes(*wanted: tuple[float, float, float]) -> Any:
    return pytest.approx(np.array(sorted(wanted)), abs=CLOSE)


def test_a_plate_with_holes_and_a_slot(rig: Rig) -> None:
    drawn, plate = rig.drawn("Plate"), rig.shape("Plate").flat
    assert plate and plate.thick == pytest.approx(6) and not plate.work and not plate.other
    assert drawn.low == pytest.approx([0, 0], abs=1e-6) and drawn.size == pytest.approx([120, 80], abs=CLOSE) and drawn.said == pytest.approx((120, 80), abs=CLOSE)
    assert drawn.area == pytest.approx(9600 - 2 * math.pi * 4.1**2 - math.pi * 2.5**2 - 120 - math.pi * 9, abs=CLOSE)
    assert drawn.area * 6 == pytest.approx(rig.mm3["Plate"], rel=1e-5)
    circles = np.array(drawn.circles["CUT"])
    assert sorted(circles[:, 2]) == pytest.approx([5, 8.2, 8.2])
    # seen from one of its two sides, so it may be the other way up
    assert any(circles == holes(*some) for some in ([(10, 10, 8.2), (110, 10, 8.2), (30, 60, 5)], [(10, 70, 8.2), (110, 70, 8.2), (30, 20, 5)]))
    assert sorted(drawn.kinds["CUT"]) == ["ARC"] * 2 + ["CIRCLE"] * 3 + ["LINE"] * 6 and not drawn.kinds["OTHER"]


def test_a_plate_that_lies_askew(rig: Rig) -> None:
    drawn = rig.drawn("Tilted plate")
    assert drawn.size == pytest.approx([90, 50], abs=CLOSE) and drawn.low == pytest.approx([0, 0], abs=1e-6)
    assert drawn.area == pytest.approx(4500 - 50 * 20 / 2 - math.pi * 36, abs=CLOSE)
    ((x, y, d),) = drawn.circles["CUT"]
    assert d == pytest.approx(12) and (min(x, 90 - x), min(y, 50 - y)) == pytest.approx((20, 15), abs=CLOSE)


def test_countersinks_are_cut_at_their_narrow_end(rig: Rig) -> None:
    drawn, plate = rig.drawn("Countersunk"), rig.shape("Countersunk").flat
    assert plate and [one.what for one in plate.work] == ["countersink"] * 2 and {one.side for one in plate.work} == {"A"}
    assert np.array(drawn.circles["CUT"])[:, 2] == pytest.approx([5.1, 5.1], abs=CLOSE) and np.array(drawn.circles["OTHER"])[:, 2] == pytest.approx([8.2, 8.2], abs=CLOSE)
    assert np.array(drawn.circles["CUT"])[:, :2] == pytest.approx(np.array(drawn.circles["OTHER"])[:, :2], abs=CLOSE)
    assert drawn.area == pytest.approx(9600 - 2 * math.pi * 2.55**2, abs=CLOSE) and drawn.kinds["OTHER"] == ["CIRCLE"] * 2
    assert rig.rows(rig.piece("Countersunk"))[0]["work"][0].startswith("2 countersinks, 8.2 to 5.1 mm, 1.55 mm deep, 90°, from the A side")


def test_a_hole_that_is_narrowest_in_the_middle(rig: Rig) -> None:
    drawn, plate = rig.drawn("Two sides"), rig.shape("Two sides").flat
    assert plate and sorted(d for *_, d in drawn.circles["CUT"]) == pytest.approx([3, 4], abs=CLOSE)
    assert sorted((one.what, one.side) for one in plate.work) == [("countersink", "A"), ("countersink", "A"), ("countersink", "B")]
    assert plate.gone == pytest.approx(sum(math.pi * h / 3 * (a * a + a * b + b * b) - math.pi * b * b * h for a, b, h in ((4, 2, 2), (4.5, 1.5, 3), (4.5, 1.5, 3))), rel=1e-3)


def test_what_is_left_to_do_is_never_lost(rig: Rig) -> None:
    bored = rig.shape("Counterbored").flat
    assert bored and [(one.what, one.d, one.to, one.deep) for one in bored.work] == [("counterbore", pytest.approx(10), pytest.approx(5.5), pytest.approx(4))]
    assert [d for *_, d in rig.drawn("Counterbored").circles["OTHER"]] == pytest.approx([10])
    pocketed, drawn = rig.shape("Pocketed").flat, rig.drawn("Pocketed")
    assert pocketed and drawn.kinds["CUT"] == ["LINE"] * 4 and drawn.area == pytest.approx(9600, abs=CLOSE)
    work = {one.what: one for one in pocketed.work}
    assert set(work) == {"pocket", "blind", "across"} and len(pocketed.work) == 3
    assert work["pocket"].size == pytest.approx((40, 30), abs=CLOSE) and work["pocket"].deep == pytest.approx(2)
    assert (work["blind"].d, work["blind"].deep) == pytest.approx((6, 3.5)) and (work["across"].d, work["across"].long, work["across"].through) == (pytest.approx(3), pytest.approx(30), False)
    assert pocketed.gone == pytest.approx(2400 + math.pi * 9 * 3.5 + math.pi * 2.25 * 30, rel=1e-3)
    stepped = rig.shape("Stepped").flat
    assert stepped and [(one.what, one.deep) for one in stepped.work] == [("step", pytest.approx(4))] and rig.drawn("Stepped").area == pytest.approx(9600, abs=CLOSE)
    chamfered = rig.shape("Chamfered").flat
    assert chamfered and [one.what for one in chamfered.work] == ["chamfer"] and rig.drawn("Chamfered").size == pytest.approx([60, 40], abs=CLOSE)
    assert (chamfered.work[0].deep, chamfered.work[0].to) == pytest.approx((1, 1), abs=1e-3)


def test_a_hole_with_a_thin_skin_left_is_not_cut_through(rig: Rig) -> None:
    plate = rig.shape("Skin left").flat
    assert plate and len(plate.cut) == 1 and [(one.what, one.deep) for one in plate.work] == [("blind", pytest.approx(5.6))]


def test_a_slanted_hole_is_cut_only_where_it_is_open_straight_through(rig: Rig) -> None:
    plate = rig.shape("Slanted hole").flat
    assert plate and [(one.what, round(one.slant)) for one in plate.work] == [("across", 60)]
    a, b, apart = 4 / math.cos(math.pi / 6), 4.0, 6 * math.tan(math.pi / 6) / 2  # two ellipses, moved against each other
    lens = 2 * a * b * (math.acos(apart / a) - apart / a * math.sqrt(1 - (apart / a) ** 2))
    assert rig.drawn("Slanted hole").area == pytest.approx(9600 - lens, abs=0.1)


def test_a_free_curve_becomes_a_fine_polyline(rig: Rig) -> None:
    drawn = rig.drawn("Wavy")
    assert "LWPOLYLINE" in drawn.kinds["CUT"] and drawn.area == pytest.approx(rig.wavy, abs=CLOSE * drawing.length_of(rig.shape("Wavy").flat.cut[0]) / 2)  # type: ignore[union-attr]
    from build123d import Edge, Vertex

    curve = Edge.make_spline([(0, 0), (30, 12), (60, -5), (90, 20), (70, 60), (20, 50)])
    at = np.array([[*(curve @ (one / 400))][:2] for one in range(401)])
    assert Vertex
    region = drawing.Region(rig.shape("Wavy").flat.cut)  # type: ignore[union-attr]
    (hole,) = [piece for loop in region.loops for piece in loop if piece[0] == "c"]
    ends = [np.array(drawing.ends_of(piece)) for piece in region.loops[0] if piece[0] == "l"]
    assert len(ends) == 1
    best = np.inf
    for a, b in (ends[0], ends[0][::-1]):  # laid on the drawing by the straight side and the hole
        for flip in (1.0, -1.0):
            way, its = (b - a) / math.dist(a, b), (at[0] - at[-1]) / math.dist(at[0], at[-1])
            turn = np.c_[way, flip * np.array([-way[1], way[0]])] @ np.c_[its, [-its[1], its[0]]].T
            by = a - turn @ at[-1]
            if math.dist(turn @ (50, 30) + by, hole[1:3]) < CLOSE:
                best = min(best, float(region.off(at @ turn.T + by).max()))
    assert best < CLOSE


def test_a_mirror_image_is_the_same_file_turned_over(rig: Rig) -> None:
    rows = rig.rows(rig.piece("Hook left", copies=2, group="Left arm"), rig.piece("Hook right", group="Right arm"), rig.piece("Hook again", copies=3))
    assert len(rows) == 1 and rows[0]["count"] == 6 and rows[0]["file"] == "5mm 6061 - Hook left - x6.dxf"
    assert [(one["name"], one["count"], one["turned_over"]) for one in rows[0]["pieces"]] == [("Hook left", 2, 0), ("Hook right", 1, 1), ("Hook again", 3, 0)]
    assert "1 of these is the mirror image (Hook right)" in rows[0]["note"] and "turn it over" in rows[0]["note"] and "Left arm, Right arm" in rows[0]["group"]
    apart = rig.rows(rig.piece("Hook left"), rig.piece("Hook right", material="Steel"))
    assert len(apart) == 2 and {row["material"] for row in apart} == {ALUMINUM, "Steel"}


def test_tubes(rig: Rig) -> None:
    round_one = rig.shape("Round tube").long
    assert round_one and round_one.form == "round" and (round_one.across[0], round_one.wall, round_one.long) == pytest.approx((20, 2, 200), abs=1e-3)
    assert sorted((one.what, one.walls, round((one.low + one.high) / 2, 2)) for one in round_one.work) in ([("across", 1, 170), ("across", 2, 30)], [("across", 1, 30), ("across", 2, 170)])
    square = rig.shape("Square tube").long
    assert square and square.form == "rectangular" and (*square.across, square.wall, square.corner, square.long) == pytest.approx((25.4, 25.4, 1.6, 3, 300), abs=1e-3)
    rows = rig.rows(rig.piece("Square tube", copies=2), rig.piece("Round tube"))
    assert [row["kind"] for row in rows] == ["tube", "tube"] and rows[0]["length_mm"] in (200, 300)
    row = next(row for row in rows if row["length_mm"] == 300)
    assert row["section"] == "25.4 × 25.4 with a wall of 1.6, 22.2 × 22.2 inside, corners R3 mm" and row["total_mm"] == 600 and row["inch"] == "1 × 1 × 1/16 wall in"
    assert row["work"][0].startswith("1 hole, ⌀6 mm through both walls") and not rig.shape("Square tube").flat


def test_bars(rig: Rig) -> None:
    flat, mitred, angle = rig.rows(rig.piece("Flat bar"))[0], rig.shape("Mitred bar").long, rig.rows(rig.piece("Angle"))[0]
    assert flat["kind"] == "bar" and flat["section"] == "15 × 5 mm" and flat["length_mm"] == 200 and "2 holes, ⌀5 mm right through, 20 / 180 mm" in flat["work"][0]
    assert rig.rows(rig.piece("Flat bar", "sheet"))[0]["kind"] == "sheet"
    assert mitred and [(one.what, round(one.angle)) for one in mitred.work] == [("mitre", 45)] and mitred.long == pytest.approx(106)
    assert (angle["kind"], angle["section"], angle["length_mm"]) == ("bar", "angle, 50 × 50 × 5 mm", 80)


@pytest.mark.parametrize("name", ["Angle", "Short angle", "Open box", "Wedge", "Bent sheet", "Round tube", "Square tube", "Mitred bar"])
def test_no_plate(rig: Rig, name: str) -> None:
    assert (rig.shape(name).flat is None or name == "Short angle") and all(row["kind"] != "sheet" for how in ("", "sheet") for row in rig.rows(rig.piece(name, how)))


def test_what_is_not_cut_says_why(rig: Rig) -> None:
    said = {name: rig.rows(rig.piece(name))[0] for name in ("Block", "Open box", "Wedge", "Bent sheet")}
    assert {row["kind"] for row in said.values()} == {"left"}, {name: (row["kind"], row.get("section")) for name, row in said.items()}
    assert "bent or curved sheet, about 2 mm thick" in said["Bent sheet"]["note"] and "neither thin" in said["Block"]["note"]
    for how in ("bought", "printed"):
        assert rig.rows(rig.piece("Plate", how))[0]["kind"] == {"bought": "bought", "printed": "left"}[how]


def test_the_zip(rig: Rig) -> None:
    pieces = [rig.piece("Plate", copies=2, material=""), rig.piece(FORMULA, "sheet"), rig.piece("Round tube"), rig.piece("Block"), rig.piece("Wedge", "bought", 4), rig.piece("Hook left"), rig.piece("Hook right")]
    pieces[-3] = pieces[-3]._replace(name="+1;=2\n@x")
    with zipfile.ZipFile(io.BytesIO(lists.packed(pieces, rig.shapes, "=My\nrobot"))) as inside:
        names = inside.namelist()
        assert set(names) == {"6mm - Plate - x2.dxf", "2mm 6061 - HYPERLINK( http x ) - x1.dxf", "5mm 6061 - Hook left - x2.dxf", "cut list.csv", "read me.txt"}
        content, read_me = inside.read("cut list.csv"), inside.read("read me.txt").decode()
    assert content.startswith(b"\xef\xbb\xbf") and b"\r\n" in content
    table = list(csv.reader(io.StringIO(content.decode("utf-8-sig"))))
    assert len(table) == 7 and all(len(row) == len(table[0]) for row in table)
    cells = [cell for row in table for cell in row]
    assert not any(cell[:1] in "=+-@\t\r" for cell in cells if cell) and "'+1,=2 @x" in cells and f"'{FORMULA}" in cells
    assert not any(cell.strip()[:1] in "=+-@" for line in content.decode("utf-8-sig").splitlines() for cell in line.split(";")[1:])
    for word in ("millimetres", "kerf", "Block", "Mirror".upper(), "turn over"):
        assert word in read_me
    assert "\n=" not in read_me


def test_usual_inches() -> None:
    assert [lists._inch(mm) for mm in (3.175, 3.18, 6.35, 12.7, 1.6, 3.0, 2.0, 8.0, 10.0, 31.75, 19.0)] == ["1/8 in", "1/8 in", "1/4 in", "1/2 in", "1/16 in", "", "", "", "", "1 1/4 in", ""]


def test_names_lead_nowhere() -> None:
    rows = [{"thickness_mm": 3.0, "material": material, "name": name, "count": 1} for material, name in (("", "../../etc/passwd"), ("", "..\\..\\etc\\passwd"), ("CON", "a/b:c*?\0"), ("", "\u202egnp.exe"), ("", "x" * 500), ("", ""), ("", ""))]
    lists._name_files(rows)
    files = [row["file"] for row in rows]
    assert len({file.casefold() for file in files}) == len(files) and all(len(file) < 110 and not set(file) & set('/\\:*?"<>|\0\u202e') and file.startswith("3mm") for file in files)


def test_the_box_is_not_believed(rig: Rig) -> None:
    """What comes back was worked out where a stranger's file could have had a say."""

    square = [["l", 0, 0, 50, 0], ["l", 50, 0, 50, 40], ["l", 50, 40, 0, 40], ["l", 0, 40, 0, 0]]
    flat = {"thick": 3, "area": 2000 - math.pi * 4, "size": [50, 40], "wide": 20, "cut": [square, [["c", 20, 20, 2]]], "other": [], "work": []}
    good = {"kind": "cut", "mm3": 3 * (2000 - math.pi * 4), "size": [50, 40, 3], "flat": flat}
    assert cutting._shape(good).flat
    bad: list[dict[str, Any]] = [
        {"cut": [square[:3], [["c", 20, 20, 2]]]}, {"cut": [square, [["c", 200, 20, 2]]]}, {"cut": [square, [["c", 20, 20, -2]]]}, {"cut": [square, [["c", 20, 20, float("nan")]]]}, {"cut": [square, [["c", 20, 20, True]]]},
        {"cut": [square, [["x", 20, 20, 2]]]}, {"cut": []}, {"cut": "no"}, {"area": 1990}, {"thick": 1e9}, {"thick": -3}, {"thick": 2}, {"size": [50, 41]}, {"size": [50]}, {"other": [["l", 0, 0, 1e300, 0]]}, {"work": [{"what": "=1+1"}]}, {"work": [{}]}, {"wide": None},
        {"cut": [square, [["l", 1, 1, 2, 2]]]}, {"cut": [square, [["a", 20, 20, 2, 0, 3]]]}, {"other": [["p", 1, 2, 3]]},
    ]  # fmt: skip
    for one in bad:
        with pytest.raises((ValueError, KeyError, TypeError)):
            cutting._shape(good | {"flat": flat | one})


def test_a_file_that_is_none(tmp_path: Path, rig: Rig) -> None:
    broken = tmp_path / ".real"
    broken.write_bytes(b"PK nothing")
    found = lists.shapes_of({"x": broken, "rig": rig.real}, [("x", 1), ("gone", 2), ("rig", 99999)])
    assert {shape.why for shape in found.values()} == {"unsure"} and len(found) == 3
    assert lists.cut_list([Piece("x", 1, "A", "", 1, "", "sheet")], found)[0]["kind"] == "left"


def test_a_part_that_hangs_or_crashes_costs_only_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    scripts = tmp_path / "box_reading"
    scripts.mkdir()
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "drawing.py").write_text("")
    (scripts / "flat.py").write_text("""import json, os, sys, time
job = json.load(open(sys.argv[1]))
with open(os.path.join(os.path.dirname(sys.argv[1]), "lines"), "a") as said:
    for at, (file, number) in job["parts"]:
        print(json.dumps({"begins": at}), file=said, flush=True)
        if number == 2: time.sleep(60)
        if number == 4: os.abort()
        print(json.dumps({"number": at, "what": {"kind": "other", "why": "shape"}}), file=said, flush=True)
""")
    monkeypatch.setattr(cutting, "SCRIPTS", scripts)
    monkeypatch.setattr(reading, "PAIR_SECONDS", 1.5)
    real = tmp_path / ".real"
    real.write_bytes(b"x")
    found = lists.shapes_of({"x": real}, [("x", number) for number in range(1, 6)])
    assert [found["x", number].why for number in range(1, 6)] == ["shape", "stuck", "shape", "stuck", "shape"]


def test_a_wrong_volume_is_noticed(rig: Rig, tmp_path: Path) -> None:
    """The kernel is wrong now and then. Here the volume that was written down when the file was read is only half of what is there."""

    wrong = tmp_path / ".real"
    with zipfile.ZipFile(rig.real) as inside, zipfile.ZipFile(wrong, "w") as out:
        for name in inside.namelist():
            content = inside.read(name)
            if name == "index.json":
                about = json.loads(content)
                for part in about["parts"]:
                    part["mm3"] /= 2
                content = json.dumps(about).encode()
            out.writestr(name, content)
    assert lists.shapes_of({"rig": wrong}, [("rig", rig.numbers["Plate"])])["rig", rig.numbers["Plate"]].why == "unsure"
