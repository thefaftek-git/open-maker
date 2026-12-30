"""Stress tests against what a textbook says, through the locked box as open maker does it. In MPa, N and mm."""

from __future__ import annotations

import json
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
from open_maker.engine import box
from open_maker.engine.errors import MakerError
from open_maker.engine.native import Native
from open_maker.made import kept as materials
from open_maker.made.known import strength
from open_maker.strength import kept, page, tool, work
from open_maker.strength.said import read

# As `box/run_design.py` does it: the drawing library would look for a machine-learning library that nobody needs here.
scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

gmsh = pytest.importorskip("gmsh", reason="needs gmsh", exc_type=(ImportError, OSError)) if box.why_not() is None else None
needs_box = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")
E = 68_900.0
SAID = {"title": "A test", "says": "Somebody pushes."}


def make(file: Path) -> None:
    from build123d import Align, Box, Compound, Cylinder, Pos, Rot, export_step

    beam = Box(100, 10, 5, align=(Align.MIN,) * 3)
    plate = Pos(0, 100, 0) * (Box(200, 40, 4) - Cylinder(5, 10))
    strut = Pos(0, 200, 0) * (Box(170, 20, 3) - Pos(-75, 0, 0) * Cylinder(3, 9) - Pos(75, 0, 0) * Cylinder(3, 9))
    # The same strut once more, standing at an angle: nothing may depend on how a part lies in the file.
    leaning = Pos(20, 300, 80) * Rot(20, 35, 10) * (Box(170, 20, 3) - Pos(-75, 0, 0) * Cylinder(3, 9) - Pos(75, 0, 0) * Cylinder(3, 9))
    two = Pos(0, 400, 0) * Compound([Box(5, 5, 5), Pos(20, 0, 0) * Box(5, 5, 5)])
    named = {"Beam": beam, "Plate": plate, "Strut": strut, "Leaning": leaning, "Two": two}
    for name, one in named.items():
        one.label = name
    export_step(Compound(label="Cases", children=list(named.values())), str(file))


@pytest.fixture(scope="module")
def cases(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Designs, Design, Version]]:
    folder = tmp_path_factory.mktemp("stress")
    make(folder / "cases.step")
    designs = Designs(folder / "designs", b"k" * 32)
    design = designs.new("Cases")
    place = design.folder / "files" / "0123456789ab"
    place.mkdir(parents=True)
    shutil.copy(folder / "cases.step", place / "cases.step")
    brought.Item(place.name, "cases.step", "model", file="cases.step", place=place).keep()
    engine = Native()
    try:
        code = 'from build123d import *\nPARAMS = {}\n\n\ndef build(p):\n    return {"All": step("cases.step")}'
        version = designs.add(design, engine.draw(code, None, files=brought.files_of(design)), "x")
    finally:
        engine.close()
    materials.keep(designs, design, 1, [{"parts": ["*"], "material": "6061-T6 aluminum", "g_cm3": 2.7, "grams": None, "together": None, "how": "sheet", "sure": True, "from": ""}])
    yield designs, design, version


def run(cases: tuple[Designs, Design, Version], **asked: Any) -> dict[str, Any]:
    return work.test(*cases, read({**SAID, **asked}))


@needs_box
def test_a_beam_bends_as_far_as_the_textbook_says(cases: tuple[Designs, Design, Version]) -> None:
    found = run(cases, part="Beam", holds=[{"at": [0, 5, 2.5], "hole": False, "kind": "fixed"}], loads=[{"at": [100, 5, 2.5], "hole": False, "force": [0, 0, -100]}])
    inertia = 10 * 5**3 / 12
    assert found["moves_mm"] == pytest.approx(100 * 100**3 / (3 * E * inertia) + 1.2 * 100 * 100 / (E / 2.66 * 50), rel=0.02)
    assert found["largest_mpa"] == pytest.approx(100 * 100 * 2.5 / inertia, rel=0.08)  # a little more in the corner where it is held
    assert found["verdict"] == "close" and 1 < found["times"] < 1.3 and found["bows_times"] is None or found["bows_times"] > 10
    assert found["sure"] and any("small movements" in note for note in found["notes"])  # 4.6 mm is much for 5 mm


@needs_box
def test_a_hole_makes_the_stress_as_much_larger_as_it_should(cases: tuple[Designs, Design, Version]) -> None:
    found = run(cases, part="Plate", loads=[{"at": [100, 100, 0], "hole": False, "force": [1000, 0, 0]}, {"at": [-100, 100, 0], "hole": False, "force": [-1000, 0, 0]}])
    left = 1 - 10 / 40
    assert found["largest_mpa"] == pytest.approx((2 + 0.284 * left - 0.6 * left**2 + 1.32 * left**3) * 1000 / (30 * 4), rel=0.04)  # Peterson, and nothing holds it
    assert math.hypot(found["largest_at"][0], found["largest_at"][1] - 100) == pytest.approx(5, abs=0.3) and found["verdict"] == "holds"


@needs_box
def test_a_strut_bows_at_eulers_load_however_it_lies(cases: tuple[Designs, Design, Version]) -> None:
    from build123d import Pos, Rot, Vector

    euler = math.pi**2 * E * (20 * 3**3 / 12) / 150**2
    straight = run(cases, part="Strut", pressed_between={"a": [-75, 200, 0], "b": [75, 200, 0], "force_n": 1000})
    lies = Pos(20, 300, 80) * Rot(20, 35, 10)
    a, b = ([*(lies * Pos(x, 0, 0)).position] for x in (-75, 75))
    leaning = run(cases, part="Leaning", pressed_between={"a": a, "b": b, "force_n": 1000})
    for found in (straight, leaning):
        assert 0.97 < found["bows_times"] * 1000 / euler < 1.12  # stiffer than a plain strut, since its ends go on beyond the pins
        assert found["verdict"] == "close" and "before the material gives way" in found["why"]
    assert leaning["bows_times"] == pytest.approx(straight["bows_times"], rel=0.03) and leaning["largest_mpa"] == pytest.approx(straight["largest_mpa"], rel=0.12)
    pulled = run(cases, part="Strut", pressed_between={"a": [-75, 200, 0], "b": [75, 200, 0], "force_n": -1000})
    assert pulled["bows_times"] is None or pulled["bows_times"] > 20
    plastic = run(cases, part="Strut", material="polycarbonate", pressed_between={"a": [-75, 200, 0], "b": [75, 200, 0], "force_n": 1000})
    assert plastic["bows_times"] == pytest.approx(straight["bows_times"] * 2300 / E, rel=0.03) and plastic["verdict"] == "fails" and not plastic["sure"]
    # What the page gets lies where the part lies in the design.
    designs, design, _ = cases
    test = next(one for one in (kept.written(design, 1) or (0, []))[1] if one["title"] == "A test")
    kind, body, _ = page.answer(designs, f"/api/designs/{design.id}/1/stress/{test['id']}.bin") or ("", b"", {})
    corners, triangles = np.frombuffer(body, "<u4", 2)
    x = np.frombuffer(body, "<f4", 3 * corners, 8).reshape(-1, 3)
    assert kind == "application/octet-stream" and len(body) == 8 + 28 * corners + 12 * triangles
    assert x.min(axis=0) == pytest.approx([-85, 190, -1.5], abs=1e-3) and x.max(axis=0) == pytest.approx([85, 210, 1.5], abs=1e-3)
    assert Vector(*a).length > 0


@needs_box
@pytest.mark.parametrize(
    ("asked", "says"),
    [
        ({"part": "Beam", "loads": [{"at": [100, 5, 2.5], "hole": False, "force": [0, 0, -100]}]}, "Nothing holds it"),
        ({"part": "Two", "loads": [{"at": [0, 400, 2.5], "hole": False, "force": [0, 0, -1]}]}, "several bodies"),
        ({"part": "Beam", "holds": [{"at": [50, 5, 2.5], "hole": True, "kind": "fixed"}], "loads": [{"at": [100, 5, 2.5], "hole": False, "force": [0, 0, -1]}]}, "no round hole"),
        ({"part": "Beam", "loads": [{"at": [100, 500, 2.5], "hole": False, "force": [0, 0, -1]}]}, "beside “Beam”"),
        ({"part": "Beems", "loads": [{"at": [100, 5, 2.5], "hole": False, "force": [0, 0, -1]}]}, "Close to it: Beam"),
        ({"part": "Beam", "material": "plywood", "loads": [{"at": [100, 5, 2.5], "hole": False, "force": [0, 0, -1]}]}, "how strong “plywood” is"),
    ],
)
def test_what_can_not_be_tested_is_said_and_never_guessed(cases: tuple[Designs, Design, Version], asked: dict[str, Any], says: str) -> None:
    before = kept.written(cases[1], 1)
    with pytest.raises(MakerError, match=says):
        run(cases, **asked)
    assert kept.written(cases[1], 1) == before


@needs_box
def test_the_ai_hears_what_came_out_and_a_test_is_kept_once(cases: tuple[Designs, Design, Version]) -> None:
    asked = {"title": "Hung up", "says": "It hangs from one end.", "part": "Beam", "holds": [{"at": [0, 5, 2.5], "hole": False, "kind": "fixed"}], "loads": [{"at": [100, 5, 2.5], "hole": False, "force": [100, 0, 0]}]}
    for _ in range(2):
        says, line = tool.use(*cases, asked)
    assert says.startswith("It should hold.") and "An estimate" in says and line == "Tested “Hung up”: it should hold"
    data = json.loads((page.answer(cases[0], f"/api/designs/{cases[1].id}/1/stress") or ("", b"{}"))[1])["data"]
    assert data["version"] == 1 and [one["title"] for one in data["tests"]].count("Hung up") == 1 and "asked" not in data["tests"][0]
    with pytest.raises(MakerError, match="no such test"):
        page.answer(cases[0], f"/api/designs/{cases[1].id}/1/stress/99.bin")


# Without the box


@pytest.mark.parametrize(
    ("asked", "says"),
    [
        ({}, "Without a load"),
        ({"loads": [{"at": [0, 0], "hole": False, "force": [0, 0, 1]}]}, "three numbers"),
        ({"loads": [{"at": [0, 0, 0], "hole": False, "force": [0, 0, 0]}]}, "load of nothing"),
        ({"loads": [{"at": [0, 0, float("nan")], "hole": False, "force": [0, 0, 1]}]}, "three numbers"),
        ({"holds": [{"at": [0, 0, 0], "hole": False, "kind": "pin"}], "loads": [{"at": [0, 0, 0], "hole": False, "force": [0, 0, 1]}]}, "through a hole"),
        ({"holds": [{"at": [0, 0, 0], "hole": False, "kind": "glued"}], "loads": [{"at": [0, 0, 0], "hole": False, "force": [0, 0, 1]}]}, "kind is"),
        ({"pressed_between": {"a": [0, 0, 0], "b": [0, 0, 0], "force_n": 5}}, "same place"),
        ({"pressed_between": {"a": [0, 0, 0], "b": [9, 0, 0], "force_n": 0}}, "force_n"),
        ({"pressed_between": {"a": [0, 0, 0], "b": [9, 0, 0], "force_n": 5}, "loads": [{}]}, "either"),
        ({"loads": [{"at": [0, 0, 0], "hole": False, "force": [0, 0, 1]}], "nu": 0.5}, "nu goes"),
    ],
)
def test_a_test_is_read_with_care(asked: dict[str, Any], says: str) -> None:
    with pytest.raises(MakerError, match=says):
        read({**SAID, "part": "Beam", **asked})


def test_what_the_numbers_mean() -> None:
    assert work.judged(18.0, None, 15.3, 276)[0] == "holds" and "18 times" in work.judged(18.0, None, 15.3, 276)[1]
    assert work.judged(4.0, 1.1, 15.3, 62)[0] == "close" and work.judged(4.0, 1.1, 15.3, 62)[1].startswith("It bows aside at 1.1 times")
    assert work.judged(4.0, 0.9, 15.3, 62)[0] == "fails" and work.judged(0.99, None, 280, 276)[0] == "fails" and work.judged(None, None, 0, 276)[0] == "unknown"


def test_how_strong_a_material_is() -> None:
    assert strength("6061-T6 aluminum") == (68_900, 0.33, 276, "") and strength("Polycarbonate") == (2_300, 0.37, 60, "")
    assert "T6 was taken" in (strength("6061 aluminum") or (0, 0, 0, ""))[3] and (strength("5052-H34") or (0, 0, 0, "x"))[3] == ""
    assert strength("plywood") is None and strength("aluminum") is None and strength("carbon fiber") is None  # of the last two nobody can say it without more words


# What a program drew itself

PLA = 3_300.0
DRAWN = """from build123d import *
PARAMS = {"thick": {"value": 5, "min": 3, "max": 9, "step": 1, "label": "Thickness"}}


def build(p):
    low = (Align.MIN, Align.MIN, Align.MIN)
    return {"Hook": Box(100, 10, p["thick"], align=low), "Base": Pos(0, 50, 0) * Box(40, 40, 4, align=low), "Pair": Pos(0, 200, 0) * Compound([Box(5, 5, 5), Pos(20, 0, 0) * Box(5, 5, 5)])}
"""
IN_ONE = """from build123d import *
PARAMS = {"long": {"value": 100, "min": 50, "max": 200, "step": 10, "label": "Length"}}


def build(p):
    return Box(p["long"], 10, 5, align=(Align.MIN, Align.MIN, Align.MIN))
"""
BENT = {"holds": [{"at": [0, 5, 2.5], "hole": False, "kind": "fixed"}], "loads": [{"at": [100, 5, 2.5], "hole": False, "force": [0, 0, -5]}]}


@pytest.fixture(scope="module")
def drawn(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Designs, Native, Design, Version, Design, Version]]:
    designs = Designs(tmp_path_factory.mktemp("drawn") / "designs", b"k" * 32)
    engine = Native()
    try:
        several, single = designs.new("Hooks"), designs.new("Bar")
        first = designs.add(several, engine.draw(DRAWN, None), "x")
        second = designs.add(single, engine.draw(IN_ONE, None), "x")
        yield designs, engine, several, first, single, second
    finally:
        engine.close()


def bends(e: float, force: float = 5) -> float:
    return force * 100**3 / (3 * e * (10 * 5**3 / 12)) + 1.2 * force * 100 / (e / 2.7 * 50)


@needs_box
def test_a_part_that_the_program_drew_bends_as_the_textbook_says(drawn: tuple[Designs, Native, Design, Version, Design, Version]) -> None:
    designs, engine, design, version, *_ = drawn
    found = work.test(designs, design, version, read({**SAID, "part": "hook", "material": "PLA", **BENT}), engine)
    assert found["part"] == "Hook" and found["whose"] == 0 and found["material"] == "PLA" and not found["sure"]
    assert found["moves_mm"] == pytest.approx(bends(PLA), rel=0.03) and found["largest_mpa"] == pytest.approx(5 * 100 * 2.5 / (10 * 5**3 / 12), rel=0.08)
    assert any("weaker between its layers" in note for note in found["notes"])
    assert (version.folder / work.DRAWN).read_bytes().startswith(b"PK")
    again = work.test(designs, design, version, read({**SAID, "title": "Once more", "part": "Hook", "material": "PLA", **BENT}))  # the shapes are there, so nothing is drawn
    assert again["moves_mm"] == pytest.approx(found["moves_mm"], rel=1e-6)


@needs_box
def test_the_material_that_was_said_for_a_drawn_part_counts(drawn: tuple[Designs, Native, Design, Version, Design, Version]) -> None:
    designs, engine, design, version, *_ = drawn
    materials.keep(designs, design, version.number, [{"parts": ["Hook"], "material": "6061-T6 aluminum", "g_cm3": 2.7, "grams": None, "together": None, "how": "bar", "sure": True, "from": ""}])
    found = work.test(designs, design, version, read({**SAID, "title": "Of metal", "part": "Hook", **BENT}), engine)
    assert found["material"] == "6061-T6 aluminum" and found["sure"] and found["moves_mm"] == pytest.approx(bends(E), rel=0.03)
    assert not any("layers" in note for note in found["notes"])


@needs_box
def test_a_design_in_one_piece_is_its_only_part(drawn: tuple[Designs, Native, Design, Version, Design, Version]) -> None:
    designs, engine, *_, design, version = drawn
    found = work.test(designs, design, version, read({**SAID, "part": "Bar", "material": "PETG", **BENT}), engine)
    assert found["part"] == "Bar" and found["whose"] == 0 and found["moves_mm"] == pytest.approx(bends(2_000), rel=0.03)
    says, line = tool.use(designs, design, version, {**SAID, "title": "Told", "part": "the bar", "material": "PETG", **BENT}, engine)
    assert "Material: PETG, assumed." in says and line.startswith("Tested “Told”")


@needs_box
def test_what_can_not_be_tested_of_a_drawn_design_is_said(drawn: tuple[Designs, Native, Design, Version, Design, Version], tmp_path: Path) -> None:
    designs, engine, design, version, single, second = drawn
    with pytest.raises(MakerError, match="several bodies"):
        work.test(designs, design, version, read({**SAID, "part": "Pair", "material": "PLA", "loads": [{"at": [0, 200, 2.5], "hole": False, "force": [0, 0, -1]}]}), engine)
    with pytest.raises(MakerError, match="No part here is called “Hok”. Close to it: Hook"):
        work.test(designs, design, version, read({**SAID, "part": "Hok", "material": "PLA", **BENT}), engine)
    with pytest.raises(MakerError, match="doesn't know how strong this part is"):
        work.test(designs, design, version, read({**SAID, "part": "Base", "holds": [{"at": [0, 70, 2], "hole": False, "kind": "fixed"}], "loads": [{"at": [40, 70, 2], "hole": False, "force": [0, 0, -1]}]}), engine)
    (second.folder / work.DRAWN).unlink(missing_ok=True)
    with pytest.raises(MakerError, match="can't be drawn once more"):
        work.test(designs, single, second, read({**SAID, "part": "Bar", "material": "PLA", **BENT}))


# Files to cut for what a program drew itself

PANELS = """from build123d import *
PARAMS = {"thick": {"value": 3, "min": 2, "max": 6, "step": 1, "label": "Thickness"}}


def build(p):
    low = (Align.MIN, Align.MIN, Align.MIN)
    side = Box(120, 80, p["thick"], align=low) - Pos(20, 20, 0) * Cylinder(4, 20)
    return {"Side": side, "Other side": Pos(0, 0, 50) * side, "Rail": Pos(0, 100, 0) * Box(200, 20, 20, align=low), "Knob": Pos(0, 200, 10) * Sphere(10)}
"""


@needs_box
def test_drawn_plates_and_bars_are_cut_like_those_of_a_file(drawn: tuple[Designs, Native, Design, Version, Design, Version]) -> None:
    from open_maker.made import cut
    from open_maker.parts import cutting

    designs, engine, *_ = drawn
    design = designs.new("Panels")
    version = designs.add(design, engine.draw(PANELS, None), "x")
    with pytest.raises(MakerError, match="can't be drawn once more"):
        cut.to_cut(designs, design, version)  # nobody to draw it again, and nothing kept yet
    pieces, shapes, said = cut.to_cut(designs, design, version, engine)
    rows = {row["name"]: row for row in cutting.cut_list(pieces, shapes)}
    assert not said and rows["Side"]["kind"] == "sheet" and rows["Side"]["thickness_mm"] == 3 and sorted(rows["Side"]["size_mm"]) == [80, 120]
    assert rows["Side"]["count"] == 2 and "Other side" not in rows  # the same plate twice is one drawing
    assert rows["Rail"]["kind"] == "bar" and rows["Rail"]["length_mm"] == 200 and rows["Knob"]["kind"] == "left"
    kind, body, _ = cut.answer(designs, f"/api/designs/{design.id}/{version.number}/cut.zip") or ("", b"", {})  # the shapes are kept by now
    assert kind == "application/zip" and body.startswith(b"PK")
    assert "sheet: 2 x Side" in cut.use(designs, design, version, engine)


@needs_box
def test_a_design_in_one_piece_is_cut_as_its_only_part(drawn: tuple[Designs, Native, Design, Version, Design, Version]) -> None:
    from open_maker.made import cut
    from open_maker.parts import cutting

    designs, engine, *_, single, second = drawn
    pieces, shapes, _ = cut.to_cut(designs, single, second, engine)
    (row,) = cutting.cut_list(pieces, shapes)
    assert row["name"] == "Bar" and row["kind"] == "bar" and row["length_mm"] == 100


MIXED = """from build123d import *
PARAMS = {}


def build(p):
    cover = Pos(0, 500, 0) * (Box(120, 60, 3) - Cylinder(4, 9))
    return {"Frame": [step("cases.step"), cover, Pos(0, 600, 0) * Box(150, 20, 20)], "Lid": Pos(0, 700, 0) * Box(90, 50, 2)}
"""


@needs_box
def test_what_was_drawn_beside_parts_of_a_file_is_cut_too(cases: tuple[Designs, Design, Version]) -> None:
    from open_maker.box import run_design
    from open_maker.made import cut, drawn
    from open_maker.parts import cutting

    assert run_design.BESIDE == drawn.BESIDE > run_design.MOST_PARTS
    designs, first, _ = cases
    design = designs.new("Mixed")
    place = design.folder / "files" / "0123456789ab"
    shutil.copytree(first.folder / "files" / "0123456789ab", place)
    brought.Item(place.name, "cases.step", "model", file="cases.step", place=place).keep()
    engine = Native()
    try:
        version = designs.add(design, engine.draw(MIXED, None, files=brought.files_of(design)), "x")
        (version.folder / drawn.BEFORE).write_bytes(b"of an older Open Maker")
        pieces, shapes, _ = cut.to_cut(designs, design, version, engine)
    finally:
        engine.close()
    assert not (version.folder / drawn.BEFORE).exists() and (version.folder / drawn.DRAWN).is_file()
    mine = sorted((one.number, one.name, one.group) for one in pieces if one.file == drawn.DRAWN)
    assert mine == [(1001, "Frame", "Frame"), (1002, "Frame", "Frame"), (2, "Lid", "Lid")] or mine == [(2, "Lid", "Lid"), (1001, "Frame", "Frame"), (1002, "Frame", "Frame")]
    rows = cutting.cut_list(pieces, shapes)
    sheets = {(row["name"], row["thickness_mm"], tuple(sorted(row["size_mm"]))) for row in rows if row["kind"] == "sheet"}
    assert {("Frame", 3, (60, 120)), ("Lid", 2, (50, 90))} <= sheets and ("Plate", 4, (40, 200)) in sheets  # and those of the file as before
    assert any(row["kind"] == "bar" and row["name"] == "Frame" and row["length_mm"] == 150 for row in rows)
