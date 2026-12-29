"""A design as one page to send: what is in it, and that nothing in a name can break out of the place where it stands."""

from __future__ import annotations

import base64
import gzip
import json
import re
import struct
from pathlib import Path

import numpy as np
import pytest

from open_maker import share
from open_maker.designs import Designs
from open_maker.engine import Drawing
from open_maker.engine.errors import MakerError
from open_maker.engine.geometry import binary_stl
from open_maker.parts.named import Part

TETRA = [((0, 0, 0), (0, 10, 0), (10, 0, 0)), ((0, 0, 0), (10, 0, 0), (0, 0, 10)), ((0, 0, 0), (0, 0, 10), (0, 10, 0)), ((10, 0, 0), (0, 10, 0), (0, 0, 10))]


def moved(by: float) -> list:
    return [tuple((x + by, y, z) for x, y, z in corner) for corner in TETRA]


def of(page: bytes, what: str) -> str:
    return re.search(rf'<script type="[a-z/-]+" id="{what}">(.*?)</script>', page.decode("utf-8"), re.DOTALL)[1]


@pytest.fixture
def made(tmp_path: Path) -> tuple[Designs, object, object]:
    designs = Designs(tmp_path / "designs", b"k" * 32)
    design = designs.new("Lamp </script><script>alert(1)</script> & co")
    triangles = [*TETRA, *moved(20)]
    joint = {"round": [[0.0, 0.0, 0.0], [0.0, 0.0, 1.0]], "from": -30.0, "to": 90.0, "at": 10.0, "label": "Arm"}
    parts = (Part("Foot", TETRA), Part("Arm </script>", moved(20), on="Foot", bends=joint))
    version = designs.add(design, Drawing("PARAMS = {}", {}, {}, triangles, binary_stl(triangles), (), parts), "First")
    return designs, design, version


def test_the_page_holds_the_shape_its_parts_and_no_program(made: tuple) -> None:
    designs, design, version = made
    page = share.page(designs, design, version)
    text = page.decode("utf-8")
    said = json.loads(of(page, "about"))
    assert said["title"] == design.title and said["number"] == 1 and said["size_mm"] == [30, 10, 10]
    assert [(part["name"], part["triangles"]) for part in said["parts"]] == [("Foot", 4), ("Arm </script>", 4)]
    assert said["parts"][1]["bends"]["label"] == "Arm" and said["parts"][1]["on"] == "Foot" and "bends" not in said["parts"][0]
    plain = gzip.decompress(base64.b64decode(of(page, "mesh")))
    points, numbers = struct.unpack("<II", plain[:8])
    assert numbers == 24 and len(plain) == 8 + points * 12 + numbers * 4
    corners = np.frombuffer(plain, dtype="<f4", count=points * 3, offset=8).reshape(-1, 3)
    assert corners.min(axis=0).tolist() == [0, 0, 0] and corners.max(axis=0).tolist() == [30, 10, 10]
    assert "PARAMS" not in text and str(designs.root_of(design.folder)) not in text and "three.js authors, MIT License" in text
    assert text.count("<script") == 3 and text.count("</script>") == 3  # nothing in a name or in the script ends one early
    assert "<title>Lamp &lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt; &amp; co</title>" in text


def test_the_same_design_gives_the_same_page(made: tuple) -> None:
    assert share.page(*made) == share.page(*made)


def test_without_its_script_it_says_so(made: tuple, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(share, "VIEWER", tmp_path / "gone.js")
    with pytest.raises(MakerError) as wrong:
        share.page(*made)
    assert wrong.value.code == "no_page_to_send"


def test_a_script_can_not_end_its_own_place(made: tuple, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "viewer.js").write_text('const says = "</script><p>out</p></SCRIPT>";', encoding="utf-8")
    monkeypatch.setattr(share, "VIEWER", tmp_path / "viewer.js")
    text = share.page(*made).decode("utf-8")
    assert '"<\\/script><p>out</p><\\/SCRIPT>"' in text and text.count("</script>") == 3
