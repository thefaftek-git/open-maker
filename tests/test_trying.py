"""Trials of a machine against what one works out by hand, through the locked box as open maker does it. In mm, grams and seconds."""

from __future__ import annotations

import io
import json
import math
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
from open_maker.engine import box
from open_maker.engine.errors import MakerError
from open_maker.engine.native import Native
from open_maker.made import kept as materials
from open_maker.made.weigh import weighed
from open_maker.parts import apart
from open_maker.trying import heavy, kept, page, tool, work
from open_maker.trying.said import read

# As `box/run_design.py` does it: the drawing library would look for a machine-learning library that nobody needs here.
scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

if box.why_not() is None:
    pytest.importorskip("mujoco", reason="needs mujoco-core")
needs_box = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")
G = 9.81
SAID = {"title": "A trial", "says": "Something moves."}
ARM_KG = 400 * 20 * 20 * 2.7e-6

CODE = '''from build123d import *
PARAMS = {}


def build(p):
    all = step("machine.step")
    def one(name):
        return all.only(name)
    return {
        "Base": one("Base"),
        "Arm": {"shape": one("Arm"), "on": "Base", "bends": {"label": "Lift", "round": [(0, 0, 300), (0, -1, 300)], "from": -90, "to": 90}},
        "Hand": {"shape": one("Hand"), "on": "Arm", "bends": {"round": [(400, 0, 300), (400, -1, 300)], "with": "Arm", "times": -1}},
        "Motor": {"shape": one("Motor"), "on": "Base", "bends": {"round": [(0, 200, 300), (0, 199, 300)], "from": 0, "to": 3600}},
        "Wheel": {"shape": one("Wheel"), "on": "Base", "bends": {"round": [(0, 300, 300), (0, 299, 300)], "with": "Motor", "times": 0.01}},
        "Cam": {"shape": one("Cam"), "on": "Base", "bends": {"round": [(0, 400, 300), (0, 399, 300)], "with": [("Arm", [(-90, 0), (0, 0), (30, 40), (90, 40)])]}},
        "Cup": one("Cup"),
    }
'''


def make(file: Path) -> None:
    from build123d import Box, Compound, Cylinder, Plane, Pos, Rot, export_step, mirror

    cup = Pos(0, 0, 50) * Box(200, 200, 100) - Pos(0, 0, 60) * Box(180, 180, 100) - Pos(-95, 0, 60) * Box(20, 180, 100)  # open above, and to the left
    named = {
        "Base": Pos(-150, 0, 5) * Box(200, 100, 10),
        "Arm": Pos(200, 0, 300) * Box(400, 20, 20),
        "Hand": Pos(425, 0, 300) * Box(50, 20, 20),
        "Motor": Pos(0, 200, 300) * Rot(90, 0, 0) * Cylinder(20, 20),
        "Wheel": Pos(0, 300, 300) * Rot(90, 0, 0) * Cylinder(50, 20),
        "Cam": Pos(0, 400, 300) * Rot(90, 0, 0) * Cylinder(30, 20),
        "Cup": Pos(1000, 0, 0) * mirror(cup, Plane.YZ),
    }
    for name, one in named.items():
        one.label = name
    export_step(Compound(label="Machine", children=list(named.values())), str(file))


Machine = tuple[Designs, Design, Version]


@pytest.fixture(scope="module")
def machine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Machine]:
    folder = tmp_path_factory.mktemp("trying")
    make(folder / "machine.step")
    designs = Designs(folder / "designs", b"k" * 32)
    design = designs.new("Machine")
    place = design.folder / "files" / "0123456789ab"
    place.mkdir(parents=True)
    shutil.copy(folder / "machine.step", place / "machine.step")
    brought.Item(place.name, "machine.step", "model", file="machine.step", place=place).keep()
    engine = Native()
    try:
        version = designs.add(design, engine.draw(CODE, None, files=brought.files_of(design)), "x")
    finally:
        engine.close()
    materials.keep(designs, design, 1, [{"parts": ["*"], "material": "6061-T6 aluminum", "g_cm3": 2.7, "grams": None, "together": None, "how": "sheet", "sure": True, "from": ""}])
    yield designs, design, version


def run(machine: Machine, **asked: Any) -> dict[str, Any]:
    return work.attempt(*machine, read({**SAID, "seconds": 1, **asked}))


def played(machine: Machine, trial: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """What the page gets, read as the page reads it."""

    kind, body, _ = page.answer(machine[0], f"/api/designs/{machine[1].id}/1/trials/{trial['id']}.bin") or ("", b"", {})
    frames, parts, things, zero = (int(one) for one in np.frombuffer(body, "<u4", 4))
    assert kind == "application/octet-stream" and zero == 0 and parts == 7 and frames == trial["frames"]
    assert len(body) == 16 + 4 * frames * (8 + parts + 7 * things)
    times, whole, joints, its = np.split(np.frombuffer(body, "<f4", offset=16), np.cumsum([frames, 7 * frames, parts * frames]))
    return times, whole.reshape(frames, 7), joints.reshape(frames, parts), its.reshape(frames, things, 7)


@needs_box
def test_a_motor_needs_the_torque_that_the_arm_weighs(machine: Machine) -> None:
    levels = ARM_KG * G * 0.2 + ARM_KG / 8 * G * 0.4  # the hand hangs from the end of it, and stays level
    found = run(machine, drives=[{"joint": "Lift", "to": [[0, 0], [1, 0]]}], wants=[{"kind": "reaches", "joint": "Arm", "at": 0, "within": 0.1}])
    drive = found["drives"][0]
    assert drive["joint"] == "Lift" and drive["peak"] == pytest.approx(levels, rel=0.02) and drive["unit"] == "N·m" and drive["allowed"] is None and drive["reached"]
    assert found["verdict"] == "works" and found["why"] == "Arm reached 0.0."
    weak = run(machine, drives=[{"joint": "Arm", "to": 60, "most": 0.8 * levels}], wants=[{"kind": "reaches", "joint": "Arm", "at": 60}])
    assert weak["verdict"] == "fails" and weak["joints"]["Arm"] < -1 and not weak["drives"][0]["reached"] and weak["drives"][0]["peak"] == pytest.approx(0.8 * levels, rel=1e-3)
    strong = run(machine, drives=[{"joint": "Arm", "to": 60, "most": 2 * levels}], seconds=1.2)
    assert strong["verdict"] == "seen" and strong["joints"] == pytest.approx({"Arm": 60, "Hand": -60, "Motor": 0, "Wheel": 0, "Cam": 40}, abs=0.3)
    # Between two moments the hand follows its gear, and the cam its curve.
    times, whole, joints, _ = played(machine, strong)
    assert np.allclose(np.diff(times), 1 / 60, atol=6e-4) and np.allclose(whole, [0, 0, 0, 1, 0, 0, 0], atol=1e-4)
    assert np.allclose(joints[:, 2], -joints[:, 1], atol=0.2) and np.allclose(joints[:, 5], np.interp(joints[:, 1], [0, 30], [0, 40]), atol=0.6)


@needs_box
def test_gears_carry_the_weight_of_a_wheel_back_to_the_motor(machine: Machine) -> None:
    drive = {"joint": "Motor", "speed": [[0, 0], [0.01, 36000]], "most": 0.02}
    found = run(machine, drives=[drive], seconds=0.5)
    _, _, joints, _ = played(machine, found)
    motor, wheel = (math.pi * r * r * 20 * 2.7e-6 * (r / 1000) ** 2 / 2 for r in (20, 50))
    assert found["joints"]["Wheel"] == pytest.approx(found["joints"]["Motor"] / 100, rel=0.01)
    assert math.radians(joints[-1, 3]) == pytest.approx(0.5 * 0.02 / (motor + wheel / 100**2 + 1e-6) * 0.5**2, rel=0.03)
    # The same motor gets weaker the faster it turns, and never faster than it can.
    slower = run(machine, drives=[{**drive, "most": 0.2, "fastest": 7200}], seconds=1)
    _, _, joints, _ = played(machine, slower)
    assert np.diff(joints[:, 3])[-1] * 60 == pytest.approx(7200, rel=0.02) and not slower["drives"][0]["reached"]


@needs_box
def test_a_loose_arm_comes_to_rest_on_its_spring(machine: Machine) -> None:
    found = run(machine, loose=[{"joint": "Arm", "spring": 0.5, "rest": 0, "damping": 0.004}], seconds=5)
    turns = lambda at: ARM_KG * G * 0.2 * math.cos(at) + ARM_KG / 8 * G * 0.4 * math.cos(at)  # noqa: E731
    at = next(one for one in np.linspace(0, -30, 30001) if -one * 0.5 >= turns(math.radians(one)))
    assert found["joints"]["Arm"] == pytest.approx(at, abs=0.05) and found["swung"][0]["from"] < at - 0.5 and found["swung"][0]["to"] == 0


BALL = {"name": "Ball", "shape": "ball", "size": 80, "grams": 200, "at": [500, 0, 40], "grip": 1, "rolls": 0}


@needs_box
def test_a_ball_falls_and_rolls_as_it_should(machine: Machine) -> None:
    found = run(machine, things=[{**BALL, "at": [500, -300, 1500]}], seconds=0.5)
    assert found["ground"] == 0 and run(machine, ground=False)["ground"] is None and run(machine, ground={"z": -20})["ground"] == -20
    assert found["ends"][0]["at"] == pytest.approx([500, -300, 1500 - G / 2 * 0.25 * 1000], abs=3) and not found["marks"]
    for hollow, share in ((False, 5 / 7), (True, 3 / 5)):  # pushed without turning, it slides until it rolls
        found = run(machine, things=[{**BALL, "at": [500, -300, 40], "speed": [700, 0, 0], "hollow": hollow}], ground={"grip": 1}, seconds=0.6)
        _, _, _, its = played(machine, found)
        assert (its[-1, 0, 0] - its[-7, 0, 0]) * 10 == pytest.approx(700 * share, rel=0.03)


@needs_box
def test_things_meet_the_true_shape_with_its_hollows(machine: Machine) -> None:
    """The cup is open to the right, since the file has it as in a mirror. A ball rolls in from there, and from the left it meets a wall."""

    inside = {"kind": "ends_in", "thing": "Ball", "low": [905, -90, 10], "high": [1090, 90, 90]}
    into = run(machine, title="From the right", things=[{**BALL, "at": [1200, 0, 51], "speed": [-900, 0, 0], "rolls": 0.1}], wants=[inside], seconds=1.5)
    assert into["verdict"] == "works", into
    assert [one["says"] for one in into["marks"]].count("Ball touches Cup") == 1
    against = run(machine, title="From the left", things=[{**BALL, "at": [800, 0, 40], "speed": [900, 0, 0], "rolls": 0.1}], wants=[inside], seconds=1.5)
    assert against["verdict"] == "fails" and against["ends"][0]["at"][0] < 865 and "didn’t end where it should" in against["why"]
    above = run(machine, title="From above", things=[{**BALL, "at": [1000, 0, 200]}], wants=[inside, {"kind": "softly", "thing": "Ball", "most_n": 1}], seconds=1)
    assert above["verdict"] == "fails" and above["ends"][0]["at"][2] == pytest.approx(50, abs=1) and above["why"].startswith("The hardest knock on Ball was")
    # The split shapes lie beside the version, so nobody has to split them again.
    assert (machine[1].folder / "1" / "hulls.npz").is_file() and into["took"] > 0
    stuck = run(machine, title="In the wall", things=[{**BALL, "at": [905, 0, 50]}], seconds=0.1)
    assert any("deep inside Cup" in note for note in stuck["notes"]) and any("0.5 was taken" in note for note in stuck["notes"])


@needs_box
def test_a_base_drives_and_a_free_one_tips(machine: Machine) -> None:
    there = {"kind": "ends_in", "thing": "Ball", "low": [905, -90, 10], "high": [1090, 90, 90]}
    asked = {"base": {"kind": "drives", "plan": [[1, 300, 0, 0]]}, "things": [{**BALL, "shape": "box", "at": [1000, 0, 51]}], "seconds": 1.5}
    found = run(machine, **asked, wants=[there])  # it rides along in the cup, as the machine sees it
    _, whole, _, _ = played(machine, found)
    assert whole[-1] == pytest.approx([300, 0, 0, 1, 0, 0, 0], abs=0.5) and found["verdict"] == "works"
    assert run(machine, **asked, wants=[{**there, "room": True}])["verdict"] == "fails"
    # The arm reaches far beyond the base, and only the cup stands on the ground on that side: pushed up there, all of it tips.
    free = run(machine, base={"kind": "free"}, wants=[{"kind": "stays_upright"}])
    assert free["verdict"] == "works"
    tipped = run(machine, base={"kind": "free"}, pushes=[{"on": "Cup", "at": [1050, 0, 50], "force": [0, 0, 60]}], wants=[{"kind": "stays_upright"}])
    assert tipped["verdict"] == "fails" and "It leaned by up to" in tipped["why"]


@needs_box
def test_every_joint_turns_the_way_the_page_turns_it(machine: Machine) -> None:
    """A ball that lies on the arm goes where the arm goes, in the way that `apart` moves it."""

    found = run(machine, drives=[{"joint": "Arm", "to": [[0, 0], [1, 20]]}], things=[{**BALL, "shape": "box", "size": 40, "at": [100, 0, 330]}], seconds=1.2, surfaces=[{"parts": ["Arm"], "grip": 2}])
    parts = weighed(machine[1], machine[2], machine[0].triangles(machine[1], machine[2])).parts
    place = apart.places(parts, {1: found["joints"]["Arm"]})[1]
    assert found["ends"][0]["at"] == pytest.approx(list(place[:3, :3] @ [100, 0, 330] + place[:3, 3]), abs=4)


@needs_box
@pytest.mark.parametrize(
    ("asked", "says"),
    [
        ({"drives": [{"joint": "Lifd", "to": 5}]}, "No joint is called “Lifd”. There is “Lift”"),
        ({"drives": [{"joint": "Hand", "to": 5}]}, "“Hand” is driven by “Arm”"),
        ({"drives": [{"joint": "Arm", "to": 5}, {"joint": "Lift", "speed": 5}]}, "Two drives"),
        ({"drives": [{"joint": "Arm", "to": 5}], "loose": [{"joint": "Lift"}]}, "loose and driven"),
        ({"surfaces": [{"parts": ["Cop"], "grip": 1}]}, "No part is called “Cop”. There is “Cup”"),
        ({"wants": [{"kind": "ends_in", "thing": "Boll", "low": [0, 0, 0], "high": [1, 1, 1]}], "things": [BALL]}, "Nothing here is called “Boll”"),
        ({"pushes": [{"on": "Cup", "force": [0, 0, 1]}]}, "needs at"),
    ],
)
def test_what_can_not_be_tried_is_said_and_never_guessed(machine: Machine, asked: dict[str, Any], says: str) -> None:
    before = kept.written(machine[1], 1)
    with pytest.raises(MakerError, match=says):
        run(machine, **asked)
    assert kept.written(machine[1], 1) == before


@needs_box
def test_the_ai_hears_what_came_out_and_a_trial_is_kept_once(machine: Machine) -> None:
    asked = {"title": "Dropped", "says": "A ball falls.", "seconds": 0.6, "things": [{**BALL, "at": [1000, 0, 100]}], "drives": [{"joint": "Arm", "to": 10, "most": 9}]}
    for _ in range(2):
        says, line = tool.use(*machine, asked)
    assert says.startswith("It ran.") and "Lift: needed up to" in says and "Ball touches Cup" in says and "nobody has tried it for real" in says and line == "Tried “Dropped”: it ran"
    data = json.loads((page.answer(machine[0], f"/api/designs/{machine[1].id}/1/trials") or ("", b"{}"))[1])["data"]
    assert data["version"] == 1 and [one["title"] for one in data["trials"]].count("Dropped") == 1 and "asked" not in data["trials"][0]
    assert data["trials"][-1]["things"] == [{"name": "Ball", "shape": "ball", "size": [80, 80, 80], "grams": 200}]
    with pytest.raises(MakerError, match="no such trial"):
        page.answer(machine[0], f"/api/designs/{machine[1].id}/1/trials/999.bin")


@needs_box
def test_how_hard_a_part_is_to_turn(machine: Machine) -> None:
    found = weighed(machine[1], machine[2], machine[0].triangles(machine[1], machine[2]))
    arm, wheel = (heavy.of_each(found.parts, found.pieces)[at] for at in (1, 4))
    grams = 400 * 20 * 20 * 0.0027
    assert arm.grams == pytest.approx(grams) and arm.centre == pytest.approx([200, 0, 300]) and arm.guessed == 0
    assert np.diag(arm.inertia) == pytest.approx([grams * 800 / 12, grams * 160400 / 12, grams * 160400 / 12], rel=1e-4)
    assert wheel.inertia[1, 1] == pytest.approx(wheel.grams * 50**2 / 2, rel=0.03)


# Without the box


@pytest.mark.parametrize(
    ("asked", "says"),
    [
        ({"title": ""}, "Give it a title"),
        ({"seconds": 60}, "seconds is a number"),
        ({"drives": [{"joint": "Arm"}]}, "either to"),
        ({"drives": [{"joint": "Arm", "to": 5, "speed": 5}]}, "either to"),
        ({"drives": [{"joint": "Arm", "to": [[1, 0], [1, 5]]}]}, "each is later"),
        ({"drives": [{"joint": "Arm", "to": [[0, float("nan")]]}]}, "a list of up to"),
        ({"drives": [{"joint": "Arm", "speed": 5, "fastest": 9}]}, "fastest needs most"),
        ({"base": {"kind": "drives"}}, "needs a plan"),
        ({"base": {"kind": "held", "plan": [[0, 0, 0, 0]]}}, "needs a plan"),
        ({"things": [{**BALL, "size": [80, 90, 80]}]}, "isn't round"),
        ({"things": [BALL, BALL]}, "a name of its own"),
        ({"things": [{**BALL, "grams": 0}]}, "grams is a number"),
        ({"pushes": [{"on": "Ball", "force": [0, 0, 1], "from": 2, "to": 1}]}, "end after it begins"),
        ({"wants": [{"kind": "ends_in", "thing": "Ball", "low": [0, 0, 0], "high": [0, 1, 1]}]}, "from low to high"),
        ({"wants": [{"kind": "wins"}]}, "kind is one of"),
        ({"surfaces": [{"parts": [], "grip": 1}]}, "parts is a list"),
    ],
)
def test_a_trial_is_read_with_care(asked: dict[str, Any], says: str) -> None:
    with pytest.raises(MakerError, match=says):
        read({**SAID, "seconds": 1, **asked})


def test_what_could_go_either_way_is_said_first() -> None:
    assert work._why([(True, "In.")], [(True, "In.")]) == "In."
    assert work._why([(True, "In."), (True, "Up.")], [(False, "Out."), (True, "Up.")]) == "It could go either way. What you see: In. Up. Reckoned again with finer steps: Out."


def test_shapes_out_of_the_box_are_read_with_care() -> None:
    def file(**some: np.ndarray) -> bytes:
        content = io.BytesIO()
        np.savez(content, **some)
        return content.getvalue()

    points = np.zeros((8, 3), dtype=np.float32)
    good = kept.read_hulls(file(**{"hull-a": points, "ends-a": np.array([4, 8])}))
    assert good["a"][1].tolist() == [4, 8]
    for bad in ({"hull-a": points, "ends-a": np.array([4, 9])}, {"hull-a": points * np.nan, "ends-a": np.array([8])}, {"hull-a": points, "ends-a": np.array([1, 8])}, {"hull-a": points[:, :2], "ends-a": np.array([8])}):
        with pytest.raises(ValueError, match="hull-a"):
            kept.read_hulls(file(**bad))


# A machine that a program drew itself

DRAWN = '''from build123d import *
PARAMS = {"long": {"value": 400, "min": 200, "max": 600, "step": 50, "label": "Arm"}}


def build(p):
    return {
        "Base": Pos(-150, 0, 5) * Box(200, 100, 10),
        "Arm": {"shape": Pos(p["long"] / 2, 0, 300) * Box(p["long"], 20, 20), "on": "Base", "bends": {"label": "Lift", "round": [(0, 0, 300), (0, -1, 300)], "from": -90, "to": 90}},
    }
'''


@pytest.fixture(scope="module")
def drawn_machine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Machine]:
    designs = Designs(tmp_path_factory.mktemp("drawn-machine") / "designs", b"k" * 32)
    design = designs.new("Arm")
    engine = Native()
    try:
        version = designs.add(design, engine.draw(DRAWN, None), "x")
    finally:
        engine.close()
    materials.keep(designs, design, 1, [{"parts": ["*"], "material": "6061-T6 aluminum", "g_cm3": 2.7, "grams": None, "together": None, "how": "bar", "sure": True, "from": ""}])
    yield designs, design, version


@needs_box
def test_a_drawn_machine_is_tried_like_one_out_of_a_file(drawn_machine: Machine) -> None:
    found = run(drawn_machine, drives=[{"joint": "Lift", "to": [[0, 0], [1, 0]]}], wants=[{"kind": "reaches", "joint": "Arm", "at": 0, "within": 0.1}])
    drive = found["drives"][0]
    assert drive["peak"] == pytest.approx(ARM_KG * G * 0.2, rel=0.02) and drive["reached"] and found["verdict"] == "works"


# Wheels on the ground, and what stands on it

CART = '''from build123d import *
PARAMS = {"wheel": {"value": 80, "min": 40, "max": 120, "step": 10, "label": "Wheel"}}


def build(p):
    r = p["wheel"] / 2
    def wheel(x, y):
        return Pos(x, y, r) * Rot(90, 0, 0) * Cylinder(r, 20)
    def turns(x, y, **more):
        return {"shape": wheel(x, y), "on": "Chassis", "bends": {"round": [(x, y, r), (x, y + 1, r)], "from": 0, "to": 360, **more}}
    return {
        "Chassis": Pos(0, 0, r + 20) * Box(300, 180, 20),
        "Front left": turns(100, 110, label="Drive"),
        "Front right": turns(100, -110, **{"with": "Front left", "times": 1}),
        "Back left": turns(-100, 110, **{"with": "Front left", "times": 1}),
        "Back right": turns(-100, -110, **{"with": "Front left", "times": 1}),
    }
'''


@pytest.fixture(scope="module")
def cart(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Machine]:
    designs = Designs(tmp_path_factory.mktemp("cart") / "designs", b"k" * 32)
    design = designs.new("Cart")
    engine = Native()
    try:
        version = designs.add(design, engine.draw(CART, None), "x")
    finally:
        engine.close()
    materials.keep(designs, design, 1, [{"parts": ["*"], "material": "6061-T6 aluminum", "g_cm3": 2.7, "grams": None, "together": None, "how": "bar", "sure": True, "from": ""}])
    yield designs, design, version


def went(machine: Machine, trial: dict[str, Any]) -> np.ndarray:
    kind, body, _ = page.answer(machine[0], f"/api/designs/{machine[1].id}/1/trials/{trial['id']}.bin") or ("", b"", {})
    frames, parts, things, _zero = (int(one) for one in np.frombuffer(body, "<u4", 4))
    return np.frombuffer(body, "<f4", offset=16)[frames : frames + 7 * frames].reshape(frames, 7)


@needs_box
def test_wheels_drive_a_free_base_as_far_as_they_turn(cart: Machine) -> None:
    found = run(cart, seconds=2, base={"kind": "free"}, ground={"grip": 0.9}, surfaces=[{"parts": ["*"], "grip": 0.9}], drives=[{"joint": "Drive", "speed": 360}])
    whole = went(cart, found)
    assert whole[-1, 0] - whole[-61, 0] == pytest.approx(2 * np.pi * 40, rel=0.02)  # in its last second: once round with each wheel
    assert whole[-1, 0] > 400 and abs(whole[-1, 1]) < 5 and abs(whole[-1, 2]) < 1 and found["drives"][0]["reached"]


@needs_box
def test_a_free_base_climbs_a_sill_and_stops_at_a_wall(cart: Machine) -> None:
    same = {"seconds": 3, "base": {"kind": "free"}, "ground": {"grip": 0.9}, "surfaces": [{"parts": ["*"], "grip": 0.9}], "drives": [{"joint": "Drive", "speed": 360}], "wants": [{"kind": "base_reaches", "at": [680, 0], "within": 90}]}
    over = run(cart, things=[{"name": "Sill", "shape": "box", "size": [20, 400, 6], "at": [250, 0, 3], "fixed": True, "grip": 0.9}], **same)
    assert over["verdict"] == "works" and over["why"].startswith("The base ended 6") and over["found"][0].startswith("The base ended 6")
    stopped = run(cart, things=[{"name": "Wall", "shape": "box", "size": [20, 400, 200], "at": [250, 0, 100], "fixed": True}], **same)
    assert stopped["verdict"] == "fails" and went(cart, stopped)[-1, 0] < 105 and "not at (680, 0)" in stopped["why"]
    assert stopped["ends"] == [{"thing": "Wall", "at": [250.0, 0.0, 100.0]}]  # it stands where it stood


HANGS = {"name": "Weight", "shape": "box", "size": 40, "grams": 1000}


@needs_box
@pytest.mark.parametrize(
    ("kind", "begins", "more", "ends", "pulls"),
    [
        ("spring", 500, {"stiff": 0.5, "damping": 0.03}, 500 - 9.81 / 0.5, 9.81),  # it hangs as much lower as its weight stretches the spring
        ("elastic", 600, {"stiff": 1.0, "rest": 300, "damping": 0.05}, 400 - 9.81, 9.81),  # slack at first, then as a spring
        ("cord", 600, {"rest": 300}, 400, 9.81),  # it falls until the cord is taut, and hangs there
    ],
)
def test_springs_bands_and_cords_pull_as_they_should(machine: Machine, kind: str, begins: float, more: dict[str, Any], ends: float, pulls: float) -> None:
    spring = {"name": "Line", "kind": kind, "from": {"on": "room", "at": [0, -1000, 700]}, "to": {"on": "Weight", "at": [0, 0, 0]}, **more}
    found = run(machine, seconds=6, ground=False, things=[{**HANGS, "at": [0, -1000, begins]}], springs=[spring])
    assert found["ends"][0]["at"][2] == pytest.approx(ends, abs=1.5)
    long, hardest = re.search(r"Line was between \d+ and (\d+) mm long, and pulled with up to ([\d.]+) N", " ".join(found["found"])).groups()  # type: ignore[union-attr]
    assert float(long) >= 700 - ends - 1 and float(hardest) >= pulls * 0.98
    # The page draws it: behind the things the file has both ends of the line in each frame.
    _, body, _ = page.answer(machine[0], f"/api/designs/{machine[1].id}/1/trials/{found['id']}.bin") or ("", b"", {})
    frames, parts, things, lines = (int(one) for one in np.frombuffer(body, "<u4", 4))
    last = np.frombuffer(body, "<f4", offset=16)[-6:]
    assert (things, lines) == (1, 1) and found["lines"] == [{"name": "Line", "kind": kind}] and last.tolist() == pytest.approx([0, -1000, 700, 0, -1000, ends], abs=1.5)


@needs_box
def test_a_magnet_holds_what_is_lighter_than_its_pull(machine: Machine) -> None:
    def tried(pull: float) -> dict[str, Any]:
        things = [{"name": "Shelf", "shape": "box", "size": [100, 100, 10], "at": [0, -1000, 505], "fixed": True}, {"name": "Steel", "shape": "ball", "size": 20, "grams": 100, "at": [0, -1000, 490]}]
        return run(machine, seconds=1, ground=False, things=things, magnets=[{"name": "Catch", "from": {"on": "Shelf", "at": [0, 0, -5]}, "to": {"on": "Steel", "at": [0, 0, 10]}, "pull": pull}])

    held, dropped = tried(5), tried(0.5)
    assert held["ends"][1]["at"][2] == pytest.approx(490, abs=0.5) and "Catch: the two came as near as 0." in " ".join(held["found"])
    assert dropped["ends"][1]["at"][2] < 0


@needs_box
def test_air_brakes_a_light_ball_and_wind_carries_it(machine: Machine) -> None:
    ball = {"name": "Ball", "shape": "ball", "size": 40, "grams": 2.7, "hollow": True, "at": [0, -1000, 2000]}
    bare, still, blown = (run(machine, seconds=1, ground=False, things=[ball], **more)["ends"][0]["at"] for more in ({}, {"air": True}, {"air": {"wind": [5, 0, 0]}}))
    assert bare[2] == pytest.approx(2000 - 4905, abs=5) and 300 < still[2] - bare[2] < 2500 and abs(still[0]) < 1 and blown[0] > 100


@needs_box
def test_things_float_or_sink_by_their_weight(machine: Machine) -> None:
    things = [{"name": "Cork", "shape": "ball", "size": 50, "grams": 32.72, "at": [0, -1000, 0]}, {"name": "Steel", "shape": "ball", "size": 50, "grams": 500, "at": [200, -1000, 0]}]
    found = run(machine, seconds=3, ground={"z": -200}, things=things, water={"level": 0}, wants=[{"kind": "floats", "thing": "Cork"}])
    cork, steel = found["ends"]
    assert found["verdict"] == "works" and cork["at"][2] == pytest.approx(0, abs=1.5) and steel["at"][2] == pytest.approx(-175, abs=1)
    assert "Cork floats with 50% of it under water in the end." in found["found"] and "Steel is wholly under water in the end." in found["found"]
    assert any("Only loose things are carried by the water" in note for note in found["notes"])


@needs_box
def test_a_motor_draws_the_current_that_its_torque_takes(machine: Machine) -> None:
    levels = ARM_KG * G * 0.2 + ARM_KG / 8 * G * 0.4
    found = run(machine, drives=[{"joint": "Lift", "to": [[0, 0], [1, 0]], "most": 2 * levels, "amps": 10, "volts": 12}])
    peak, usual, energy = (float(one) for one in re.search(r"Lift drew up to ([\d.]+) A and ([\d.]+) A on average, ([\d.e-]+) Wh at 12 V", found["found"][0]).groups())  # type: ignore[union-attr]
    assert peak == pytest.approx(5, rel=0.03) and usual == pytest.approx(5, rel=0.03) and energy == pytest.approx(12 * 5 / 3600, rel=0.04)


@pytest.mark.parametrize(
    ("asked", "says"),
    [
        ({"springs": [{"from": {"on": "room", "at": [0, 0, 0]}, "to": {"on": "Arm", "at": [0, 0, 0]}}]}, "stiff is a number"),
        ({"springs": [{"kind": "cord", "from": {"on": "Arm", "at": [0, 0, 0]}, "to": {"on": "Arm", "at": [9, 0, 0]}}]}, "both ends on the same thing"),
        ({"springs": [{"kind": "cord", "from": {"on": "Arn", "at": [0, 0, 0]}, "to": {"on": "room", "at": [9, 0, 0]}}]}, "Nothing here is called “Arn”"),
        ({"magnets": [{"from": {"on": "room", "at": [0, 0, 0]}, "to": {"on": "Arm"}, "pull": 5}]}, "at is three numbers"),
        ({"drives": [{"joint": "Lift", "to": 10, "amps": 5}]}, "amps needs most"),
        ({"water": {"deep": 5}}, "level is a number"),
        ({"air": 7}, "air is true"),
        ({"wants": [{"kind": "base_reaches", "at": 5}]}, "base_reaches needs at"),
    ],
)
def test_what_pulls_and_flows_is_read_with_care(machine: Machine, asked: dict[str, Any], says: str) -> None:
    with pytest.raises(MakerError, match=says):
        run(machine, **asked)


CUPS = '''from build123d import *
PARAMS = {"deep": {"value": 30, "min": 20, "max": 40, "step": 5, "label": "Depth"}}


def build(p):
    cup = Pos(0, 0, 20) * Box(60, 60, 40) - Pos(0, 0, 20 + 40 - p["deep"]) * Box(50, 50, 40)
    return {"Left": Pos(-50, 0, 0) * cup, "Right": Pos(50, 0, 0) * cup}
'''


@needs_box
def test_two_hollow_parts_are_split_at_once_without_harm(tmp_path: Path) -> None:
    designs = Designs(tmp_path / "designs", b"k" * 32)
    design = designs.new("Cups")
    engine = Native()
    try:
        version = designs.add(design, engine.draw(CUPS, None), "x")
    finally:
        engine.close()
    ball = {"shape": "ball", "size": 20, "grams": 10}
    found = work.attempt(designs, design, version, read({**SAID, "seconds": 1, "things": [{**ball, "name": "One", "at": [-50, 0, 80]}, {**ball, "name": "Other", "at": [50, 0, 80]}]}))
    assert [one["at"][2] for one in found["ends"]] == pytest.approx([20, 20], abs=1)  # each lies on the floor of its cup, and not on a lid that isn't there
