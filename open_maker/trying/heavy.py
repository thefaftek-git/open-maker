"""How hard each part is to set in motion: its weight, where it balances, and how far from there its weight lies."""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np

from ..made.weigh import Piece
from ..parts.named import Part

UNKNOWN_G_CM3 = 1.2  # of what nobody has said anything about: about that of most plastics
LEAST_GRAMS = 1.0


class Heavy(NamedTuple):
    grams: float
    centre: np.ndarray  # as it is drawn
    inertia: np.ndarray  # 3 x 3, around that point, in g mm2
    guessed: int  # so many pieces of it that nobody has said a material of


def of_each(parts: Sequence[Part], pieces: Sequence[Piece]) -> list[Heavy]:
    """A cord weighs nothing here: what it weighs goes to the part that holds its beginning."""

    at = {part.name: one for one, part in enumerate(parts)}
    some: list[list[tuple[float, np.ndarray, np.ndarray, bool]]] = [[] for _ in parts]
    waiting = list(pieces)
    for whose, part in enumerate(parts):
        spreads = _spreads(part)
        mine, waiting = waiting[: len(spreads)], waiting[len(spreads) :]
        for piece, spread in zip(mine, spreads, strict=True):
            grams = piece.grams if piece.grams is not None else piece.mm3 / 1000 * UNKNOWN_G_CM3
            some[at[part.cord["through"][0][0]] if part.cord else whose].append((grams, np.array(piece.centre), spread, piece.grams is None))
    return [_together(one) for one in some]


def _together(some: list[tuple[float, np.ndarray, np.ndarray, bool]]) -> Heavy:
    grams = sum(one[0] for one in some)
    if grams <= 0:
        return Heavy(0.0, np.zeros(3), np.zeros((3, 3)), sum(one[3] for one in some))
    centre = sum(one[0] * one[1] for one in some) / grams
    spread = sum(one[0] * (one[2] + np.outer(one[1] - centre, one[1] - centre)) for one in some)
    return Heavy(grams, centre, np.trace(spread) * np.eye(3) - spread, sum(one[3] for one in some))


def _spreads(part: Part) -> list[np.ndarray]:
    """Of each piece, how far its volume lies from its middle: the mean of x times x, x times y and so on, in mm2."""

    corners = np.asarray(part.triangles, dtype=np.float64)
    runs = [one["triangles"] for one in part.real or ({"triangles": len(corners)},) if one["triangles"]]
    if not runs:
        return []
    begins = np.cumsum([0, *runs[:-1]])
    near = corners.reshape(-1, 3).mean(axis=0)
    a, b, c = (corners[:, side] - near for side in range(3))
    six = np.einsum("ij,ij->i", a, np.cross(b, c))
    # Again so many small pyramids, from one point to each triangle (see made/weigh.py).
    volumes = np.add.reduceat(six, begins) / 6
    middles = np.add.reduceat(six[:, None] * (a + b + c) / 24, begins)
    total = a + b + c
    squares = np.add.reduceat(six[:, None, None] / 120 * (a[:, :, None] * a[:, None] + b[:, :, None] * b[:, None] + c[:, :, None] * c[:, None] + total[:, :, None] * total[:, None]), begins)
    low, high = np.minimum.reduceat(corners.min(axis=1), begins), np.maximum.reduceat(corners.max(axis=1), begins)
    found = []
    for volume, middle, square, size in zip(volumes, middles, squares, high - low, strict=True):
        if abs(volume) > 0.01:
            spread = square / volume - np.outer(middle / volume, middle / volume)
            # What a faulty surface gives can't be: nothing lies further out than its own box.
            if np.linalg.eigvalsh(spread).min() > 0 and (np.diag(spread) <= (size / 2) ** 2 + 1e-9).all():
                found.append(spread)
                continue
        found.append(np.diag(np.maximum(size, 0.1) ** 2 / 12))
    return found
