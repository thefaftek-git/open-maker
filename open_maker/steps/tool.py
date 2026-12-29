"""The one tool that an AI has for the steps, and for the wiring that goes with them."""

from __future__ import annotations

from typing import Any

from ..designs import Design, Designs, Version
from ..engine.errors import MakerError
from ..parts.measure import measured, with_how
from ..parts.named import WAYS, of
from . import wires
from .kept import keep, written
from .order import ways
from .said import DOES, MOST, MOST_NEEDS, read

_PLACE = {"type": "array", "minItems": 3, "maxItems": 3, "items": {"type": "number"}}


def _end(says: str) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["what"],
        "description": says,
        "properties": {
            "what": {"type": "string", "description": "The terminal in words: Battery +."},
            "part": {"type": "string", "description": "The named part that it is on, if it is on one."},
            "at": {**_PLACE, "description": "Where it is, as [x, y, z] in millimetres, as the design is drawn. Without it the wire stands in the list only, and has no length."},
        },
    }


TOOL: dict[str, Any] = {
    "name": "steps",
    "description": "Say how a hand puts the shown version together, when it has several named parts. The person sees each step move in 3D, with your sentence beside it, and a list of all that they need. Give all steps, in the order in which they are done: every part comes in exactly one of them. The first step is what the rest is built on. With wiring you also say which thing is wired to which. Each call takes the place of the one before, steps and wiring alike.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["steps"],
        "properties": {
            "steps": {
                "type": "array",
                "minItems": 1,
                "maxItems": MOST,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["do", "parts", "says"],
                    "properties": {
                        "do": {"enum": list(DOES), "description": "With screw the part itself turns. With fasten no part moves: something bought, such as a screw, holds parts that are there already."},
                        "parts": {"type": "array", "minItems": 1, "items": {"type": "string"}, "description": "The part, by its name. Several only if they are alike and go in together."},
                        "from": {"type": "object", "additionalProperties": {"type": "number"}, "description": f"From where it comes, with millimetres: {{\"up\": 40}}. One of {', '.join(WAYS)}, as the design is drawn. Its way has to be free by then. Not for the first step, and not with fasten."},
                        "says": {"type": "string", "description": "One short sentence in their language, as you would say it beside them: “Slide the shaft into the foot until it stops.”"},
                        "careful": {"type": "string", "description": "Only where something is easily done wrong: one short sentence on how to tell that it is right."},
                        "needs": {
                            "type": "array",
                            "maxItems": MOST_NEEDS,
                            "description": "What this step uses up or what it takes: screws, nuts, magnets, lights, glue, tools. The numbers of all steps are added up, so name a tube of glue only once.",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": ["what"],
                                "properties": {"what": {"type": "string", "description": "One of it: Screw."}, "size": {"type": "string", "description": "So that one can buy it: M3 × 12, countersunk."}, "number": {"type": "integer", "minimum": 1}, "tool": {"type": "boolean", "description": "true for a tool, which is there again afterwards."}},
                            },
                        },
                    },
                },
            },
            "wiring": {
                "type": "array",
                "maxItems": wires.MOST,
                "description": "Only when they ask how to wire it, or for a build with electronics. Wires, cables and hoses aren't drawn as parts, so say here which thing is connected to which: one wire for each connection. The person sees them as a list under “Wiring” and drawn over the design, and the list of what they need gets the length of each kind. It is no circuit diagram, and nothing checks a current: tell them to check fuse and gauge themselves.",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["from", "to", "wire"],
                    "properties": {
                        "from": _end("Where it begins."),
                        "to": _end("Where it ends."),
                        "wire": {"type": "string", "description": "What to use, as a builder would buy it, with gauge and colour: “12 AWG red”, “CAN, twisted pair”, “USB-C, 1 m”. Wires with the same words are added up."},
                        "colour": {"type": "string", "description": "How it is drawn, as #rrggbb. Without it each kind of wire gets a colour by itself."},
                        "through": {"type": "array", "maxItems": wires.MOST_THROUGH, "items": _PLACE, "description": "Places between its two ends, in their order, so that it runs along the frame and not through the air. Not through a joint that moves, unless says tells how."},
                        "says": {"type": "string", "description": "Only where there is something to watch out for: “Leave a loop so the arm can fold.”"},
                        "spare": {"type": "number", "minimum": 0, "description": "Millimetres added to its way. Without it a tenth of the way, and at least 50."},
                    },
                },
            },
        },
    },
}  # fmt: skip


def use(designs: Designs, design: Design, version: Version, given: dict[str, Any]) -> str:
    """What the AI is told. The steps are kept, also when a hand would run into something: then it may send them again. Wiring that is wrong keeps nothing."""

    parts = of(version.posed, designs.triangles(design, version)) if version.parts else ()
    if not parts:
        raise MakerError(422, "no_parts", "This design is in one part, so there is nothing to put together. What they need to buy for it belongs into your answer.")
    names = [part.name for part in parts]
    steps, found = read(given.get("steps"), names), measured(design.id, version.number, parts)
    wiring = wires.read(given.get("wiring"), names, wires.around(found.corners))
    before = written(designs, design, version.number)
    in_the_way = ways(steps, parts, with_how(found))
    keep(designs, design, version.number, steps, wiring)
    wired = ""
    if wiring:
        wired = " " + wires.in_words(wiring)
    elif before and before[2]:
        wired = " The wiring that they saw before is gone with this. If it still holds, send the steps once more, with wiring."
    if in_the_way:
        return f"Kept, but look at this and send all steps once more: {' '.join(in_the_way)}{wired}"
    return f"The person sees these {len(steps)} steps when they press “Put it together”, with the list of what they need.{wired}"
