"""At which places of its joints a machine is looked at: each joint by itself, and several of them together.

Two parts care only for the joints between them. Whatever carries both moves both alike. So a machine with a dozen joints doesn't have
to be looked at in millions of places: for each two parts it is a few dozen, of the two or three joints that matter there.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence

import numpy as np

from . import apart, cords
from .named import Part, drivers

STEPS, MOST_STEPS, STEP_DEGREES = 6, 13, 10.0  # in so many places a joint is looked at on its way to each end. 13 for a whole turn: with 12, whatever has six arms would always look the same
TOGETHER = {2: 9, 3: 5, 4: 4}  # so many places of each joint, when so many of them move together
ROUND = {2: 7, 3: 3, 4: 3}  # and of one that turns round and round: a wheel or a roller looks the same all around
AT_RANDOM = 200  # of five and more
Places = dict[int, float]  # some joints, by the number of their part, and how each stands


def leads(parts: Sequence[Part]) -> dict[int, frozenset[int]]:
    """For each part with a joint the ones that move it: itself, or those that drive it."""

    names = {part.name: at for at, part in enumerate(parts)}
    joints = {part.name: part.bends for part in parts if part.bends}
    return {names[name]: frozenset(names[lead] for lead in drivers(joints, name)) for name in joints}


def between(parts: Sequence[Part]) -> dict[tuple[int, int], frozenset[int]]:
    """For each two stiff parts the joints that move the one against the other."""

    chains, moves = [chain(parts, at) for at in range(len(parts))], leads(parts)
    stiff = [at for at, part in enumerate(parts) if not part.cord]
    return {(one, other): frozenset().union(*(moves[joint] for joint in chains[one] ^ chains[other])) for one, other in itertools.combinations(stiff, 2)}


def chain(parts: Sequence[Part], at: int) -> frozenset[int]:
    """The joints that move a part: its own, and those of all that carry it."""

    names, found = {part.name: one for one, part in enumerate(parts)}, set()
    one: int | None = at
    while one is not None:
        if parts[one].bends:
            found.add(one)
        on = parts[one].on
        one = names[on] if on else None
    return frozenset(found)


def of_a_cord(parts: Sequence[Part], cord: Mapping[str, object]) -> frozenset[int]:
    names, moves = {part.name: at for at, part in enumerate(parts)}, leads(parts)
    chains = [chain(parts, names[name]) for name in {point[0] for point in cord["through"]}]  # type: ignore[attr-defined]
    alike = frozenset.intersection(*chains)
    own = {names[cord["winds"]["on"]]} if cord.get("winds") else set()  # type: ignore[index]
    return frozenset().union(*(moves[joint] for joint in frozenset.union(*chains) - alike | own))


def steps(part: Part) -> list[tuple[float, float]]:
    """On its way from how it stands to each of its ends: that end, and where it is looked at."""

    bends, found = part.bends or {}, []
    begin = bends["at"]
    for end in (bends["from"], bends["to"]):
        if end != begin:
            # of what turns round and round, the first round is enough
            far = end if bends.get("slides") else begin + float(np.clip(end - begin, -360, 360))
            many = STEPS if bends.get("slides") else min(MOST_STEPS, max(STEPS, math.ceil(abs(far - begin) / STEP_DEGREES)))
            found += [(end, begin + (far - begin) * step / many) for step in range(1, many + 1)]
    return found


def turns_round(part: Part) -> bool:
    bends = part.bends or {}
    return not bends.get("slides") and bends["to"] - bends["from"] >= 359


def levels(part: Part, many: int) -> list[float]:
    """Of the places where it is looked at anyway, so many: both ends, how it stands, and some between."""

    all_of_them = sorted({part.bends["at"], *(far for _, far in steps(part))})  # type: ignore[index]
    if turns_round(part):  # the last one looks like the first
        all_of_them = [far for far in all_of_them if far < all_of_them[0] + 359]
    if len(all_of_them) <= many:
        return all_of_them
    chosen = {all_of_them[round(at)] for at in np.linspace(0, len(all_of_them) - 1, many)}
    return sorted(chosen | {part.bends["at"]})  # type: ignore[index]


def together(parts: Sequence[Part], joints: Iterable[int]) -> list[Places]:
    """Where to look when these move together."""

    some = sorted(joints)
    if len(some) in TOGETHER or len(some) == 1:
        each = [levels(parts[at], (ROUND if turns_round(parts[at]) else TOGETHER).get(len(some), MOST_STEPS)) for at in some]
        return [dict(zip(some, those, strict=True)) for those in itertools.product(*each)]
    each = [levels(parts[at], 2 * MOST_STEPS) for at in some]
    ends = [{at: level[end] for at, level in zip(some, each, strict=True)} for end in (0, -1)]
    return ends + [{at: level[min(len(level) - 1, int(_spread(number, base) * len(level)))] for at, level, base in zip(some, each, itertools.cycle(PRIMES))} for number in range(1, AT_RANDOM + 1)]


PRIMES = (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37)


def _spread(number: int, base: int) -> float:
    """Numbers from 0 to 1 that leave no large gap (Halton)."""

    found, share = 0.0, 1.0
    while number:
        share /= base
        found += share * (number % base)
        number //= base
    return found


def said(parts: Sequence[Part], places: Places, first: Mapping[int, float] | None = None) -> str:
    """In words: how these joints stand. With ``first`` only those that stand otherwise than there."""

    some = [f"{parts[at].bends['label']} {far:.4g}{unit(parts[at])}" for at, far in sorted(places.items()) if first is None or abs(first[at] - far) > 1e-6]  # type: ignore[index]
    return " and ".join([", ".join(some[:-1]), some[-1]] if len(some) > 1 else some) or "how it stands now"


def unit(part: Part) -> str:
    return " mm" if (part.bends or {}).get("slides") else "°"


def cord_rows(parts: Sequence[Part]) -> list[tuple[str, str, bool, str]]:
    """Of each cord, whether it is long enough wherever the joints go: a name for the row, its title, whether it is good, and the sentence."""

    found, first = [], apart.at_first(parts)
    names = [part.name for part in parts]
    for at, part in enumerate(parts):
        if not part.cord:
            continue
        drawn = cords.needs(part.cord, dict.fromkeys(names, cords.STILL), {})
        looks, joints = [], of_a_cord(parts, part.cord)
        for places in together(parts, joints) if joints else [{}]:
            angles = apart.together_with(parts, {**first, **places})
            there = dict(zip(names, apart.places(parts, angles), strict=True))
            looks.append((cords.needs(part.cord, there, {names[joint]: far for joint, far in angles.items()}), said(parts, places)))
        good, sentence = cords.says(part.name, part.cord, drawn, looks)
        found.append((f"cord-{at + 1}", f"{part.name}: long enough", good, sentence))
    return found
