"""The list that an AI goes through, made from what this design is."""

from __future__ import annotations

from typing import Any

from ..designs import Version

HEAVY_G = 23_000  # more than one person should lift alone
SMALL_MM = 45.0  # what fits into a small child's mouth is smaller than about 32 by 57 mm


def facts(version: Version, grams: float | None) -> list[str]:
    """What the design itself says about where to look."""

    parts = version.posed
    said = []
    joints = [part for part in parts if part.get("bends")]
    if joints:
        each = [f"“{part['bends'].get('label') or part['name']}” ({'slides' if part['bends'].get('slides') else 'turns'} from {part['bends']['from']:g} to {part['bends']['to']:g}{' mm' if part['bends'].get('slides') else '°'})" for part in joints[:24]]
        said.append(f"It has {len(joints)} joint{'s' if len(joints) != 1 else ''}: {', '.join(each)}{f' and {len(joints) - 24} more' if len(joints) > 24 else ''}. At each one, think where it closes on another part: fingers, hair, a sleeve or a cable get caught there. `check` says where parts meet.")
    cords = [part["name"] for part in parts if part.get("cord")]
    if cords:
        said.append(f"It has cords, bands or springs: {', '.join(f'“{name}”' for name in cords[:12])}. What is stretched or wound up holds energy, and lets go when something breaks or comes loose.")
    size = [float(side) for side in version.size_mm]
    said.append(f"It is {' × '.join(f'{side:g}' for side in size)} mm{f', and weighs about {grams / 1000:.3g} kg by what `materials` says' if grams else ', and nobody has said its weight (`materials`)'}.")
    if grams and grams > HEAVY_G:
        said.append("That is more than one person should lift alone: say how it is carried, and where one holds it.")
    small = [part["name"] for part in parts if part.get("size_mm") and max(part["size_mm"]) < SMALL_MM and not part.get("cord")]
    if small or (not parts and max(size) < SMALL_MM):
        said.append(f"Small enough to be swallowed, if a small child gets it: {', '.join(f'“{name}”' for name in small[:12]) or 'the whole thing'}{f' and {len(small) - 12} more' if len(small) > 12 else ''}.")
    return said


QUESTIONS = (
    "Who uses it, and who else comes near it: children, pets, people who don't know it? Say that in `for`.",
    "Caught, crushed, cut: every place where two parts close on each other, every gear, belt, chain and roller, every edge that moves. What keeps a hand out, and what stops it?",
    "Sharp and pointed: corners and edges at the height of hands, eyes and shins. In your own design round them now.",
    "Tipping and falling: does it stand when somebody leans on it or pulls at it (“Push it”), and what if it falls from where it stands or hangs?",
    "Breaking: which part carries the most, and what happens to people when it gives way? `stress_test` the weakest one that carries a load. A print is weak between its layers.",
    "Stored energy: springs, stretched bands and cords, things under pressure, a heavy part held up. What happens when it lets go at once?",
    "Runs away: a motor that doesn't stop, a wheel that drives on. Is there a stop within reach, and limits that don't depend on software alone?",
    "Heat and fire: motors, heaters, lamps, batteries, a hot end. What touches them, and what burns? PLA goes soft at 60 °C.",
    "Electricity: mains voltage, large batteries, bare contacts, a fuse of the right size, wires that rub on moving parts.",
    "For children: small parts and parts that come off (swallowing), gaps that hold a finger (5 to 12 mm) or a head, cords longer than 22 cm, magnets and button cells that can be reached.",
    "Flying parts: what turns fast, what is shot, thrown or sprung. Where does it go, and who stands there?",
    "Food, skin and air: what touches food or a mouth, dust and fumes when it is made.",
)


def told(version: Version, grams: float | None, before: tuple[int, dict[str, Any]] | None) -> str:
    """What the AI reads before it writes anything down."""

    first = "Go through this design once with the list below, and then call safety_check again with what you found. Leave out what doesn't apply, and add what the list doesn't know."
    if before:
        first += f" There is a check of version {before[0]} with {len(before[1]['hazards'])} hazards. The design may have changed since: go through all of it again."
    rules = (
        "Rules for what you write and say: a hazard in your own design that the shape can take away, take away now, in this turn, and say so. One that comes from their own file or wish you leave, and name it first. "
        "Say what a feature is meant to do, never that something can't happen, and never call the design safe: nothing has been built or tested. "
        "A result of `stress_test`, `try_out` or “Push it” is an estimate, and one that failed is never a pass."
    )
    return "\n".join((first, "", "This design:", *(f"- {one}" for one in facts(version, grams)), "", "The list:", *(f"{at}. {one}" for at, one in enumerate(QUESTIONS, 1)), "", rules))
