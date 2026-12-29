"""A rough picture before the drawing: what an AI may say, and that the page gets it at once."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from open_maker import sketch
from open_maker.designs import Designs
from open_maker.engine.errors import MakerError
from open_maker.plugins import Plugins
from open_maker.settings import Settings
from open_maker.turn import TOOLS, Turn

BOX = {"kind": "box", "from": [0, 0, 0], "to": [80, 50, 30]}
ROD = {"kind": "rod", "from": [0, 0, 30], "to": [0, 0, 120], "d": 12, "colour": "#C0392B"}
BALL = {"kind": "ball", "from": [0, 0, 130], "d": 25.0004}


def test_shapes_come_out_as_the_page_draws_them() -> None:
    says, shapes = sketch.read({"says": "  A lamp\non a foot ", "shapes": [BOX, ROD, BALL]})
    assert says == "A lamp on a foot"
    assert shapes == [
        {"kind": "box", "from": [0.0, 0.0, 0.0], "to": [80.0, 50.0, 30.0]},
        {"kind": "rod", "from": [0.0, 0.0, 30.0], "to": [0.0, 0.0, 120.0], "d": 12.0, "colour": "#c0392b"},
        {"kind": "ball", "from": [0.0, 0.0, 130.0], "to": [0.0, 0.0, 130.0], "d": 25.0},
    ]
    assert sketch.read({"shapes": [BOX]})[0] == ""


def test_the_small_model_is_forgiven_a_shape_that_is_wrong() -> None:
    nothing = {"kind": "rod", "from": [0, 0, 0], "to": [0, 0, 0], "d": 2}
    assert [one["kind"] for one in sketch.read({"shapes": [nothing, BALL, {"kind": "cone"}, BOX]}, forgiving=True)[1]] == ["ball", "box"]
    with pytest.raises(MakerError) as wrong:
        sketch.read({"shapes": [nothing, {"kind": "cone"}]}, forgiving=True)
    assert "None of its shapes can be drawn." in str(wrong.value)


@pytest.mark.parametrize(
    ("given", "says"),
    [
        ({"shapes": []}, "A sketch has 1 to 40 shapes."),
        ({"shapes": [BOX] * 41}, "A sketch has 1 to 40 shapes."),
        ({"shapes": [{**BOX, "kind": "cone"}]}, "Shape 1 has a kind, one of box, rod, ball"),
        ({"shapes": [BOX, {**ROD, "from": [0, 0]}]}, "Shape 2: from is [x, y, z] in millimetres"),
        ({"shapes": [{**BOX, "to": [80, 50, 0]}]}, "a box goes between two opposite corners, which differ in x, y and z"),
        ({"shapes": [{"kind": "rod", "from": [0, 0, 0], "to": [0, 0, 5]}]}, "a rod needs d, its diameter in millimetres"),
        ({"shapes": [{**ROD, "to": ROD["from"]}]}, "a rod goes from one point to another one"),
        ({"shapes": [{**BALL, "d": True}]}, "a ball needs d"),
        ({"shapes": [{**BOX, "from": [0, 0, 1e9]}]}, "each within 100000"),
        ({"shapes": [{**BOX, "from": [0, 0, float("nan")]}]}, "from is [x, y, z]"),
        ({"shapes": [{**BOX, "colour": "red"}]}, "a colour is written #rrggbb"),
        ({"shapes": [{**BOX, "name": "Foot"}]}, "Nothing else."),
        ({"says": 5, "shapes": [BOX]}, "says is a few words"),
    ],
)
def test_what_is_wrong_is_said(given: dict[str, Any], says: str) -> None:
    with pytest.raises(MakerError) as wrong:
        sketch.read(given)
    assert says in str(wrong.value)


def test_the_page_hears_of_it_at_once_and_nothing_is_kept(tmp_path: Path) -> None:
    settings = Settings(tmp_path / "settings")
    plugins, designs = Plugins(settings), Designs(tmp_path / "designs", b"only for this test")
    design = designs.new("Lamp")
    turn = Turn(None, designs, design, plugins, "A lamp")  # type: ignore[arg-type]
    assert "sketch" in {tool["name"] for tool in TOOLS}
    answer = turn.use("sketch", {"says": "A lamp on a foot", "shapes": [BOX, ROD]})
    assert not answer.failed and "only a guess" in answer.text
    heard = []
    while not turn.events.empty():
        heard.append(turn.events.get())
    told = next(what for kind, what in heard if kind == "sketch")
    assert told["says"] == "A lamp on a foot" and [one["kind"] for one in told["shapes"]] == ["box", "rod"]
    assert any(kind == "line" and what["says"] == "Sketched it roughly: A lamp on a foot" for kind, what in heard)
    assert sorted(path.name for path in design.folder.iterdir() if not path.name.startswith(".")) == sorted(path.name for path in design.folder.iterdir() if not path.name.startswith(".") and path.name != "sketch.json")
    wrong = turn.use("sketch", {"shapes": []})
    assert wrong.failed and "A sketch has 1 to 40 shapes." in wrong.text
