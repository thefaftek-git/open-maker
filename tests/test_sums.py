"""Calculators that an AI sets up: how a formula is read without ever being run, what it comes to, and how one is kept and given to the page."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import pytest
from conftest import Ask
from test_designs import box_of

from open_maker.designs import Design
from open_maker.engine import Drawing
from open_maker.engine.errors import MakerError
from open_maker.engine.geometry import binary_stl
from open_maker.server import Maker
from open_maker.sums import formula, kept, tool
from open_maker.sums.formula import ALLOWED, Cannot, Odd, reckon, tree_of
from open_maker.sums.said import read
from open_maker.sums.work import reckoned
from open_maker.turn import Turn

# The page reckons the same trees (web/src/sums/reckon.ts), and its own test reads this very file.
CASES = json.loads(Path(__file__).parents[1].joinpath("web", "src", "sums", "cases.json").read_text(encoding="utf-8"))

ARM: dict[str, Any] = {
    "title": "Motor for the arm",
    "says": "How much torque does the motor of the arm need?",
    "inputs": [
        {"name": "load", "label": "Load at the end", "value": 2, "min": 0, "max": 10, "step": 0.1, "unit": "kg"},
        {"name": "arm", "label": "Length of the arm", "value": 300, "min": 50, "max": 800, "step": 10, "unit": "mm"},
        {"name": "ratio", "label": "Gear ratio", "value": 4, "min": 0, "max": 20, "step": 1},
    ],
    "results": [
        {"name": "joint", "label": "Torque at the joint", "formula": "load * 9.81 * arm / 1000", "unit": "N·m", "digits": 2},
        {"name": "motor", "label": "Torque at the motor", "formula": "joint  /  ratio", "unit": "N·m", "good": {"max": 1.2}},
        {"name": "spare", "label": "Times what it needs", "formula": "1.2 / motor", "good": {"min": 2}},
    ],
    "plot": {"x": "load", "y": ["joint", "motor"]},
    "notes": ["The 1.2 N·m of the motor are a guess.", "  ", "The arm's own weight is left out."],
}


def arm(**other: Any) -> dict[str, Any]:
    return {**ARM, **other}


def with_result(**other: Any) -> dict[str, Any]:
    return arm(results=[{**ARM["results"][0], **other}], plot=None)


def with_input(**other: Any) -> dict[str, Any]:
    return arm(inputs=[{**ARM["inputs"][0], **other}, *ARM["inputs"][1:]])


def turn_on(maker: Maker, title: str = "Arm") -> Turn:
    triangles = box_of((0, 0, 0), (40, 20, 10))
    design = maker.designs.new(title)
    maker.designs.add(design, Drawing("PARAMS = {}", {}, {}, triangles, binary_stl(triangles), ()), "First")
    return Turn(maker.engine, maker.designs, design, maker.plugins, "How strong does the motor have to be?")


def another_version(maker: Maker, design: Design) -> None:
    version = maker.designs.version(design, 1)
    maker.designs.add(design, Drawing(version.code, {}, {}, maker.designs.triangles(design, version), version.stl, ()), "Wider")


# A formula


@pytest.mark.parametrize("case", CASES, ids=[case["says"] for case in CASES])
def test_a_formula_becomes_a_tree_and_the_tree_a_number(case: dict[str, Any]) -> None:
    assert tree_of(case["formula"], case.get("knows", list(case["inputs"]))) == case["tree"]
    if isinstance(case["gives"], str):
        with pytest.raises(Cannot) as why:
            reckon(case["tree"], case["inputs"])
        assert why.value.why == case["gives"]
    else:
        found = reckon(case["tree"], case["inputs"])
        assert found == pytest.approx(case["gives"], rel=1e-12, abs=1e-12) and math.copysign(1, found) == (1 if found >= 0 else -1)  # and no nought with a minus


@pytest.mark.parametrize(
    "text",
    [
        '__import__("os").system("true")',
        "(lambda: 1)()",
        "[x for x in (1, 2)]",
        "x.real",
        "x[0]",
        '"x" * 3',
        "f'{x}'",
        "open('here')",
        "x := 2",
        "max(*x)",
        "max(x, key=x)",
        "abs.__call__(x)",
        "math.sqrt.__call__(x)",
        "os.getcwd()",
        "{1: 2}",
        "x; x",
        "print(x)",
        "~x",
        "x @ x",
        "x is x",
        "x in x",
        "await x",
        "...",
        "None",
        "2j",
    ],
)
def test_a_formula_is_never_run_and_only_what_is_named_gets_into_it(text: str) -> None:
    with pytest.raises(Odd) as said:
        tree_of(text, ["x"])
    assert ALLOWED in str(said.value)


def test_nothing_in_it_runs_a_text() -> None:
    written = "\n".join(path.read_text(encoding="utf-8") for path in Path(formula.__file__).parent.glob("*.py"))
    assert not re.search(r"(?<![.\w])(?:eval|exec|compile|literal_eval|getattr|__import__)\s*\(", written)  # re.compile is another thing


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("load ^ 2", r"Write \*\* for it"),
        ("lod * 2", "uses “lod”, which is no input and no result before it. It may use load, arm and pi."),
        ("spare * 2", "uses “spare”, a result that comes after it. Put that one first."),
        ("sqrt * 2", r"Write sqrt\(...\)"),
        ("sqrt(1, 2)", "gives sqrt 2 numbers, and it takes 1."),
        ("min(load)", "gives min 1 numbers, and it takes 2 to 8."),
        ("if(load, 1)", "gives if 2 numbers, and it takes 3."),
        ("pow(load, 2)", "calls “pow”, which isn't there. A formula may have"),
        ("load > 1 and arm > 1", r"min\(a < b, c < d\) is 1 when both are true"),
        ("not load", "Turn the comparison round"),
        ("1 < load < arm < 5 < 6", "compares too much at once"),
        ("1 < load * 2 < 5", "compares too much at once"),
        ("load % 2", r"floor\(a / b\)"),
        ("load // 2", r"floor\(a / b\)"),
        ("2 +", "can't be read. Write it as on a pocket calculator"),
        ("if(load, 1, 2) if (arm) else 4", "can't be read"),
        ("True", "write 1 and 0"),
        ("1e999", "no number to reckon with"),
        ("9" * 301, "up to 300 letters"),
        ("", "up to 300 letters"),
        (None, "up to 300 letters"),
        ("-(" * 50 + "load" + ")" * 50, "Split it into two results"),
        ("+".join(["load"] * 60), "Split it into two results"),
    ],
)
def test_what_is_wrong_with_a_formula_is_said(text: Any, says: str) -> None:
    with pytest.raises(Odd, match=says):
        tree_of(text, ["load", "arm"], ["spare"])


def test_each_result_may_use_those_before_it_and_one_without_a_number_takes_the_later_ones_along() -> None:
    asked = read(ARM)
    assert reckoned(asked["results"], {"load": 2, "arm": 300, "ratio": 4}) == pytest.approx([5.886, 1.4715, 1.2 / 1.4715])
    assert reckoned(asked["results"], {"load": 2, "arm": 300, "ratio": 0}) == [pytest.approx(5.886), "divided", "needs"]
    assert reckoned(asked["results"], {"load": 0, "arm": 300, "ratio": 4}) == [0, 0, "divided"]


# What an AI says


def test_what_an_ai_says_is_read_with_care() -> None:
    asked = read({**ARM, "title": " Motor\nfor the arm ", "more": 1})
    assert asked["title"] == "Motor for the arm" and asked["notes"] == ["The 1.2 N·m of the motor are a guess.", "The arm's own weight is left out."] and asked["plot"] == {"x": "load", "y": ["joint", "motor"]}
    assert asked["inputs"][2] == {"name": "ratio", "label": "Gear ratio", "value": 4.0, "min": 0.0, "max": 20.0, "step": 1.0, "unit": ""}
    assert asked["results"][1] == {"name": "motor", "label": "Torque at the motor", "formula": "joint / ratio", "tree": ["/", "joint", "ratio"], "unit": "N·m", "digits": None, "good": {"min": None, "max": 1.2}}
    assert asked["results"][0]["digits"] == 2 and asked["results"][0]["good"] is None
    assert read(arm(plot={"x": "arm", "y": "joint"}))["plot"] == {"x": "arm", "y": ["joint"]}
    assert len(read(with_input(unit="kilograms and more"))["inputs"][0]["unit"]) == 12 and len(read(arm(notes=["x" * 500]))["notes"][0]) == 200


@pytest.mark.parametrize(("least", "most", "step"), [(0, 100, 1), (0, 90, 1), (0, 1, 0.01), (50, 800, 10), (0, 0.3, 0.005), (-5, 5, 0.1), (0, 1e12, 1e10), (0, 0.000001, 0.000001)])
def test_a_slider_without_a_step_gets_a_round_one(least: float, most: float, step: float) -> None:
    assert read(with_input(min=least, max=most, value=least, step=None))["inputs"][0]["step"] == step


@pytest.mark.parametrize(
    ("asked", "says"),
    [
        (arm(title=""), "title of up to 60"),
        (arm(says="x" * 241), "which question it answers"),
        (arm(inputs=[]), "inputs is a list of 1 to 8"),
        (arm(inputs=ARM["inputs"] * 3), "inputs is a list of 1 to 8"),
        (arm(results="joint"), "results is a list of 1 to 10"),
        (with_input(name="2load"), "name of its own for the formulas"),
        (with_input(name="sqrt"), "“sqrt” isn't one, or is taken, or is a word of the formulas"),
        (with_input(name="pi"), "name of its own"),
        (with_input(name="Arm"), "name of its own"),
        (with_input(name="x" * 25), "name of its own"),
        (with_result(name="load"), "name of its own"),
        (with_input(label=""), "“load” needs a label of up to 40"),
        (with_input(value=11), "value lies between them"),
        (with_input(min=10), "min is less than max"),
        (with_input(max=1e13), "numbers up to 1e\\+12"),
        (with_input(value="2"), "value, min and max are numbers"),
        (with_input(value=True), "value, min and max are numbers"),
        (with_input(value=float("nan")), "value, min and max are numbers"),
        (with_input(step=0), "step is more than nothing"),
        (with_input(step=11), "no more than from min to max"),
        (with_input(step=0.00001), "no more than 100000 stops"),
        (with_input(value=0.1234567), "up to 6 digits behind the point"),
        (with_result(formula="load *"), "The formula of “Torque at the joint” can't be read"),
        (with_result(formula="load * weight"), "The formula of “Torque at the joint” uses “weight”"),
        (arm(results=[{**ARM["results"][0], "formula": "motor * ratio"}, *ARM["results"][1:]]), "uses “motor”, a result that comes after it"),
        (with_result(formula="joint * 2"), "uses “joint”, which is no input"),
        (with_result(digits=7), "digits is how many stand behind the point"),
        (with_result(digits=1.5), "digits is how many"),
        (with_result(good={}), "good is"),
        (with_result(good={"min": 2, "max": 1}), "min is no more than max"),
        (with_result(good={"max": "1"}), "good is"),
        (with_result(good=[1, 2]), "good is"),
        (arm(plot={"x": "joint", "y": ["motor"]}), "the name of one input"),
        (arm(plot={"x": "load", "y": ["load"]}), "the names of 1 to 3 results"),
        (arm(plot={"x": "load", "y": ["joint", "joint"]}), "the names of 1 to 3 results"),
        (arm(plot={"x": "load", "y": []}), "the names of 1 to 3 results"),
        (arm(plot="load"), "the names of 1 to 3 results"),
        (arm(plot={"x": "load", "y": ["joint", "spare"]}), "need the same unit"),
        (arm(notes="None"), "notes is a list of up to 6"),
        (arm(notes=["a"] * 7), "notes is a list of up to 6"),
    ],
)
def test_what_is_wrong_with_a_calculator_is_said(asked: dict[str, Any], says: str) -> None:
    with pytest.raises(MakerError, match=says):
        read(asked)


# The tool, and what is kept


def test_the_ai_hears_what_comes_out_at_the_start_and_where_there_is_no_number(maker: Maker) -> None:
    turn = turn_on(maker)
    answer = turn.use("work_out", ARM)
    assert not answer.failed and turn.lines[-1] == {"says": "Set up the calculator “Motor for the arm”", "status": "done"}
    first, start, *weak, last = answer.text.split("\n")
    assert first == "“Motor for the arm” is kept for version 1. The person finds it under Find out, Work it out."
    assert start == "At the start values: Torque at the joint = 5.886 N·m; Torque at the motor = 1.4715 N·m (NOT fine: good is at most 1.2); Times what it needs = 0.815494 (NOT fine: good is at least 2)."
    assert weak == [
        "“Torque at the motor” gives no number with Gear ratio at 0: it divides by nothing.",
        "“Times what it needs” gives no number with Load at the end at 0 kg: it divides by nothing.",
        "The page shows no number there. Narrow the slider or change the formula, unless that is as it should be.",
    ]
    assert "nobody has measured anything" in last
    strong = turn.use("work_out", arm(inputs=[{**one, "min": 1} for one in ARM["inputs"]], results=[*ARM["results"][:2], {**ARM["results"][2], "formula": "6 / motor", "good": {"min": 2, "max": 9}}]))
    assert "Times what it needs = 4.07747 (fine)." in strong.text and "no number" not in strong.text


def test_only_all_sliders_at_their_ends_may_show_where_there_is_no_number(maker: Maker) -> None:
    both = arm(results=[{"name": "left", "label": "What is left", "formula": "sqrt(25 - load - ratio)"}], plot=None)
    assert "“What is left” gives no number with Load at the end at 10 kg, Length of the arm at 50 mm, Gear ratio at 20: there is no such number" in turn_on(maker).use("work_out", both).text


@pytest.mark.parametrize(
    ("asked", "says"),
    [
        (with_input(value=0) | {"results": ARM["results"]}, "“Times what it needs” gives no number at the start values: it divides by nothing. Change its formula or the start values."),
        (with_result(formula="sqrt(load - 5)"), "gives no number at the start values: there is no such number, as with a root"),
        (with_result(formula="exp(arm * 10)"), "gives no number at the start values: it gets larger than a number can be"),
        (with_result(formula="import os"), "The formula of “Torque at the joint” can't be read"),
    ],
)
def test_what_gives_no_number_at_the_start_is_not_kept_and_is_no_failed_drawing(maker: Maker, asked: dict[str, Any], says: str) -> None:
    turn = turn_on(maker)
    answers = [turn.use("work_out", asked) for _ in range(5)]
    assert all(answer.failed and says in answer.text for answer in answers) and turn.failures == 0 and turn.over is None
    assert kept.written(turn.design, 1) is None and not (turn.design.folder / "1" / "sums.json").exists()


def test_a_calculator_lies_beside_its_version_and_the_page_gets_its_trees(ask: Ask, maker: Maker) -> None:
    turn = turn_on(maker)
    address = f"/api/designs/{turn.design.id}/1/sums"
    assert ask(address)[1]["data"] == {"version": None, "sums": []}  # nobody has set one up yet
    turn.use("work_out", ARM)
    said = ask(address)[1]["data"]
    assert said["version"] == 1 and (turn.design.folder / "1" / "sums.json").is_file()
    (one,) = said["sums"]
    assert one == {"id": 1, **read(ARM)} and [each["tree"] for each in one["results"]] == [["/", ["*", ["*", "load", 9.81], "arm"], 1000], ["/", "joint", "ratio"], ["/", 1.2, "motor"]]

    another_version(maker, turn.design)
    assert ask(address.replace("/1/", "/2/"))[1]["data"] == said  # a version without any shows those of the last one before it
    turn.use("work_out", arm(title="Speed of the arm"))
    assert ask(address.replace("/1/", "/2/"))[1]["data"]["version"] == 2 and [each["title"] for each in ask(address)[1]["data"]["sums"]] == ["Motor for the arm"]
    for damage in ("{", '{"sums": 7}', "[]", '{"sums": [{"id": "1"}]}'):  # a damaged file is as good as none
        (turn.design.folder / "2" / "sums.json").write_text(damage, encoding="utf-8")
        assert ask(address.replace("/1/", "/2/"))[1]["data"]["version"] == 1
    assert ask(f"/api/designs/{turn.design.id}/3/sums")[0] == 404 and ask(f"{address}/1.bin")[0] == 404


def test_one_with_the_same_title_takes_the_place_of_the_one_before_and_there_are_twelve_at_most(maker: Maker) -> None:
    turn = turn_on(maker)
    for title in ("Motor for the arm", "Speed of the arm", "Motor for the arm"):
        turn.use("work_out", arm(title=title, says=f"About {title}?"))
    assert [(one["id"], one["title"]) for one in kept.written(turn.design, 1)[1]] == [(2, "Speed of the arm"), (1, "Motor for the arm")]  # it keeps its number, so it stays open on the page
    for number in range(14):
        tool.use(maker.designs, turn.design, maker.designs.version(turn.design, 1), arm(title=f"Number {number}"))
    found = kept.written(turn.design, 1)[1]
    assert [one["title"] for one in found] == [f"Number {number}" for number in range(2, 14)] and len({one["id"] for one in found}) == 12
