"""The shapes of a flat drawing, as a design's program gets them from ``outline("Logo.svg")``.

An SVG or a DXF file was read when it was added (``box_reading/outline.py``): its closed lines became flat faces, with the closed lines
inside them as holes, and all of it lies on the ground at z = 0, in millimetres. Here a program takes them as a sketch of build123d,
which it can extrude, cut out of something, move, turn and scale like one it drew itself.

This runs in the box, with the program of a design. It reads what ``outline.py`` left, which came out of a box itself.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path


class Outlines:
    """What ``outline`` is in a program."""

    def __init__(self, given: dict) -> None:
        self._given, self._read = given, {}

    def __call__(self, name, *which, layer=None, lines=False):  # noqa: ANN001, ANN002, ANN204
        """The closed shapes of the file as one sketch. ``which``: only these, by their numbers in what ``read_file`` says, 1 for F1.
        ``layer``: only those of this layer of a DXF file. ``lines=True``: the lines that don't close instead, as a curve."""

        from build123d import Curve, Face, Sketch, Wire

        if not isinstance(name, str) or name not in self._given:
            raise ValueError(f"outline takes the name of an SVG or a DXF file of this design, written out: {', '.join(repr(one) for one in self._given) or 'there is none'}")
        kind, letter = ("line", "L") if lines else ("face", "F")
        have = [(about, shape) for about, shape in self._shapes(name) if about["kind"] == kind]
        if not have:
            raise ValueError(f"{name!r} has no {'lines that stay open' if lines else 'closed shapes: its lines don’t close. Look at them with outline(..., lines=True), or tell the person'}")
        chosen = have
        if which:
            numbers = [int(str(one).upper().removeprefix(letter)) if str(one).upper().removeprefix(letter).isdigit() else 0 for one in which]
            if any(not 1 <= one <= len(have) for one in numbers):
                raise ValueError(f"{name!r} has {letter}1 to {letter}{len(have)}, and outline was asked for {', '.join(repr(one) for one in which)}")
            chosen = [have[one - 1] for one in numbers]
        if layer is not None:
            layers = sorted({about.get("layer", "") for about, _ in have})
            chosen = [one for one in chosen if one[0].get("layer", "") == layer]
            if not chosen:
                raise ValueError(f"nothing of {name!r} is in a layer {layer!r}. Its layers: {', '.join(repr(one) for one in layers if one) or 'it has none'}")
        return Curve([Wire(shape) for _, shape in chosen]) if lines else Sketch([Face(shape) for _, shape in chosen])

    def _shapes(self, name: str) -> list:
        if name not in self._read:
            from OCP.BinTools import BinTools
            from OCP.TopAbs import TopAbs_FACE
            from OCP.TopoDS import TopoDS, TopoDS_Iterator, TopoDS_Shape

            packed = self._given[name]
            with zipfile.ZipFile(packed) as inside:
                index = json.loads(inside.read("index.json"))["shapes"]
                alone = Path(packed).with_name("shapes")
                alone.write_bytes(inside.read("shapes.bin"))
            whole = TopoDS_Shape()
            BinTools.Read_s(whole, str(alone))
            alone.unlink()
            found, each = [], TopoDS_Iterator(whole)
            while each.More():
                one = each.Value()
                found.append(TopoDS.Face_s(one) if one.ShapeType() == TopAbs_FACE else TopoDS.Wire_s(one))
                each.Next()
            if len(found) != len(index):
                raise ValueError(f"the shapes of {name!r} can't be read. Add the file once more")
            self._read[name] = list(zip(index, found, strict=True))
        return self._read[name]
