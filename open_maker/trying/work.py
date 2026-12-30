"""From what somebody wants tried to an answer: which parts and joints are meant, what can touch what, and whether it did what it should."""

from __future__ import annotations

import difflib
import time
from collections.abc import Sequence
from typing import Any

import numpy as np

from ..designs import Design, Designs, Version
from ..engine import motion
from ..engine.motion import Tried
from ..made.said import fits
from ..made.weigh import weighed
from ..parts import apart
from ..parts.named import Part, follows
from . import heavy, kept
from .said import ROOM, odd

RATE = 60
USUAL_GRIP = 0.5
CLOSE_DEGREES, CLOSE_MM, CLOSE_SPEED = 2.0, 2.0, 0.1  # so near counts as there
STUCK_MM = 2.0  # a thing that begins so deep in something is pushed out at once, and flies
SMALL_MM = 50.0  # where nothing loose is there: a part up to this size counts without its hollows


def attempt(designs: Designs, design: Design, version: Version, asked: dict[str, Any]) -> dict[str, Any]:
    begun = time.monotonic()
    found = weighed(design, version, designs.triangles(design, version))
    parts = found.parts
    notes: list[str] = []
    drives = [{**one, "part": _joint(parts, one["joint"])} for one in asked["drives"]]
    if len({one["part"] for one in drives}) < len(drives):
        raise odd("Two drives turn the same joint. Give it one, with several points in to or speed.")
    loose = {_joint(parts, one["joint"]): one for one in asked["loose"]}
    if both := next((one for one in drives if one["part"] in loose), None):
        raise odd(f"“{both['joint']}” is loose and driven at once.")
    begins = _begins(parts, version, asked)
    for one in drives:
        if one["plan"][0][0] > 0:
            one["plan"] = [[0.0, begins[one["part"]] if one["kind"] == "to" else 0.0], *one["plan"]]
    weights = heavy.of_each(parts, found.pieces)
    if guessed := sum(one.guessed for one in weights):
        notes.append(f"Nobody has said the material of {guessed} pieces, so each was taken for solid plastic. Say them with materials, and this gets truer.")
    pieces, shapes = _shapes(parts, asked)
    ground = asked["ground"]
    if ground is not None and ground["z"] is None:
        ground = {**ground, "z": _lowest(parts, begins)}
    names = {part.name: at for at, part in enumerate(parts)}
    job = {
        "parts": [_part(part, weight, names, next((one for one in drives if one["part"] == at), None), loose.get(at)) for at, (part, weight) in enumerate(zip(parts, weights, strict=True))],
        "pieces": pieces, "begins": [begins.get(at, 0.0) for at in range(len(parts))],
        "drives": [{key: one[key] for key in ("part", "kind", "plan", "most", "fastest")} for one in drives],
        "things": [{**one, "turned": _quaternion(one["turned"])} for one in asked["things"]],
        "pushes": [_push(parts, asked["things"], one) for one in asked["pushes"]],
        "springs": [_spring(parts, asked["things"], begins, one) for one in asked["springs"]],
        "magnets": [{**one, "from": _end(parts, asked["things"], one["from"]), "to": _end(parts, asked["things"], one["to"])} for one in asked["magnets"]],
        "air": asked["air"], "water": asked["water"],
        "base": asked["base"], "ground": ground, "seconds": asked["seconds"], "rate": RATE,
    }  # fmt: skip
    if asked["air"] is not None:
        notes.append("The air is reckoned roughly: each part and each thing counts as a box of its own weight and size.")
    if asked["water"] is not None:
        notes.append("Only loose things are carried by the water, each as a whole and without waves. The design itself is not: a hull that floats can't be tried here.")
    wants = [_wanted(parts, asked["things"], one) for one in asked["wants"]]
    known = kept.hulls(design, version.number)
    tried, again, hulls = motion.simulate(job, shapes, known)
    if any(name not in known for name in hulls):
        kept.keep_hulls(designs, design, version.number, {**known, **hulls})
    good = [_came_true(tried, asked["things"], one) for one in wants]
    finer = [_came_true(again, asked["things"], one) for one in wants]
    verdict = "seen" if not good else "works" if all(true for true, _ in good) else "fails"
    trial = {
        "title": asked["title"], "says": asked["says"], "seconds": asked["seconds"], "frames": len(tried.times), "ground": None if ground is None else round(ground["z"], 3), "verdict": verdict,
        "why": _why(good, finer),
        "things": [{**{key: one[key] for key in ("name", "shape", "size", "grams")}, **({"fixed": True} if one["fixed"] else {})} for one in asked["things"]],
        "drives": [_driven(parts, one, peak, tried) for one, peak in zip(drives, tried.peaks, strict=True)],
        "found": _found(parts, asked, drives, tried),
        "lines": [{"name": one["name"], "kind": one["kind"]} for one in asked["springs"]] + [{"name": one["name"], "kind": "magnet", "reach": one["reach"]} for one in asked["magnets"]],
        "marks": [mark for one in tried.marks if (mark := _mark(parts, asked["things"], one))][:40],
        "notes": notes + _notes(parts, asked, tried), "took": round(time.monotonic() - begun, 1), "asked": asked,
        "ends": [{"thing": one["name"], "at": [round(float(side), 1) + 0.0 for side in tried.things[-1, at, :3]]} for at, one in enumerate(asked["things"])],
        "joints": {part.name: round(float(tried.joints[-1, at]), 1) + 0.0 for at, part in enumerate(parts) if part.bends},
        "swung": [{"joint": parts[at].name, "from": round(float(tried.joints[:, at].min()), 1) + 0.0, "to": round(float(tried.joints[:, at].max()), 1) + 0.0} for at in loose],
    }  # fmt: skip
    kept.keep(designs, design, version.number, trial, tried.content)
    return trial


# Who is meant


def _joint(parts: Sequence[Part], name: str, also_driven: bool = False) -> int:
    """A joint by the name of its part, or by its label."""

    plain, some = name.casefold(), [(at, part.name, part.bends) for at, part in enumerate(parts) if part.bends]
    at = next((at for at, its, _ in some if plain == its.casefold()), None)
    if at is None:
        at = next((at for at, _, bends in some if plain == bends["label"].casefold()), None)
    if at is None:
        raise odd(f"No joint is called “{name}”. " + _near(name, list(dict.fromkeys(word for _, its, bends in some for word in (its, bends["label"])))))
    if not also_driven and (leads := follows(parts[at].bends or {})):
        raise odd(f"“{name}” is driven by {' and '.join(f'“{lead}”' for lead, _ in leads)}. Say it about that one.")
    return at


def _near(name: str, known: Sequence[str]) -> str:
    close = difflib.get_close_matches(name, known, 3, 0.4) or list(known)[:12]
    return f"There is {', '.join(f'“{one}”' for one in close)}." if close else "There is none at all."


def _thing(names: Sequence[str], name: str) -> int:
    at = next((at for at, one in enumerate(names) if one.casefold() == name.casefold()), None)
    if at is None:
        raise odd(f"Nothing here is called “{name}”. " + _near(name, names))
    return at


def _push(parts: Sequence[Part], things: Sequence[dict[str, Any]], one: dict[str, Any]) -> dict[str, Any]:
    stiff = [(at, part.name) for at, part in enumerate(parts) if not part.cord]
    its = _thing([*(name for _, name in stiff), *(thing["name"] for thing in things)], one["on"])
    part, thing = (stiff[its][0], None) if its < len(stiff) else (None, its - len(stiff))
    if part is not None and one["at"] is None:
        raise odd("A push on a part needs at: the point where it pushes, as the design is drawn.")
    return {"part": part, "thing": thing, "at": one["at"] or [0.0, 0.0, 0.0], "force": one["force"], "from": one["from"], "to": one["to"]}


def _end(parts: Sequence[Part], things: Sequence[dict[str, Any]], one: dict[str, Any]) -> dict[str, Any]:
    """Where one end of a spring or of a pair of magnets sits: on a part, on a thing, or in the room."""

    if one["on"].casefold() == ROOM:
        return {"part": None, "thing": None, "at": one["at"]}
    stiff = [(at, part.name) for at, part in enumerate(parts) if not part.cord]
    its = _thing([*(name for _, name in stiff), *(thing["name"] for thing in things), ROOM], one["on"])
    part, thing = (stiff[its][0], None) if its < len(stiff) else (None, its - len(stiff))
    return {"part": part, "thing": thing, "at": one["at"]}


def _spring(parts: Sequence[Part], things: Sequence[dict[str, Any]], begins: dict[int, float], one: dict[str, Any]) -> dict[str, Any]:
    """Without a length of its own it is at rest as it is drawn, with the joints as they stand at first."""

    ends = [_end(parts, things, one[side]) for side in ("from", "to")]
    if ends[0]["part"] == ends[1]["part"] and ends[0]["thing"] == ends[1]["thing"]:
        raise odd(f"“{one['name']}” has both ends on the same thing, so it pulls at nothing.")
    rest = one["rest"]
    if rest is None:
        places = apart.places(parts, begins)
        spots = []
        for end in ends:
            at = np.array(end["at"], dtype=float)
            if end["part"] is not None:
                at = places[end["part"]][:3, :3] @ at + places[end["part"]][:3, 3]
            elif end["thing"] is not None:
                at = turned(np.array(_quaternion(things[end["thing"]]["turned"]))) @ at + np.array(things[end["thing"]]["at"])
            spots.append(at)
        rest = float(np.linalg.norm(spots[1] - spots[0]))
        if rest < 0.01:
            raise odd(f"“{one['name']}” has no length as it is drawn. Give it rest, in mm.")
    return {"kind": one["kind"], "from": ends[0], "to": ends[1], "stiff": one["stiff"], "rest": rest, "damping": one["damping"]}


def _wanted(parts: Sequence[Part], things: Sequence[dict[str, Any]], one: dict[str, Any]) -> dict[str, Any]:
    if "thing" in one:
        return {**one, "which": _thing([thing["name"] for thing in things], one["thing"])}
    if "joint" in one:
        return {**one, "which": _joint(parts, one["joint"], also_driven=True)}
    return one


def _slides(part: Part) -> bool:
    return (part.bends or {}).get("slides") is True


# What the engine gets


def _begins(parts: Sequence[Part], version: Version, asked: dict[str, Any]) -> dict[int, float]:
    """How each joint stands at first: as the trial says, else as the person has left it, else as the design says."""

    begins = apart.at_first(parts)
    begins |= {at: float(version.bent[part.name]) for at, part in enumerate(parts) if part.bends and part.name in version.bent}
    begins |= {_joint(parts, one["joint"]): one["at"] for one in asked["begins"]}
    return apart.together_with(parts, begins)


def _part(part: Part, weight: heavy.Heavy, names: dict[str, int], drive: dict[str, Any] | None, loose: dict[str, Any] | None) -> dict[str, Any]:
    joint, leads, bends = None, [], part.bends
    grams, centre, inertia = weight.grams, weight.centre, weight.inertia
    if bends:
        begin, end = (np.array(one) for one in bends["round"])
        slides = _slides(part)
        leads = [[names[lead], share] for lead, share in follows(bends)]
        # What turns round and round has no ends, whatever its slider says.
        round_and_round = not slides and (bends["to"] - bends["from"] >= 359 or (drive is not None and drive["kind"] == "speed"))
        own = loose or {"spring": 0.0, "rest": 0.0, "damping": 0.0}
        # A spring and a damper are said per degree or millimetre, and the engine has them per radian or metre.
        per = 1000.0 if slides else 180 / np.pi
        joint = {
            "kind": "slide" if slides else "turn", "point": begin.tolist(), "along": ((end - begin) / np.linalg.norm(end - begin)).tolist(), "from": bends["from"], "to": bends["to"], "ends": not round_and_round,
            "spring": own["spring"] * per, "rest": own["rest"], "damping": own["damping"] * per, "rotor": max(drive["rotor"] if drive else 0.0, 1e-3 if slides else 1e-6), "loose": loose is not None,
        }  # fmt: skip
        if grams < heavy.LEAST_GRAMS:
            grams, centre, inertia = heavy.LEAST_GRAMS, begin if weight.grams <= 0 else centre, np.eye(3) * 100.0
    xx, yy, zz, xy, xz, yz = (float(inertia[side]) for side in ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2)))
    return {"on": names[part.on] if part.on else -1, "joint": joint, "leads": leads, "grams": float(grams), "centre": centre.tolist(), "inertia": [xx, yy, zz, xy, xz, yz]}


def _shapes(parts: Sequence[Part], asked: dict[str, Any]) -> tuple[list[dict[str, Any]], list[tuple[np.ndarray, bool]]]:
    """What may touch something, each shape once. A screw that is there forty times is one shape in forty places."""

    surfaces = _surfaces(parts, asked["surfaces"])
    if not asked["things"] and not (asked["base"]["kind"] == "free" and asked["ground"] is not None):
        return [], []
    # Nothing gets into a hollow that is much smaller than itself, so such a part needs no splitting.
    least = min((min(one["size"]) / 2 for one in asked["things"]), default=SMALL_MM)
    pieces: list[dict[str, Any]] = []
    shapes: list[tuple[np.ndarray, bool]] = []
    seen: dict[tuple[str, int], int] = {}
    for whose, part in enumerate(parts):
        if part.cord:
            continue
        corners, start = np.asarray(part.triangles, dtype=np.float64), 0
        for run in part.real or ({"triangles": len(corners)},):
            mine, start = corners[start : start + run["triangles"]], start + run["triangles"]
            if not len(mine):
                continue
            surface = next((one for names, one in reversed(surfaces) if part.name in names or run.get("name") in names), {"grip": USUAL_GRIP, "soft": "hard"})
            at, mirrored, same = np.eye(4)[:3], False, None
            turn = np.array(run["at"], dtype=np.float64)[:, :3] if "file" in run else None
            if turn is not None and np.abs(turn @ turn.T - np.eye(3)).max() < 1e-4:
                at, same = np.array(run["at"], dtype=np.float64), (run["file"], run["part"])
                if np.linalg.det(turn) < 0:  # its x is turned round then, and it gets the shape as in a mirror
                    mirrored, at = True, np.column_stack([turn * [-1, 1, 1], at[:, 3]])
                if same not in seen:
                    mine = (mine - at[:, 3]) @ turn
            if same is None or same not in seen:
                shapes.append((mine.astype(np.float32), bool(np.ptp(mine.reshape(-1, 3), axis=0).max() > least)))
            number = len(shapes) - 1 if same is None else seen.setdefault(same, len(shapes) - 1)
            pieces.append({"part": whose, "shape": number, "at": at.tolist(), "mirrored": mirrored, "grip": surface["grip"], "soft": surface["soft"]})
    return pieces, shapes


def _surfaces(parts: Sequence[Part], said: Sequence[dict[str, Any]]) -> list[tuple[set[str], dict[str, Any]]]:
    known = list(dict.fromkeys([*(part.name for part in parts), *(run["name"] for part in parts for run in part.real if run.get("name"))]))
    found = []
    for one in said:
        for name in one["parts"]:
            if not any(fits(name, other) for other in known):
                raise odd(f"No part is called “{name}”. " + _near(name.strip("*"), known))
        found.append(({name for name in known if any(fits(some, name) for some in one["parts"])}, one))
    return found


def _lowest(parts: Sequence[Part], begins: dict[int, float]) -> float:
    lowest = np.inf
    for part, place in zip(parts, apart.places(parts, begins), strict=True):
        if not part.cord and len(part.triangles):
            lowest = min(lowest, float((np.asarray(part.triangles, dtype=np.float64).reshape(-1, 3) @ place[2, :3]).min() + place[2, 3]))
    return lowest


def _quaternion(degrees: Sequence[float]) -> list[float]:
    """First round x, then round y, then round z."""

    w, x, y, z = 1.0, 0.0, 0.0, 0.0
    for axis, half in enumerate(np.radians(degrees) / 2):
        a, its = float(np.cos(half)), [0.0, 0.0, 0.0]
        its[axis] = float(np.sin(half))
        b, c, d = its
        w, x, y, z = a * w - b * x - c * y - d * z, a * x + b * w + c * z - d * y, a * y - b * z + c * w + d * x, a * z + b * y - c * x + d * w
    return [w, x, y, z]


# What came out


def turned(quaternion: np.ndarray) -> np.ndarray:
    w, x, y, z = quaternion / np.linalg.norm(quaternion)
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], [2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)]])


def _came_true(tried: Tried, things: Sequence[dict[str, Any]], one: dict[str, Any]) -> tuple[bool, str]:
    if one["kind"] == "ends_in":
        place, name = tried.things[-1, one["which"], :3], things[one["which"]]["name"]
        if not one["room"]:  # as the machine sees it, wherever that has gone
            place = turned(tried.whole[-1, 3:]).T @ (place - tried.whole[-1, :3])
        good = bool((place >= one["low"]).all() and (place <= one["high"]).all())
        return good, f"{name} {'ended where it should' if good else 'didn’t end where it should, but'} at ({', '.join(f'{side:.0f}' for side in place)})."
    if one["kind"] == "reaches":
        far = float(tried.joints[-1, one["which"]])
        good = abs(far - one["at"]) <= one["within"]
        return good, f"{one['joint']} reached {far:.1f}." if good else f"{one['joint']} ended at {far:.1f}, not at {one['at']:g}."
    if one["kind"] == "base_reaches":
        far = tried.whole[-1, :2] - tried.whole[0, :2]
        good = float(np.linalg.norm(far - one["at"])) <= one["within"]
        x, y = (round(float(side)) + 0 for side in far)
        return good, f"The base ended {x} mm along x and {y} mm along y from where it began{'' if good else f', not at ({one['at'][0]:g}, {one['at'][1]:g})'}."
    if one["kind"] == "floats":
        under, name = tried.sunk[one["which"]], things[one["which"]]["name"]
        return 0 < under < 0.999, f"{name} floats with {under:.0%} of it under water." if 0 < under < 0.999 else f"{name} {'is wholly under water' if under else 'is not in the water'} in the end."
    if one["kind"] == "softly":
        hardest = tried.hardest[one["which"]]
        return hardest <= one["most_n"], f"The hardest knock on {things[one['which']]['name']} was {hardest:.0f} N, and {one['most_n']:g} N is allowed."
    leans = max(float(np.degrees(np.arccos(np.clip(turned(moment)[2, 2], -1, 1)))) for moment in tried.whole[:, 3:])
    return leans <= one["leans"], f"It leaned by up to {leans:.1f}°, and {one['leans']:g}° is allowed."


def _why(good: Sequence[tuple[bool, str]], finer: Sequence[tuple[bool, str]]) -> str:
    """What failed comes first. Where the smallest difference changes what comes out, that is said before all else."""

    if not good:
        return "Nothing was said that has to come true. It just shows what happens."
    why = " ".join(says for _, says in sorted(good, key=lambda one: one[0]))
    other = [says for (first, _), (second, says) in zip(good, finer, strict=True) if first != second]
    return f"It could go either way. What you see: {why} Reckoned again with finer steps: {' '.join(other)}" if other else why


def _driven(parts: Sequence[Part], one: dict[str, Any], peak: float, tried: Tried) -> dict[str, Any]:
    at, wanted, slides = one["part"], one["plan"][-1][1], _slides(parts[one["part"]])
    if one["kind"] == "to":
        reached = abs(float(tried.joints[-1, at]) - wanted) <= (CLOSE_MM if slides else CLOSE_DEGREES)
    else:
        reached = abs(tried.speeds[at] - wanted) <= max(CLOSE_SPEED * abs(wanted), 1.0)
    return {"joint": (parts[at].bends or {})["label"], "peak": round(peak, 3), "allowed": one["most"], "unit": "N" if slides else "N·m", "reached": bool(reached)}


def _found(parts: Sequence[Part], asked: dict[str, Any], drives: Sequence[dict[str, Any]], tried: Tried) -> list[str]:
    """What came out beside the forces, a sentence each: where the base went, what the motors drew, how far springs were pulled, whether magnets met, what floats."""

    found, seconds = [], asked["seconds"]
    if asked["base"]["kind"] != "held":
        far = tried.whole[-1, :3] - tried.whole[0, :3]
        ahead = turned(tried.whole[-1, 3:]) @ turned(tried.whole[0, 3:]).T
        x, y, up, turn = (round(float(one)) + 0 for one in (*far, np.degrees(np.arctan2(ahead[1, 0], ahead[0, 0]))))
        found.append(f"The base ended {x} mm along x and {y} mm along y from where it began, {up:+d} mm in height, turned by {turn}°.")
    for one, most, mean, work in zip(drives, tried.peaks, tried.means, tried.work, strict=True):
        label = (parts[one["part"]].bends or {})["label"]
        if one["amps"] is not None:
            peak, usual = (one["amps"] * min(1.0, pull / one["most"]) for pull in (most, mean))
            energy = f", {one['volts'] * usual * seconds / 3600:.3g} Wh at {one['volts']:g} V" if one["volts"] is not None else ""
            found.append(f"{label} drew up to {peak:.3g} A and {usual:.3g} A on average{energy}. It did {work:.3g} J of work.")
        elif work >= 0.001:
            found.append(f"{label} did {work:.3g} J of work.")
    for one, its in zip(asked["springs"], tried.springs, strict=True):
        found.append(f"{one['name']} was between {its['shortest']:.0f} and {its['longest']:.0f} mm long, and pulled with up to {its['hardest']:.3g} N.")
    for one, its in zip(asked["magnets"], tried.magnets, strict=True):
        found.append(f"{one['name']}: the two came as near as {its['nearest']:.1f} mm, and are {its['last']:.1f} mm apart in the end.")
    if asked["water"] is not None:
        for thing, under in zip(asked["things"], tried.sunk, strict=True):
            if not thing["fixed"]:
                found.append(f"{thing['name']} {'floats with ' + format(under, '.0%') + ' of it under water' if 0 < under < 0.999 else 'is wholly under water' if under else 'is not in the water'} in the end.")
    return found


def _other(parts: Sequence[Part], things: Sequence[dict[str, Any]], one: dict[str, Any]) -> str:
    return parts[one["part"]].name if one["part"] is not None else things[one["other"]]["name"] if one["other"] is not None else "the ground"


def _mark(parts: Sequence[Part], things: Sequence[dict[str, Any]], one: dict[str, Any]) -> dict[str, Any] | None:
    """``None`` for what lay against each other from the start."""

    return {"at": round(one["at"], 3), "says": f"{things[one['thing']]['name']} touches {_other(parts, things, one)}"} if one["at"] >= 0.02 else None


def _notes(parts: Sequence[Part], asked: dict[str, Any], tried: Tried) -> list[str]:
    notes, things = [], asked["things"]
    for one in tried.begins_in:
        if one["mm"] >= STUCK_MM:
            notes.append(f"{things[one['thing']]['name']} begins {one['mm']:.0f} mm deep inside {_other(parts, things, one)}, and is pushed out hard. Let it begin somewhere else.")
    for at, one in enumerate(things):
        if np.abs(tried.things[-1, at, :3]).max() > 20_000:
            notes.append(f"{one['name']} flew off. That is a fault of this trial, and nothing it shows is true.")
    if asked["base"]["kind"] == "free" and asked["ground"] is None:
        notes.append("There is no ground, so all of it falls.")
    if any(part.cord for part in parts):
        notes.append("Cords and springs only go along: they pull at nothing here.")
    if pieces_touch(asked) and not asked["surfaces"]:
        notes.append(f"Nobody said how well anything grips, so {USUAL_GRIP:g} was taken for every surface.")
    return notes


def pieces_touch(asked: dict[str, Any]) -> bool:
    return bool(asked["things"]) or asked["base"]["kind"] == "free"
