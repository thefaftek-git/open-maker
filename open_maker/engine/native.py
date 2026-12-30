"""The engine of today: build123d in Python, in a box that the system locks (:mod:`box`)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..parts.proven import together
from . import CHANGED, Drawing, Files, Rough, changed_name, never, no_files
from .box import MAX_STL_BYTES, Box, Boxes, left, why_not
from .errors import MakerError
from .live import Live
from .program import params_for, safe_traceback, source, taken_in, validate_source
from .solid import proven


class Native:
    id = "build123d"

    def __init__(self) -> None:
        self._boxes = Boxes()
        self._live = Live(self._boxes)
        self.soon = self._boxes.soon

    def close(self) -> None:
        self._live.close()
        self._boxes.close()

    @property
    def at_work(self) -> bool:
        return self._boxes.at_work

    @staticmethod
    def why_not() -> str | None:
        return why_not()

    def draw(self, program: Any, sizes: Any = None, stopped: Callable[[], bool] = never, files: Files = no_files) -> Drawing:
        code, schema, values = _asked(program, sizes)
        its = {name: files(name) for name in taken_in(code)}  # the first time a large one is read here, which takes minutes. Nobody else has to wait for that
        with self._boxes.one() as box:
            said = _drawn(box, code, values, stopped, files=its)
            changed = _changed(box, said)
            built, parts = together(box.stl, said["parts"]) if said.get("parts") else (proven(box.stl), ())
        sharp, notes = said.get("left_sharp"), built.notes
        if type(sharp) is int and sharp > 0:
            notes = (*notes, f"Not all roundings fit: {min(sharp, 999)} of the edges are still sharp.")
        notes = (*notes, *(str(one)[:900] for one in (said.get("notes") or [])[:8])) if isinstance(said.get("notes"), list) else notes
        return Drawing(code, schema, values, built.triangles, built.stl, notes, parts, changed)

    def step(self, program: Any, sizes: Any, name: str, files: Files = no_files) -> bytes:
        code, _schema, values = _asked(program, sizes)
        its = {name: files(name) for name in taken_in(code)}
        with self._boxes.one() as box:
            _drawn(box, code, values, never, name, its)
            step = left_in_the_box(box.step, b"ISO-10303-21;")
        if step is None:
            raise MakerError(422, "no_step", "This shape could not be saved as a STEP file. The STL and the 3MF are there.")
        return step

    def exact(self, program: Any, sizes: Any, files: Files = no_files) -> bytes:
        code, _schema, values = _asked(program, sizes)
        its = {name: files(name) for name in taken_in(code)}
        with self._boxes.one() as box:
            _drawn(box, code, values, never, "", its, exact=True)
            content = left_in_the_box(box.exact, b"PK")
        if content is None:
            raise MakerError(422, "no_exact", "The exact shape of what was drawn could not be kept.")
        return content

    def rough(self, program: Any, sizes: dict[str, Any], newer: Callable[[], bool] = never, files: Files = no_files) -> Rough | None:
        code, _schema, values = _asked(program, sizes)
        return self._live.draw(code, values, newer, {name: files(name) for name in taken_in(code)})


def left_in_the_box(path: Path, begins: bytes) -> bytes | None:
    """A file that is handed on as it is, so it has to be what it says."""

    try:
        content = left(path)
    except OSError:
        return None
    return content if content.startswith(begins) and len(content) < MAX_STL_BYTES else None


def _changed(box: Box, said: dict[str, Any]) -> bytes:
    """The real parts that the program gave another shape, as the box left them. From here on they are called by their checksum, so nobody mistakes those of one drawing for those of another."""

    if said.get("changed") is not True or not isinstance(said.get("parts"), list):
        return b""
    content = left_in_the_box(box.stl.with_name("changed.real"), b"PK")
    if content is None:
        raise MakerError(422, "not_drawn", "The parts that got another shape could not be kept.")
    name = changed_name(content)
    for part in said["parts"]:
        for run in part.get("real") or [] if isinstance(part, dict) and isinstance(part.get("real"), list) else []:
            if isinstance(run, dict) and run.get("file") == CHANGED:
                run["file"] = name
    return content


def _asked(program: Any, sizes: Any) -> tuple[str, dict[str, Any], dict[str, float]]:
    code = source(program)
    schema = validate_source(code)
    usual = params_for(schema, None)
    return code, schema, params_for(schema, {**usual, **sizes}) if isinstance(sizes, dict) else usual


def _drawn(box: Box, code: str, values: dict[str, float], stopped: Callable[[], bool], step_name: str = "", files: dict[str, Path] | None = None, exact: bool = False) -> dict[str, Any]:
    said = box.draw(code, values, stopped, step_name, files, exact)
    if not said.get("ok"):
        what = said.get("exception") if isinstance(said.get("exception"), str) else "Error"
        where = said.get("traceback") if isinstance(said.get("traceback"), str) else ""
        raise MakerError(422, "not_drawn", "The program could not draw this.", traceback=safe_traceback(what, where))
    if not box.stl.is_file() or not box.stl.stat().st_size:
        raise MakerError(422, "not_drawn", "The program ended without a shape.")
    return said
