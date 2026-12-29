"""A mesh as a file, as something the page can draw, and in numbers."""

from __future__ import annotations

from typing import Any

from .stl import Corners, Triangle, binary_stl_bytes, mesh_dimensions

STL_HEADER = b"Open Maker"


def is_number(value: Any) -> bool:
    """A number to reckon with: no truth value, no NaN, and not a whole number of 400 digits, which no float can hold."""

    return type(value) in (int, float) and -1e300 < value < 1e300


def binary_stl(triangles: list[Triangle] | tuple[Triangle, ...]) -> bytes:
    return binary_stl_bytes(triangles, STL_HEADER)


def viewer_mesh(triangles: list[Triangle] | tuple[Triangle, ...]) -> dict[str, list[Any]]:
    """Indexed vertices for three.js; geometry is unchanged, only de-duplicated."""

    if isinstance(triangles, Corners):
        return _in_one_go(triangles)
    vertices: list[float] = []
    indices: list[int] = []
    lookup: dict[tuple[float, float, float], int] = {}
    for triangle in triangles:
        for point in triangle:
            index = lookup.get(point)
            if index is None:
                index = len(lookup)
                lookup[point] = index
                vertices.extend(point)
            indices.append(index)
    return {"vertices": vertices, "indices": indices}


def _in_one_go(triangles: Corners) -> dict[str, list[Any]]:
    """The same, in the same order: a corner gets its number where it comes for the first time."""

    import numpy as np

    points = np.ascontiguousarray(triangles.numbers.reshape(-1, 3) + 0.0)
    # Each corner as one number, so that one sort is enough. That two corners get the same one is as good as impossible, and it is looked at.
    bits, mixed = points.view(np.uint64), np.zeros(len(points), dtype=np.uint64)
    for axis in range(3):
        mixed = (mixed ^ bits[:, axis]) * np.uint64(0x9E3779B97F4A7C15)
        mixed ^= mixed >> np.uint64(29)
    _, first, numbers = np.unique(mixed, return_index=True, return_inverse=True)
    numbers = numbers.reshape(-1)
    if not np.array_equal(points[first[numbers]], points):
        return viewer_mesh(list(triangles))
    order = np.argsort(first)
    place = np.empty(len(order), dtype=np.int64)
    place[order] = np.arange(len(order))
    return {"vertices": points[first[order]].reshape(-1).tolist(), "indices": place[numbers].tolist()}


def size_mm(triangles: list[Triangle] | tuple[Triangle, ...]) -> list[float]:
    return [round(extent, 4) for extent in mesh_dimensions(triangles)]
