"""A real part of a STEP file with another shape: its holes, its length, a flat side, its thickness. And that it stays the part it is for everything that asks about it afterwards."""

from __future__ import annotations

import math
import shutil
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from open_maker import brought
from open_maker.designs import Design, Designs, Version
from open_maker.engine import CHANGED, Drawing, box, reading
from open_maker.engine.errors import MakerError
from open_maker.engine.native import Native
from open_maker.made import cut
from open_maker.made import kept as materials
from open_maker.made.weigh import weighed
from open_maker.parts import turn
from open_maker.strength import work
from open_maker.strength.said import read

scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

pytestmark = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")

PLATE = 100 * 60 * 5 - math.pi * (2 * 9 * 5 + 16 * 5 + 4 * 3) - (math.pi * 9 * 2 + math.pi * (36 + 18 + 9))  # two plain holes of 6, one of 8, a blind one of 4, a countersunk one of 6


def make(file: Path) -> None:
    """A plate with holes of several kinds and a pin in its hole of 8, a beam, a square tube with a hole across, and two brackets that are the same part."""

    from build123d import Align, Box, Color, Compound, Cone, Cylinder, Pos, Rot, export_step

    top = (Align.CENTER, Align.CENTER, Align.MAX)
    plate = Box(100, 60, 5) - Pos(-30, 0, 0) * Cylinder(3, 5) - Pos(30, 0, 0) * Cylinder(3, 5) - Pos(0, 15, 0) * Cylinder(4, 5)
    plate = plate - Pos(0, -15, 2.5) * Cone(3, 6, 3, align=top) - Pos(0, -15, 0) * Cylinder(3, 5) - Pos(40, 20, 2.5) * Cylinder(2, 3, align=top)
    pin = Pos(0, 15, 0) * Cylinder(4, 30)
    beam = Pos(50, 100, 0) * Box(100, 10, 5)
    tube = Pos(0, 200, 0) * (Box(300, 25, 25) - Box(300, 21, 21) - Pos(50, 0, 0) * Cylinder(3.2, 40))
    bracket = Box(40, 20, 3) - Pos(10, 0, 0) * Cylinder(2.5, 3)
    brackets = []
    for at, turned in ((Pos(0, 300, 0), 0), (Pos(100, 300, 50), 90)):
        one = at * Rot(0, 0, turned) * bracket
        one.label = "Bracket"
        brackets.append(one)
    plate.label, pin.label, beam.label, tube.label = "Plate", "Pin", "Beam", "Tube"
    plate.color = Color(0, 0, 1)
    export_step(Compound(label="Things", children=[plate, pin, beam, tube, *brackets]), str(file))


@pytest.fixture(scope="module")
def engine() -> Iterator[Native]:
    one = Native()
    yield one
    one.close()


@pytest.fixture(scope="module")
def things(tmp_path_factory: pytest.TempPathFactory) -> Path:
    file = tmp_path_factory.mktemp("things") / "things.step"
    make(file)
    return file


@pytest.fixture
def made(tmp_path: Path, things: Path) -> tuple[Designs, Design]:
    designs = Designs(tmp_path / "designs", b"k" * 32)
    design = designs.new("Things")
    place = design.folder / "files" / "0123456789ab"
    place.mkdir(parents=True)
    shutil.copy(things, place / "things.step")
    brought.Item(place.name, "things.step", "model", file="things.step", place=place).keep()
    return designs, design


def program(body: str, params: str = "{}") -> str:
    return f'from build123d import *\nPARAMS = {params}\n\n\ndef build(p):\n    all = step("things.step")\n{"".join(f"    {line}{chr(10)}" for line in body.splitlines())}'


def drawn(engine: Native, design: Design, body: str) -> Drawing:
    return engine.draw(program(body), None, files=brought.files_of(design))


def one_of(drawing: Drawing, name: str) -> dict[str, Any]:
    return next(run for part in drawing.parts for run in part.real if run.get("name") == name)


def box_of(drawing: Drawing, name: str) -> list[float]:
    """From where to where the part with this name goes."""

    for part in drawing.parts:
        start = 0
        for run in part.real:
            if run.get("name") == name:
                corners = np.asarray(part.triangles[start : start + run["triangles"]]).reshape(-1, 3)
                return np.round(np.concatenate([corners.min(axis=0), corners.max(axis=0)]), 2).tolist()
            start += run["triangles"]
    raise AssertionError(name)


def changed(body: str) -> str:
    return f'plate = all.only("Plate"){body}\nreturn {{"Plate": plate, "Rest": all.without(plate)}}'


def test_wider_holes_and_it_stays_the_part_it_is(engine: Native, made: tuple[Designs, Design]) -> None:
    designs, design = made
    plain = drawn(engine, design, changed(""))
    assert one_of(plain, "Plate")["mm3"] == pytest.approx(PLATE, abs=0.01) and plain.changed == b"" and plain.notes == ()
    drawing = drawn(engine, design, changed(".with_holes(8, of=6)"))
    run = one_of(drawing, "Plate")
    # The countersink is 6 wide where the hole ends, and 8 one millimetre further up: there the new hole stops taking anything
    less = math.pi * (16 - 9) * (5 + 5 + 2) + math.pi * (16 - (9 + 3 + 1 / 3))
    assert run["mm3"] == pytest.approx(PLATE - less, abs=0.05) and run["name"] == "Plate" and run["file"].startswith(CHANGED) and len(run["file"]) == len(CHANGED) + 20
    assert drawing.parts[0].painted[0][0] == "#0000ff" and box_of(drawing, "Plate") == [-50, -30, -2.5, 50, 30, 2.5]
    assert drawing.notes == ('1 part of things.step got another shape: "Plate": 3 holes of 6 mm now 8 mm (29.17 → 28.9 cm³).',)  # and nothing is missing or there twice
    version = designs.add(design, drawing, "x")
    assert brought.files_of(design)(run["file"]).parent == version.folder
    assert weighed(design, version, designs.triangles(design, version)).pieces[0].mm3 == pytest.approx(PLATE - less, abs=0.05)
    twin = designs.duplicate(design)
    assert brought.files_of(twin)(run["file"]).is_file()  # they went along


@pytest.mark.parametrize(
    ("body", "mm3"),
    [
        (".with_holes(0, of=6)", 2 * math.pi * 9 * 5 + math.pi * 9 * 2 + math.pi * (36 + 18 + 9)),  # the countersink goes with its hole
        (".with_holes(4, of=6)", 2 * math.pi * (9 - 4) * 5 + math.pi * (9 - 4) * 2),  # it stays where the hole only gets narrower
        (".with_holes(5, at=(40, 20, 1))", -math.pi * (2.5**2 - 4) * 3),  # a blind one stays as deep as it is
        (".with_holes(0, at=(40, 20, 1))", math.pi * 4 * 3),
        (".with_holes(7, of=6, at=[(-30, 0, 0), (30, 1, 0)])", -2 * math.pi * (3.5**2 - 9) * 5),
        (".with_holes(8, of=6).with_holes(10, at=(-30, 0, 0))", -math.pi * (16 - 9) * 7 - math.pi * (16 - (9 + 3 + 1 / 3)) - math.pi * (25 - 9) * 5),  # one change after the other
        (".with_holes(6, of=6)", 0),
    ],
)
def test_holes(engine: Native, made: tuple[Designs, Design], body: str, mm3: float) -> None:
    assert one_of(drawn(engine, made[1], changed(body)), "Plate")["mm3"] == pytest.approx(PLATE + mm3, abs=0.05)


def test_longer_and_shorter(engine: Native, made: tuple[Designs, Design]) -> None:
    design = made[1]
    longer = drawn(engine, design, changed('.longer(25, at=(10, 0, 0), along="x")'))
    assert box_of(longer, "Plate") == [-50, -30, -2.5, 75, 30, 2.5] and one_of(longer, "Plate")["mm3"] == pytest.approx(PLATE + 25 * 60 * 5, abs=0.01)
    other = drawn(engine, design, changed('.longer(25, at=(10, 0, 0), along="-x")'))
    assert box_of(other, "Plate") == [-75, -30, -2.5, 50, 30, 2.5]
    holes = drawn(engine, design, 'plate = all.only("Plate").longer(25, at=(10, 0, 0), along=(1, 0, 0))\nassert sorted(round(one["at"][0]) for one in plate.holes(6)) == [-30, 0, 55], plate.holes(6)\nreturn {"Plate": plate, "Rest": all.without(plate)}')
    assert holes.parts
    shorter = drawn(engine, design, changed('.longer(-8, at=(10, 0, 0), along="x")'))
    assert box_of(shorter, "Plate") == [-50, -30, -2.5, 42, 30, 2.5] and one_of(shorter, "Plate")["mm3"] == pytest.approx(PLATE - 8 * 60 * 5, abs=0.01)
    tube = drawn(engine, design, 'tube = all.only("Tube").longer(50, at=(0, 200, 0), along="x")\nreturn {"Tube": tube, "Rest": all.without(tube)}')
    assert box_of(tube, "Tube") == [-150, 187.5, -12.5, 200, 212.5, 12.5] and one_of(tube, "Tube")["mm3"] - one_of(drawn(engine, design, "return all"), "Tube")["mm3"] == pytest.approx(50 * (625 - 441), abs=0.01)


def test_a_flat_side_is_pushed(engine: Native, made: tuple[Designs, Design]) -> None:
    out = drawn(engine, made[1], changed(".pushed((50, 0, 0), 12)"))
    assert box_of(out, "Plate") == [-50, -30, -2.5, 62, 30, 2.5] and one_of(out, "Plate")["mm3"] == pytest.approx(PLATE + 12 * 60 * 5, abs=0.01)
    back = drawn(engine, made[1], changed(".pushed((50, 0, 0), -5)"))
    assert box_of(back, "Plate") == [-50, -30, -2.5, 45, 30, 2.5] and one_of(back, "Plate")["mm3"] == pytest.approx(PLATE - 5 * 60 * 5, abs=0.01)


def test_a_plate_gets_thicker(engine: Native, made: tuple[Designs, Design]) -> None:
    design = made[1]
    both = drawn(engine, design, changed(".thick(8)"))
    assert box_of(both, "Plate") == [-50, -30, -4, 50, 30, 4]
    up = drawn(engine, design, 'plate = all.only("Plate")\nassert plate.thickness == 5\nplate = plate.thick(8, towards="z")\nassert plate.thickness == 8\nreturn {"Plate": plate, "Rest": all.without(plate)}')
    assert box_of(up, "Plate") == [-50, -30, -2.5, 50, 30, 5.5]
    down = drawn(engine, design, changed('.thick(2, towards="-z")'))
    assert box_of(down, "Plate") == [-50, -30, 0.5, 50, 30, 2.5]  # the side that looks down came up
    # Two brackets are one part of the file, one of them turned. Both get it, each on its own side, and it is made once
    drawing = drawn(engine, design, 'some = all.only("Bracket").thick(5, towards="z").with_holes(6, of=5)\nreturn {"Brackets": some, "Rest": all.without(some)}')
    first, second = (run for run in drawing.parts[0].real)
    assert first["part"] == second["part"] and first["mm3"] == pytest.approx((40 * 20 - math.pi * 9) * 5, abs=0.01)
    assert "2 parts" not in drawing.notes[0] and '"Bracket": 3 mm thick, now 5 mm, 1 hole of 5 mm now 6 mm' in drawing.notes[0]


@pytest.mark.parametrize(
    ("body", "says"),
    [
        (".with_holes(8)", "Say which holes: of=6.35"),
        (".with_holes(8, of=7)", '"Plate" has no round hole of 7 mm. It has holes of 4, 6, 8 mm.'),
        (".with_holes(8, at=(20, -20, 0))", "No round hole is at (20, -20, 0) in \"Plate\". The nearest one, of 6 mm, has its middle line 20.6 mm from there."),
        (".with_holes(-1, of=6)", "to is a number of millimetres from 0 to 2000, not -1"),
        (".with_holes(70, of=6)", '"Plate": 3 holes of 6 mm now 70 mm would leave 5 solid pieces where there was one'),
        ('.longer(10, at=(500, 0, 0), along="x")', '"Plate": the cut doesn\'t go through it'),
        ('.longer(10, at=(0, 0, 0), along="up")', 'A direction is "x", "y", "z", "-x" and so on'),
        (".pushed((0, 0, 40), 3)", '"Plate": no flat side is there: the nearest one is 37.5 mm away'),
        ('.thick(8, towards="x")', "it is thick along (0, 0, 1), and towards 'x' is another way"),
    ],
)
def test_what_is_wrong_is_said(engine: Native, made: tuple[Designs, Design], body: str, says: str) -> None:
    with pytest.raises(MakerError) as wrong:
        drawn(engine, made[1], changed(body))
    assert says in f"{wrong.value} {wrong.value.traceback}"


def test_one_at_a_time_where_a_point_is_meant(engine: Native, made: tuple[Designs, Design]) -> None:
    with pytest.raises(MakerError) as wrong:
        drawn(engine, made[1], 'return all.only("Bracket").longer(5, at=(0, 300, 0), along="x")')
    assert 'longer is for one part at one place, and 2 parts were chosen ("Bracket"). Choose it with only() or inside(), or go through copies().' in f"{wrong.value} {wrong.value.traceback}"
    each = drawn(engine, made[1], 'first, second = all.only("Bracket").copies()\nfirst = first.longer(5, at=(0, 300, 0), along="x")\nreturn {"One": first, "Rest": all.without(first)}')
    assert box_of(each, "Bracket") == [-20, 290, -1.5, 25, 310, 1.5] and each.notes[0].startswith("1 part of")


def checked(designs: Designs, design: Design, version: Version) -> dict[str, dict[str, str]]:
    return {row["label"]: row for row in turn.rows(designs, design, version)}


def test_the_check_takes_the_new_shape(engine: Native, made: tuple[Designs, Design]) -> None:
    """The pin of 8 sits in its hole of 8. With a hole of 6 it is in the plate, by a ring of 5 long."""

    designs, design = made
    fits = checked(designs, design, designs.add(design, drawn(engine, design, changed(".with_holes(10, of=8)")), "x"))
    assert fits["Parts in the same place"]["status"] == "good"
    tight = checked(designs, design, designs.add(design, drawn(engine, design, changed(".with_holes(6, of=8)")), "x"))["Parts in the same place"]
    assert tight["status"] != "good" and f"{math.pi * (16 - 9) * 5:.3g} mm³" in tight["says"] and "“Plate”" in tight["says"] and "“Pin”" in tight["says"]


def test_the_stress_test_takes_the_new_shape(engine: Native, made: tuple[Designs, Design]) -> None:
    """A beam that is twice as thick bends an eighth as far."""

    designs, design = made
    asked = read({"title": "Bent", "says": "A weight on its end.", "part": "Beam", "material": "6061-T6 aluminum", "holds": [{"at": [0, 100, 0], "hole": False, "kind": "fixed"}], "loads": [{"at": [100, 100, 0], "hole": False, "force": [0, 0, -20]}]})
    moves = []
    for body in ("", '.thick(10, towards="z")'):
        version = designs.add(design, drawn(engine, design, f'beam = all.only("Beam"){body}\nreturn {{"Beam": beam, "Rest": all.without(beam)}}'), "x")
        materials.keep(designs, design, version.number, [{"parts": ["*"], "material": "6061-T6 aluminum", "g_cm3": 2.7, "grams": None, "together": None, "how": "sheet", "sure": True, "from": ""}])
        moves.append(work.test(designs, design, version, asked)["moves_mm"])
    assert moves[0] / moves[1] == pytest.approx(8, rel=0.06)


def test_what_is_cut_takes_the_new_shape(engine: Native, made: tuple[Designs, Design]) -> None:
    designs, design = made
    version = designs.add(design, drawn(engine, design, changed('.thick(8, towards="z").with_holes(9, of=8)')), "x")
    materials.keep(designs, design, version.number, [{"parts": ["*"], "material": "6061-T6 aluminum", "g_cm3": 2.7, "grams": None, "together": None, "how": "sheet", "sure": True, "from": ""}])
    pieces, shapes, _ = cut.to_cut(designs, design, version)
    plate = next(shapes[one.file, one.number] for one in pieces if one.name == "Plate")
    assert plate.flat is not None and plate.flat.thick == pytest.approx(8) and plate.mm3 == pytest.approx(one_of_version(version, "Plate")["mm3"], rel=1e-6)
    loops = [np.array(loop, dtype=object) for loop in plate.flat.cut[1:]]
    assert len(loops) >= 4  # its holes are cut, the one that was 8 wide among them


def one_of_version(version: Version, name: str) -> dict[str, Any]:
    return next(run for part in version.with_real for run in part.get("real") or () if run.get("name") == name)


def test_the_step_file_has_the_new_shape(engine: Native, made: tuple[Designs, Design], tmp_path: Path) -> None:
    file = tmp_path / "again.step"
    file.write_bytes(engine.step(program(changed('.longer(25, at=(10, 0, 0), along="x").with_holes(0, of=6)')), None, "Again", brought.files_of(made[1])))
    shape = reading.model(file, "step", tmp_path / "real")
    said = next(line for line in shape.report.splitlines() if "“Plate”" in line and "mm³" in line)
    assert "125 × 60 × 5" in said and "colour #0000ff" in said and "⌀6" not in shape.report.split("“Plate”")[-1].split("\nP")[0]


def test_a_slider_changes_a_real_part(engine: Native, made: tuple[Designs, Design]) -> None:
    designs, design = made
    code = program('plate = all.only("Plate").with_holes(p["bore"], of=6).longer(p["longer"], at=(10, 0, 0), along="x")\nreturn {"Plate": plate, "Rest": all.without(plate)}', '{"bore": {"value": 6, "min": 3, "max": 12, "step": 0.5, "label": "Holes"}, "longer": {"value": 0, "min": -20, "max": 60, "step": 1, "label": "Longer"}}')
    as_it_is = engine.draw(code, None, files=brought.files_of(design))
    assert as_it_is.changed == b"" and as_it_is.notes == ()  # nothing differs yet, so it is the part of the file
    for sizes, long in (({"bore": 9, "longer": 30}, 130), ({"bore": 4, "longer": -10}, 90), ({"bore": 9, "longer": 30}, 130)):
        rough = engine.rough(code, sizes, files=brought.files_of(design))
        corners = np.asarray(rough.triangles).reshape(-1, 3)
        assert rough is not None and float(np.ptp(corners[:, 0])) >= long
    kept = engine.draw(code, {"bore": 9, "longer": 30}, files=brought.files_of(design))
    assert box_of(kept, "Plate")[3] == 80 and one_of(kept, "Plate")["mm3"] == pytest.approx(PLATE + 30 * 60 * 5 - math.pi * (4.5**2 - 9) * 12 - math.pi * 9, abs=0.05)  # and what the countersink has below 9 mm
    version = designs.add(design, kept, "x")
    # A version that only has its joints left otherwise takes the parts along from the one before
    again = designs.add(design, kept._replace(changed=b""), "moved")
    assert (again.folder / (version.folder / "x").parent.glob("changed-*.real").__next__().name).is_file()
