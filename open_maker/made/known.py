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
NAMES = tuple(name for name, _ in _KNOWN)


def density(words: str) -> float | None:
    """In g/cm³, or ``None`` for something that isn't here."""

    plain = " ".join(re.sub(r"[^a-z0-9]+", " ", words.casefold()).split())
    for name, heavy in _KNOWN:
        if re.search(rf"\b{re.escape(name)}\b", plain):
            return heavy
    return None
