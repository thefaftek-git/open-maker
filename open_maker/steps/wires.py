"""Which thing is wired to which, with what wire, and along which way. Wires, cables and hoses aren't drawn as parts, so somebody says them beside the steps.

Like the steps they come from an AI or out of a file, so nothing of them is believed unread. It is a list for a builder, and no circuit diagram: nobody here checks a current.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import Any

import numpy as np

from ..engine.geometry import is_number
from ..parts.named import FARTHEST_MM
from .said import _odd, _words

MOST, MOST_THROUGH = 80, 20
WORDS, SENTENCE = 60, 200  # letters
# What is added to the way when nobody says how much: a tenth of it, and never less than a hand needs to strip and fasten both ends.
SPARE, LEAST_SPARE_MM = 0.1, 50.0
# So many times the size of the design away from its box, a place is nearly always a mistake of units.
TOO_FAR = 2.0
# Without a design to compare with, a place is at least a number that a length can be reckoned from.
REACH_MM = 1_000_000.0
COLOUR = re.compile(r"#[0-9a-f]{6}\Z")
ENDS = ("from", "to")
NAMED = 8  # so many wires without a length are named one by one

Wire = dict[str, Any]  # {"from": {"what", "part", "at"}, "to": the same, "wire", "colour", "through": places, "says", "spare"}
Box = tuple[np.ndarray, np.ndarray]


def read(said: Any, names: Sequence[str] | None = None, box: Box | None = None) -> list[Wire]:
    """The wires as they are kept. Without ``names`` and ``box`` they come out of a file: then it is looked at what they are made of, and not whether they fit this design."""

    if said is None:
        return []
    if not isinstance(said, list) or len(said) > MOST or not all(isinstance(one, dict) for one in said):
        raise _odd(f"wiring is a list of {MOST} wires at most, each with from, to and wire.")
    known, found = None if names is None else {name.casefold(): name for name in names}, []
    for number, one in enumerate(said, 1):
        ends = {end: _end(number, end, one.get(end), known, box) for end in ENDS}
        wire, says, colour, spare = _words(one.get("wire")), _words(one.get("says")), one.get("colour", one.get("color")), one.get("spare")
        if not wire or len(wire) > WORDS:
            raise _odd(f"Wire {number}: wire says what to use, as one would buy it, in {WORDS} letters at most, like “12 AWG red”.")
        if len(says) > SENTENCE:
            raise _odd(f"Wire {number}: says has {SENTENCE} letters at most. Say it shorter.")
        if colour is not None and not (isinstance(colour, str) and COLOUR.match(colour.strip().lower())):
            raise _odd(f"Wire {number}: colour is how it is drawn, as #rrggbb, like “#c0392b”. Leave it out, and it gets a colour by itself.")
        if spare is not None and not (is_number(spare) and 0 <= spare <= FARTHEST_MM):
            raise _odd(f"Wire {number}: spare is how many millimetres are added to its way, from 0 to {FARTHEST_MM:g}. Leave it out, and a tenth of the way is added, at least {LEAST_SPARE_MM:g} mm.")
        found.append({**ends, "wire": wire, "colour": None if colour is None else colour.strip().lower(), "through": _through(number, one.get("through"), box), "says": says, "spare": None if spare is None else float(spare)})
    return found


def _end(number: int, end: str, said: Any, known: dict[str, str] | None, box: Box | None) -> dict[str, Any]:
    said = {"what": said} if isinstance(said, str) else said if isinstance(said, dict) else {}
    what, part, at = _words(said.get("what")), _words(said.get("part")), said.get("at")
    if not what or len(what) > WORDS:
        raise _odd(f"Wire {number}: {end} says in what which terminal it is, in {WORDS} letters at most, like {{\"what\": \"Battery +\"}}.")
    if part and known is not None:
        if part.casefold() not in known:
            raise _odd(f"Wire {number}: there is no part “{part}”. The parts are {', '.join(known.values())}. For something that isn't drawn, leave part out.")
        part = known[part.casefold()]
    return {"what": what, "part": part, "at": None if at is None else _place(number, f"at of {end}", at, box)}


def _through(number: int, said: Any, box: Box | None) -> list[list[float]]:
    if said is None:
        return []
    if not isinstance(said, list) or len(said) > MOST_THROUGH:
        raise _odd(f"Wire {number}: through is a list of {MOST_THROUGH} places at most, each as [x, y, z], in the order in which the wire passes them.")
    return [_place(number, f"place {at} of through", one, box) for at, one in enumerate(said, 1)]


def _place(number: int, which: str, said: Any, box: Box | None) -> list[float]:
    if not isinstance(said, list | tuple) or len(said) != 3 or not all(is_number(one) and abs(one) <= REACH_MM for one in said):
        raise _odd(f"Wire {number}: {which} has to be a place as [x, y, z], in millimetres, as the design is drawn.")
    place = [float(one) for one in said]
    if box is not None:
        low, high = box
        away, size = float(np.linalg.norm(np.maximum(0, np.maximum(low - place, place - high)))), float(np.linalg.norm(high - low))
        if away > TOO_FAR * size:
            raise _odd(f"Wire {number}: {which} is {_numbers(place)}, which is {away:.0f} mm away from the design. The design goes from {_numbers(low)} to {_numbers(high)}. Places are in millimetres, as the design is drawn: take them from there.")
    return place


def _numbers(place: Sequence[float] | np.ndarray) -> str:
    return f"[{', '.join(f'{one + 0.0:g}' for one in np.round(place, 1).tolist())}]"


def around(corners: Sequence[np.ndarray]) -> Box:
    """The box around all parts of a design, as it is drawn."""

    every = [one.reshape(-1, 3) for one in corners]
    return np.min([one.min(axis=0) for one in every], axis=0), np.max([one.max(axis=0) for one in every], axis=0)


def length_of(wire: Wire) -> float | None:
    """In millimetres: the way from end to end through its places, and what is to spare. ``None`` when an end has no place."""

    if any(wire[end]["at"] is None for end in ENDS):
        return None
    way = np.array([wire["from"]["at"], *wire["through"], wire["to"]["at"]], dtype=np.float64)
    long = float(np.linalg.norm(np.diff(way, axis=0), axis=1).sum())
    return round(long + (max(SPARE * long, LEAST_SPARE_MM) if wire["spare"] is None else wire["spare"]), 1)


def fitted(wires: Sequence[Wire], names: Sequence[str]) -> list[Wire]:
    """Wires that were said for another version. A part that is gone is no longer named, and its wire stays."""

    known = {name.casefold(): name for name in names}
    return [{**wire, **{end: {**wire[end], "part": known.get(wire[end]["part"].casefold(), "")} for end in ENDS}} for wire in wires]


def shown(wires: Sequence[Wire]) -> list[Wire]:
    """For the page: each wire with its length."""

    return [{**wire, "length": length_of(wire)} for wire in wires]


def metres(mm: float) -> float:
    """What one buys: rounded up to a tenth of a metre. The page says the same (``web/src/steps/wires.ts``)."""

    return math.ceil(round(mm) / 100) / 10


def in_words(wires: Sequence[Wire]) -> str:
    """For the AI: how many wires there are, how much of each kind, and which ones have no length."""

    kinds, without = dict[str, tuple[str, float]](), []
    for number, wire in enumerate(wires, 1):
        long = length_of(wire)
        if long is None:
            without.append(f"wire {number} ({wire['from']['what']} → {wire['to']['what']})")
        else:
            name, so_far = kinds.get(wire["wire"].casefold(), (wire["wire"], 0.0))
            kinds[wire["wire"].casefold()] = (name, so_far + long)
    says = [f"Under “Wiring” they see {'this 1 wire' if len(wires) == 1 else f'these {len(wires)} wires'}, drawn over the design where both ends have a place."]
    if kinds:
        says.append(f"With what is to spare, the list of what they need has {', '.join(f'{name}: {metres(long):g} m' for name, long in kinds.values())}.")
    if without:
        more = f" and {len(without) - NAMED} more" if len(without) > NAMED else ""
        says.append(f"No length, because an end has no place: {', '.join(without[:NAMED])}{more}. Give at for both ends, or say the length in wire.")
    return " ".join(says)

