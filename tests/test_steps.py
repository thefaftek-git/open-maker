"""How a design is put together: what an AI may say about it, the order that is worked out when none has said anything, and how it is wired."""

from __future__ import annotations

import json
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest
from conftest import Ask
from test_designs import box_of
from test_parts import box_and_lid, crane, kept_in, runner  # noqa: F401 - the last one is a fixture

from open_maker.engine import Drawing
from open_maker.engine.errors import MakerError
from open_maker.engine.program import params_for, validate_source
from open_maker.parts import apart, rays
from open_maker.parts.measure import Measured, measure, with_how
from open_maker.parts.named import WAYS, Part
from open_maker.parts.proven import together
from open_maker.server import Maker
from open_maker.steps import order, page, wires
from open_maker.steps.said import read
from open_maker.turn import Turn

SCREWS = {"what": "Screw", "size": "M3 × 12", "number": 4}
BOX = {"do": "put", "parts": ["Box"], "says": "Stand the box on the table."}
LID = {"do": "put", "parts": ["Lid"], "from": {"up": 40}, "says": "Lay the lid on it."}
SHUT = {"do": "fasten", "parts": ["Lid"], "says": "Screw it down.", "careful": "Not too tight.", "needs": [SCREWS, {"what": "Hex key", "tool": True}]}

# A lamp in a box: the battery lies in the box, and the switch and the light sit in the lid.
RED = {"from": {"what": "Battery +", "part": "box", "at": [5, 5, 5]}, "to": {"what": "Switch, in", "part": "Lid", "at": [20, 20, 31]}, "wire": "22 AWG red", "through": [[5, 5, 28]]}
BLACK = {"from": "Battery −", "to": {"what": "Light −", "part": "Lid"}, "wire": "22 AWG black", "says": "Leave a loop so that the lid can open."}
ROUND = {"from": {"what": "Switch, out", "at": [0, 0, 0]}, "to": {"what": "Light +", "at": [0, 0, 0]}, "wire": "22 awg  RED", "colour": "#C0392B", "through": [[0, 0, -100], [0, 0, 100], [0, 0, -100], [0, 0, 100]]}
ROOM = (np.zeros(3), np.array([40.0, 40.0, 33.0]))


def turn_on(maker: Maker, parts: tuple[Part, ...]) -> Turn:
    return Turn(maker.engine, maker.designs, kept_in(maker, parts), maker.plugins, "How do I put it together?")


@pytest.fixture(scope="module")
def engine(runner: ModuleType, tmp_path_factory: pytest.TempPathFactory) -> tuple[tuple[Part, ...], Measured]:  # noqa: F811
    """Twelve parts, drawn without the locked box: this program is ours."""

    folder, program = tmp_path_factory.mktemp("engine"), Path(__file__).with_name("together").joinpath("engine.py").read_text(encoding="utf-8")
    (folder / "asked").write_text(json.dumps({"code": program, "params": params_for(validate_source(program), None), "stl": str(folder / "part.stl")}), encoding="utf-8")
    runner.main(["", str(folder / "asked"), str(folder / "said")])
    parts = together(folder / "part.stl", json.loads((folder / "said").read_text(encoding="utf-8"))["parts"])[1]
    return parts, measure(parts)


# What an AI says


def test_what_an_ai_says_is_read_with_care() -> None:
    first, second, third = read([{**BOX, "from": {"up": 9}}, {"do": "put", "part": " lid\n", "from": {"top": 40}, "says": "Lay  it on."}, SHUT], ["Box", "Lid"])
    assert first == {"do": "put", "parts": ["Box"], "from": None, "says": "Stand the box on the table.", "careful": "", "needs": []}  # the first one only stands there
    assert (second["parts"], second["from"], second["says"]) == (["Lid"], {"up": 40.0}, "Lay it on.")
    assert third["needs"] == [{**SCREWS, "tool": False}, {"what": "Hex key", "size": "", "number": 1, "tool": True}] and third["careful"] == "Not too tight."


@pytest.mark.parametrize(
    ("steps", "says"),
    [
        ([], "1 to 40 steps"),
        ("Put the lid on", "1 to 40 steps"),
        ([BOX] * 41, "1 to 40 steps"),
        ([BOX, {**LID, "do": "exec"}], "Step 2: do has to be one of put, slide"),
        ([BOX, {**LID, "do": ["put"]}], "Step 2: do has to be one of put, slide"),
        ([BOX, {**LID, "parts": ["Lit"]}], "there is no part “Lit”. The parts are Box, Lid"),
        ([BOX, {**LID, "parts": [None]}], "there is no part “”"),
        ([BOX, {**LID, "parts": ["Lid", "lid"]}], "each once"),
        ([BOX, {**LID, "parts": []}], "which part it is about"),
        ([BOX, LID, LID], "Step 3: “Lid” is there already"),
        ([BOX, SHUT, LID], "Step 2 fastens “Lid”, which is not there yet"),
        ([BOX], "No step says where these come in: Lid"),
        ([BOX, {**LID, "from": {"away": 4}}], "from has to be where it comes from"),
        ([BOX, {**LID, "from": {"up": 50000}}], "from has to be where it comes from"),
        ([BOX, {**LID, "says": " "}], "Step 2: says is missing"),
        ([BOX, {**LID, "says": "x" * 161}], "160 letters at most"),
        ([BOX, {**LID, "needs": [{"what": ""}]}], "what it is"),
        ([BOX, {**LID, "needs": [{**SCREWS, "number": 0}]}], "from 1 to 500"),
        ([BOX, {**LID, "needs": [{**SCREWS, "number": True}]}], "from 1 to 500"),
        ([BOX, {**LID, "needs": [SCREWS] * 9}], "8 things at most"),
    ],
)
def test_what_is_wrong_with_a_step_is_said(steps: Any, says: str) -> None:
    with pytest.raises(MakerError, match=says.replace("(", r"\(")):
        read(steps, ["Box", "Lid"])


def test_the_steps_lie_beside_their_version_and_a_later_one_says_where_they_are_from(ask: Ask, maker: Maker) -> None:
    turn = turn_on(maker, box_and_lid())
    address = f"/api/designs/{turn.design.id}/1/steps"
    assert ask(address)[1]["data"]["version"] is None  # nobody has said anything yet
    assert "The person sees these 3 steps" in turn.use("steps", {"steps": [BOX, LID, SHUT]}).text
    said = ask(address)[1]["data"]
    assert said["version"] == 1 and [(one["parts"], one["from"]) for one in said["steps"]] == [([0], None), ([1], [0, 0, 40]), ([1], None)]
    assert (turn.design.folder / "1" / "steps.json").is_file()

    version = maker.designs.version(turn.design, 1)
    maker.designs.add(turn.design, Drawing(version.code, {}, {}, maker.designs.triangles(turn.design, version), version.stl, (), box_and_lid()), "Wider")
    assert ask(address.replace("/1/", "/2/"))[1]["data"] == {**said, "version": 1}
    twin = maker.designs.duplicate(turn.design)
    assert ask(f"/api/designs/{twin.id}/2/steps")[1]["data"]["version"] == 1
    turn.use("steps", {"steps": [BOX, LID]})
    assert ask(address.replace("/1/", "/2/"))[1]["data"]["version"] == 2 and len(ask(address)[1]["data"]["steps"]) == 3

    for damage in ("{", '{"steps": 7}', "[]", json.dumps({"steps": [LID]})):  # a damaged file is as good as none
        (turn.design.folder / "2" / "steps.json").write_text(damage, encoding="utf-8")
        assert ask(address.replace("/1/", "/2/"))[1]["data"]["version"] == 1


def test_an_ai_hears_what_a_hand_would_run_into_and_may_leave_the_way_to_us(maker: Maker) -> None:
    turn = turn_on(maker, box_and_lid())
    answer = turn.use("steps", {"steps": [BOX, {**LID, "from": {"down": 40}}]})
    assert not answer.failed and "“Lid” can't come from down" in answer.text and "From up there is less in its way" in answer.text
    assert "The person sees" in turn.use("steps", {"steps": [BOX, {key: value for key, value in LID.items() if key != "from"}]}).text
    assert json.loads((turn.design.folder / "1" / "steps.json").read_text(encoding="utf-8"))["steps"][1]["from"] == {"up": 0.0}


def test_steps_that_are_wrong_are_no_failed_attempt_at_drawing(ask: Ask, maker: Maker) -> None:
    turn = turn_on(maker, box_and_lid())
    assert all(turn.use("steps", {"steps": [BOX]}).failed for _ in range(5)) and turn.failures == 0 and turn.over is None
    block = turn_on(maker, (Part("Block", box_of((0, 0, 0), (9, 9, 9))),))
    assert "in one part" in block.use("steps", {"steps": [BOX]}).text
    assert ask(f"/api/designs/{block.design.id}/1/steps")[0] == 404


# How it is wired


def test_wires_are_read_with_care_and_measured_along_their_way() -> None:
    red, black, round_about, cut = wires.read([RED, BLACK, ROUND, {**RED, "spare": 0, "color": " #2e86c1 "}], ["Box", "Lid"], ROOM)
    assert red == {"from": {"what": "Battery +", "part": "Box", "at": [5.0, 5.0, 5.0]}, "to": {"what": "Switch, in", "part": "Lid", "at": [20.0, 20.0, 31.0]}, "wire": "22 AWG red", "colour": None, "through": [[5.0, 5.0, 28.0]], "says": "", "spare": None}
    assert black["from"] == {"what": "Battery −", "part": "", "at": None} and black["says"].startswith("Leave a loop") and (round_about["wire"], round_about["colour"], cut["colour"]) == ("22 awg RED", "#c0392b", "#2e86c1")
    way = 23 + 459**0.5
    assert wires.length_of(red) == round(way + 50, 1)  # a short wire still gets enough to strip and fasten
    assert wires.length_of(round_about) == 880  # and a long one a tenth more
    assert wires.length_of(cut) == round(way, 1) and wires.length_of(black) is None
    assert wires.read(None) == wires.read([]) == []
    assert (wires.metres(1400), wires.metres(1400.4), wires.metres(1401), wires.metres(3)) == (1.4, 1.4, 1.5, 0.1)

    says = wires.in_words([red, black, round_about])
    assert "these 3 wires" in says and "22 AWG red: 1 m" in says and "22 awg" not in says  # 94.4 mm and 880 mm of the same wire
    assert "No length, because an end has no place: wire 2 (Battery − → Light −). Give at for both ends" in says
    assert "this 1 wire" in wires.in_words([red]) and "No length" not in wires.in_words([red])
    assert "wire 8 (Battery − → Light −) and 2 more." in wires.in_words([black] * 10)

    gone = wires.fitted([red, black], ["Box", "Cap"])  # for a later version, in which the lid has another name
    assert [(one["from"]["part"], one["to"]["part"]) for one in gone] == [("Box", ""), ("", "")] and gone[0]["through"] == red["through"]
    assert [one["length"] for one in wires.shown(gone)] == [wires.length_of(red), None]
    assert wires.read([red, black]) == [red, black]  # as it comes out of a file again


@pytest.mark.parametrize(
    ("wiring", "says"),
    [
        ("Red to the switch", "wiring is a list of 80 wires at most"),
        ([RED] * 81, "wiring is a list of 80 wires at most"),
        ([RED, "Black"], "wiring is a list of 80 wires at most"),
        ([RED, {**RED, "from": {"part": "Box"}}], "Wire 2: from says in what which terminal it is"),
        ([{**RED, "to": None}], "Wire 1: to says in what which terminal it is"),
        ([{**RED, "to": "x" * 61}], "in 60 letters at most"),
        ([{**RED, "from": {"what": "Battery +", "part": "Battery"}}], "there is no part “Battery”. The parts are Box, Lid. For something that isn't drawn, leave part out"),
        ([{**RED, "wire": ""}], "wire says what to use"),
        ([{**RED, "wire": 12}], "wire says what to use"),
        ([{**RED, "wire": "x" * 61}], "wire says what to use"),
        ([{**RED, "says": "x" * 201}], "says has 200 letters at most"),
        ([{**RED, "colour": "red"}], "colour is how it is drawn, as #rrggbb"),
        ([{**RED, "colour": 0xC0392B}], "colour is how it is drawn, as #rrggbb"),
        ([{**RED, "spare": -1}], "spare is how many millimetres"),
        ([{**RED, "spare": True}], "spare is how many millimetres"),
        ([{**RED, "through": [[0, 0, 0]] * 21}], "through is a list of 20 places at most"),
        ([{**RED, "through": [[0, 0]]}], "place 1 of through has to be a place as \\[x, y, z\\]"),
        ([{**RED, "from": {"what": "Battery +", "at": "inside"}}], "at of from has to be a place"),
        ([{**RED, "to": {"what": "Switch", "at": [0, 0, float("nan")]}}], "at of to has to be a place"),
        ([{**RED, "to": {"what": "Switch", "at": [0, 0, 1e9]}}], "at of to has to be a place"),
        ([{**RED, "to": {"what": "Switch", "at": [0, 0, 200]}}], "at of to is \\[0, 0, 200\\], which is 167 mm away from the design. The design goes from \\[0, 0, 0\\] to \\[40, 40, 33\\]"),
        ([{**RED, "through": [[5, 5, 28], [-150, 5, 5]]}], "Wire 1: place 2 of through is"),
    ],
)
def test_what_is_wrong_with_a_wire_is_said(wiring: Any, says: str) -> None:
    with pytest.raises(MakerError, match=says):
        wires.read(wiring, ["Box", "Lid"], ROOM)


def test_a_place_may_lie_beside_the_design_and_a_file_is_not_asked_whether_it_fits() -> None:
    beside = {**RED, "to": {"what": "Plug", "at": [0, 0, 160]}}  # less than twice the size of the box away
    assert wires.length_of(wires.read([beside], ["Box", "Lid"], ROOM)[0]) is not None
    far = {**RED, "from": {"what": "Battery +", "part": "Battery", "at": [0, 0, 9000]}}
    assert wires.read([far])[0]["from"] == {"what": "Battery +", "part": "Battery", "at": [0.0, 0.0, 9000.0]}
    box = wires.around([np.array(part.triangles, dtype=np.float64) for part in box_and_lid()])
    assert (box[0].tolist(), box[1].tolist()) == (ROOM[0].tolist(), ROOM[1].tolist())


def test_the_wiring_lies_with_the_steps_and_the_next_steps_take_its_place(ask: Ask, maker: Maker) -> None:
    turn = turn_on(maker, box_and_lid())
    address, file = f"/api/designs/{turn.design.id}/1/steps", turn.design.folder / "1" / "steps.json"
    assert ask(address)[1]["data"]["wiring"] == []
    said = turn.use("steps", {"steps": [BOX, LID], "wiring": [RED, BLACK]}).text
    assert "The person sees these 2 steps" in said and "Under “Wiring” they see these 2 wires" in said and "22 AWG red: 0.1 m" in said and "wire 2 (Battery − → Light −)" in said
    shown = ask(address)[1]["data"]["wiring"]
    assert [(one["from"]["what"], one["to"]["part"], one["wire"], one["length"]) for one in shown] == [("Battery +", "Lid", "22 AWG red", 94.4), ("Battery −", "Lid", "22 AWG black", None)]
    assert len(json.loads(file.read_text(encoding="utf-8"))["wiring"]) == 2

    wrong = turn.use("steps", {"steps": [BOX, LID], "wiring": [{**RED, "to": {"what": "Switch", "part": "Cap"}}]})  # nothing of it is kept then
    assert wrong.failed and "there is no part “Cap”" in wrong.text and turn.failures == 0 and ask(address)[1]["data"]["wiring"] == shown
    in_the_way = turn.use("steps", {"steps": [BOX, {**LID, "from": {"down": 40}}], "wiring": [RED]}).text
    assert "send all steps once more" in in_the_way and "this 1 wire" in in_the_way

    version = maker.designs.version(turn.design, 1)
    box, lid = box_and_lid()
    maker.designs.add(turn.design, Drawing(version.code, {}, {}, maker.designs.triangles(turn.design, version), version.stl, (), (box, lid._replace(name="Cap"))), "With a cap")
    later = ask(address.replace("/1/", "/2/"))[1]["data"]
    assert later["version"] == 1 and [(one["from"]["part"], one["to"]["part"]) for one in later["wiring"]] == [("Box", "")]  # the lid is gone, and its wire stays

    gone = turn.use("steps", {"steps": [BOX, {**LID, "parts": ["Cap"]}]}).text
    assert "The wiring that they saw before is gone with this" in gone and ask(address.replace("/1/", "/2/"))[1]["data"]["wiring"] == []
    assert "wiring" not in json.loads((turn.design.folder / "2" / "steps.json").read_text(encoding="utf-8"))  # a file without wires is as it always was
    assert "wiring" not in turn.use("steps", {"steps": [BOX, {**LID, "parts": ["Cap"]}]}).text

    (turn.design.folder / "2" / "steps.json").write_text(json.dumps({"steps": [BOX, {**LID, "parts": ["Cap"]}], "wiring": [{"wire": "22 AWG red"}]}), encoding="utf-8")
    assert ask(address.replace("/1/", "/2/"))[1]["data"]["version"] == 1  # damaged wiring is a damaged file


# An order without anybody's words


def in_order(parts: tuple[Part, ...], measured: Measured) -> list[tuple[list[str], str | None]]:
    return [(step["parts"], next(iter(step["from"] or ()), None)) for step in order.worked_out(parts, measured)]


def test_many_parts_go_in_as_a_hand_could_do_it(engine: tuple[tuple[Part, ...], Measured]) -> None:
    parts, measured = engine
    found = in_order(parts, measured)
    assert found[:3] == [(["Pan"], None), (["Block"], "up"), (["Crankshaft"], found[2][1])] and found[2][1] in ("left", "right")
    assert (["Piston 1", "Piston 2"], "up") in found and (["Plug 1", "Plug 2"], "up") in found  # equal ones go in together
    when = {name: at for at, (names, _) in enumerate(found) for name in names}
    assert sorted(when) == sorted(part.name for part in parts)
    assert when["Crankshaft"] < when["Piston 1"] < when["Head"] < when["Plug 1"] and when["Crankshaft"] < when["Front"] < when["Fan"]

    at, there = {part.name: one for one, part in enumerate(parts)}, [at for at, part in enumerate(parts) if part.name == "Pan"]
    boxes = [rays.box_of(one) for one in measured.corners]
    for step in order.placed(order.worked_out(parts, measured), parts, measured)[1:]:
        for one in step["parts"]:
            way = next(way for way, to in WAYS.items() if np.dot(to, step["from"]) > 0)
            assert apart.best_way(measured.how, boxes, one, there, way) == (way, 0)  # nothing is in its way
            assert any((min(one, other), max(one, other)) in measured.fits for other in there)  # and something holds it when it is there
            for other in there:  # it begins beside the design, and not in it
                low, high = boxes[one][0] + step["from"], boxes[one][1] + step["from"]
                assert (np.maximum(low, boxes[other][0]) - np.minimum(high, boxes[other][1])).max() > 4
        there += step["parts"]
    assert len(there) == len(at)


def test_what_sits_on_a_part_comes_after_it() -> None:
    parts = crane()
    assert [names for names, _ in in_order(parts, measure(parts))] == [["Foot"], ["Mast"], ["Boom"], ["Hook"]]


def machine() -> tuple[Part, ...]:
    """As from a STEP file: how its parts stand to each other isn't worked out until somebody asks."""

    painted = {"painted": (("grey", 12),)}
    cord = {"through": [("Foot", (5.0, 5.0, 10.0)), ("Boom", (5.0, 5.0, 60.0))], "stretches": 0}
    return tuple(part._replace(**painted) for part in crane()) + (Part("Cord", box_of((4, 4, 10), (6, 6, 60)), cord=cord),)


def test_the_parts_of_a_step_file_go_together_too_and_cords_come_after_what_holds_them() -> None:
    parts = machine()
    measured = measure(parts)
    assert parts[0].is_real and not measured.how  # it takes a while with a whole machine, and only the steps need it
    names = [names for names, _ in in_order(parts, with_how(measured))]
    assert sorted(name for some in names for name in some) == sorted(part.name for part in parts)
    assert names[0] == ["Foot"] and names.index(["Cord"]) > names.index(["Boom"]) > names.index(["Mast"])
    assert with_how(measured) is measured


def test_what_the_page_asks_for_and_what_an_ai_says_work_for_a_step_file(maker: Maker, monkeypatch: pytest.MonkeyPatch) -> None:
    parts, turn = machine(), turn_on(maker, crane())
    version = turn.design.versions[-1]["number"]
    monkeypatch.setattr("open_maker.steps.page.of", lambda *_: parts)
    kind, body, _ = page.answer(maker.designs, f"/api/designs/{turn.design.id}/{version}/steps") or ("", b"{}", {})
    steps = json.loads(body)["data"]["steps"]
    assert kind.startswith("application/json") and sorted(one for step in steps for one in step["parts"]) == list(range(len(parts)))


def test_only_the_triangles_over_each_other_are_looked_at_and_that_changes_nothing(engine: tuple[tuple[Part, ...], Measured]) -> None:
    corners = engine[1].corners
    assert all(found == apart.standing(corners[one], corners[other]) for (one, other), found in apart.pairs(corners).items())


def test_steps_of_an_older_version_fit_to_what_the_design_is_now() -> None:
    box, lid = box_and_lid()
    sole = Part("Sole", box_of((-5, -5, -4), (45, 45, 0)))
    parts = (box, lid._replace(name="Cap"), sole)
    measured = measure(parts)
    steps = order.fitted(read([BOX, LID, SHUT], ["Box", "Lid"]), parts, measured)
    assert [(step["parts"], step["from"]) for step in steps] == [(["Box"], None), (["Sole"], {"down": 0.0}), (["Cap"], {"up": 0.0})]
    placed = order.placed(steps, parts, measured)
    assert placed[0]["from"] is None and placed[1]["from"][2] < -4 and placed[2]["from"][2] > 7
