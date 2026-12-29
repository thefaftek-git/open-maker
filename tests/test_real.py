"""A design out of the real parts of a STEP file: that they are the same ones, in their places, and that joints and collisions are right."""

from __future__ import annotations

import importlib.util
import re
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
from open_maker.engine import Drawing, box, reading
from open_maker.engine.errors import MakerError
from open_maker.engine.native import Native
from open_maker.engine.program import files_in, validate_source
from open_maker.parts import apart, named, poses, turn

scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

pytestmark = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")


def make(file: Path) -> None:
    """A frame with a post at its right end, an arm that lies on it at z = 20 and turns about x = 0, y = 0, a pin in both of them, and two feet."""

    from build123d import Align, Box, Color, Compound, Cylinder, Pos, export_step

    low = (Align.CENTER, Align.CENTER, Align.MIN)
    frame = Pos(0, 0, 0) * Box(200, 200, 10, align=low) - Cylinder(4, 10, align=low) + Pos(0, 80, 10) * Box(20, 20, 30, align=low)
    arm = Pos(40, 0, 20) * Box(100, 10, 10, align=low) - Pos(0, 0, 20) * Cylinder(4, 10, align=low)
    pin = Cylinder(4, 40, align=low)
    foot = Cylinder(5, 5, align=low)
    frame.label, arm.label, pin.label = "Frame [1]", "Arm", "Pivot pin"
    frame.color, arm.color = Color(1, 0, 0), Color(0, 0, 1)
    feet = []
    for x in (-90, 90):
        one = Pos(x, -90, -5) * foot
        one.label = "Foot"
        feet.append(one)
    mover = Compound(label="Mover", children=[arm, pin])
    export_step(Compound(label="Rig", children=[frame, mover, *feet]), str(file))


@pytest.fixture(scope="module")
def engine() -> Iterator[Native]:
    one = Native()
    yield one
    one.close()


@pytest.fixture(scope="module")
def rig(tmp_path_factory: pytest.TempPathFactory) -> Path:
    file = tmp_path_factory.mktemp("rig") / "rig.step"
    make(file)
    return file


@pytest.fixture
def made(tmp_path: Path, rig: Path) -> tuple[Designs, Design]:
    designs = Designs(tmp_path / "designs", b"k" * 32)
    design = designs.new("Rig")
    place = design.folder / "files" / "0123456789ab"
    place.mkdir(parents=True)
    shutil.copy(rig, place / "Rig 1.step")
    brought.Item(place.name, "Rig 1.step", "model", file="Rig 1.step", place=place).keep()
    return designs, design


def program(body: str) -> str:
    return f'from build123d import *\nPARAMS = {{}}\n\n\ndef build(p):\n    rig = step("Rig 1.step")\n{"".join(f"    {line}{chr(10)}" for line in body.splitlines())}'


def drawn(engine: Native, design: Design, body: str) -> Drawing:
    return engine.draw(program(body), None, files=brought.files_of(design))


def box_of(part: named.Part) -> list[float]:
    return np.round(np.concatenate([edge(axis=0) for edge in (np.asarray(part.triangles).reshape(-1, 3).min, np.asarray(part.triangles).reshape(-1, 3).max)]), 2).tolist()


JOINT = '"bends": {"round": rig.only("Pivot pin").axis(), "from": 0, "to": 180, "label": "Arm"}'


def test_the_parts_are_there_with_their_places_and_colours(engine: Native, made: tuple[Designs, Design]) -> None:
    designs, design = made
    drawing = drawn(engine, design, 'arm = rig.only("arm")\nreturn {"Rest": rig.without(arm), "Arm": arm}')
    rest, arm = drawing.parts
    assert box_of(arm) == [-10, -5, 20, 90, 5, 30] and box_of(rest) == [-100, -100, -5, 100, 100, 40]
    assert [one["name"] for one in rest.real] == ["Frame [1]", "Pivot pin", "Foot", "Foot"] and arm.painted[0][0] == "#0000ff" and rest.painted[0][0] == "#ff0000"
    assert drawing.notes == ()
    version = designs.add(design, drawing, "x")
    again = designs.version(design, version.number)
    assert again.parts[1]["colours"] == [["#0000ff", len(arm.triangles)]] and again.with_real[1]["real"][0]["name"] == "Arm"
    twin = designs.duplicate(design)
    assert drawn(engine, twin, "return rig").triangles  # its files went along


def test_whatever_is_left_out_or_there_twice_is_said(engine: Native, made: tuple[Designs, Design]) -> None:
    notes = drawn(engine, made[1], 'return {"A": rig.only("Mover"), "B": rig.only("Arm")}').notes
    assert "3 of the 5 parts in Rig 1.step are not in this design: Frame [1], Foot." in notes and "1 parts of Rig 1.step are in it more than once: Arm." in notes


def test_ways_to_choose(engine: Native, made: tuple[Designs, Design]) -> None:
    body = """left, right = rig.only("Foot").copies()
one = rig.inside((None, None, -10), (0, None, 0))
return {"Left": left, "Right": right.moved(Pos(0, 0, 100)), "Same": one, "Frame": rig.only("Frame [1]"), "By number": rig.only("P2"), "Turned": Pos(0, 0, 50) * Rot(0, 0, 90) * rig.only("Arm")}"""
    parts = {part.name: part for part in drawn(engine, made[1], body).parts}
    assert box_of(parts["Left"]) == box_of(parts["Same"]) == [-95, -95, -5, -85, -85, 0]
    assert box_of(parts["Right"]) == [85, -95, 95, 95, -85, 100]
    assert box_of(parts["Turned"]) == [-5, -10, 70, 5, 90, 80]


@pytest.mark.parametrize(
    ("body", "says"),
    [
        ('return rig.only("Arn")', "Nothing in \"Rig 1.step\" is called \"Arn\". Close to it: 'Arm'"),
        ('return step("Other.step")', "This design has no STEP file \"Other.step\". It has \"Rig 1.step\""),
        ('return {"A": rig.only("Arm"), "B": {"shape": rig.only("Mover"), "bends": {"round": [(0, 0, 0), (0, 0, 1)], "with": "A"}}}', "with has to be the name of another part that has a joint"),
        ('return {"A": rig.only("Arm"), "B": {"shape": rig.only("Foot"), "slides": {"along": [(0, 0, 0), (0, 0, 1)], "from": 5, "to": 9}}}', "0 has to lie between"),
        ('return 5 * rig', "moved by a Location"),
    ],
)
def test_what_is_wrong_is_said(engine: Native, made: tuple[Designs, Design], body: str, says: str) -> None:
    with pytest.raises(MakerError) as wrong:
        drawn(engine, made[1], body)
    assert says in f"{wrong.value} {wrong.value.traceback}"


def test_something_is_cut_out_of_a_real_part(engine: Native, made: tuple[Designs, Design]) -> None:
    drawing = drawn(engine, made[1], 'return {"Cut": rig.only("Frame*").shape - Pos(-60, 0, 0) * Box(20, 20, 50), "Mixed": [rig.only("Arm"), Pos(0, 0, 200) * Box(10, 10, 10)]}')
    cut, mixed = drawing.parts
    corners = np.asarray(cut.triangles)
    volume = abs(np.einsum("ij,ij->", corners[:, 0], np.cross(corners[:, 1], corners[:, 2]))) / 6
    assert volume == pytest.approx(200 * 200 * 10 - np.pi * 16 * 10 + 20 * 20 * 30 - 20 * 20 * 10, rel=1e-3)
    assert box_of(mixed) == [-10, -5, 20, 90, 5, 205] and not cut.is_real and mixed.is_real


def test_joints_drive_each_other(engine: Native, made: tuple[Designs, Design]) -> None:
    body = f"""return {{
    "Frame": rig.without("Mover", "Foot"), "Arm": {{"shape": rig.only("Arm"), "on": "Frame", {JOINT}}},
    "Pin": {{"shape": rig.only("Pivot pin"), "on": "Frame", "bends": {{"round": rig.only("Pivot pin").axis(), "with": "arm", "times": -2}}}},
    "Feet": {{"shape": rig.only("Foot"), "slides": {{"along": [(0, 0, 0), (0, 0, 3)], "with": "Pin", "times": 0.1}}}},
}}"""
    parts = drawn(engine, made[1], body).parts
    pin, feet = parts[2].bends, parts[3].bends
    assert pin and feet and (pin["from"], pin["to"]) == (-360, 0) and (feet["from"], feet["to"], feet["slides"]) == (-36, 0, True)
    angles = apart.together_with(parts, {1: 90.0})
    assert angles == {1: 90.0, 2: -180.0, 3: -18.0}
    there = apart.posed(parts, [np.asarray(part.triangles) for part in parts], angles)
    assert np.round(there[1].reshape(-1, 3).min(axis=0), 3).tolist() == [-5, -10, 20] and round(there[3][..., 2].min(), 3) == -23
    about = named.posed(named.kept(parts), {"Arm": 45.0})
    assert [one["bends"]["at"] for one in about if one["bends"]] == [45, -90, -9]


def checked(designs: Designs, design: Design, version: Version) -> dict[str, dict[str, str]]:
    return {row["label"]: row for row in turn.rows(designs, design, version)}


def test_collisions_are_found_where_they_are(engine: Native, made: tuple[Designs, Design]) -> None:
    """The arm is 10 wide and 90 long, and the post begins at y = 70 and x = 10. Its side meets the post's corner at asin or so: worked out below."""

    designs, design = made
    free = checked(designs, design, designs.add(design, drawn(engine, design, f'return {{"Frame": rig.without("Arm"), "Arm": {{"shape": rig.only("Arm"), "on": "Frame", {JOINT.replace("180", "60")}}}}}'), "x"))
    assert free["Parts in the same place"]["status"] == "good" and free["Arm moves"]["status"] == "good"
    hits = checked(designs, design, designs.add(design, drawn(engine, design, f'return {{"Frame": rig.without("Arm"), "Arm": {{"shape": rig.only("Arm"), "on": "Frame", {JOINT}}}}}'), "x"))["Arm moves"]
    # The left side of the arm, 5 away from its middle line, comes to the corner (10, 70) of the post
    angle = np.degrees(np.arctan2(70, 10) - np.arcsin(5 / np.hypot(10, 70)))
    until, at = (float(one) for one in re.search(r"free until ([\d.]+)°, and at ([\d.]+)°", hits["says"]).groups())
    assert hits["status"] == "look" and until - 0.5 <= angle <= at + 0.5 and at - until < 1.1 and "“Arm” in Arm and “Frame [1]” in Frame" in hits["says"]


def test_how_much_two_parts_have_in_common(engine: Native, made: tuple[Designs, Design]) -> None:
    designs, design = made
    rows = checked(designs, design, designs.add(design, drawn(engine, design, 'return {"Rest": rig.without("Arm"), "Arm": rig.only("Arm").moved(Pos(0, 0, -12))}'), "x"))
    # 2 mm deep in the frame, 100 x 10, without the hole of the pin. That is at one end, so the middle is 40 * 1000 / (1000 - 50)
    said = rows["Parts in the same place"]["says"]
    assert f"{(100 * 10 - np.pi * 16) * 2:.3g} mm³ at (42, 0, 9)" in said and "1 pairs of the 5 parts" in said


def test_a_program_says_which_files_it_takes() -> None:
    assert files_in('def build(p):\n    a = step("A.step")\n    return a + step(b)') == ["A.step"]
    with pytest.raises(MakerError):
        validate_source("PARAMS = {}\ndef build(p):\n    return Box(1, 1, 1)")


def test_the_kernel_may_get_stuck_on_a_pair(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Then that one is left open, and the others are still answered."""

    asked = []

    def common(_files: object, pairs: list[tuple[int, object]]) -> tuple[dict[int, tuple[float, ...] | None], int | None]:
        asked.append([at for at, _ in pairs])
        return ({at: (float(at),) for at, _ in pairs if at < 2}, 2) if any(at == 2 for at, _ in pairs) else ({at: (float(at),) for at, _ in pairs}, None)

    monkeypatch.setattr(reading, "_common", common)
    assert reading.common_volumes({}, [None] * 5) == [(0.0,), (1.0,), None, (3.0,), (4.0,)] and asked == [[0, 1, 2, 3, 4], [3, 4]]


def test_a_step_file_of_it_is_an_assembly_again(engine: Native, made: tuple[Designs, Design], tmp_path: Path) -> None:
    """With the names, the colours and the places, and each part in it once. Something of one's own stands beside them."""

    body = 'return {"Rest": [rig.without("Arm"), Pos(0, 0, 100) * Box(10, 10, 10)], "Arm": Pos(0, 0, 7) * rig.only("Arm")}'
    file = tmp_path / "again.step"
    file.write_bytes(engine.step(program(body), None, "Again", brought.files_of(made[1])))
    shape = reading.model(file, "step", tmp_path / "real")
    assert (shape.low, shape.high) == (pytest.approx([-100, -100, -5]), pytest.approx([100, 100, 105]))
    tree = [line.strip() for line in shape.report.splitlines() if line.lstrip().startswith("- ")]
    assert any(line.startswith("- “Again”, assembly") for line in tree) and any(re.match(r"- P\d+ “Foot” × 2", line) for line in tree) and any(re.match(r"- P\d+ “Arm”: \(40, 0, 32\)", line) for line in tree)
    assert "colour #0000ff" in shape.report and "colour #ff0000" in shape.report


def test_parts_of_two_files_in_one_design(engine: Native, made: tuple[Designs, Design], rig: Path) -> None:
    place = made[1].folder / "files" / "ba9876543210"
    place.mkdir()
    shutil.copy(rig, place / "Rig 2.step")
    brought.Item(place.name, "Rig 2.step", "model", file="Rig 2.step", place=place).keep()
    whole, pin = drawn(engine, made[1], 'other = step("Rig 2.step")\nreturn {"Whole": [rig, Pos(500, 0, 0) * other.without("Pivot pin")], "Pin": Pos(500, 0, 0) * other.only("Pivot pin")}').parts
    assert box_of(whole) == [-100, -100, -5, 600, 100, 40] and len(whole.real) == 9 and pin.real[0]["file"] == "Rig 2.step"


LIFTED = """return {
    "Frame": rig.without("Mover"),
    "Lift": {"shape": rig.only("Pivot pin"), "on": "Frame", "slides": {"along": [(0, 0, 0), (0, 0, 1)], "from": 0, "to": 30, "at": 30, "label": "Lift"}},
    "Arm": {"shape": rig.only("Arm"), "on": "Lift", "bends": {"round": [(0, 0, 0), (0, 0, 1)], "from": 0, "to": 180, "label": "Arm"}},
}"""


def test_what_only_happens_when_two_joints_move_together(engine: Native, made: tuple[Designs, Design]) -> None:
    """Up on its lift the arm goes over the post, which ends at z = 40. Down there it runs into it, at the same angle as before."""

    designs, design = made
    rows = checked(designs, design, designs.add(design, drawn(engine, design, LIFTED), "x"))
    assert rows["Arm moves"]["status"] == rows["Lift moves"]["status"] == "good"
    assert rows["Joints moving together"]["status"] == "look" and "In 1 of the groups" in rows["Joints moving together"]["says"]
    (both,) = [row for row in rows.values() if row["id"].startswith("together-")]
    by_lift = {float(lift): (float(low), float(high)) for lift, low, high in re.findall(r"at ([\d.]+) mm from ([\d.]+) to ([\d.]+)°", both["says"])}
    assert both["label"] == "Arm, with Lift" and len(by_lift) == 7 and "“Arm” in Arm and “Frame [1]” in Frame" in both["says"]
    angle = np.degrees(np.arctan2(70, 10) - np.arcsin(5 / np.hypot(10, 70)))
    assert all(low == 0 and (abs(high - angle) < 1.5 if lift < 20 else high == 180) for lift, (low, high) in by_lift.items())


def test_joints_that_have_nothing_to_do_with_each_other_say_so(engine: Native, made: tuple[Designs, Design]) -> None:
    designs, design = made
    rows = checked(designs, design, designs.add(design, drawn(engine, design, LIFTED.replace('"to": 180', '"to": 60')), "x"))
    assert rows["Joints moving together"]["status"] == "good" and not any(row["id"].startswith("together-") for row in rows.values())


CORD = """return {
    "Frame": rig.without("Mover"), "Pin": {"shape": rig.only("Pivot pin"), "on": "Frame", "bends": {"round": [(0, 0, 0), (0, 0, 1)], "with": "Arm", "times": 2}},
    "Arm": {"shape": rig.only("Arm"), "on": "Frame", "bends": {"round": [(0, 0, 0), (0, 0, 1)], "from": 0, "to": 90, "label": "Arm"}},
    "Cord": {"thick": 1, "cord": {"through": [("frame", (0, -90, 25)), ("Arm", (90, -6, 25))], "stretches": 10MORE}},
}"""


def test_a_cord_follows_its_parts_and_says_how_long_it_has_to_be(engine: Native, made: tuple[Designs, Design]) -> None:
    designs, design = made
    drawing = drawn(engine, design, CORD.replace("MORE", ""))
    parts = drawing.parts
    assert parts[3].cord == {"through": [["Frame", [0, -90, 25]], ["Arm", [90, -6, 25]]], "stretches": 10}
    there = apart.posed(parts, [np.asarray(part.triangles) for part in parts], {2: 90.0})[3].reshape(-1, 3)
    assert np.round([there.min(axis=0), there.max(axis=0)]).tolist() == [[-0, -90, 24], [6, 90, 26]] or np.abs(there.max(axis=0) - [6.5, 90, 25.5]).max() < 0.6
    drawn_long, most = np.hypot(90, 84), np.hypot(6, 180)
    version = designs.add(design, drawing, "x")
    assert designs.version(design, version.number).parts[3]["cord"]["stretches"] == 10  # it is kept
    row = checked(designs, design, version)["Cord: long enough"]
    assert row["status"] == "look" and f"needs the most at Arm 90°: {most:.4g} mm, {most - drawn_long:.3g} mm more" in row["says"]
    # A drum that pays it out: 180 degrees of the pin give half of its 130 mm
    paid = drawn(engine, design, CORD.replace("MORE", ', "winds": {"on": "Pin", "mm": -130}'))
    assert checked(designs, design, designs.add(design, paid, "x"))["Cord: long enough"]["status"] == "good"


@pytest.mark.parametrize(
    ("old", "new", "says"),
    [
        ('("frame", (0, -90, 25))', '("Fram", (0, -90, 25))', "there is no part “Fram” to hold it"),
        ('"thick": 1,', '"thick": 1, "on": "Frame",', "takes no on, bends, slides or opens"),
        ("10MORE", '10, "winds": {"on": "Frame", "mm": 5}', "turns by a joint of its own"),
        ('("Arm", (90, -6, 25))', '("Arm", (0, -90, 25))', "different points"),
    ],
)
def test_what_is_wrong_with_a_cord_is_said(engine: Native, made: tuple[Designs, Design], old: str, new: str, says: str) -> None:
    with pytest.raises(MakerError) as wrong:
        drawn(engine, made[1], CORD.replace(old, new).replace("MORE", ""))
    assert says in f"{wrong.value} {wrong.value.traceback}"


def test_a_cord_that_would_go_through_a_part_is_seen(engine: Native, made: tuple[Designs, Design]) -> None:
    """From the front edge to the tip of the arm. Once that points to the back, the post stands between them."""

    designs, design = made
    body = CORD.replace("(0, -90, 25)", "(0, 60, 35)").replace("(90, -6, 25)", "(90, 6, 35)").replace('"to": 90', '"to": 180').replace("MORE", "")
    rows = checked(designs, design, designs.add(design, drawn(engine, design, body.replace("(0, 60, 35)", "(60, 95, 35)")), "x"))
    assert rows["Cord: the way is free"]["status"] == "look" and "“Frame [1]” in Frame" in rows["Cord: the way is free"]["says"]


def gear(teeth: int, module: float):  # noqa: ANN201
    from build123d import Box, Cylinder, Pos, Rot

    root, tip = module * (teeth - 2.5) / 2, module * (teeth + 2) / 2
    whole = Cylinder(root, 6)
    for at in range(teeth):
        whole += Rot(0, 0, 360 * at / teeth) * Pos((root + tip) / 2 - 0.2, 0, 0) * Box(tip - root + 0.4, module * 1.4, 6)
    return whole - Cylinder(3, 6)


def test_teeth_are_counted_and_who_drives_whom(tmp_path: Path) -> None:
    from build123d import Compound, Cylinder, Pos, Rot, export_step

    small, large, far = gear(12, 2), Pos(36, 0, 0) * Rot(0, 0, 7.5) * gear(24, 2), Pos(-150, 0, 0) * gear(18, 2)
    plate = Pos(0, 0, 40) * (Cylinder(30, 5) - sum((Rot(0, 0, 36 * at) * Pos(22, 0, 0) * Cylinder(2, 5) for at in range(1, 10)), Pos(22, 0, 0) * Cylinder(2, 5)))
    for shape, name in ((small, "Pinion"), (large, "Wheel"), (far, "Sprocket"), (plate, "Plate with ten holes")):
        shape.label = name
    export_step(Compound(label="Gears", children=[small, large, far, plate]), str(tmp_path / "gears.step"))
    report = reading.model(tmp_path / "gears.step", "step", tmp_path / "real").report
    said = report[report.index("2b. WHAT") : report.index("3. THE PARTS")]
    assert "“Pinion” has 12 teeth" in said and "“Wheel” has 24 teeth" in said and "“Sprocket” has 18 teeth" in said and "ten holes" not in said
    assert re.search(r"P1 \(12 teeth\) and P2 \(24 teeth\), 36 apart, touch each other like gears.*one turn of P1 is 0\.5 turns of P2", said)
    assert re.search(r"P1 \(12 teeth\) and P3 \(18 teeth\), 150 apart, lie in one plane", said)


def test_the_line_of_a_cord(engine: Native, made: tuple[Designs, Design], tmp_path: Path) -> None:
    from build123d import Align, Compound, Cylinder, Plane, export_step

    through = [(0.0, 0.0, 0.0), (50.0, 0.0, 0.0), (50.0, 40.0, 0.0), (50.0, 40.0, 30.0)]
    pieces = [Plane(origin=a, z_dir=tuple(q - p for p, q in zip(a, b, strict=True))) * Cylinder(1, sum(abs(q - p) for p, q in zip(a, b, strict=True)), align=(Align.CENTER, Align.CENTER, Align.MIN)) for a, b in ((through[1], through[0]), (through[2], through[3]), (through[1], through[2]))]
    cord = Compound(pieces)
    cord.label = "Cord"
    place = made[1].folder / "files" / "ba9876543210"
    place.mkdir()
    export_step(cord, str(place / "Cord.step"))
    brought.Item(place.name, "Cord.step", "model", file="Cord.step", place=place).keep()
    body = 'cord = step("Cord.step")\nline = cord.line()\nline = line if line[0][0] < 1 else line[::-1]\nreturn {"Frame": rig, **{f"At {number}": Pos(*point) * Box(1, 1, 1) for number, point in enumerate(line)}, "Cord": cord}'
    parts = drawn(engine, made[1], body).parts
    assert [np.round(np.asarray(part.triangles).reshape(-1, 3).mean(axis=0) * 2).tolist() for part in parts if part.name.startswith("At")] and [[round((a + b) / 2, 2) for a, b in zip(box_of(part)[:3], box_of(part)[3:], strict=True)] for part in parts if part.name.startswith("At")] == [list(point) for point in through]


def linked(engine: Native, design: Design, pin: str) -> tuple[named.Part, ...]:
    body = f"""return {{
    "Frame": rig.without("Mover", "Foot"), "Arm": {{"shape": rig.only("Arm"), "on": "Frame", {JOINT}}},
    "Feet": {{"shape": rig.only("Foot"), "slides": {{"along": [(0, 0, 0), (0, 0, 1)], "from": -10, "to": 20, "at": 5}}}},
    "Pin": {{"shape": rig.only("Pivot pin"), "on": "Frame", "bends": {{"round": [(0, 0, 0), (0, 0, 1)], {pin}}}}},
}}"""
    return drawn(engine, design, body).parts


def test_a_joint_follows_several_others_and_along_points(engine: Native, made: tuple[Designs, Design]) -> None:
    """As a wing does that is at its stop long before the arm is, and a belt on an arm that turns its wheel as well."""

    parts = linked(engine, made[1], '"with": [("Arm", [(0, 0), (30, 60), (180, 60)]), ("feet", -2)]')
    pin = parts[3].bends
    assert pin and pin["with"] == [["Arm", [[0, 0], [30, 60], [180, 60]]], ["Feet", -2]] and (pin["from"], pin["to"], pin["at"]) == (-40, 80, -10)
    assert [apart.together_with(parts, {1: arm, 2: 1.0})[3] for arm in (15.0, 30.0, 100.0)] == [28, 58, 58]
    about = named.kept(parts)
    assert [one["bends"]["at"] for one in named.posed(about, {"Arm": 15.0}) if one["bends"]] == [15, 5, 20]  # the feet stay where they are
    assert named.again(about)[3]["bends"] == pin  # it is kept
    assert poses.between(parts)[0, 3] == {1, 2} and poses.leads(parts)[3] == {1, 2}


@pytest.mark.parametrize(
    ("pin", "says"),
    [
        ('"with": "Arm", "times": [(0, 1), (30, 60)]', "have to go through (0, 0)"),
        ('"with": "Arm", "times": [(0, 0), (30, 60), (20, 5)]', "from the smallest place"),
        ('"with": [("Arm", 1), ("arm", 2)]', "drives it twice"),
        ('"with": [("Arm", 1), ("Pin", 2)]', "with has to be the name of another part"),
        ('"with": [("Arm", 1)], "times": 2', "without times"),
    ],
)
def test_what_is_wrong_with_what_a_joint_follows(engine: Native, made: tuple[Designs, Design], pin: str, says: str) -> None:
    with pytest.raises(MakerError) as wrong:
        linked(engine, made[1], pin)
    assert says in f"{wrong.value}"


def test_joints_that_go_round_in_a_circle_are_seen() -> None:
    joints = {"A": {"with": [["B", 1.0], ["C", 1.0]]}, "B": {"with": "A", "times": 2.0}, "C": {}}
    assert named.drivers(joints, "A") == frozenset() and named.drivers(joints, "C") == {"C"}


def quick() -> tuple[Any, Any]:
    sys.path[:0] = [str(Path(named.__file__).parent), str(reading.SCRIPTS)]
    try:
        import rays

        spec = importlib.util.spec_from_file_location("clash_in_the_box", reading.SCRIPTS / "clash.py")
        inside = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(inside)  # type: ignore[union-attr]
    finally:
        del sys.path[:2]
    return inside, rays


def block(low: tuple[float, ...], high: tuple[float, ...]) -> np.ndarray:
    corners = np.array([[(low, high)[number >> axis & 1][axis] for axis in range(3)] for number in range(8)], dtype=float)
    return corners[[(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]]


def test_the_quick_look_before_a_cut() -> None:
    """It may send too much on to the exact cut, but never leave out what is really in the same place."""

    inside, rays = quick()
    plate, small = block((0, 0, 0), (100, 60, 2)), block((40, 20, 0.5), (45, 25, 1.5))
    assert inside._closed(plate) and not inside._closed(plate[:-1])
    assert inside._may_meet(rays, plate, small, 0.25) and inside._may_meet(rays, small, plate, 0.25)  # it lies all inside
    ring = np.concatenate([block((0, 0, 0), (100, 10, 20)), block((0, 50, 0), (100, 60, 20)), block((0, 10, 0), (10, 50, 20)), block((90, 10, 0), (100, 50, 20))])
    assert not inside._may_meet(rays, ring, block((30, 20, 5), (60, 40, 15)), 0.25)  # in the middle of a ring there is nothing
    assert inside._may_meet(rays, ring, block((30, 20, 5), (60, 40, 15)), 0.25, (False, True))  # with a hole in it nobody knows, so it is cut
    assert not inside._may_meet(rays, plate, block((20, 20, 1.9), (30, 30, 9)), 0.25)  # a touch
    assert inside._may_meet(rays, plate, block((20, 20, 1.5), (30, 30, 9)), 0.25)




def test_what_is_there_at_one_place_alone_is_no_hit(engine: Native, made: tuple[Designs, Design], monkeypatch: pytest.MonkeyPatch) -> None:
    """The kernel is made to find 80 mm³ wherever it is asked first, and to say the truth from then on. Only the real hit is left."""

    really, asked = reading.common_volumes, []

    def wrong_at_first(files: Any, pairs: Any) -> list[Any]:
        asked.append(len(pairs))
        true = really(files, pairs)
        return [(80.0, *one[1:]) if one and pair[3] and len(asked) == 1 else one for pair, one in zip(pairs, true, strict=True)]

    monkeypatch.setattr(reading, "common_volumes", wrong_at_first)
    designs, design = made
    row = checked(designs, design, designs.add(design, drawn(engine, design, f'return {{"Frame": rig.without("Arm"), "Arm": {{"shape": rig.only("Arm"), "on": "Frame", {JOINT}}}}}'), "x"))["Arm moves"]
    assert float(re.search(r"free until ([\d.]+)°", row["says"])[1]) == pytest.approx(77.8, abs=1) and "Pivot pin" not in row["says"]  # type: ignore[index]
    assert len(asked) > 1


@pytest.mark.parametrize(
    ("answers", "unsure", "mm3"),
    [
        ([None, 0.0, 0.0, 0.0], False, None),  # no answer at one single place: it is free beside it
        ([None, 9.0, 8.0, 9.5], False, 8.0),  # and here it isn't
        ([None, None, 0.0, 0.0], False, None),
        ([None, None, None, 0.0], True, None),  # one answer is not enough to go by
        ([None, None, None, None], True, None),
        ([9.0, 9.0, 0.0, 9.0], False, None),  # wrong at one place alone, as before
        ([9.0, 9.0, 8.0, None], False, 9.0),
    ],
)
def test_a_place_without_an_answer_is_asked_for_again_a_hair_beside_it(monkeypatch, answers, unsure, mm3):
    from open_maker.parts import clash

    box = np.array([[[0, 0, 0], [10, 0, 0], [0, 10, 10]]], dtype=float)
    pieces = [clash.Piece(whose, name, box, np.zeros(3), np.full(3, 10.0), np.eye(4), "a.step", whose) for whose, name in enumerate("ab")]
    exact = clash._Exact(pieces, lambda name: name)
    left = list(answers)
    monkeypatch.setattr(clash.reading, "common_volumes", lambda files, asked: [None if (one := left.pop(0)) is None else (one, 1.0, 2.0, 3.0) for _ in asked])

    def look(by):
        stands = np.stack([np.eye(4), np.eye(4)])
        stands[1, 0, 3] = 5 + by
        return stands

    [found] = exact.each([(look, np.stack([np.eye(4), np.eye(4)]))])

    assert bool(exact.unsure) is unsure
    assert found == ({} if mm3 is None else {(0, 1): mm3})
    assert not left
