"""The one tool that an AI has for stress tests."""

from __future__ import annotations

from typing import Any

from ..designs import Design, Designs, Version
from ..engine import Engine
from .said import KINDS, read
from .work import test

_AT = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "[x, y, z] in the millimetres of the design: for a part of a STEP file as in its report, for one that you drew as your program has it, with its joints at rest. For a hole the middle of it, for a face a point on it."}
_HOLE = {"type": "boolean", "description": "true for a round hole or a round outside, false for a face."}

TOOL: dict[str, Any] = {
    "name": "stress_test",
    "description": "Reckon with finite elements whether one part stands a load, a real part of a STEP file or one that you drew: the largest stress against what its material takes, how far it moves, and whether it bows aside. The person sees it in colours under Stress. One part and one load for each call, and one solid body. It takes 5 to 60 seconds. A test with the same title takes the place of the one before.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "says", "part"],
        "properties": {
            "title": {"type": "string", "description": "What happens to it, in a few words: “Holding the arm down”."},
            "says": {"type": "string", "description": "One sentence for the person: how it is held, what pushes, and where that number comes from."},
            "part": {"type": "string", "description": "The name of one part: as it stands in the STEP file, or a named part of the design that you drew. For a design in one piece, its title."},
            "pressed_between": {
                "type": "object",
                "additionalProperties": False,
                "required": ["a", "b", "force_n"],
                "properties": {"a": _AT, "b": _AT, "force_n": {"type": "number", "description": "Newtons for this one part. Positive presses the two together, negative pulls them apart."}},
                "description": "For a link, strut or rod with a pin at each end: the middles of its two holes. It may tilt on both pins, which is the careful way for bowing. Instead of holds and loads.",
            },
            "holds": {
                "type": "array",
                "items": {"type": "object", "additionalProperties": False, "required": ["at", "hole", "kind"], "properties": {"at": _AT, "hole": _HOLE, "kind": {"enum": list(KINDS), "description": "fixed: nothing moves there, as when it is bolted flat. pin: a hole that may only turn on its pin. slides: a flat face that may only slide."}}},
            },
            "loads": {
                "type": "array",
                "items": {"type": "object", "additionalProperties": False, "required": ["at", "hole", "force"], "properties": {"at": _AT, "hole": _HOLE, "force": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "[x, y, z] in newtons, spread over that face, or pressed against the side of the hole that it points to."}}},
            },
            "material": {"type": "string", "description": "Only if it is another one than `materials` says, to compare."},
            "e_mpa": {"type": "number", "description": "Its modulus, for a material that Open Maker doesn't know."},
            "nu": {"type": "number"},
            "allowed_mpa": {"type": "number", "description": "What it may take, if that is another number than the usual yield strength."},
        },
    },
}  # fmt: skip


def use(designs: Designs, design: Design, version: Version, given: dict[str, Any], engine: Engine | None = None) -> tuple[str, str]:
    """What the AI is told, and the line that the person sees."""

    found = test(designs, design, version, read(given), engine)
    first = {"holds": "It should hold.", "close": "It is close to its limit.", "fails": "It should fail.", "unknown": "No answer."}[found["verdict"]]
    at = ", ".join(f"{side:g}" for side in found["largest_at"])
    says = f"{first} {found['why']} Largest stress at ({at}). It moves by up to {found['moves_mm']:.3g} mm. Material: {found['material']}{'' if found['sure'] else ', assumed'}. {' '.join(found['notes'])} An estimate: nobody has tested the part."
    return " ".join(says.split()), f"Tested “{found['title']}”: {first[0].lower()}{first[1:-1]}"
