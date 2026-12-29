"""What an AI says about the hazards of a design, read so that nothing is believed unread. And never in words that promise something."""

from __future__ import annotations

import re
from typing import Any

from ..engine.errors import MakerError
from ..words import seen

FOR = {
    "child": "it is for a child, or children will be near it",
    "carries_people": "it carries somebody's weight, or holds a load above people",
    "could_injure": "it could hurt somebody badly or start a fire: it moves by a motor or a spring, cuts, gets hot, or has mains voltage or a large battery",
}
HOW_BAD = ("minor", "serious", "deadly")
ANSWERS = {
    "designed_out": "the shape itself is meant to keep it from happening",
    "guarded": "a guard, a stop or a limit is meant to stand in the way",
    "warned": "only a warning or care keeps it from happening",
    "open": "nothing is done about it yet",
}
MOST, MOST_TESTED = 20, 8
WHAT, SAYS, CHECK = 160, 300, 200
# Words that promise what nobody has tried. A design that was never built is "meant to" do something.
_SURE = re.compile(r"\b(?:safe|safely|cannot|can[’']t|won[’']t|impossible|never|guarantee[sd]?|foolproof|harmless|no risk|risk[- ]free)\b", re.IGNORECASE)


def _word(said: Any) -> str:
    """One line of it, with every letter to be seen."""

    return " ".join(seen(said).split()) if isinstance(said, str) else ""


def _odd(says: str) -> MakerError:
    return MakerError(422, "bad_safety", says)


def read(given: Any, names: list[str]) -> dict[str, Any]:
    """``names``: the parts of the design, which a hazard may point at."""

    if not isinstance(given, dict):
        raise _odd("Give it as one object with for and hazards.")
    risks = given.get("for")
    if not isinstance(risks, list) or any(one not in FOR for one in risks):
        raise _odd(f"for is a list with any of {', '.join(FOR)}, or an empty one if none of them is true.")
    hazards = given.get("hazards")
    if not isinstance(hazards, list) or len(hazards) > MOST:
        raise _odd(f"hazards is a list of up to {MOST}.")
    if risks and not hazards:
        raise _odd("You said that it could hurt somebody, so name the hazards: each with what it is, how bad, and what the design does about it.")
    known = {name.casefold(): name for name in names}
    found = []
    for at, one in enumerate(hazards, 1):
        if not isinstance(one, dict) or set(one) - {"what", "parts", "how_bad", "answer", "says", "check"}:
            raise _odd(f"Hazard {at} has what, how_bad, answer and says, and may have parts and check. Nothing else.")
        what, says, check = _word(one.get("what")), _word(one.get("says")), _word(one.get("check"))
        if not 1 <= len(what) <= WHAT or not 1 <= len(says) <= SAYS or len(check) > CHECK:
            raise _odd(f"Hazard {at}: what has up to {WHAT} letters and says up to {SAYS}, and both are needed. check has up to {CHECK}.")
        if one.get("how_bad") not in HOW_BAD or one.get("answer") not in ANSWERS:
            raise _odd(f"Hazard {at}: how_bad is one of {', '.join(HOW_BAD)}, and answer one of {', '.join(ANSWERS)}.")
        if promised := _SURE.search(says) or _SURE.search(check):
            raise _odd(f"Hazard {at} says “{promised[0]}”. Nothing here has been built or tested, so say what the design is meant to do, and not that something can't happen: “The cover is meant to keep fingers away from the gears.”")
        parts = one.get("parts") or []
        if not isinstance(parts, list) or len(parts) > 12 or any(not isinstance(name, str) or name.casefold() not in known for name in parts):
            raise _odd(f"Hazard {at}: parts are names of parts of this design: {', '.join(names[:40]) or 'it has none by name'}.")
        found.append({"what": what, "parts": [known[name.casefold()] for name in parts], "how_bad": one["how_bad"], "answer": one["answer"], "says": says, **({"check": check} if check else {})})
    tested = given.get("tested") or []
    if not isinstance(tested, list) or len(tested) > MOST_TESTED or any(not isinstance(one, str) for one in tested):
        raise _odd(f"tested is a list of up to {MOST_TESTED} short sentences: which test or trial stands behind what you say.")
    return {"for": [one for one in FOR if one in risks], "hazards": found, "tested": [_word(one)[:CHECK] for one in tested if _word(one)]}
