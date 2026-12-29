"""How much two parts of a STEP file have in common, as exact shapes. In the box, with ``parts/rays.py`` beside it.

    python clash.py <job>

``job`` says which files there are and which pairs to look at. For each one a line goes into ``lines``: its number, the volume in cubic
millimetres and its middle as the first part sees it, or null when the kernel can't say. Whoever started this watches the lines: on a faulty surface the kernel may never end.
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

import numpy as np


def main(job: str) -> None:
    sys.path.append(str(Path(__file__).resolve().parent))
    import rays
    from OCP.BinTools import BinTools
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.BRepGProp import BRepGProp
    from OCP.gp import gp_Trsf
    from OCP.GProp import GProp_GProps
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS_Shape

    asked = json.loads(Path(job).read_text(encoding="utf-8"))
    files = {name: zipfile.ZipFile(where) for name, where in asked["files"].items()}
    shapes: dict = {}
    closed: dict = {}
    meshes = {(name, number): mesh for name, inside in files.items() for number, mesh in _meshes(inside)}
    alone = Path(job).with_name("shape")

    def exact(file: str, number: int):  # noqa: ANN202
        if (file, number) not in shapes:
            alone.write_bytes(files[file].read(f"shapes/{number}.bin"))
            shapes[file, number] = TopoDS_Shape()
            BinTools.Read_s(shapes[file, number], str(alone))
        return shapes[file, number]

    def in_common(one: list, other: list, between: list, least: float) -> list | None:
        a, b, way = meshes[tuple(one)], meshes[tuple(other)], np.array(between)
        for its in (one, other):
            if tuple(its) not in closed:
                closed[tuple(its)] = _closed(meshes[tuple(its)])
        if not _may_meet(rays, a, b @ way[:, :3].T + way[:, 3], least, (closed[tuple(one)], closed[tuple(other)])):
            return [0.0, 0.0, 0.0, 0.0]
        go = gp_Trsf()
        go.SetValues(*(float(value) for value in way.reshape(-1)))
        both = BRepAlgoAPI_Common(exact(*one), exact(*other).Located(TopLoc_Location(go), False))
        if not both.IsDone() or both.Shape().IsNull():
            return None
        mass = GProp_GProps()
        BRepGProp.VolumeProperties_s(both.Shape(), mass)
        return [abs(mass.Mass()), *mass.CentreOfMass().Coord()]

    with Path(job).with_name("lines").open("a", encoding="utf-8") as said:
        for number, pair in asked["pairs"]:
            said.write(json.dumps({"begins": number}) + "\n")
            said.flush()
            try:
                common = in_common(*pair)
            except Exception:  # noqa: BLE001 - the CAD kernel has many
                common = None
            said.write(json.dumps({"number": number, "common": common}) + "\n")
            said.flush()


def _meshes(inside: zipfile.ZipFile) -> list:
    with inside.open("points.npy") as some:
        points = np.load(some, allow_pickle=False).astype(np.float64)
    with inside.open("corners.npy") as some:
        corners = np.load(some, allow_pickle=False).astype(np.int64)
    found, a, b = [], 0, 0
    for part in json.loads(inside.read("index.json"))["parts"]:
        found.append((part["part"], points[a : a + part["points"]][corners[b : b + part["corners"]]]))
        a, b = a + part["points"], b + part["corners"]
    return found


def _may_meet(rays, a: np.ndarray, b: np.ndarray, least: float, closed: tuple = (True, True)) -> bool:  # noqa: ANN001
    """Whether they are in each other by more than ``least`` millimetres. By their triangles, which is ten times faster. Only where these say that there is nothing in common, or a mesh has a hole and says nothing at all, is that the end or not."""

    boxes = [(one.min(axis=1), one.max(axis=1)) for one in (a, b)]
    low, high = (pick([edge(axis=0) for edge in ends], axis=0) for pick, ends in ((np.max, (a.reshape(-1, 3).min, b.reshape(-1, 3).min)), (np.min, (a.reshape(-1, 3).max, b.reshape(-1, 3).max))))
    if (high - low < max(0.01, least)).any():
        return False
    there = [int(((least <= high) & (most >= low)).all(axis=1).sum()) for least, most in boxes]
    if not all(there):  # one has no surface where both boxes are: so all of that place lies in it, or nothing of it
        return all(not whole or _within(rays, one, (low + high) / 2) for one, many, whole in zip((a, b), there, closed, strict=True) if not many)
    return _deep(rays, a, b, least) or not all(closed)


def _deep(rays, a: np.ndarray, b: np.ndarray, least: float) -> bool:  # noqa: ANN001
    """Along the three axes: how long the stretches of a line are that lie in both. The shortest way through tells how thick it is what they
    share. Round things are drawn with straight sides, so a shaft that fits its hole exactly seems to be in it by a little all around."""

    found = []
    for axis in (2, 0, 1):
        lines = rays.shared(a, b, axis, fine=48)
        if lines is None:
            continue
        some = []
        for mesh in (a, b):
            here = np.ones(len(mesh), dtype=bool)
            for side, along in zip(rays.ACROSS[axis], (lines.u, lines.v), strict=True):
                here &= (mesh[:, :, side].min(axis=1) <= along[-1]) & (mesh[:, :, side].max(axis=1) >= along[0])
            some.append(rays.through(mesh[here], lines))
        shared = np.concatenate([np.minimum(a_end, b_end) - np.maximum(a_begin, b_begin) for a_begin, a_end, b_begin, b_end in rays._on_the_same(*some)] or [np.zeros(0)])
        shared = shared[shared > 1e-4]
        if len(shared):
            found.append(float(np.quantile(shared, 0.75)))
            if least == 0:
                return True
    return bool(found) and min(found) > least


def _within(rays, mesh: np.ndarray, point: np.ndarray) -> bool:  # noqa: ANN001
    lines = rays.grid(2, point - 0.05, point + 0.05, 12)
    met = rays.through(mesh, lines)
    return bool(((met.begin <= point[2]) & (met.end >= point[2])).any())


def _closed(mesh: np.ndarray) -> bool:
    """Whether each side of a triangle has another triangle on it that goes the other way."""

    points, number = np.unique(np.round(mesh.reshape(-1, 3) * 1000).astype(np.int64), axis=0, return_inverse=True)
    a, b, c = number.reshape(-1, 3).T
    some = (a != b) & (b != c) & (a != c)
    begins, ends = np.concatenate([a[some], b[some], c[some]]), np.concatenate([b[some], c[some], a[some]])
    there, back = np.sort(begins * len(points) + ends), np.sort(ends * len(points) + begins)
    return bool(len(there) and (there == back).all())


if __name__ == "__main__":
    main(sys.argv[1])
