"""The one tool that an AI has for the materials."""

from __future__ import annotations

from typing import Any

from ..designs import Design, Designs, Version
from ..engine.errors import MakerError
from .kept import keep
from .look import kilos, rows
from .said import HOW, MOST, nobody, read
from .weigh import names, open_ones, weighed

TOOL: dict[str, Any] = {
    "name": "materials",
    "description": "Say what the parts of the shown version are made of and what bought ones weigh, for its weight and balance point and for the files to cut it from. For machines out of STEP files, and for designs of several named parts that you drew. It replaces what was said before, so give all rows. A later row counts more than one before it. Without made_of it says what is still missing.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "made_of": {
                "type": "array",
                "minItems": 1,
                "maxItems": MOST,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["parts", "sure"],
                    "properties": {
                        "parts": {"type": "array", "minItems": 1, "items": {"type": "string"}, "description": "Names as they stand in the STEP file, or named parts of the design. * stands for any letters: “10-32 x*”."},
                        "material": {"type": "string", "description": "As one would order it: 6061-T6 aluminum, polycarbonate, steel."},
                        "g_cm3": {"type": "number", "description": "Only for a material that Open Maker doesn't know, or when the maker says another number."},
                        "grams": {"type": "number", "description": "What each one weighs, instead of its volume times the material: for motors, gearboxes, wheels, boards and all else that isn't solid or is only a stand-in."},
                        "together": {"type": "number", "description": "What all that this row is about weighs together, in grams: for a module that the file has in many pieces."},
                        "how": {"enum": list(HOW), "description": "How one gets it: cut from a sheet, from a tube or a bar, printed, bought, or other."},
                        "sure": {"type": "boolean", "description": "true only if the file, the person or a maker's data says it. false for what you know by heart or take for likely."},
                        "from": {"type": "string", "description": "Where that comes from, in a few words: “they said so”, “name in the file”, “assumed, usual for such plates”."},
                    },
                },
            }
        },
    },
}  # fmt: skip


def use(designs: Designs, design: Design, version: Version, given: dict[str, Any]) -> tuple[str, bool]:
    """What the AI is told, and whether something was kept."""

    triangles, said = designs.triangles(design, version), given.get("made_of")
    if said is not None:
        made_of, there = read(said), weighed(design, version, triangles)
        if wrong := nobody(made_of, names(there.parts, there.pieces)):
            raise MakerError(422, "bad_materials", f"Nothing was kept. Nothing is called {', '.join(wrong[:12])}. Send all rows again with the names as they stand in the file.")
        keep(designs, design, version.number, made_of)
    found = weighed(design, version, triangles)
    if not found.parts:
        raise MakerError(422, "no_parts", "This design has no named parts, so there is nothing to say this about.")
    missing = open_ones(found.pieces)
    left = f" Still missing, with the cubic centimetres of one: {'; '.join(f'{count} × {name} ({mm3 / 1000:.2f})' for name, count, mm3 in missing[:60])}{f'; and {len(missing) - 60} more names' if len(missing) > 60 else ''}." if missing else " Nothing is missing."
    if found.version is None:
        return f"Nobody has said any materials yet.{left}", False
    heaviest = sorted(((sum(one.grams or 0 for one in found.pieces if one.whose == at), part.name) for at, part in enumerate(found.parts)), reverse=True)[:8]
    says = "".join(row["says"] + " " for row in rows(found)) or "Nothing has a weight yet. "
    return f"{'Kept. ' if said is not None else ''}{says}Heaviest: {', '.join(f'{name} {kilos(grams)}' for grams, name in heaviest if grams)}.{left}", said is not None
