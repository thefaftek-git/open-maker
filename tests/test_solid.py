"""A mesh as a solid body: that an STL, 3MF or OBJ file becomes a part that can be cut and saved as STEP, and that an open skin is said."""

from __future__ import annotations

import importlib.util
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

scans = types.ModuleType("build123d.brep_from_stl")
scans.detect_primitives = None  # type: ignore[attr-defined]
sys.modules.setdefault(scans.__name__, scans)

HERE = Path(__file__).resolve().parent.parent / "open_maker" / "box_reading"


def _loaded(name: str):  # noqa: ANN202
    spec = importlib.util.spec_from_file_location(f"box_reading_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


solid = _loaded("solid")


def corners_of(shape, tolerance: float = 0.05) -> np.ndarray:  # noqa: ANN001
    points, triangles = shape.tessellate(tolerance, 0.3)
    return np.array([[one.X, one.Y, one.Z] for one in points])[np.array(triangles)]


def stl(file: Path, corners: np.ndarray) -> None:
    facets = np.zeros(len(corners), dtype=[("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("more", "<u2")])
    facets["corners"] = corners
    file.write_bytes(b"\0" * 80 + len(corners).to_bytes(4, "little") + facets.tobytes())


def volume(shape) -> float:  # noqa: ANN001
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps

    mass = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, mass)
    return mass.Mass()


def faces(shape) -> int:  # noqa: ANN001
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer

    count, each = 0, TopExp_Explorer(shape, TopAbs_FACE)
    while each.More():
        count += 1
        each.Next()
    return count


def plate():  # noqa: ANN201
    from build123d import Box, Cylinder, Pos

    return Box(60, 40, 5) - Pos(10, 5, 0) * Cylinder(4, 5)


def test_a_box_gets_its_six_sides_back() -> None:
    from build123d import Box

    (one,) = solid.bodies(corners_of(Box(30, 20, 10)))
    assert faces(one) == 6 and volume(one) == pytest.approx(6000)


def test_flat_sides_are_one_face_and_a_hole_stays_a_ring_of_flat_ones() -> None:
    corners = corners_of(plate())
    (one,) = solid.bodies(corners)
    assert 20 < faces(one) < len(corners) / 2
    assert volume(one) == pytest.approx(60 * 40 * 5 - np.pi * 16 * 5, rel=0.003)


def test_a_mesh_that_is_inside_out_is_a_body_all_the_same() -> None:
    from build123d import Box

    (one,) = solid.bodies(corners_of(Box(30, 20, 10))[:, ::-1])
    assert volume(one) == pytest.approx(6000)


def test_each_skin_is_a_body_of_its_own() -> None:
    from build123d import Box, Pos

    both = np.concatenate([corners_of(Box(10, 10, 10)), corners_of(Pos(30, 0, 0) * Box(5, 5, 5))])
    made = solid.bodies(both)
    assert [round(volume(one)) for one in made] == [1000, 125]


def test_the_same_corner_written_a_little_differently_is_one() -> None:
    from build123d import Box

    corners = corners_of(Box(30, 20, 10)).astype(np.float32).astype(np.float64)
    corners[::2] += 1e-7
    assert len(solid.bodies(corners)) == 1


@pytest.mark.parametrize(
    ("spoiled", "says"),
    [
        (lambda corners: corners[:-1], "its skin isn't closed: 3 edges with a triangle on one side only"),
        (lambda corners: corners[:2], "too few triangles"),
        (lambda corners: np.concatenate([corners, corners[:1] + [[0, 0, 0], [0, 0, 0], [0, 0, 30]]]), "more than two triangles meet"),
        (lambda corners: np.repeat(corners, solid.MOST_TRIANGLES // len(corners) + 1, axis=0), "triangles, and a solid can be made of"),
    ],
)
def test_why_a_mesh_is_no_body(spoiled, says: str) -> None:  # noqa: ANN001
    from build123d import Box

    with pytest.raises(solid.NoSolid, match=says):
        solid.bodies(spoiled(corners_of(Box(30, 20, 10))))


# In a design

needs_a_box = pytest.mark.skipif(box.why_not() is not None, reason="no locked box here")


@pytest.fixture(scope="module")
def engine() -> Iterator[Native]:
    one = Native()
    yield one
    one.close()


def design_with(tmp_path: Path, name: str, corners: np.ndarray) -> Design:
    designs = Designs(tmp_path / "designs", b"k" * 32)
    design = designs.new("Bracket")
    place = design.folder / "files" / "0123456789ab"
    place.mkdir(parents=True)
    stl(place / name, corners)
    brought.Item(place.name, name, "model", file=name, place=place).keep()
    return design


def program(body: str) -> str:
    return f"from build123d import *\nPARAMS = {{}}\n\n\ndef build(p):\n{''.join(f'    {line}{chr(10)}' for line in body.splitlines())}"


@needs_a_box
def test_a_design_takes_the_mesh_cuts_it_and_saves_it_as_step(engine: Native, tmp_path: Path) -> None:
    design = design_with(tmp_path, "Old bracket.stl", corners_of(plate()))
    files = brought.files_of(design)
    whole = engine.draw(program('return step("Old bracket.stl")'), None, files=files)
    assert whole.parts[0].real[0]["name"] == "Old bracket" and np.ptp(np.asarray(whole.triangles).reshape(-1, 3), axis=0).round(2).tolist() == [60, 40, 5]
    assert (design.folder / "files" / "0123456789ab" / ".real").is_file()
    cut = engine.draw(program('old = step("Old bracket.stl")\nreturn old.shape - Pos(-15, 0, 0) * Cylinder(6, 20)'), None, files=files)
    was, now = _volume(whole), _volume(cut)
    assert was - now == pytest.approx(np.pi * 36 * 5, rel=0.01)
    written = engine.step(program('return step("Old bracket.stl")'), None, "Old bracket", files=files)
    assert written.startswith(b"ISO-10303-21") and b"MANIFOLD_SOLID_BREP" in written and b"Old bracket" in written


def _volume(drawing) -> float:  # noqa: ANN001
    corners = np.asarray(drawing.triangles, dtype=np.float64).reshape(-1, 3, 3)
    return abs(float(np.einsum("ij,ij->i", corners[:, 0], np.cross(corners[:, 1], corners[:, 2])).sum()) / 6)


@needs_a_box
def test_an_open_mesh_is_refused_in_words_and_not_tried_again(engine: Native, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    design = design_with(tmp_path, "Scan.stl", corners_of(plate())[:-2])
    files = brought.files_of(design)
    with pytest.raises(MakerError, match="\"Scan.stl\" can’t be taken as a solid: its skin isn't closed") as refused:
        engine.draw(program('return step("Scan.stl")'), None, files=files)
    assert "draw after it" in str(refused.value)
    monkeypatch.setattr(brought.reading, "model", lambda *given, **more: pytest.fail("read once more"))
    with pytest.raises(MakerError, match="its skin isn't closed"):
        files("Scan.stl")


def test_the_ai_is_told_what_a_mesh_can_be(tmp_path: Path) -> None:
    place = tmp_path / "0123456789ab"
    place.mkdir()
    said = brought._introduced(brought.Item(place.name, "Old bracket.stl", "model", file="Old bracket.stl", place=place))
    assert "`step(\"Old bracket.stl\")` is that mesh as one solid body" in said
