"""One trial of a machine in the locked box. Nothing that comes back is believed unread."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import tempfile
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from ..trying.kept import MOST_HULL_BYTES, Hulls, read_hulls
from ..words import understood
from . import box
from .errors import MakerError
from .geometry import is_number
from .reading import SCRIPTS, Unreadable, _left, _run_in_python

SECONDS, MEMORY = 420, 8 * 1024**3
MOST_BYTES = 100_000_000
WRONG = {
    "model": "The machine can't be put together for this: {about}",
    "burst": "The numbers burst: something pushes against itself much too hard. Usually two things begin inside each other, or a motor may push without any limit.",
}
_ONE = threading.Lock()  # each takes several cores


class Tried(NamedTuple):
    peaks: list[float]  # of each drive, N m or N
    marks: list[dict[str, Any]]  # who touched whom first, and when
    begins_in: list[dict[str, Any]]  # things that lie inside something at the start
    hardest: list[float]  # the hardest knock on each thing, in N
    speeds: list[float]  # of each part's joint in the end, degrees or mm per second
    times: np.ndarray
    whole: np.ndarray  # frames x 7: x, y, z in mm and a quaternion w, x, y, z
    joints: np.ndarray  # frames x parts
    things: np.ndarray  # frames x things x 7
    content: bytes  # the same four, as the page gets them
    means: Sequence[float] = ()  # of each drive: what it pulled with on average, N m or N
    work: Sequence[float] = ()  # of each drive: the work it did, in joules, whichever way it turned
    springs: Sequence[dict[str, float]] = ()  # of each spring: longest and shortest in mm, and the hardest pull in N
    magnets: Sequence[dict[str, float]] = ()  # of each pair: the nearest they came, and how far apart they are in the end, in mm
    sunk: Sequence[float] = ()  # of each thing: which share of it is under water in the end


def key(corners: np.ndarray, split: bool) -> str:
    return hashlib.sha256(np.ascontiguousarray(corners, dtype="<f4").tobytes() + (b"split" if split else b"whole")).hexdigest()[:32]


def simulate(job: dict[str, Any], shapes: list[tuple[np.ndarray, bool]], known: Hulls) -> tuple[Tried, Tried, Hulls]:
    """``shapes``: the triangles of each, and whether its hollows matter. Gives back what came out, the same with steps half as long, and the shapes as they were split."""

    if box.why_not() is not None:
        raise MakerError(503, "no_box", "Trying it out needs the locked box, which doesn't work on this computer.")
    if importlib.util.find_spec("mujoco") is None:
        raise MakerError(503, "no_engine", "Trying it out needs the package mujoco-core, which isn't installed here.")
    keys = [key(*one) for one in shapes]
    given: dict[str, np.ndarray] = {}
    for at, ((corners, _), name) in enumerate(zip(shapes, keys, strict=True)):
        if name in known:
            given[f"hull-{at}"], given[f"ends-{at}"] = known[name]
        else:
            given[f"mesh-{at}"] = np.asarray(corners, dtype=np.float32)
    job = {**job, "shapes": [{"ready": name in known, "split": split} for name, (_, split) in zip(keys, shapes, strict=True)]}
    with _ONE, tempfile.TemporaryDirectory(prefix="open-maker-", ignore_cleanup_errors=box.WINDOWS) as folder:
        root = Path(folder).resolve()
        script = shutil.copy(SCRIPTS / "motion.py", root / "motion.py")
        np.savez(root / "shapes.npz", **given)
        (root / "job").write_text(json.dumps(job), encoding="utf-8")
        try:
            _run_in_python([str(script), str(root / "job")], root, SECONDS, MEMORY)
        except Unreadable:
            raise MakerError(422, "not_tried", "Trying it took too long or needed too much memory, so there is no answer. A shorter time or fewer things help.") from None
        try:
            said = understood(_left(root / "answer"))
            if not isinstance(said, dict):
                raise ValueError
            if "wrong" in said:
                about = "".join(letter for letter in str(said.get("about") or "it doesn't say why") if letter.isprintable())[:200]
                raise MakerError(422, "not_tried", WRONG.get(str(said["wrong"]), WRONG["burst"]).format(about=about))
            many = (len(job["parts"]), len(job["things"]), len(job["drives"]), len(job.get("springs") or ()), len(job.get("magnets") or ()))
            tried, again = (_read(one, _bytes(root / name, MOST_BYTES), *many) for one, name in ((said, "frames"), (said["again"], "frames-again")))
            made = read_hulls(_bytes(root / "hulls.npz", MOST_HULL_BYTES))
            fresh = {keys[int(at)]: hull for at, hull in made.items() if at.isdigit() and int(at) < len(keys)}
        except MakerError:
            raise
        except (OSError, ValueError, KeyError, TypeError, IndexError, EOFError):
            raise MakerError(422, "not_tried", "Trying it ended without an answer.") from None
    return tried, again, {name: hull for name in keys if (hull := fresh.get(name) or known.get(name)) is not None}


def _bytes(where: Path, most: int) -> bytes:
    handle = os.open(where, os.O_RDONLY | (0 if box.WINDOWS else os.O_NOFOLLOW | os.O_NONBLOCK))
    with os.fdopen(handle, "rb") as some:
        content = some.read(most + 1)
    if len(content) > most:
        raise ValueError
    return content


def _read(said: dict[str, Any], content: bytes, parts: int, things: int, drives: int, springs: int = 0, magnets: int = 0) -> Tried:
    frames, its_parts, its_things, lines = (int(one) for one in np.frombuffer(content, "<u4", 4))
    if (its_parts, its_things, lines) != (parts, things, springs + magnets) or frames < 2 or len(content) != 16 + 4 * frames * (1 + 7 + parts + 7 * things + 6 * lines):
        raise ValueError
    times, whole, joints, thing, drawn = np.split(np.frombuffer(content, "<f4", offset=16).astype(np.float64), np.cumsum([frames, 7 * frames, parts * frames, 7 * things * frames]))
    if not all(np.isfinite(one).all() for one in (times, whole, joints, thing, drawn)):
        raise ValueError

    def met(one: dict[str, Any]) -> dict[str, Any]:
        return {"thing": _index(one["thing"], things), "part": None if one["part"] is None else _index(one["part"], parts), "other": None if one["other"] is None else _index(one["other"], things)}

    marks = [{"at": _some(one["at"]), **met(one)} for one in _list(said["marks"], 200)]
    begins = [{"mm": _some(one["mm"]), **met(one)} for one in _list(said["begins_in"], 200)]
    peaks, hardest, speeds = ([_some(one) for one in _list(said[name], many)] for name, many in (("peaks", drives), ("hardest", things), ("speeds", parts)))
    if (len(peaks), len(hardest), len(speeds)) != (drives, things, parts):
        raise ValueError
    means, work, sunk = ([_some(one) for one in _list(said.get(name, [0.0] * many), many)] for name, many in (("means", drives), ("work", drives), ("sunk", things)))
    sprung = [{key: _some(one[key]) for key in ("longest", "shortest", "hardest")} for one in _list(said.get("springs", []), springs)]
    near = [{key: _some(one[key]) for key in ("nearest", "last")} for one in _list(said.get("magnets", []), magnets)]
    if (len(means), len(work), len(sunk), len(sprung), len(near)) != (drives, drives, things, springs, magnets):
        raise ValueError
    return Tried(peaks, marks, begins, hardest, speeds, times, whole.reshape(frames, 7), joints.reshape(frames, parts), thing.reshape(frames, things, 7), content, means, work, sprung, near, sunk)


def _list(said: Any, most: int) -> list[Any]:
    if not isinstance(said, list) or len(said) > most:
        raise ValueError
    return said


def _some(value: Any) -> float:
    if not is_number(value) or abs(value) > 1e15:
        raise ValueError
    return float(value)


def _index(value: Any, many: int) -> int:
    if type(value) is not int or not 0 <= value < many:
        raise ValueError
    return value
