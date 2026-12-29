"""What somebody says about the materials. It comes from an AI or out of a file, so nothing of it is believed unread."""

from __future__ import annotations

import difflib
import re
from collections.abc import Sequence
from typing import Any

from ..engine.errors import MakerError
from ..engine.geometry import is_number
from .known import density

HOW = ("sheet", "tube", "bar", "printed", "bought", "other")
MOST, MOST_NAMES, WORDS, WHERE = 200, 100, 60, 160
HEAVIEST_KG = 100_000.0
DENSEST = 23.0  # osmium has 22.6

Row = dict[str, Any]  # {"parts": names, "material", "g_cm3", "grams", "together", "how", "sure", "from"}


def read(said: Any) -> list[Row]:
    """Each row is about some parts by their names. A later one counts more than one before it."""

    if not isinstance(said, list) or not 1 <= len(said) <= MOST or not all(isinstance(one, dict) for one in said):
        raise _odd(f"Give 1 to {MOST} rows.")
    found = []
    for number, one in enumerate(said, 1):
        names = one.get("parts")
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list) or not 1 <= len(names) <= MOST_NAMES or not all(word(name) and len(word(name)) <= 300 for name in names):
            raise _odd(f"Row {number}: parts are 1 to {MOST_NAMES} names, as they stand in the file or in the design. * stands for any letters.")
        material, heavy = word(one.get("material")), one.get("g_cm3")
        if len(material) > WORDS:
            raise _odd(f"Row {number}: say the material in {WORDS} letters.")
        grams, together = one.get("grams"), one.get("together")
        if grams is not None and together is not None:
            raise _odd(f"Row {number}: grams is for each of them, and together for all of them. Say one of both.")
        for name, value in (("grams", grams), ("together", together)):
            if value is not None and not (is_number(value) and 0 <= value <= HEAVIEST_KG * 1000):
                raise _odd(f"Row {number}: {name} is a weight in grams.")
        if heavy is not None and not (is_number(heavy) and 0 < heavy <= DENSEST):
            raise _odd(f"Row {number}: g_cm3 is how heavy the material is, in grams per cubic centimetre, up to {DENSEST:g}.")
        if grams is None and together is None and heavy is None:
            if not material:
                raise _odd(f"Row {number}: say the material, or the grams.")
            heavy = density(material)
            if heavy is None:
                raise _odd(f"Row {number}: Open Maker doesn't know how heavy “{material}” is. Say it with g_cm3, or give the grams.")
        how = one.get("how") or ""
        if how and how not in HOW:
            raise _odd(f"Row {number}: how is one of {', '.join(HOW)}.")
        if type(one.get("sure", False)) is not bool:
            raise _odd(f"Row {number}: sure is true or false.")
        found.append({
            "parts": [word(name) for name in names], "material": material, "g_cm3": None if heavy is None else float(heavy), "grams": None if grams is None else float(grams),
            "together": None if together is None else float(together), "how": how, "sure": one.get("sure", False), "from": word(one.get("from"))[:WHERE],
        })  # fmt: skip
    return found


def meant(row: Row, names: Sequence[str]) -> set[str]:
    """Which of these names a row is about."""

    return {name for name in names if any(fits(one, name) for one in row["parts"])}


def fits(said: str, name: str) -> bool:
    said, name = said.casefold(), " ".join(name.split()).casefold()
    if "*" not in said:
        return said == name
    return re.fullmatch(".*".join(re.escape(some) for some in said.split("*")), name) is not None


def nobody(rows: Sequence[Row], names: Sequence[str]) -> list[str]:
    """What stands in the rows and is the name of nothing, each with what comes close to it."""

    found = []
    for row in rows:
        for one in row["parts"]:
            if not any(fits(one, name) for name in names):
                low = {name.casefold(): name for name in names}
                close = [low[other] for other in difflib.get_close_matches(one.casefold().strip("*"), list(low), 2, 0.5)]
                found.append(f"“{one}”" + (f" (close to it: {', '.join(close)})" if close else ""))
    return found


def word(said: Any) -> str:
    return " ".join("".join(letter if letter.isprintable() else " " for letter in said).split()) if isinstance(said, str) else ""


def _odd(message: str) -> MakerError:
    return MakerError(422, "bad_materials", message)
