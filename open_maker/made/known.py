"""Materials and how heavy they are, in grams per cubic centimetre. Usual values from data sheets: a batch may be a few percent off."""

from __future__ import annotations

import re

# The first words that fit count, so what is special stands before what is common.
_KNOWN = (
    ("7075", 2.81), ("6061", 2.70), ("6063", 2.69), ("5052", 2.68), ("2024", 2.78), ("aluminum", 2.70), ("aluminium", 2.70),
    ("stainless", 7.95), ("4130", 7.85), ("steel", 7.85), ("titanium", 4.43), ("brass", 8.50), ("bronze", 8.80), ("copper", 8.94), ("magnesium", 1.77), ("zinc", 6.60), ("lead", 11.34), ("tungsten", 19.3),
    ("polycarbonate", 1.20), ("lexan", 1.20), ("acetal", 1.41), ("delrin", 1.41), ("pom", 1.41), ("hdpe", 0.95), ("uhmw", 0.94), ("polypropylene", 0.91), ("ptfe", 2.18), ("teflon", 2.18), ("peek", 1.31),
    ("glass filled nylon", 1.35), ("nylon", 1.14), ("onyx", 1.20), ("petg", 1.27), ("pla", 1.24), ("asa", 1.07), ("abs", 1.04), ("tpu", 1.21), ("resin", 1.18), ("acrylic", 1.19), ("pvc", 1.38), ("dyneema", 0.97), ("polyester", 1.38),
    ("carbon fiber", 1.60), ("carbon fibre", 1.60), ("g10", 1.85), ("fr4", 1.85), ("fiberglass", 1.85), ("fibreglass", 1.85),
    ("plywood", 0.68), ("mdf", 0.75), ("oak", 0.72), ("pine", 0.50), ("cardboard", 0.69),
    ("polyethylene foam", 0.030), ("eva foam", 0.10), ("neoprene foam", 0.17), ("polyurethane foam", 0.030), ("pool noodle", 0.025), ("foam", 0.030),
    ("neoprene", 1.23), ("silicone", 1.15), ("polyurethane", 1.20), ("latex", 0.95), ("rubber", 1.15), ("glass", 2.50), ("concrete", 2.40),
)  # fmt: skip

# How stiff a material is, how much it narrows when it is pulled, and where it begins to give way for good: MPa, a share, and MPa. The yield strength
# of data sheets, of the usual temper. None for what bends without breaking, crumbles, or is another thing along than across, such as wood.
_STRONG = (
    ("7075", 71_700, 0.33, 503), ("6061", 68_900, 0.33, 276), ("6063", 68_900, 0.33, 145), ("5052", 70_300, 0.33, 193), ("2024", 73_100, 0.33, 345),
    ("stainless", 193_000, 0.29, 215), ("4130", 205_000, 0.29, 435), ("steel", 200_000, 0.29, 250), ("titanium", 113_800, 0.34, 880), ("brass", 97_000, 0.34, 124), ("copper", 117_000, 0.34, 70),
    ("polycarbonate", 2_300, 0.37, 60), ("lexan", 2_300, 0.37, 60), ("acetal", 2_900, 0.37, 65), ("delrin", 2_900, 0.37, 65), ("pom", 2_900, 0.37, 65), ("hdpe", 1_000, 0.42, 25), ("uhmw", 700, 0.42, 20),
    ("polypropylene", 1_400, 0.42, 32), ("nylon", 1_700, 0.39, 45), ("petg", 2_000, 0.38, 45), ("pla", 3_300, 0.35, 50), ("abs", 2_100, 0.37, 40), ("asa", 2_100, 0.37, 40), ("acrylic", 3_100, 0.37, 65),
)  # fmt: skip
USUAL_TEMPER = {"7075": "T6", "6061": "T6", "6063": "T5", "5052": "H32", "2024": "T3"}


NAMES = tuple(name for name, _ in _KNOWN)


def density(words: str) -> float | None:
    """In g/cm³, or ``None`` for something that isn't here."""

    return next((heavy for name, heavy in _KNOWN if _is(name, words)), None)


def strength(words: str) -> tuple[float, float, float, str] | None:
    """Its modulus in MPa, its Poisson's ratio, its yield strength in MPa, and what was taken for granted. ``None`` for something that isn't here."""

    name = next((name for name, _ in _KNOWN if _is(name, words)), "")
    found = next((one for one in _STRONG if one[0] == name), None)
    if found is None:
        return None
    temper = USUAL_TEMPER.get(name, "")
    taken = f"No temper was said, so {name}-{temper} was taken." if temper and not _is(temper.casefold(), words) and not re.search(r"\b[th]\d", words.casefold()) else ""
    return float(found[1]), found[2], float(found[3]), taken


def _is(name: str, words: str) -> bool:
    return re.search(rf"\b{re.escape(name)}\b", " ".join(re.sub(r"[^a-z0-9]+", " ", words.casefold()).split())) is not None
