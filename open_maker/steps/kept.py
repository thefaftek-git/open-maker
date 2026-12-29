"""``steps.json`` beside a version: the steps, and the wiring if somebody said one. An older Open Maker leaves it alone, and a copy of the design has it too."""

from __future__ import annotations

from collections.abc import Sequence

from ..designs import FORMAT, Design, Designs, as_json, inside, write, writes
from ..engine.errors import MakerError
from ..words import understood
from . import wires
from .said import Step, read
from .wires import Wire

FILE = "steps.json"


@writes
def keep(_designs: Designs, design: Design, number: int, steps: Sequence[Step], wiring: Sequence[Wire] = ()) -> None:
    """Both take the place of what was there. A file without wires is as it always was."""

    write(design.folder / str(number) / FILE, as_json({"format": FORMAT, "steps": steps, **({"wiring": wiring} if wiring else {})}))


def written(designs: Designs, design: Design, number: int) -> tuple[int, list[Step], list[Wire]] | None:
    """The steps of this version with their wiring, or else of the last one before it that has some, and which one that is. A damaged file is as good as none."""

    for one in sorted((version["number"] for version in design.versions if version["number"] <= number), reverse=True):
        try:
            said = understood(inside(design.folder, str(one), FILE).read_text(encoding="utf-8"))
            return one, read(said["steps"], [part["name"] for part in designs.version(design, one).parts]), wires.read(said.get("wiring"))
        except (OSError, ValueError, KeyError, TypeError, MakerError):
            continue
    return None
