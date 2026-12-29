"""``trials.json`` beside a version, and for each trial a file with where everything was. A version without them shows those of the last one before it."""

from __future__ import annotations

import io
import itertools
from typing import Any

import numpy as np

from ..designs import FORMAT, Design, Designs, as_json, inside
from ..words import understood

FILE, HULLS = "trials.json", "hulls.npz"
MOST, MOST_HULL_BYTES = 12, 100_000_000
Hulls = dict[str, tuple[np.ndarray, np.ndarray]]  # by what the shape is: the corners of all its pieces, and where each piece ends


def frames(number: int) -> str:
    return f"trial-{number}.bin"


def _until(design: Design, number: int) -> list[int]:
    return sorted((version["number"] for version in design.versions if version["number"] <= number), reverse=True)


def written(design: Design, number: int) -> tuple[int, list[dict[str, Any]]] | None:
    for one in _until(design, number):
        try:
            said = understood(inside(design.folder, str(one), FILE).read_text(encoding="utf-8"))["trials"]
            if isinstance(said, list) and said and all(isinstance(trial, dict) and type(trial.get("id")) is int for trial in said):
                return one, said
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def keep(designs: Designs, design: Design, number: int, trial: dict[str, Any], content: bytes) -> list[dict[str, Any]]:
    """One with the same title takes the place of the one before. Those of an older version stay with that one."""

    before = written(design, number)
    mine = before[1] if before and before[0] == number else []
    trial["id"] = next(one for one in itertools.count(1) if one not in {other["id"] for other in mine}) if len(mine) < 900 else 1
    trials = [*(one for one in mine if one.get("title") != trial["title"]), trial][-MOST:]
    designs.keep_with(design, number, frames(trial["id"]), content)
    designs.keep_with(design, number, FILE, as_json({"format": FORMAT, "trials": trials}))
    return trials


def hulls(design: Design, number: int) -> Hulls:
    """The shapes that were split before, also for an older version: most parts of a machine stay the same."""

    for one in _until(design, number):
        try:
            where = inside(design.folder, str(one), HULLS)
            if where.stat().st_size <= MOST_HULL_BYTES:
                return read_hulls(where.read_bytes())
        except (OSError, ValueError, KeyError, EOFError):
            continue
    return {}


def read_hulls(content: bytes) -> Hulls:
    found: Hulls = {}
    with np.load(io.BytesIO(content), allow_pickle=False) as some:
        for name in some.files:
            kind, _, key = name.partition("-")
            if kind != "hull":
                continue
            points, ends = some[name], some[f"ends-{key}"]
            if points.ndim != 2 or points.shape[1] != 3 or points.dtype.kind != "f" or ends.ndim != 1 or ends.dtype.kind != "i" or not np.isfinite(points).all():
                raise ValueError(name)
            if (len(ends) and (ends[-1] != len(points) or np.diff(ends, prepend=0).min() < 4)) or (not len(ends) and len(points)):
                raise ValueError(name)
            found[key] = points.astype(np.float32), ends.astype(np.int64)
    return found


def keep_hulls(designs: Designs, design: Design, number: int, some: Hulls) -> None:
    content = io.BytesIO()
    np.savez_compressed(content, **{name: array for key, (points, ends) in some.items() for name, array in ((f"hull-{key}", points), (f"ends-{key}", ends))})
    designs.keep_with(design, number, HULLS, content.getvalue())
