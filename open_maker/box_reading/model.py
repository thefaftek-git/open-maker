"""Reads one 3D file inside its box: STL, 3MF, OBJ or STEP. It writes bare corners, and what the file says about itself.

    python model.py <file> <kind> <corners> <answer> [<name>]

Of a STEP file it also writes ``report``, beside the file: what ``exact.py`` finds in it. With a name, a mesh is made a solid body as well
(``solid.py``), and kept as ``real`` beside the file, just as the parts of a STEP file are: so a design can take it, cut it and save it as STEP.

Somebody else made the file, so nothing outside the box ever reads it. What comes out are numbers in millimetres: ``corners``
holds nine of them for each triangle, as 32-bit floats, and ``answer`` is a line of JSON.
"""

from __future__ import annotations

import json
import math
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import numpy as np

# With more than this it is only measured: a picture of it would take too long.
MOST_TRIANGLES = 600_000
UNPACKED_BYTES = 4_000_000_000
IN_MM = {"micron": 0.001, "millimeter": 1.0, "centimeter": 10.0, "inch": 25.4, "foot": 304.8, "meter": 1000.0}
NO_UNIT = "This kind of file has no unit. Its numbers are taken as millimetres."


class Unreadable(ValueError):
    pass


def stl(file: Path) -> tuple[np.ndarray, str]:
    data = file.read_bytes()
    count = int.from_bytes(data[80:84], "little") if len(data) >= 84 else 0
    if count and len(data) >= 84 + 50 * count:
        facets = np.frombuffer(data, dtype=[("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("more", "<u2")], count=count, offset=84)
        return facets["corners"], NO_UNIT
    number = rb"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
    found = re.findall(rb"vertex\s+(%s)\s+(%s)\s+(%s)" % (number, number, number), data)
    if not data.lstrip()[:5].lower() == b"solid" or not found or len(found) % 3:
        raise Unreadable
    return np.array(found, dtype="S32").astype(np.float64).reshape(-1, 3, 3), NO_UNIT


def obj(file: Path) -> tuple[np.ndarray, str]:
    points: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    with file.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            words = line.split()
            if not words:
                continue
            if words[0] == "v":
                points.append((float(words[1]), float(words[2]), float(words[3])))
            elif words[0] == "f":
                around = [int(word.split("/", 1)[0]) for word in words[1:]]
                around = [at - 1 if at > 0 else len(points) + at for at in around]
                faces += [(around[0], around[at], around[at + 1]) for at in range(1, len(around) - 1)]
    chosen = np.array(faces, dtype=np.int64).reshape(-1, 3)
    if not len(chosen) or chosen.min() < 0 or chosen.max() >= len(points):
        raise Unreadable
    return np.array(points, dtype=np.float64)[chosen], NO_UNIT


def three_mf(file: Path) -> tuple[np.ndarray, str]:
    """Every object where the file puts it. Some slicers keep each part in a file of its own inside the packet."""

    with zipfile.ZipFile(file) as packed:
        names = {"/" + one.filename.lstrip("/"): one for one in packed.infolist()}
        if sum(one.file_size for one in names.values()) > UNPACKED_BYTES:
            raise Unreadable
        roots = {}
        for name, one in names.items():
            if name.lower().endswith(".model"):
                roots[name] = ElementTree.fromstring(packed.read(one))  # noqa: S314 - in the box, where memory and time have an end
    main = next((name for name in roots if name.lower() == "/3d/3dmodel.model"), None) or next((name for name, root in roots.items() if root.find("{*}build") is not None), None)
    if main is None:
        raise Unreadable

    def placed(corners: np.ndarray, how: str | None) -> np.ndarray:
        if not how:
            return corners
        turn = np.array([float(one) for one in how.split()]).reshape(4, 3)
        return corners @ turn[:3] + turn[3]

    def of(where: str, number: str | None, deep: int = 0) -> list[np.ndarray]:
        thing = next((one for one in roots[where].iterfind("{*}resources/{*}object") if one.get("id") == number), None)
        if thing is None or deep > 8:
            return []
        parts = []
        mesh = thing.find("{*}mesh")
        if mesh is not None:
            points = np.array([[float(one.get(axis, "nan")) for axis in "xyz"] for one in mesh.iterfind("{*}vertices/{*}vertex")], dtype=np.float64).reshape(-1, 3)
            corners = np.array([[int(one.get(corner, "-1")) for corner in ("v1", "v2", "v3")] for one in mesh.iterfind("{*}triangles/{*}triangle")], dtype=np.int64).reshape(-1, 3)
            if len(corners):
                if corners.min() < 0 or corners.max() >= len(points):
                    raise Unreadable
                parts.append(points[corners])
        for one in thing.iterfind("{*}components/{*}component"):
            parts += [placed(corners, one.get("transform")) for corners in of(elsewhere(one, where), one.get("objectid"), deep + 1)]
        return parts

    def elsewhere(one: ElementTree.Element, where: str) -> str:
        path = next((value for name, value in one.attrib.items() if name.endswith("}path")), where)
        return path if path in roots else where

    found = [placed(corners, item.get("transform")) for item in roots[main].iterfind("{*}build/{*}item") for corners in of(elsewhere(item, main), item.get("objectid"))]
    if not found:
        raise Unreadable
    unit = roots[main].get("unit", "millimeter")
    return np.concatenate(found) * IN_MM.get(unit, 1.0), "" if unit == "millimeter" else f"Its unit is the {unit}, and this is worked out in millimetres."


def step(file: Path) -> tuple[np.ndarray, str]:
    """The whole assembly, read exactly (``box_reading/exact.py``). What is in it goes into ``report``, for the AI."""

    sys.path.append(str(Path(__file__).resolve().parent))  # Python in the box doesn't look beside a script by itself
    import exact

    return exact.read(file, file.with_name("report"), MOST_TRIANGLES)


def as_solid(file: Path, corners: np.ndarray, name: str) -> str:
    """Writes ``real`` beside the file: the bodies of the mesh as parts. In words what came of it, or why nothing did."""

    sys.path.append(str(Path(__file__).resolve().parent))
    import exact
    import solid

    try:
        made = solid.bodies(corners)
    except solid.NoSolid as why:
        return f"no: {why}"
    parts, roots, features, weights = [], [], {}, {}
    for number, shape in enumerate(made, 1):
        called = name if len(made) == 1 else f"{name}, body {number}"
        part = exact.Part(number, called, shape, places=[np.eye(4)[:3]])
        if not exact._mesh(part, *exact.FINE):
            continue
        parts.append(part)
        roots.append(exact.Node(called, part, np.eye(4)[:3], str(number), number=number))
        features[number], weights[number] = [], exact._weighed(shape)
    if not parts:
        return "no: the CAD kernel made no surfaces of it"
    exact._keep(file.with_name("real"), roots, parts, features, weights)
    return f"{len(parts)} bod{'y' if len(parts) == 1 else 'ies'}, {sum(weights[part.number][1] for part in parts) / 1000:.4g} cm³"


def main(file: str, kind: str, corners_file: str, answer_file: str, name: str = "") -> None:
    try:
        corners, says = {"stl": stl, "3mf": three_mf, "obj": obj, "step": step}[kind](Path(file))
        points = np.asarray(corners, dtype=np.float64).reshape(-1, 3)
        low, high = points.min(axis=0), points.max(axis=0)
        if not np.isfinite([low, high]).all() or np.abs([low, high]).max() > 1e6 or math.isclose(float((high - low).max()), 0):
            raise Unreadable
        few = len(corners) <= MOST_TRIANGLES
        if few:
            Path(corners_file).write_bytes(np.asarray(corners, dtype="<f4").tobytes())
        answer = {"ok": True, "low": low.tolist(), "high": high.tolist(), "triangles": len(corners), "drawn": few, "says": says}
        if name and kind != "step":
            answer["solid"] = as_solid(Path(file), np.asarray(corners, dtype=np.float64).reshape(-1, 3, 3), name)
    except Exception as exc:  # noqa: BLE001 - whatever is wrong with it, it can't be read
        answer = {"ok": False, "why": f"{type(exc).__name__}: {exc}"[:300]}
    Path(answer_file).write_text(json.dumps(answer), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:6])
