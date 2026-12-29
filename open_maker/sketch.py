"""A rough picture at once: a few plain shapes that the person sees in a second, while the AI still thinks about the real drawing.

Nothing of it is kept. The page shows it faintly where the design will stand, until a version is there or the turn is over.
"""

from __future__ import annotations

import math
import re
from typing import Any

from .engine.errors import MakerError
from .words import seen

KINDS = ("box", "rod", "ball")
MOST, FAR, SAYS = 40, 100_000.0, 160
_COLOUR = re.compile(r"#[0-9a-fA-F]{6}\Z")

TOOL: dict[str, Any] = {
    "name": "sketch",
    "description": "Show a rough picture at once, before you draw: up to 40 plain shapes in millimetres, where the design will stand, Z up. The person sees them within a second, faintly, until your drawing takes their place. Use it first when you begin a new design or a large change that will take you a while, so that they see where you are heading and can say no early. It is only a guess: think the design through afresh afterwards, and draw it with `draw`. Not for a small change, and never instead of `draw`.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["shapes"],
        "properties": {
            "says": {"type": "string", "description": f"What you are about to draw, in a few words of their language, up to {SAYS} letters."},
            "shapes": {
                "type": "array",
                "minItems": 1,
                "maxItems": MOST,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["kind", "from"],
                    "properties": {
                        "kind": {"enum": list(KINDS), "description": "box: between two opposite corners. rod: a round bar from one point to another, d thick. ball: round, d wide, with its middle at from."},
                        "from": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "[x, y, z] in millimetres."},
                        "to": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": "The other corner of a box, or the other end of a rod."},
                        "d": {"type": "number", "description": "The diameter of a rod or a ball, in millimetres."},
                        "colour": {"type": "string", "description": "#rrggbb, if it helps to tell the parts apart."},
                    },
                },
            },
        },
    },
}  # fmt: skip


def _odd(says: str) -> MakerError:
    return MakerError(422, "bad_sketch", says)


def _point(said: Any, at: int, what: str) -> list[float]:
    if not isinstance(said, list) or len(said) != 3 or any(isinstance(one, bool) or not isinstance(one, (int, float)) or not math.isfinite(one) or abs(one) > FAR for one in said):
        raise _odd(f"Shape {at}: {what} is [x, y, z] in millimetres, each within {FAR:g}.")
    return [round(float(one), 3) for one in said]


def read(given: Any, forgiving: bool = False) -> tuple[str, list[dict[str, Any]]]:
    """What it says, and its shapes as the page draws them. ``forgiving``: a shape that is wrong is left out, as long as one is right.
    That is for the small model that sketches meanwhile, which nobody can tell to try again."""

    if not isinstance(given, dict) or not isinstance(given.get("shapes"), list) or not 1 <= len(given["shapes"]) <= MOST:
        raise _odd(f"A sketch has 1 to {MOST} shapes.")
    says = given.get("says", "")
    if not isinstance(says, str):
        raise _odd("says is a few words.")
    found = []
    for at, one in enumerate(given["shapes"], 1):
        try:
            found.append(_shape(one, at))
        except MakerError:
            if not forgiving:
                raise
    if not found:
        raise _odd("None of its shapes can be drawn.")
    return " ".join(seen(says).split())[:SAYS], found


def _shape(one: Any, at: int) -> dict[str, Any]:
    if not isinstance(one, dict) or one.get("kind") not in KINDS or set(one) - {"kind", "from", "to", "d", "colour"}:
        raise _odd(f"Shape {at} has a kind, one of {', '.join(KINDS)}, with from, and to, d and colour where they belong. Nothing else.")
    kind, start = one["kind"], _point(one.get("from"), at, "from")
    end = _point(one.get("to"), at, "to") if kind != "ball" else start
    wide = one.get("d")
    if kind == "box":
        if any(abs(a - b) < 0.01 for a, b in zip(start, end, strict=True)):
            raise _odd(f"Shape {at}: a box goes between two opposite corners, which differ in x, y and z.")
    else:
        if isinstance(wide, bool) or not isinstance(wide, (int, float)) or not math.isfinite(wide) or not 0.01 <= wide <= FAR:
            raise _odd(f"Shape {at}: a {kind} needs d, its diameter in millimetres.")
        if kind == "rod" and math.dist(start, end) < 0.01:
            raise _odd(f"Shape {at}: a rod goes from one point to another one.")
    colour = one.get("colour")
    if colour is not None and (not isinstance(colour, str) or not _COLOUR.match(colour)):
        raise _odd(f"Shape {at}: a colour is written #rrggbb.")
    return {"kind": kind, "from": start, "to": end, **({"d": round(float(wide), 3)} if kind != "box" else {}), **({"colour": colour.lower()} if colour else {})}
