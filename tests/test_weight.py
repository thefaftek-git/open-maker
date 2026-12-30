"""What a machine is made of and what it weighs, against shapes whose numbers are known."""

from __future__ import annotations

import json

import numpy as np
import pytest
from test_designs import box_of
from test_parts import crane, kept_in

from open_maker.engine.errors import MakerError
from open_maker.made import kept, known, look, page, said, tool, weigh
from open_maker.parts.named import Part
from open_maker.server import Maker
from open_maker.turn import Turn

ALU = {"parts": ["Bar"], "material": "6061-T6 aluminum", "how": "bar", "sure": True}


def arm() -> tuple[Part, ...]:
    """A foot of 100 x 100 x 10 mm, on it a bar of 200 x 10 x 10 that turns up around its left end, and a cord between both."""

    foot = Part("Foot", box_of((0, 0, 0), (100, 100, 10)))
    bar = Part("Bar", box_of((0, 45, 10), (200, 55, 20)), on="Foot", bends={"label": "Lift", "round": [[0, 0, 10], [0, -1, 10]], "from": 0.0, "to": 90.0, "at": 0.0})
    return foot, bar, Part("Cord", box_of((50, 50, 10), (51, 51, 30)), cord={"through": [["Foot", [50.0, 50.0, 10.0]], ["Bar", [50.0, 50.0, 30.0]]], "stretches": 0.0})


def weighed(parts: tuple[Part, ...], rows: list) -> weigh.Weighed:
    return weigh.Weighed(parts, weigh.with_materials(parts, weigh.pieces(parts), said.read(rows)), 1)


# Materials


@pytest.mark.parametrize(("words", "heavy"), [("6061-T6 aluminum", 2.70), ("Aluminium", 2.70), ("Stainless steel 304", 7.95), ("glass-filled nylon", 1.35), ("nylon", 1.14), ("Polycarbonate (Lexan)", 1.20), ("zinc plated steel", 7.85), ("leadership", None), ("unobtainium", None), ("", None)])
def test_how_heavy_a_material_is(words: str, heavy: float | None) -> None:
    assert known.density(words) == heavy


@pytest.mark.parametrize(
    ("rows", "says"),
    [
        ([], "1 to"),
        ([{"parts": [], "material": "steel"}], "names"),
        ([{"parts": ["Bar"]}], "say the material"),
        ([{"parts": ["Bar"], "material": "unobtainium"}], "g_cm3"),
        ([{"parts": ["Bar"], "material": "steel", "g_cm3": 400}], "g_cm3"),
        ([{"parts": ["Bar"], "grams": -1}], "weight in grams"),
        ([{"parts": ["Bar"], "grams": float("nan")}], "weight in grams"),
        ([{"parts": ["Bar"], "grams": 1, "together": 2}], "one of both"),
        ([{"parts": ["Bar"], "material": "steel", "how": "magic"}], "how is one of"),
        ([{"parts": ["Bar"], "material": "steel", "sure": "yes"}], "true or false"),
    ],
)
def test_nothing_that_is_said_is_believed_unread(rows: list, says: str) -> None:
    with pytest.raises(MakerError, match=says):
        said.read(rows)


def test_a_star_stands_for_any_letters_and_nothing_else_does() -> None:
    assert said.fits("10-32 x*", "10-32 x 0.5 button") and said.fits("*BUTTON*", "10-32 x 0.5 button") and said.fits("a.c", "A.C")
    assert not said.fits("a.c", "abc") and not said.fits("10-32", "10-32 x 0.5") and not said.fits("[a-z]*", "abc")


# Weight


def test_weights_and_balance_are_what_one_works_out_by_hand() -> None:
    parts = arm()
    found = weighed(parts, [{"parts": ["Foot"], "material": "steel"}, ALU, {"parts": ["Cord"], "grams": 0}])
    each = weigh.of_each(found.parts, found.pieces)
    assert [one.grams for one in each] == pytest.approx([100 * 7.85, 20 * 2.70, 0], rel=1e-6)
    foot, bar = 785.0, 54.0
    assert weigh.balance(parts, each, {1: 0.0}) == pytest.approx([(foot * 50 + bar * 100) / 839, 50, (foot * 5 + bar * 15) / 839], abs=1e-4)
    # Straight up, the middle of the bar stands 100 mm over its end, and 5 mm to the left of it.
    assert weigh.balance(parts, each, {1: 90.0}) == pytest.approx([(foot * 50 - bar * 5) / 839, 50, (foot * 5 + bar * 110) / 839], abs=1e-4)


def test_a_part_of_a_file_has_its_own_name_and_its_exact_volume() -> None:
    whole = np.concatenate([np.asarray(box_of((0, 0, 0), (10, 10, 10))), np.asarray(box_of((20, 0, 0), (30, 10, 10)))])
    at = [[1.0, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]]
    runs = tuple({"file": "a.step", "place": place, "part": place, "name": name, "triangles": 12, "colour": "", "at": at, "mm3": mm3} for place, (name, mm3) in enumerate((("Plate", 1030.0), ("Motor", 4000.0))))
    parts = (Part("Frame", whole, real=runs),)
    plate, motor = weigh.pieces(parts)
    assert (plate.mm3, motor.mm3) == (1030.0, pytest.approx(1000))  # the second is too far off to be true
    assert plate.centre == pytest.approx((5, 5, 5)) and motor.centre == pytest.approx((25, 5, 5))
    found = weigh.with_materials(parts, [plate, motor], said.read([{"parts": ["Frame"], "material": "steel"}, {"parts": ["mot*"], "grams": 540}]))
    assert [one.grams for one in found] == pytest.approx([1.03 * 7.85, 540])  # the later row counts


def test_a_weight_for_all_together_is_shared_by_volume_and_what_nobody_said_is_named() -> None:
    parts = arm()
    found = weighed(parts, [{"parts": ["Foot", "Bar"], "together": 1200, "sure": True}])
    assert [one.grams for one in found.pieces] == pytest.approx([1000, 200, None])
    assert weigh.open_ones(found.pieces) == [("Cord", 1, pytest.approx(20))]
    row = look.rows(found)[0]
    assert row["status"] == "look" and row["says"].startswith("1.20 kg") and "Cord" in row["says"] and "Lift: from" in row["says"] and "assumed" not in row["says"]


# From the AI to the page


def test_the_ai_says_it_the_page_shows_it_and_a_later_version_keeps_it(maker: Maker) -> None:
    turn = Turn(maker.engine, maker.designs, kept_in(maker, crane()), maker.plugins, "What does it weigh?")
    assert "Nobody has said any materials yet" in turn.use("materials", {}).text
    wrong = turn.use("materials", {"made_of": [{"parts": ["Mats"], "material": "steel", "sure": False}]})
    assert wrong.failed and "Mast" in wrong.text and kept.written(turn.design, 1) is None  # with what comes close, and nothing kept
    says = turn.use("materials", {"made_of": [{"parts": ["Foot", "Mast", "Boom"], "material": "steel", "sure": False}]})
    assert not says.failed and says.text.startswith("Kept.") and "1 × Hook" in says.text and "assumed" in says.text
    kind, body, _ = page.answer(maker.designs, f"/api/designs/{turn.design.id}/1/weight") or ("", b"{}", {})
    data = json.loads(body)["data"]
    assert kind.startswith("application/json") and data["version"] == 1 and data["missing"] == [{"name": "Hook", "count": 1}]
    assert [bool(one["centre"]) for one in data["parts"]] == [True, True, True, False]
    assert data["materials"][0]["material"] == "steel" and data["assumed"] == pytest.approx(sum(one["grams"] for one in data["parts"]), abs=0.1)
    turn.design.versions.append({"number": 2, "why": "", "made_at": ""})
    assert (kept.written(turn.design, 2) or (0, []))[0] == 1


def test_the_tool_takes_no_more_than_it_says() -> None:
    assert set(tool.TOOL["input_schema"]["properties"]["made_of"]["items"]["properties"]) == {"parts", "material", "g_cm3", "grams", "together", "how", "sure", "from"}


# Files to cut


def test_what_is_cut_goes_by_what_was_said_and_a_shape_is_looked_at_once(maker: Maker, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    from open_maker.engine.cutting import Shape
    from open_maker.made import cut

    at = [[1.0, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]]
    whole = np.concatenate([np.asarray(box_of((20 * side, 0, 0), (20 * side + 10, 10, 10))) for side in range(3)])
    runs = tuple({"file": "a.step", "place": place, "part": number, "name": name, "triangles": 12, "colour": "", "at": at} for place, (number, name) in enumerate(((1, "Plate"), (1, "Plate"), (2, "Motor"))))
    parts = (Part("Frame", whole, real=runs),)
    rows: list = [{"parts": ["Plate"], "material": "6061", "how": "sheet"}, {"parts": ["Motor"], "grams": 540, "how": "bought"}]
    monkeypatch.setattr(cut, "weighed", lambda *_: weighed(parts, rows))
    file = tmp_path / "real"
    file.write_bytes(b"x")
    monkeypatch.setattr(cut, "files_of", lambda _: lambda _name: file)
    asked: list = []
    monkeypatch.setattr(cut.cutting, "shapes_of", lambda _files, some: asked.append(some) or {part: Shape(why="stuck" if len(asked) == 1 else "bodies", many=2) for part in some})
    design = kept_in(maker, crane())
    version = maker.designs.version(design, 1)
    pieces, shapes, said_it = cut.to_cut(maker.designs, design, version)
    assert [(one.name, one.group, one.copies, one.material, one.how) for one in pieces] == [("Plate", "Frame", 2, "6061", "sheet"), ("Motor", "Frame", 1, "", "bought")]
    assert said_it and list(shapes) == [("a.step", 1)]  # nobody cuts a motor
    for _ in range(2):
        text = cut.use(maker.designs, design, version)
    assert asked == [[("a.step", 1)]] * 2  # once more after it got stuck, and then never again
    assert "2 x Plate" in text and "2 separate bodies" in text and "bought: 1 x Motor" in text
    kind, body, head = cut.answer(maker.designs, f"/api/designs/{design.id}/1/cut.zip") or ("", b"", {})
    assert kind == "application/zip" and body.startswith(b"PK") and "zip" in head["Content_Disposition"]
    file.write_bytes(b"another one")
    cut.to_cut(maker.designs, design, version)
    assert len(asked) == 3


def test_a_drawn_design_whose_program_can_not_be_drawn_again_has_nothing_to_cut(maker: Maker) -> None:
    turn = Turn(maker.engine, maker.designs, kept_in(maker, crane()), maker.plugins, "Cut it")
    found = turn.use("cut_list", {})
    assert found.failed  # its exact shapes would have to be drawn once more (made/drawn.py), and this program is none
