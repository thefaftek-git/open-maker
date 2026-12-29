"""The tool ``safety_check``: first the list to go through, then what was found."""

from __future__ import annotations

from typing import Any

from ..designs import Design, Designs, Version
from ..engine.errors import MakerError
from ..made.weigh import weighed
from . import guide
from .kept import keep, written
from .said import ANSWERS, CHECK, FOR, HOW_BAD, MOST, SAYS, WHAT, read

TOOL: dict[str, Any] = {
    "name": "safety_check",
    "description": "Go through what could hurt somebody with the shown version, and write down what you found. The person sees it under Safety. Call it without `hazards` first: the answer is the list to go through, with this design's joints, cords, weight and small parts. Then call it with `for` and every hazard. Use it unasked, once, when a design is finished that could hurt somebody: a machine with a motor or a spring, something that carries a person or hangs above people, something for a child, something that gets hot or has mains voltage or a large battery. And whenever they ask whether something is safe. It is a first look and no approval.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "for": {"type": "array", "items": {"enum": list(FOR)}, "description": "Which of these are true: " + "; ".join(f"{name}: {says}" for name, says in FOR.items()) + ". Empty if none is."},
            "hazards": {
                "type": "array",
                "maxItems": MOST,
                "description": "Every way in which it could hurt somebody, the worst first. Also those that the design answers already.",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["what", "how_bad", "answer", "says"],
                    "properties": {
                        "what": {"type": "string", "description": f"What happens to whom, in up to {WHAT} letters and in their language: “Fingers between the arm and the frame when it folds”."},
                        "parts": {"type": "array", "items": {"type": "string"}, "description": "The named parts of the design where it is, if it is at some."},
                        "how_bad": {"enum": list(HOW_BAD), "description": "minor: a scratch, a pinch. serious: a doctor is needed. deadly: it could kill, or start a fire."},
                        "answer": {"enum": list(ANSWERS), "description": "; ".join(f"{name}: {says}" for name, says in ANSWERS.items()) + "."},
                        "says": {"type": "string", "description": f"What the design is meant to do about it, or what is still open, in up to {SAYS} letters. “Is meant to”, never “can't” or “safe”: nothing has been built."},
                        "check": {"type": "string", "description": f"What a person has to look at, measure or try before it is used, in up to {CHECK} letters."},
                    },
                },
            },
            "tested": {"type": "array", "items": {"type": "string"}, "description": "Which stress test, trial or check stands behind what you say, each in a few words with its result."},
        },
    },
}  # fmt: skip


def use(designs: Designs, design: Design, version: Version, given: dict[str, Any]) -> tuple[str, str]:
    """What the AI is told, and the line that the person sees."""

    if not isinstance(given, dict) or "hazards" not in given:
        return guide.told(version, _grams(designs, design, version), written(design, version.number)), "Read what to look for"
    found = read(given, [part["name"] for part in version.parts])
    keep(designs, design, version.number, found)
    hazards = found["hazards"]
    left = [one for one in hazards if one["answer"] in ("open", "warned") and one["how_bad"] != "minor"]
    says = [f"Kept for version {version.number}: {len(hazards)} hazard{'s' if len(hazards) != 1 else ''}."]
    if left:
        says.append(f"{len(left)} that could hurt somebody badly {'are' if len(left) != 1 else 'is'} open or answered by a warning alone: {'; '.join(one['what'] for one in left[:6])}. If the shape of your own design can take one away, change it now and check again.")
    says.append("Tell the person in a few sentences: what is still open, the worst first; that this is a first look by an AI and no approval, since nothing has been built or tested; and to have somebody qualified check the design before it is used. Never say that it is safe.")
    line = f"Went through what could hurt somebody: {len(hazards)} found" + (f", {len(left)} still open" if left else "") if hazards else "Went through what could hurt somebody: nothing found"
    return " ".join(says), line


def _grams(designs: Designs, design: Design, version: Version) -> float | None:
    """Its weight, if somebody has said what all of it is made of."""

    try:
        found = weighed(design, version, designs.triangles(design, version))
    except (MakerError, OSError, ValueError):
        return None
    if found.version is None or not found.pieces or any(piece.grams is None for piece in found.pieces):
        return None
    return float(sum(piece.grams or 0.0 for piece in found.pieces))
