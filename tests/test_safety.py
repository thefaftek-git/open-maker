"""The safety check: the list that an AI goes through, what it may write down, and that nothing is ever called safe."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from open_maker.designs import Design, Designs, Version
from open_maker.engine import Drawing
from open_maker.engine.errors import MakerError
from open_maker.engine.geometry import binary_stl
from open_maker.parts.named import Part
from open_maker.safety import guide, kept, page, tool
from open_maker.safety.said import read

TETRA = [((0, 0, 0), (0, 10, 0), (10, 0, 0)), ((0, 0, 0), (10, 0, 0), (0, 0, 10)), ((0, 0, 0), (0, 0, 10), (0, 10, 0)), ((10, 0, 0), (0, 10, 0), (0, 0, 10))]
CAUGHT = {"what": "Fingers between the arm and the foot when it folds", "parts": ["arm"], "how_bad": "serious", "answer": "warned", "says": "Only a label is meant to keep hands away.", "check": "Fold it with a pencil in between."}
HOT = {"what": "The lamp gets hot", "how_bad": "minor", "answer": "designed_out", "says": "The shade is meant to stand 30 mm away from the bulb."}


def moved(by: float) -> list:
    return [tuple((x + by, y, z) for x, y, z in corner) for corner in TETRA]


@pytest.fixture
def made(tmp_path: Path) -> tuple[Designs, Design, Version]:
    designs = Designs(tmp_path / "designs", b"k" * 32)
    design = designs.new("Lamp")
    triangles = [*TETRA, *moved(20)]
    joint = {"round": [[0.0, 0.0, 0.0], [0.0, 0.0, 1.0]], "from": -30.0, "to": 90.0, "at": 10.0, "label": "Fold the arm"}
    parts = (Part("Foot", TETRA), Part("Arm", moved(20), on="Foot", bends=joint))
    return designs, design, designs.add(design, Drawing("PARAMS = {}", {}, {}, triangles, binary_stl(triangles), (), parts), "First")


def test_first_it_gives_the_list_with_what_this_design_is(made: tuple) -> None:
    says, line = tool.use(*made, {})
    assert line == "Read what to look for" and kept.written(made[1], 1) is None
    assert "It has 1 joint: “Fold the arm” (turns from -30 to 90°)" in says and "nobody has said its weight" in says
    assert "Small enough to be swallowed, if a small child gets it: “Foot”, “Arm”." in says
    assert all(f"{at}. " in says for at in range(1, len(guide.QUESTIONS) + 1)) and "never call the design safe" in says


def test_what_was_found_is_kept_and_the_ai_is_told_what_to_say(made: tuple) -> None:
    designs, design, version = made
    says, line = tool.use(designs, design, version, {"for": ["could_injure"], "hazards": [HOT, CAUGHT], "tested": ["Push it: stands until 12°"]})
    assert line == "Went through what could hurt somebody: 2 found, 1 still open"
    assert "Kept for version 1: 2 hazards." in says and "Fingers between the arm and the foot when it folds" in says and "Never say that it is safe." in says and "somebody qualified" in says
    number, found = kept.written(design, 1)
    assert number == 1 and found["for"] == ["could_injure"] and found["hazards"][1]["parts"] == ["Arm"] and found["tested"] == ["Push it: stands until 12°"] and found["at"]
    asked = json.loads(page.answer(designs, f"/api/designs/{design.id}/1/safety")[1])["data"]
    assert asked["version"] == 1 and [one["what"] for one in asked["hazards"]] == [HOT["what"], CAUGHT["what"]]
    again = tool.use(designs, design, version, {})[0]
    assert "There is a check of version 1 with 2 hazards." in again
    assert tool.use(designs, design, version, {"for": [], "hazards": []})[1] == "Went through what could hurt somebody: nothing found"
    assert page.answer(designs, "/api/designs/x/1/stress") is None


def test_a_later_version_shows_the_one_before_and_says_which(made: tuple) -> None:
    designs, design, version = made
    tool.use(designs, design, version, {"for": ["child"], "hazards": [CAUGHT]})
    triangles = designs.triangles(design, version)
    designs.add(design, Drawing("PARAMS = {}", {}, {}, triangles, version.stl, ()), "Second")
    asked = json.loads(page.answer(designs, f"/api/designs/{design.id}/2/safety")[1])["data"]
    assert asked["version"] == 1 and asked["for"] == ["child"]
    nobody = designs.new("Tray")
    designs.add(nobody, Drawing("PARAMS = {}", {}, {}, triangles, version.stl, ()), "First")
    assert json.loads(page.answer(designs, f"/api/designs/{nobody.id}/1/safety")[1])["data"] == {"version": None, "for": [], "hazards": [], "tested": [], "at": ""}


@pytest.mark.parametrize(
    ("given", "says"),
    [
        ({"for": ["could_injure"], "hazards": [{**CAUGHT, "says": "Fingers can't get in."}]}, "Hazard 1 says “can't”. Nothing here has been built or tested"),
        ({"for": [], "hazards": [{**HOT, "says": "It is safe to touch."}]}, "says “safe”"),
        ({"for": [], "hazards": [{**HOT, "check": "This will never happen."}]}, "says “never”"),
        ({"for": ["could_injure"], "hazards": []}, "You said that it could hurt somebody, so name the hazards"),
        ({"for": ["dangerous"], "hazards": []}, "for is a list with any of child, carries_people, could_injure"),
        ({"for": [], "hazards": [{**CAUGHT, "parts": ["Wheel"]}]}, "parts are names of parts of this design: Foot, Arm."),
        ({"for": [], "hazards": [{**CAUGHT, "how_bad": "bad"}]}, "how_bad is one of minor, serious, deadly"),
        ({"for": [], "hazards": [{**CAUGHT, "answer": "fine"}]}, "answer one of designed_out, guarded, warned, open"),
        ({"for": [], "hazards": [{**CAUGHT, "what": ""}]}, "what has up to 160 letters"),
        ({"for": [], "hazards": [{**CAUGHT, "fixed": True}]}, "Nothing else."),
        ({"for": [], "hazards": [CAUGHT] * 21}, "hazards is a list of up to 20"),
        ({"for": [], "hazards": [CAUGHT], "tested": "all of it"}, "tested is a list"),
    ],
)
def test_what_is_wrong_is_said_and_nothing_is_kept(made: tuple, given: dict[str, Any], says: str) -> None:
    with pytest.raises(MakerError) as wrong:
        tool.use(*made, given)
    assert says in str(wrong.value) and kept.written(made[1], 1) is None


def test_words_that_promise_nothing_are_fine() -> None:
    found = read({"for": [], "hazards": [{**HOT, "says": "The guard is meant to keep the saw away from hands, and should stop a kickback."}]}, [])
    assert found["hazards"][0]["answer"] == "designed_out" and "check" not in found["hazards"][0]
