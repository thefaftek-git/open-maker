"""What is said about the weight in words, for "Does it collide?" and for the AI."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from ..parts import apart
from .weigh import Weighed, balance, of_each, open_ones

MOVES_MM = 1.0


def rows(found: Weighed) -> list[dict[str, str]]:
    if found.version is None:
        return []
    weights, first = of_each(found.parts, found.pieces), apart.at_first(found.parts)
    grams, there = sum(one.grams for one in weights), balance(found.parts, weights, first)
    if there is None:
        return []
    missing, guessed = open_ones(found.pieces), sum(one.grams or 0.0 for one in found.pieces if one.row and not one.row["sure"])
    says = f"{kilos(grams)} as it stands now. It balances at {spot(there)}."
    for at, part in enumerate(found.parts):
        if part.bends and "with" not in part.bends:
            ends = [balance(found.parts, weights, {**first, at: part.bends[end]}) for end in ("from", "to")]
            if np.linalg.norm(np.subtract(*ends)) >= MOVES_MM:  # type: ignore[arg-type]
                says += f" {part.bends['label']}: from {spot(ends[0])} to {spot(ends[1])}."  # type: ignore[arg-type]
    says += f" Volumes are those of the shapes as drawn, and nothing was put on a scale. {kilos(guessed)} of it rest on materials or weights that were assumed." if guessed else " Volumes are those of the shapes as drawn, and nothing was put on a scale."
    if missing:
        says += f" Not in it, because nobody has said what they are made of: {listed(missing)}."
    return [{"id": "weight", "label": "Weight", "status": "look" if missing else "good", "says": says}]


def listed(missing: Sequence[tuple[str, int, float]], most: int = 8) -> str:
    said = ", ".join(f"{count} × {name}" if count > 1 else name for name, count, _ in missing[:most])
    return said + (f", and {len(missing) - most} other names" if len(missing) > most else "")


def kilos(grams: float) -> str:
    return f"{grams:.0f} g" if grams < 1000 else f"{grams / 1000:.2f} kg"


def spot(there: Sequence[float]) -> str:
    return f"({', '.join(f'{round(side) + 0:g}' for side in there)}) mm"
