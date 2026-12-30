"""A flat drawing as the start of a design: that an SVG or a DXF file is read as closed shapes with their holes, in millimetres, and that a program extrudes them."""

from __future__ import annotations

import importlib.util
import json
import sys
import types
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from open_maker import brought
from open_maker.designs import Design, Designs
from open_maker.engine import box
from open_maker.engine.errors import MakerError
from open_maker.engine.native import Native
from open_maker.engine.program import files_in, outlines_in, taken_in

scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

HERE = Path(__file__).resolve().parent.parent / "open_maker" / "box_reading"
spec = importlib.util.spec_from_file_location("box_reading_outline", HERE / "outline.py")
outline = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
spec.loader.exec_module(outline)  # type: ignore[union-attr]

PLATE = """<svg xmlns="http://www.w3.org/2000/svg" width="120mm" height="80mm" viewBox="0 0 120 80">
  <rect id="plate" x="5" y="5" width="110" height="70" fill="none" stroke="black"/>
  <circle cx="20" cy="20" r="4" fill="none" stroke="black"/>
  <path d="M 40 30 L 80 30 L 80 50 L 40 50 Z" fill="none" stroke="red"/>
  <circle cx="60" cy="40" r="5" fill="none" stroke="red"/>
  <path d="M 10 70 L 30 60 L 50 70" fill="none" stroke="blue"/>
  <path id="star" d="M 90 50 l 10 0 l 0 10 l -10 0 z" fill="green"/>
</svg>"""
ICON = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill-rule="evenodd" d="M2 2h20v20h-20zM7 7h10v10h-10z"/></svg>'


def a_dxf(file: Path, unit: int = 1) -> None:
    """A plate of 5 × 3 with a round corner, two round holes and a square one out of four lines, and marks in a layer of their own."""

    import ezdxf

    drawing = ezdxf.new("R2010")
    drawing.units = unit
    space = drawing.modelspace()
    space.add_lwpolyline([(0, 0), (4, 0, 0.4142135623730951), (5, 1), (5, 3), (0, 3)], format="xyb", close=True, dxfattribs={"layer": "CUT"})
    for middle in ((1, 1), (4, 2)):
        space.add_circle(middle, 0.25, dxfattribs={"layer": "CUT"})
    for a, b in (((2, 1), (3, 1)), ((3, 2), (2, 2)), ((3, 1), (3, 2)), ((2, 2), (2, 1))):  # not in the order in which they go round
        space.add_line(a, b, dxfattribs={"layer": "CUT"})
    space.add_line((0.5, 2.5), (4.5, 2.5), dxfattribs={"layer": "MARK"})
    space.add_text("HELLO", dxfattribs={"layer": "MARK"})
    drawing.saveas(file)


def read(tmp_path: Path, name: str, content: str | None = None, **more: int) -> tuple[list, list, list[str], np.ndarray, np.ndarray]:
    file = tmp_path / name
    if content is None:
        a_dxf(file, **more)
    else:
        file.write_text(content, encoding="utf-8")
    return outline.read(file, name.rsplit(".", 1)[1])


def test_lines_of_an_svg_that_close_are_faces_with_what_is_inside_as_holes(tmp_path: Path) -> None:
    faces, lines, says, low, high = read(tmp_path, "plate.svg", PLATE)
    assert says == [] and np.allclose(low, [5, 5], atol=1e-4) and np.allclose(high, [115, 75], atol=1e-4)
    plate, star, island = faces
    assert plate["holes"] == 2 and plate["area"] == pytest.approx(110 * 70 - np.pi * 16 - 40 * 20, rel=1e-4)
    assert star["name"] == "star" and star["area"] == pytest.approx(100, rel=1e-4)
    assert island["area"] == pytest.approx(np.pi * 25, rel=1e-4)  # the round one inside the square hole is a face again
    assert len(lines) == 1 and lines[0]["long"] == pytest.approx(2 * np.hypot(20, 10), rel=1e-4)


def test_an_svg_counts_from_the_bottom_of_its_page_and_y_goes_up(tmp_path: Path) -> None:
    faces, *_ = read(tmp_path, "plate.svg", PLATE)
    star = faces[1]
    assert np.allclose(star["low"], [90, 20], atol=1e-4) and np.allclose(star["high"], [100, 30], atol=1e-4)  # 50 to 60 from the top of a page of 80


def test_an_svg_without_a_size_says_so_and_a_fill_with_a_hole_is_one_face(tmp_path: Path) -> None:
    faces, lines, says, low, high = read(tmp_path, "icon.svg", ICON)
    assert len(faces) == 1 and faces[0]["holes"] == 1 and faces[0]["area"] == pytest.approx(300) and not lines
    assert says == ["It gives no size in millimetres or inches, so one of its units is taken as one millimetre. Scale it to the size that is meant."]


def test_a_dxf_in_inches_with_layers_arcs_and_lines_in_any_order(tmp_path: Path) -> None:
    faces, lines, says, low, high = read(tmp_path, "plate.dxf")
    assert np.allclose(low, [0, 0], atol=1e-3) and np.allclose(high, [127, 76.2], atol=1e-3)
    (plate,) = faces
    inch2 = 25.4**2
    assert plate["layer"] == "CUT" and plate["holes"] == 3
    assert plate["area"] == pytest.approx((15 - (1 - np.pi / 4) - 2 * np.pi * 0.25**2 - 1) * inch2, rel=1e-4)
    assert [one["layer"] for one in lines] == ["MARK"] and lines[0]["long"] == pytest.approx(101.6)
    assert says == ["Its unit is the inch, and this is worked out in millimetres.", "Left out, because it is no line: 1 TEXT."]


def test_a_dxf_without_a_unit_is_taken_in_millimetres(tmp_path: Path) -> None:
    *_, says, low, high = read(tmp_path, "plate.dxf", unit=0)
    assert np.allclose(high, [5, 3], atol=1e-4) and says[0] == "It names no unit. Its numbers are taken as millimetres."


@pytest.mark.parametrize(("name", "content", "why"), [("a.svg", "<svg", "no SVG that can be read"), ("a.svg", '<svg xmlns="http://www.w3.org/2000/svg"/>', "no shapes in it"), ("a.dxf", "nothing", "no DXF that can be read")])
def test_what_is_no_drawing_is_said(tmp_path: Path, name: str, content: str, why: str) -> None:
    with pytest.raises(outline.Unreadable, match=why):
        read(tmp_path, name, content)


def test_the_words_for_the_ai_list_the_shapes(tmp_path: Path) -> None:
    faces, lines, says, low, high = read(tmp_path, "plate.dxf")
    told = outline._told("dxf", faces, lines, low, high, says)
    assert "A flat drawing (DXF), 127 × 76.2 mm, from (0, 0) to (127, 76.2)." in told and "1 closed shape and 1 line that doesn't close." in told
    assert 'Its layers: "CUT", "MARK".' in told and 'F1: 127 × 76.2 mm, from (0, 0) to (127, 76.2), ' in told and '3 holes, layer "CUT"' in told
    assert 'L1: 101.6 mm long, from (12.7, 63.5) to (114.3, 63.5), layer "MARK"' in told


def test_which_files_a_program_takes() -> None:
    code = 'from build123d import *\ndef build(p):\n    return extrude(outline("Logo.svg", 1), 3) + step("Old.stl").shape + extrude(outline("Logo.svg", 2), 1)'
    assert outlines_in(code) == ["Logo.svg"] and files_in(code) == ["Old.stl"] and taken_in(code) == ["Old.stl", "outline/Logo.svg"]


# In a design

needs_a_box = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")


@pytest.fixture(scope="module")
def engine() -> Iterator[Native]:
    one = Native()
    yield one
    one.close()


@pytest.fixture
def design(tmp_path: Path) -> Design:
    designs = Designs(tmp_path / "designs", b"k" * 32)
    made = designs.new("Plate")
    for at, name in enumerate(("Plate.svg", "Plate.dxf")):
        place = made.folder / "files" / f"0123456789a{at}"
        place.mkdir(parents=True)
        if name.endswith("svg"):
            (place / name).write_text(PLATE, encoding="utf-8")
        else:
            a_dxf(place / name)
        looked = brought._look_at(brought.Item(place.name, name, "outline", file=name, place=place))
        assert not looked.trouble, looked.trouble
        looked.keep()
    return made


def program(body: str) -> str:
    return f"from build123d import *\nPARAMS = {{'t': {{'value': 3, 'min': 1, 'max': 9, 'step': 1, 'label': 'Thickness'}}}}\n\n\ndef build(p):\n{''.join(f'    {line}{chr(10)}' for line in body.splitlines())}"


def volume(drawing) -> float:  # noqa: ANN001
    corners = np.asarray(drawing.triangles, dtype=np.float64).reshape(-1, 3, 3)
    return abs(float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum()) / 6)


@needs_a_box
def test_the_card_and_what_the_ai_reads(design: Design) -> None:
    svg, dxf = (brought.Item.kept(design.folder / "files" / f"0123456789a{at}") for at in range(2))
    assert svg and dxf and svg.says == "110 × 70 mm" and svg.seen == "image/png" and (svg.place / ".picture").read_bytes().startswith(b"\x89PNG")
    assert svg.more == "110 × 70 mm (x, y), 3 closed shapes and 1 line that doesn’t close."
    assert dxf.more == "127 × 76.2 mm (x, y), 1 closed shape and 1 line that doesn’t close. Its unit is the inch, and this is worked out in millimetres. Left out, because it is no line: 1 TEXT."
    assert '`outline("Plate.svg")` is its closed shapes as a flat sketch' in brought._introduced(svg)
    words, picture = brought._words_and_picture(dxf, 1)
    assert "What is in it, page 1 of 1:" in words and 'F1: 127 × 76.2 mm' in words and brought.MATERIAL in words and picture is not None
    with pytest.raises(MakerError, match="It has 1 page"):
        brought._words_and_picture(dxf, 2)


@needs_a_box
def test_a_program_extrudes_the_shapes(engine: Native, design: Design) -> None:
    files = brought.files_of(design)
    plate = (110 * 70 - np.pi * 16 - 40 * 20) * 3
    assert volume(engine.draw(program('return extrude(outline("Plate.svg", 1), 3)'), None, files=files)) == pytest.approx(plate, rel=0.002)
    both = engine.draw(program('return extrude(outline("Plate.svg", "F1", "F3"), 3)'), None, files=files)
    assert volume(both) == pytest.approx(plate + np.pi * 25 * 3, rel=0.002)
    whole = engine.draw(program('return extrude(outline("Plate.svg"), 2)'), None, files=files)
    assert np.ptp(np.asarray(whole.triangles).reshape(-1, 3), axis=0).round(2).tolist() == [110, 70, 2]
    cut = engine.draw(program('return Pos(63.5, 38.1, 0) * Box(140, 90, 4) - extrude(outline("Plate.dxf", layer="CUT"), 10, both=True)'), None, files=files)
    inch2 = 25.4**2
    assert volume(cut) == pytest.approx((140 * 90 - (15 - (1 - np.pi / 4) - 2 * np.pi * 0.25**2 - 1) * inch2) * 4, rel=0.002)
    swept = engine.draw(program('path = outline("Plate.dxf", lines=True)\nreturn sweep(Pos(12.7, 63.5, 0) * (Plane.YZ * Circle(1)), path.wires()[0])'), None, files=files)
    assert volume(swept) == pytest.approx(np.pi * 101.6, rel=0.01)


@needs_a_box
@pytest.mark.parametrize(
    ("body", "says"),
    [
        ('return extrude(outline("Other.svg"), 3)', 'This design has no SVG or DXF file "Other.svg". It has "Plate.svg", "Plate.dxf".'),
        ('return extrude(outline("Plate.svg", 7), 3)', "'Plate.svg' has F1 to F3, and outline was asked for 7"),
        ('return extrude(outline("Plate.dxf", layer="ENGRAVE"), 3)', "nothing of 'Plate.dxf' is in a layer 'ENGRAVE'. Its layers: 'CUT'"),
    ],
)
def test_what_is_not_there_is_said(engine: Native, design: Design, body: str, says: str) -> None:
    with pytest.raises(MakerError) as refused:
        engine.draw(program(body), None, files=brought.files_of(design))
    assert says in f"{refused.value} {refused.value.traceback}"


@needs_a_box
def test_a_file_that_is_no_drawing_keeps_its_card_with_the_reason(tmp_path: Path) -> None:
    place = tmp_path / "0123456789ab"
    place.mkdir()
    (place / "Empty.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    looked = brought._look_at(brought.Item(place.name, "Empty.svg", "outline", file="Empty.svg", place=place))
    assert looked.trouble == "No shapes could be read from it: no shapes in it." and not looked.file


def test_the_kinds_for_the_page() -> None:
    assert brought.KINDS["svg"] == brought.KINDS["dxf"] == "outline" and json.dumps(brought.Brought.limits())
