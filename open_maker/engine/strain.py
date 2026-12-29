"""One stress test in the locked box. Nothing that comes back is believed unread."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from ..words import understood
from . import box
from .errors import MakerError
from .geometry import is_number
from .reading import SCRIPTS, Unreadable, _left, _run_in_python

SECONDS, MEMORY = 240, 10 * 1024**3
MOST_BYTES = 200_000_000
WRONG = {
    "bodies": "This part is made of several bodies, or of surfaces only. Only one solid body can be tested.",
    "mesh": "Its shape could not be cut into small enough pieces for this. Very thin edges or faulty surfaces do that.",
    "large": "It is too large or has too many small shapes for this.",
    "loose": "Nothing holds it against this load: it would move or turn away as a whole. Hold it in one more place, or let the loads balance each other.",
    "unsolved": "The numbers for this did not settle, so there is no answer.",
    "no hole": "There is no round hole or round outside at {about}.",
    "no face": "There is no surface of this part near {about}.",
}
NUMBERS = ("largest_mpa", "elsewhere_mpa", "rough_mpa", "rough_elsewhere_mpa", "moves_mm", "mm3", "mesh_mm3", "thick_mm")
_ONE = threading.Lock()  # each takes several cores and gigabytes


class Reckoned(NamedTuple):
    numbers: dict[str, float]
    largest_at: tuple[float, float, float]
    elsewhere_at: tuple[float, float, float]
    at_a_hold: bool
    bows_times: float | None
    bows_certain: bool
    corners: np.ndarray  # n x 3, in the part's own millimetres, as all of these
    mpa: np.ndarray
    moved: np.ndarray
    triangles: np.ndarray


def _mesher() -> list[Path]:
    """Gmsh, which cuts a shape into tetrahedra. Its library lies where the box may not read, so each job takes it along."""

    found = importlib.util.find_spec("gmsh")
    if found is None or not found.origin:
        raise MakerError(503, "no_mesher", "Stress tests need the package gmsh, which isn't installed here.")
    module = Path(found.origin)
    beside = [module.parent, module.parent.parent.parent, Path(sys.prefix) / "lib", Path(sys.prefix) / "Lib"]
    library = next((one for folder in beside for pattern in ("libgmsh.so.*", "libgmsh.*.dylib", "gmsh-*.dll") for one in sorted(folder.glob(pattern))), None)
    if library is None:
        raise MakerError(503, "no_mesher", "The package gmsh is here, but not its library.")
    return [module, library, *(one for name in ("libOpenGL.so.0", "libGLU.so.1") if (one := library.with_name(name)).is_file())]


def reckon(file: Path, job: dict[str, Any]) -> Reckoned:
    if box.why_not() is not None:
        raise MakerError(503, "no_box", "Stress tests need the locked box, which doesn't work on this computer.")
    with _ONE, tempfile.TemporaryDirectory(prefix="open-maker-", ignore_cleanup_errors=box.WINDOWS) as folder:
        root = Path(folder).resolve()
        script = shutil.copy(SCRIPTS / "strain.py", root / "strain.py")
        for one in _mesher():
            shutil.copyfile(one, root / one.name)
        (root / "job").write_text(json.dumps({**job, "file": str(shutil.copyfile(file, root / "parts"))}), encoding="utf-8")
        try:
            _run_in_python([str(script), str(root / "job")], root, SECONDS, MEMORY)
        except Unreadable:
            raise MakerError(422, "not_tested", "The test took too long or needed too much memory, so there is no answer.") from None
        try:
            said = understood(_left(root / "answer"))
            if not isinstance(said, dict):
                raise ValueError
            if "wrong" in said:
                about = "".join(letter for letter in str(said.get("about") or "that place") if letter.isprintable())[:80]
                raise MakerError(422, "not_tested", WRONG.get(str(said["wrong"]), WRONG["unsolved"]).format(about=about))
            return _read(said, root / "surface")
        except MakerError:
            raise
        except (OSError, ValueError, KeyError, TypeError):
            raise MakerError(422, "not_tested", "The test ended without an answer.") from None


def _read(said: dict[str, Any], surface: Path) -> Reckoned:
    numbers = {}
    for name in NUMBERS:
        if not is_number(said[name]) or not 0 <= said[name] < 1e15:
            raise ValueError
        numbers[name] = float(said[name])
    bows = said["bows_times"]
    if bows is not None and not (is_number(bows) and bows > 0):
        raise ValueError
    if surface.stat().st_size > MOST_BYTES:
        raise ValueError
    handle = os.open(surface, os.O_RDONLY | (0 if box.WINDOWS else os.O_NOFOLLOW | os.O_NONBLOCK))
    with os.fdopen(handle, "rb") as some:
        content = some.read(MOST_BYTES + 1)
    corners, triangles = (int(one) for one in np.frombuffer(content, "<u4", 2))
    if len(content) != 8 + 28 * corners + 12 * triangles or not corners >= 4 or not triangles >= 4:
        raise ValueError
    many = np.frombuffer(content, "<f4", 7 * corners, 8).astype(np.float64)
    index = np.frombuffer(content, "<u4", 3 * triangles, 8 + 28 * corners).reshape(-1, 3)
    if not np.isfinite(many).all() or int(index.max()) >= corners:
        raise ValueError
    return Reckoned(numbers, _spot(said["largest_at"]), _spot(said["elsewhere_at"]), said["at_a_hold"] is True, None if bows is None else float(bows), said["bows_certain"] is True,
                    many[: 3 * corners].reshape(-1, 3), many[3 * corners : 4 * corners], many[4 * corners :].reshape(-1, 3), index)  # fmt: skip


def _spot(said: Any) -> tuple[float, float, float]:
    if not isinstance(said, list) or len(said) != 3 or not all(map(is_number, said)):
        raise ValueError
    return float(said[0]), float(said[1]), float(said[2])
