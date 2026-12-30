"""The one tool that an AI has for trying a machine out."""

from __future__ import annotations

from typing import Any

from ..designs import Design, Designs, Version
from .said import BASES, LONGEST, ROOM, SHAPES, SOFT, SPRINGS, read
from .work import attempt


def _three(says: str) -> dict[str, Any]:
    return {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3, "description": says}


def _end(says: str) -> dict[str, Any]:
    return {
        "type": "object", "additionalProperties": False, "required": ["on", "at"], "description": says,
        "properties": {"on": {"type": "string", "description": f"A part, a thing, or “{ROOM}” for a spot that stands still."}, "at": _three("The point: on a part as the design is drawn, on a thing from its middle along its own x, y and z, in the room as it is.")},
    }  # fmt: skip


def _rows(says: str, needs: list[str], **has: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "description": says, "items": {"type": "object", "additionalProperties": False, "required": needs, "properties": has}}


_JOINT = {"type": "string", "description": "The name of a part with a joint of its own, not one that another joint drives."}
_GRIP = {"type": "number", "description": "Coefficient of friction. Smooth plastic about 0.2, metal 0.3, rubber or foam 0.8 to 1.2. Of two surfaces the larger one counts."}
_SOFT = {"enum": list(SOFT)}
_PLAN = {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}}

TOOL: dict[str, Any] = {
    "name": "try_out",
    "description": "Simulate the design with physics (MuJoCo): its motors turn its joints with the force they have, gears and belts hold back, everything has its weight, and loose things such as balls roll, fall and are gripped by the real shapes of its parts. A free base drives by its own wheels, over ramps and steps that stand on the ground. Springs, elastic bands and cords pull, magnets draw things in, air brakes and wind blows, and loose things float or sink in water. The person plays it under Try it. Use it to find out whether a machine does what it is for, or how much torque a joint needs. Say wants, so that it can be said whether it worked. mm, grams, seconds and degrees, in the places of the design as it is drawn. It takes seconds, and up to some minutes the first time. A trial with the same title takes the place of the one before.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "says", "seconds"],
        "properties": {
            "title": {"type": "string", "description": "What is tried, in a few words: “Taking in a ball”."},
            "says": {"type": "string", "description": "A sentence or two for the person: what happens, and which numbers you took for granted."},
            "seconds": {"type": "number", "description": f"How long, up to {LONGEST:g}."},
            "drives": _rows(
                "The motors. A joint that is neither driven nor loose is held still.", ["joint"], joint=_JOINT,
                to={"anyOf": [{"type": "number"}, _PLAN], "description": "Where the joint goes, in its own degrees or mm: one place, or [[seconds, place], ...]."},
                speed={"anyOf": [{"type": "number"}, _PLAN], "description": "Or how fast it turns, in degrees or mm per second: one speed, or [[seconds, speed], ...]. 1 rpm is 6 degrees per second."},
                most={"type": "number", "description": "The largest torque in N m, or force in N, at this joint: that of the motor times the gears between them. Without it the motor is as strong as it needs to be, and the answer says how strong that is."},
                fastest={"type": "number", "description": "How fast this joint turns without any load, in degrees or mm per second. Then its force gets less the faster it turns, as with every electric motor. Needs most."},
                rotor={"type": "number", "description": "What the motor's own rotor adds, in kg m2 at this joint: its inertia times the ratio squared."},
                amps={"type": "number", "description": "The current that the motor draws at most, its stall current behind the gears. Then the answer says what it drew at most and on average. Needs most."},
                volts={"type": "number", "description": "Of the battery. With amps, the answer says the energy that it took."},
            ),
            "loose": _rows("Joints that swing freely, with a spring if they have one.", ["joint"], joint=_JOINT, spring={"type": "number", "description": "N m per degree, or N per mm."}, rest={"type": "number", "description": "Where the spring is at rest."}, damping={"type": "number", "description": "N m per degree per second, or N per mm per second."}),
            "begins": _rows("How joints stand at first, if not as they stand now.", ["joint", "at"], joint=_JOINT, at={"type": "number"}),
            "base": {
                "type": "object", "additionalProperties": False, "required": ["kind"],
                "properties": {"kind": {"enum": list(BASES), "description": "held: it stands still. drives: it goes as plan says, whatever is in its way. free: it stands on the ground by its own weight, and may tip. A free one drives by its own wheels: give each driven wheel a drive with a speed, say how its wheels and the ground grip, and it goes as far as they take it, over whatever stands in its way."}, "plan": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}, "description": "[[seconds, x, y, degrees], ...] from where it is drawn."}},
            },
            "ground": {"anyOf": [{"type": "boolean"}, {"type": "object", "additionalProperties": False, "properties": {"z": {"type": "number", "description": "Its height. Without it, the lowest point of the design."}, "grip": _GRIP}}], "description": "false for none."},
            "things": _rows(
                "What isn't part of the design: balls, boxes, workpieces.", ["name", "shape", "size", "grams", "at"],
                name={"type": "string"}, shape={"enum": list(SHAPES)}, size={"anyOf": [{"type": "number"}, _three("Its full size along x, y and z.")], "description": "In mm. One number for a ball or a cube. A cylinder lies along z."},
                grams={"type": "number"}, hollow={"type": "boolean", "description": "All of its weight is in its skin, as with an inflated ball."},
                fixed={"type": "boolean", "description": "It stands where it is, whatever runs into it: a ramp (a box, turned), a step, a door sill, a wall, a shelf. It needs no grams."}, at=_three("Where its middle begins."), turned=_three("Degrees round x, then y, then z."),
                speed=_three("Its speed at first, in mm per second."), grip=_GRIP, soft=_SOFT, bounce={"type": "number", "description": "0 to 0.95: which share of its speed it has after it hits something hard."}, rolls={"type": "number", "description": "Rolling resistance, usually 0.01."},
            ),
            "surfaces": _rows("How well parts grip. All others have 0.5 and are hard.", ["parts", "grip"], parts={"type": "array", "items": {"type": "string"}, "description": "Names of the design's parts, or of parts in the STEP file. * stands for any letters."}, grip=_GRIP, soft=_SOFT),
            "pushes": _rows("A force from outside.", ["on", "force"], on={"type": "string", "description": "A part or a thing."}, at=_three("For a part: where it pushes, as the design is drawn."), force=_three("[x, y, z] in newtons."), **{"from": {"type": "number"}, "to": {"type": "number"}}),
            "springs": _rows(
                "What pulls between two points. It isn't drawn: say where its ends sit.", ["from", "to"],
                name={"type": "string"}, kind={"enum": list(SPRINGS), "description": "spring: pushes and pulls about its rest length. elastic: only pulls, as a rubber band or a gas strut that hangs slack when short. cord: doesn't stretch, and hangs slack when short: a rope, a chain, a tether."},
                stiff={"type": "number", "description": "N per mm. Not for a cord."}, rest={"type": "number", "description": "Its length without any load, in mm. Without it: as long as it is drawn, with the joints as they stand at first."}, damping={"type": "number", "description": "N per mm per second."},
                **{"from": _end("One end."), "to": _end("The other end.")},
            ),
            "magnets": _rows(
                "Two points that draw each other: a magnet and steel, or two magnets.", ["from", "to", "pull"],
                name={"type": "string"}, pull={"type": "number", "description": "N when the two points touch: what the magnet holds, from its data sheet."}, reach={"type": "number", "description": "mm at which a quarter of that is left. Usually 2, for a small disc magnet. Larger magnets reach further."},
                **{"from": _end("On the one."), "to": _end("On the other. Put both points on the surfaces that meet, so that their gap is 0 when these touch.")},
            ),
            "air": {"anyOf": [{"type": "boolean"}, {"type": "object", "additionalProperties": False, "properties": {"wind": _three("[x, y, z] in metres per second.")}}], "description": "true: air brakes what moves fast or is light. With wind it blows. Without it nothing is braked by air."},
            "water": {"type": "object", "additionalProperties": False, "required": ["level"], "properties": {"level": {"type": "number", "description": "How high it stands, in mm."}, "density": {"type": "number", "description": "kg per m3, usually 1000."}}, "description": "Loose things below level are carried and braked by it: they float or sink by their weight and size. The design itself is not carried."},
            "wants": _rows(
                "What has to be true for it to have worked.", ["kind"],
                kind={"enum": ["ends_in", "reaches", "stays_upright", "softly", "base_reaches", "floats"], "description": "ends_in: the middle of thing is between low and high in the end. reaches: joint is at at in the end. stays_upright: the machine leans no more than leans. softly: no knock on thing is harder than most_n. base_reaches: a base that drives ends within `within` mm of at, [x, y] from where it began. floats: thing lies partly under water in the end."},
                thing={"type": "string"}, low=_three("The smallest x, y and z."), high=_three("The largest x, y and z."), room={"type": "boolean", "description": "true: low and high are places in the room. Otherwise they go along with the machine."},
                joint={"type": "string", "description": "Any joint, also a driven one."}, at={"anyOf": [{"type": "number"}, {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}], "description": "For reaches: where the joint is. For base_reaches: [x, y]."}, within={"type": "number", "description": "Usually 2, and 30 for a base."}, leans={"type": "number", "description": "Degrees, usually 10."}, most_n={"type": "number"},
            ),
        },
    },
}  # fmt: skip


def use(designs: Designs, design: Design, version: Version, given: dict[str, Any]) -> tuple[str, str]:
    """What the AI is told, and the line that the person sees."""

    found = attempt(designs, design, version, read(given))
    first = {"works": "It worked.", "fails": "It didn't work.", "seen": "It ran."}[found["verdict"]]
    lines = [f"{first} {found['why']}"]
    for one in found["drives"]:
        most = f" of the {one['allowed']:g} it may have" if one["allowed"] is not None else ""
        lines.append(f"{one['joint']}: needed up to {one['peak']:.3g} {one['unit']}{most}, and {'got there' if one['reached'] else 'did NOT get there'}.")
    lines += [f"{one['joint']} swung between {one['from']:g} and {one['to']:g}." for one in found["swung"]]
    lines += found["found"]
    if found["marks"]:
        lines.append("What touched what first: " + "; ".join(f"{one['at']:.2f} s {one['says']}" for one in found["marks"]) + ".")
    if found["ends"]:
        lines.append("In the end, in the room: " + "; ".join(f"{one['thing']} at ({', '.join(f'{side:g}' for side in one['at'])})" for one in found["ends"]) + ".")
    if found["joints"]:
        lines.append("Joints in the end: " + ", ".join(f"{name} {far:g}" for name, far in found["joints"].items()) + ".")
    lines += [*found["notes"], "This is a simulation with rigid parts: nobody has tried it for real."]
    return "\n".join(lines), f"Tried “{found['title']}”: {first[0].lower()}{first[1:-1]}"
