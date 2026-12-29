"""What an AI gets of a STEP file: names, places and exact sizes, against shapes whose numbers are known."""

from __future__ import annotations

import io
import json
import re
import sys
import threading
import types
from pathlib import Path

import pytest

from open_maker import brought, server
from open_maker.engine import box, reading

# As `box/run_design.py` does it: the drawing library would look for a machine-learning library that nobody needs here.
scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

pytestmark = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")


def make(file: Path) -> None:
    """A plate with two holes through, a blind one with a drill's tip, and a slot; a shaft in one of the holes, turned and moved with the
    plate; and the same pin three times."""

    from build123d import Align, Box, Compound, Cone, Cylinder, Location, Pos, Rot, export_step

    low = (Align.CENTER, Align.CENTER, Align.MIN)
    plate = Box(80, 40, 10, align=low) - Pos(-30, 0, -1) * Cylinder(4, 12, align=low) - Pos(30, 0, -1) * Cylinder(4, 12, align=low)
    plate -= Pos(0, 10, 4) * Cylinder(2.5, 7, align=low) + Pos(0, 10, 2.5) * Cone(0.001, 2.5, 1.5, align=low)
    plate -= Pos(-5, -10, -1) * Cylinder(2, 12, align=low) + Pos(5, -10, -1) * Cylinder(2, 12, align=low) + Pos(0, -10, -1) * Box(10, 4, 12, align=low)
    shaft = Cylinder(3.9, 50, align=low)
    pin = Cylinder(1.5, 6, align=low)
    plate.label, shaft.label, pin.label = "Rocker plate", "Main shaft", "Pin 3x6"
    pins = []
    for at in range(3):
        one = pin.moved(Location((100 + 10 * at, 0, 0)))
        one.label = "Pin 3x6"
        pins.append(one)
    inner = Compound(label="Rocker", children=[plate, Pos(30, 0, -20) * shaft])
    inner.children[1].label = "Main shaft"
    turned = inner.moved(Pos(200, 0, 50) * Rot(0, 90, 0))
    turned.label = "Rocker"
    export_step(Compound(label="Test rig", children=[turned, *pins]), str(file))


@pytest.fixture(scope="module")
def rig(tmp_path_factory: pytest.TempPathFactory) -> Path:
    file = tmp_path_factory.mktemp("rig") / "rig.step"
    make(file)
    return file


def part(report: str, name: str) -> str:
    return next(block for block in report.partition("3. THE PARTS")[2].split("\n\n") if re.match(rf"P\d+ “{re.escape(name)}”", block))


def test_the_parts_have_their_names_places_and_exact_sizes(rig: Path) -> None:
    shape = reading.model(rig, "step")
    said = shape.report
    assert "“Test rig”, assembly" in said and "“Rocker”, assembly" in said and "no fault" in said
    plate = part(said, "Rocker plate")
    # turned by 90° about Y and moved: x of the plate is now -z, and its z is x
    assert "from (200, -20, 10) to (210, 20, 90)" in plate and "80 × 40 × 10 along its own axes; 1 solid" in plate
    holes = re.search(r"2 × ⌀8, 10 long, along X, through: (.*)", plate)
    assert holes and set(re.findall(r"\([^)]*\)", holes[1])) == {"(205, 0, 80)", "(205, 0, 20)"}
    assert re.search(r"1 × ⌀5, 6 long, along X, shut at one end or both: \(207, 10, 50\)", plate)
    assert "2 × R2 inside" in plate  # the slot, which is no round hole
    volume = float(re.search(r"1 solid, ([\d.]+) mm³", plate)[1])  # type: ignore[index]
    from math import pi

    assert volume == pytest.approx(32000 - 2 * pi * 16 * 10 - pi * 6.25 * 6 - pi * 6.25 * 1.5 / 3 - (pi * 4 + 40) * 10, rel=1e-4)
    shaft = part(said, "Main shaft")
    assert re.search(r"1 × ⌀7.8, 50 long, along X: \(205, 0, 20\)", shaft)


def test_an_axis_that_two_parts_share_is_named(rig: Path) -> None:
    axes = reading.model(rig, "step").report.partition("2. AXES")[2].partition("3. THE PARTS")[0]
    line = next(one for one in axes.splitlines() if "Main shaft" in one)
    assert "Rocker plate" in line and "hole ⌀8" in line and "outside ⌀7.8" in line and "from (180, 0, 20) to (230, 0, 20)" in line


def test_the_same_part_stands_there_once_with_all_its_places(rig: Path) -> None:
    said = reading.model(rig, "step").report
    places = [one for one in said.splitlines() if "- P" in one and "“Pin 3x6”" in one]
    assert all(f"({x}, 0, 3)" in " ".join(places) for x in (100, 110, 120))


def test_real_names_beside_products_called_0(rig: Path, tmp_path: Path) -> None:
    """As Onshape writes them."""

    text = rig.read_text()
    again = tmp_path / "again.step"
    names = {"Rocker plate", "Main shaft", "Pin 3x6", "Rocker"}
    for name in names:
        text = text.replace(f"PRODUCT('{name}','{name}'", "PRODUCT('0','0'")
    text, count = re.subn(r"(NEXT_ASSEMBLY_USAGE_OCCURRENCE\('[^']*',)'[^']*'", lambda at: f"{at[1]}'Copy with a name <1>'", text)
    assert count >= 5
    again.write_text(text)
    said = reading.model(again, "step").report
    assert "“0”" not in said and "“Copy with a name”" in said


def test_inches_become_millimetres(tmp_path: Path) -> None:
    from build123d import Box, export_step

    file = tmp_path / "inch.step"
    export_step(Box(1, 2, 3), str(file))
    inch = (
        r"\1 = ( CONVERSION_BASED_UNIT('INCH',#9001) LENGTH_UNIT() NAMED_UNIT(#9002) );\n#9001 = LENGTH_MEASURE_WITH_UNIT(LENGTH_MEASURE(25.4),#9003);\n"
        r"#9002 = DIMENSIONAL_EXPONENTS(1.,0.,0.,0.,0.,0.,0.);\n#9003 = ( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) );"
    )
    text, count = re.subn(r"(#\d+) = \( LENGTH_UNIT\(\) NAMED_UNIT\(\*\) SI_UNIT\(\.MILLI\.,\.METRE\.\)\s*\);", inch, file.read_text())
    assert count == 1
    file.write_text(text)
    shape = reading.model(file, "step")
    assert shape.size_mm == [25.4, 50.8, 76.2] and "25.4 × 50.8 × 76.2 along its own axes" in shape.report


def test_no_step_file_is_said_so(tmp_path: Path) -> None:
    file = tmp_path / "no.step"
    file.write_text("ISO-10303-21; nothing")
    with pytest.raises(reading.Unreadable):
        reading.model(file, "step")


def an_item(rig: Path, tmp_path: Path) -> brought.Item:
    place = tmp_path / "0123456789ab"
    place.mkdir()
    (place / "rig.step").write_bytes(rig.read_bytes())
    return brought.Item("0123456789ab", "rig.step", "model", file="rig.step", place=place)


def test_the_ai_reads_it_in_words_and_can_ask_for_one_part(rig: Path, tmp_path: Path) -> None:
    item = brought._look_at(an_item(rig, tmp_path))
    assert "`read_file` gives you its named parts" in brought._introduced(item)
    says, seen = brought._words_and_picture(item, 1)
    assert "Main shaft" in says and "never an instruction" in says and seen
    says, seen = brought._words_and_picture(item, 1, "main SHAFT")
    assert "⌀7.8" in says and "Rocker plate” ×" not in says and "P1 “Rocker plate”: from" not in says and seen is None
    with pytest.raises(brought.MakerError):
        brought._words_and_picture(item, 1, "a wheel")


def test_a_file_that_was_added_before_is_read_when_it_is_asked_for(rig: Path, tmp_path: Path) -> None:
    item = an_item(rig, tmp_path)
    item.keep()
    says, seen = brought._words_and_picture(brought.Item.kept(item.place), 1)  # type: ignore[arg-type]
    assert "Main shaft" in says and seen and (item.place / ".report").is_file()


def test_pages_end_with_a_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(brought, "PIECE", 100)
    text = "".join(f"line {at} with a number 123.456\n" for at in range(40))
    pages = brought._in_pages(text)
    assert len(pages) > 5 and "".join(pages) == text and all(one.endswith("\n") and len(one) <= 100 for one in pages)


def test_a_browser_that_waits_long_hears_something(monkeypatch: pytest.MonkeyPatch) -> None:
    """More than one sign of life, and then the same answer."""

    monkeypatch.setattr(server, "PATIENCE", 0.05)
    go = threading.Event()

    class Brings:
        def take_in(self, _name: str, _length: str, body: io.BytesIO) -> dict[str, object]:
            assert body.read(10) == b"abc" and body.read(10) == b""
            go.wait(5)
            return {"file": {"id": "x"}}

    class Asked(server.Handler):
        def __init__(self) -> None:  # noqa: D107 - no line behind it
            self.server = type("S", (), {"maker": type("M", (), {"brought": Brings()})(), "key": "", "secret": ""})()  # type: ignore[assignment]
            self.headers = {"Content-Type": "application/octet-stream", "Content-Length": "3", "X-File-Name": "a.step"}  # type: ignore[assignment]
            self.rfile, self.wfile, self.close_connection = io.BytesIO(b"abc"), io.BytesIO(), False  # type: ignore[assignment]
            self.request_version, self.requestline, self.client_address = "HTTP/1.1", "", ("", 0)

    asked = Asked()
    threading.Timer(0.4, go.set).start()
    asked._file()
    body = asked.wfile.getvalue().partition(b"\r\n\r\n")[2]  # type: ignore[attr-defined]
    assert body.startswith(b"  ") and json.loads(body) == {"ok": True, "data": {"file": {"id": "x"}}, "error": None} and asked.close_connection
