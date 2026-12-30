"""From what somebody wants tested to an answer: which part, of what, and what the numbers mean."""

from __future__ import annotations

import difflib
import time
from pathlib import Path
from typing import Any

import numpy as np

from ..brought import files_of
from ..designs import Design, Designs, Version, is_link, write
from ..engine import Engine, strain
from ..engine.errors import MakerError
from ..engine.strain import Reckoned
from ..made.known import strength
from ..made.weigh import Weighed, weighed
from .kept import keep

ENOUGH = 2.0  # so many times the load it has to take before this says that it holds: loads are guesses, and shocks are larger
SETTLED = 0.15  # so much the largest stress may still change with finer pieces
BENDS_FAR = 0.5  # of its own thickness. Beyond that a plate gets stiffer than is reckoned here, and a strut softer
DRAWN = "drawn.real"  # beside a version: what its program drew itself, as exactly as the parts of a STEP file are kept
PRINTED = ("pla", "petg", "abs", "asa", "nylon", "tpu", "resin", "onyx")  # of which drawn parts are mostly printed
AS_IT_IS = np.eye(4)[:3]


def test(designs: Designs, design: Design, version: Version, asked: dict[str, Any], engine: Engine | None = None) -> dict[str, Any]:
    """``engine``: draws the version once more when the part is one that its program drew itself, to have its exact shape."""

    begun = time.monotonic()
    found = weighed(design, version, designs.triangles(design, version))
    points = [asked["between"]["a"], asked["between"]["b"]] if "between" in asked else [one["at"] for one in (*asked["holds"], *asked["loads"])]
    drawn = _drawn(found, version, asked["part"])
    if drawn is None:
        whose, run, at, others = _piece(found, asked["part"], np.array(points))
        shapes = files_of(design)(run["file"])
    else:
        whose, run, at, others = drawn, {"part": drawn + 1, "name": found.parts[drawn].name if found.parts else design.title}, AS_IT_IS, 0
        shapes = _exact(design, version, engine)
    material, sure, (e, nu, allowed, taken) = _material(asked, found, whose, run)
    job = {"part": run["part"], "e_mpa": e, "nu": nu, "bows": True, **_places(asked, at)}
    reckoned = strain.reckon(shapes, job)
    turn, shift = at[:, :3], at[:, 3]
    corners, moved = reckoned.corners @ turn.T + shift, reckoned.moved @ turn.T
    forces = [np.array(one["force"]) for one in _drawn_loads(asked)]
    largest, notes = _largest(reckoned)
    times = allowed / largest if largest > 0 else None
    verdict, why = judged(times, reckoned.bows_times, largest, allowed)
    notes += [taken] if taken else []
    if reckoned.bows_times is not None and not reckoned.bows_certain:
        notes.append("When it bows aside isn't quite settled, so take that number as rough.")
    if reckoned.numbers["moves_mm"] > BENDS_FAR * reckoned.numbers["thick_mm"]:
        notes.append(f"It moves by {reckoned.numbers['moves_mm']:.2g} mm, much for something about {reckoned.numbers['thick_mm']:.2g} mm thick. This only reckons with small movements, so the numbers are rough.")
    if _printed(found, whose, run) or (drawn is not None and any(word in material.casefold() for word in PRINTED)):
        notes.append("A print is weaker between its layers than the material itself. Count on half, or less.")
    if others:
        notes.append(f"There are {others + 1} of these. The one nearest to the places that were named was tested.")
    kept = {
        "title": asked["title"], "says": asked["says"], "part": run["name"], "whose": whose, "material": material, "sure": sure, "verdict": verdict, "why": why,
        "force_n": round(max(float(np.linalg.norm(one)) for one in forces), 3), "largest_mpa": round(largest, 3), "largest_at": _back(reckoned.largest_at if largest == reckoned.numbers["largest_mpa"] else reckoned.elsewhere_at, at),
        "allowed_mpa": allowed, "times": None if times is None else round(times, 2), "moves_mm": round(reckoned.numbers["moves_mm"], 5), "bows_times": None if reckoned.bows_times is None else round(reckoned.bows_times, 2),
        "loads": [{"at": one["at"], "force": one["force"]} for one in _drawn_loads(asked)],
        "holds": [{"at": one["at"], "kind": one["kind"]} for one in asked.get("holds", [])], "notes": notes, "seconds": round(time.monotonic() - begun, 1), "asked": asked,
    }  # fmt: skip
    content = b"".join([
        np.array([len(corners), len(reckoned.triangles)], dtype="<u4").tobytes(), np.ascontiguousarray(corners, dtype="<f4").tobytes(), np.ascontiguousarray(reckoned.mpa, dtype="<f4").tobytes(),
        np.ascontiguousarray(moved, dtype="<f4").tobytes(), np.ascontiguousarray(reckoned.triangles if np.linalg.det(turn) > 0 else reckoned.triangles[:, ::-1], dtype="<u4").tobytes(),
    ])  # fmt: skip
    keep(designs, design, version.number, kept, content)
    return kept


def judged(times: float | None, bows: float | None, largest: float, allowed: float) -> tuple[str, str]:
    """In one word, and in a sentence with the numbers behind it."""

    if times is None:
        return "unknown", "There is no stress in it at all, so the load doesn't reach it."
    least = min(times, bows or np.inf)
    verdict = "holds" if least >= ENOUGH else "close" if least >= 1 else "fails"
    stress = f"The largest stress is {_n(largest)} MPa, and the material gives way at {allowed:g} MPa: at {_n(times)} times this load."
    if bows is None:
        return verdict, stress + " It doesn't bow aside."
    first = f"It bows aside at {_n(bows)} times this load"
    return verdict, f"{first}, before the material gives way. {stress}" if bows < times else f"{stress} {first}."


def _n(value: float) -> str:
    return f"{value:.0f}" if value >= 100 else f"{value:.3g}"


def _largest(found: Reckoned) -> tuple[float, list[str]]:
    """Right at a support the stress depends on how sharp that is, and grows with each finer cut. Then what counts is the largest one beside it."""

    numbers = found.numbers
    top, beside = numbers["largest_mpa"], numbers["elsewhere_mpa"]
    if found.at_a_hold and top > (1 + SETTLED) * max(numbers["rough_mpa"], 1e-12) and beside < top:
        return beside, [f"Right where it is held or pushed the numbers go up to {_n(top)} MPa and don't settle, because a real support is never as sharp. The largest stress beside that is what counts here."]
    if top > (1 + SETTLED) * max(numbers["rough_mpa"], 1e-12):
        return top, [f"With finer pieces the largest stress went from {_n(numbers['rough_mpa'])} to {_n(top)} MPa, so it may really be higher still. That is usual in a sharp inner corner."]
    return top, []


def _drawn(found: Weighed, version: Version, name: str) -> int | None:
    """Which named part of the design this is, if its program drew it itself. A design in one piece is its only part, whatever it is called."""

    if not version.parts:
        return 0
    plain = " ".join(name.split()).casefold()
    for whose, part in enumerate(found.parts):
        if part.name.casefold() == plain and not any("file" in run for run in part.real):
            return whose
    return None


def _exact(design: Design, version: Version, engine: Engine | None) -> Path:
    """Where the exact shapes of what this version's program drew lie. They are made the first time somebody tests one, and kept beside the version."""

    kept = version.folder / DRAWN
    if is_link(kept):
        raise MakerError(409, "a_link", "The exact shapes of this version are a link that leads somewhere else.")
    if not kept.is_file():
        if engine is None or not version.ours:
            raise MakerError(422, "bad_test", "The exact shape of this part isn't there, and this version can't be drawn once more to have it. Draw the design anew, and test that.")
        write(kept, engine.exact(version.code, version.sizes, files_of(design)))
    return kept


def _piece(found: Weighed, name: str, points: np.ndarray) -> tuple[int, dict[str, Any], np.ndarray, int]:
    """The part of a STEP file with this name that lies nearest to these points: whose it is, its row, and where it lies."""

    plain, best, many = " ".join(name.split()).casefold(), None, 0
    known = []
    for whose, part in enumerate(found.parts):
        start = 0
        known.append(part.name)
        for run in part.real:
            count = run["triangles"]
            corners, start = part.triangles[start : start + count], start + count
            if "file" not in run:
                continue
            known.append(run["name"])
            if run["name"].casefold() != plain or not count:
                continue
            many += 1
            box = np.asarray(corners, dtype=np.float64).reshape(-1, 3)
            outside = np.maximum(np.maximum(box.min(axis=0) - points, points - box.max(axis=0)), 0)
            far = float(np.linalg.norm(outside, axis=1).max())
            if best is None or far < best[0]:
                best = far, whose, run
    if best is None:
        close = difflib.get_close_matches(name, list(dict.fromkeys(known)), 3, 0.4)
        raise MakerError(422, "bad_test", f"No part here is called “{name}”." + (f" Close to it: {', '.join(close)}." if close else ""))
    if best[0] > 10:
        raise MakerError(422, "bad_test", f"The places that were named lie {best[0]:.0f} mm beside “{name}”. They are in the millimetres of the whole file, as in its report.")
    return best[1], best[2], np.array(best[2]["at"], dtype=float), many - 1


def _material(asked: dict[str, Any], found: Weighed, whose: int, run: dict[str, Any]) -> tuple[str, bool, tuple[float, float, float, str]]:
    row = next((one.row for one in found.pieces if one.whose == whose and one.name == run["name"] and one.row), None)
    material = asked["material"] or (row or {}).get("material", "")
    known = strength(material) if material else None
    own = [asked.get(name) for name in ("e_mpa", "nu", "allowed_mpa")]
    if known is None and (own[0] is None or own[2] is None):
        raise MakerError(422, "no_material", f"Open Maker doesn't know how strong {f'“{material}”' if material else 'this part'} is. Say its material, or give e_mpa and allowed_mpa from a data sheet.")
    usual = known or (0.0, 0.33, 0.0, "")
    sure = bool(row and row["sure"] and (not asked["material"] or asked["material"] == row["material"]))
    taken = usual[3] if own[2] is None else ""
    return material or "own numbers", sure, (own[0] or usual[0], usual[1] if own[1] is None else own[1], own[2] or usual[2], taken)


def _printed(found: Weighed, whose: int, run: dict[str, Any]) -> bool:
    return any(one.row and one.row["how"] == "printed" for one in found.pieces if one.whose == whose and one.name == run["name"])


def _places(asked: dict[str, Any], at: np.ndarray) -> dict[str, Any]:
    """The same in the part's own millimetres, as it lies in the file by itself."""

    turn, shift = at[:, :3], at[:, 3]

    def spot(point: list[float]) -> list[float]:
        return (turn.T @ (np.array(point) - shift)).tolist()

    def way(force: list[float]) -> list[float]:
        return (turn.T @ np.array(force)).tolist()

    def name(point: list[float]) -> str:
        return "(" + ", ".join(f"{side:g}" for side in point) + ")"

    if "between" in asked:
        a, b = asked["between"]["a"], asked["between"]["b"]
        toward = np.array(b) - np.array(a)
        holds = [{"at": spot(point), "name": name(point), "hole": True, "kind": "hinge", "toward": way(toward.tolist())} for point in (a, b)]
    else:
        holds = [{"at": spot(one["at"]), "name": name(one["at"]), "hole": one["hole"], "kind": one["kind"]} for one in asked["holds"]]
    return {"holds": holds, "loads": [{"at": spot(one["at"]), "name": name(one["at"]), "hole": one["hole"], "force": way(one["force"])} for one in _drawn_loads(asked)]}


def _drawn_loads(asked: dict[str, Any]) -> list[dict[str, Any]]:
    if "between" not in asked:
        return asked["loads"]
    a, b, force = np.array(asked["between"]["a"]), np.array(asked["between"]["b"]), asked["between"]["force_n"]
    way = (b - a) / np.linalg.norm(b - a) * force
    return [{"at": a.tolist(), "hole": True, "force": way.tolist()}, {"at": b.tolist(), "hole": True, "force": (-way).tolist()}]


def _back(point: tuple[float, float, float], at: np.ndarray) -> list[float]:
    return [round(float(one), 3) for one in at[:, :3] @ np.array(point) + at[:, 3]]
