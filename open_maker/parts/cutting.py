"""Files for cutting: a drawing for each flat plate, and a list of all that has to be cut or bought.

``shapes_of`` asks the locked box what the parts are, ``cut_list`` says it in words and numbers, and ``packed`` puts the drawings and the list into
one zip. What a part is made from comes from outside (``Piece.how`` and ``Piece.material``). Where nobody said it, its shape decides.

Names come out of files of strangers. In the list they can't begin a formula, and in the name of a file they can't lead anywhere.
"""

from __future__ import annotations

import csv
import io
import itertools
import math
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from ..engine import cutting
from ..engine.cutting import Part, Plate, Shape, Stock, Work
from . import drawing

CUT, OTHER = "CUT", "OTHER"
SAME = 0.005  # millimetres between two parts that are cut from the same drawing
INCH, AS_INCH = 25.4, 0.05
FRACTIONS = tuple(sorted({*(sixteenths / 16 for sixteenths in range(1, 17)), 1 / 32, 3 / 32, 5 / 32, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0}))
SHOWN_PLACES = 8
LONGEST_NAME = 60
HEAD = ("Kind", "Name", "Belongs to", "Material", "Thickness mm", "Usual inch size", "Size mm", "Length mm", "How many", "Total length of this section mm", "File", "Left to do after cutting", "Note")


class Piece(NamedTuple):
    file: str  # its STEP file, and the number of the part in it
    number: int
    name: str
    group: str  # the named part of the design that it belongs to
    copies: int
    material: str  # such as "6061-T6 aluminum", or none when nobody said it
    how: str  # sheet, tube, bar, printed, bought, other, or none: then its shape decides


def shapes_of(files: Mapping[str, Path], parts: Sequence[Part]) -> dict[Part, Shape]:
    """What each of these parts is. ``files``: where the parts of each STEP file lie (``.real``), ``parts``: (name of the file, number of the part)."""

    return cutting.look(files, parts)


def cut_list(pieces: Sequence[Piece], shapes: Mapping[Part, Shape]) -> list[dict[str, Any]]:
    """One row for each drawing, each kind of tube or bar at one length, each bought part, and each one that isn't cut, with the reason.

    All rows have ``kind`` (sheet, tube, bar, bought or left), ``name``, ``group``, ``material``, ``count``, ``work`` (a list of sentences) and
    ``note``. A sheet has ``thickness_mm``, ``inch``, ``size_mm``, ``file`` and ``pieces``: who is cut from this drawing, how often, and how often
    of these turned over. A tube or bar has ``section``, ``inch``, ``length_mm`` and ``total_mm``: of all rows with this section and material."""

    return [{key: value for key, value in row.items() if not key.startswith("_")} for row in _rows(pieces, shapes)]


def packed(pieces: Sequence[Piece], shapes: Mapping[Part, Shape], title: str) -> bytes:
    """A zip with a DXF for each drawing, ``cut list.csv`` and ``read me.txt``."""

    rows, out = _rows(pieces, shapes), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as inside:
        for row in rows:
            if row["kind"] == "sheet":
                inside.writestr(row["file"], dxf(row["_plate"]))
        inside.writestr("cut list.csv", _csv(rows))
        inside.writestr("read me.txt", _read_me(rows, title))
    return out.getvalue()


# What becomes of a piece


def _made(how: str, shape: Shape) -> tuple[Plate | Stock | None, str]:
    """What it is cut as, and a word on it: why it isn't cut, or that it is something else than was said."""

    flat, long = shape.flat, shape.long
    if how == "sheet":
        flat = flat if flat and _is_plate(flat, 2) else None
        return (flat, "") if flat else (long, "It was said to be cut from a sheet, but it isn't flat.") if long else (None, _why(shape))
    if how in ("tube", "bar"):
        return (long, "") if long else (flat, f"It was said to be a {how}, but it hasn't the same section all along.") if flat else (None, _why(shape))
    if flat and not _is_plate(flat):
        flat = None
    if long and (not _is_stock(long) or (long.form == "profile" and shape.thick)):
        long = None
    if flat and long:
        w, t = max(long.across), min(long.across)
        plain = long.form == "rectangular" and not long.wall and all(one.what == "across" for one in long.work) and w <= 4 * t and long.long >= 4 * w
        return (long if plain else flat), ""
    return flat or long, "" if flat or long else _why(shape)


def _is_plate(plate: Plate, sure: float = 1) -> bool:
    """A plate is much wider than it is thick, also between its holes, and most of it is there when it is cut. ``sure``: more than 1 when somebody said that it is one."""

    return plate.thick <= 0.5 * sure * min(plate.size) and plate.thick <= (1 + 0.5 * sure) * plate.wide and plate.gone <= 0.4 * plate.area * plate.thick


def _is_stock(stock: Stock) -> bool:
    if stock.gone > 0.4 * stock.area * stock.long or stock.share < 0.5:
        return False
    if stock.form == "profile":
        return stock.long >= 2 * max(stock.across)
    least = {"round": 0.5, "rectangular": 2.0, "hex": 1.0, "angle": 0.5}[stock.form]
    return stock.wall > 0 or stock.long >= least * max(stock.across[:2])


def _why(shape: Shape) -> str:
    size = " × ".join(_mm(one) for one in shape.size)
    if shape.thick:
        return f"It is a bent or curved sheet, about {_mm(shape.thick)} mm thick. Its flat pattern isn't worked out."
    if shape.flat or shape.long:
        return f"It is neither thin like a plate nor long like a bar ({size} mm)."
    return {
        "bodies": f"It is {shape.many} separate bodies in one part.",
        "open": "It has only surfaces and is no solid body.",
        "intricate": "It has too many surfaces.",
        "stuck": "The CAD kernel got stuck on it.",
        "unsure": "Its shape could not be worked out for certain.",
    }.get(shape.why, "It is neither flat nor the same all along.")


def _rows(pieces: Sequence[Piece], shapes: Mapping[Part, Shape]) -> list[dict[str, Any]]:
    sheets: list[dict[str, Any]] = []
    others: dict[tuple, dict[str, Any]] = {}
    for piece in pieces:
        if piece.copies < 1:
            continue
        material, shape = " ".join(piece.material.split()), shapes.get((piece.file, piece.number), Shape(why="unsure"))
        made, note = (None, "") if piece.how in ("bought", "printed", "other") else _made(piece.how, shape)
        if isinstance(made, Plate):
            _to_sheets(sheets, piece, material, made, note)
            continue
        if isinstance(made, Stock):
            kind, key = "tube" if made.wall else "bar", (piece.file, piece.number, material, piece.name)
        elif piece.how == "bought":
            kind, key = "bought", (piece.name, material)
        else:
            kind, key = "left", (piece.file, piece.number, piece.name, piece.how)
            note = {"printed": "It is printed.", "other": "It is made another way."}.get(piece.how, note)
        row = others.get((kind, key))
        if row is None:
            row = others[kind, key] = {"kind": kind, "name": piece.name, "group": piece.group, "material": material, "count": 0, "work": [], "note": note, "_groups": []}
            if isinstance(made, Stock):
                row |= {"section": _section(made), "inch": _section_inch(made), "length_mm": round(made.long, 2), "work": _bar_words(made)}
        row["count"] += piece.copies
        _with_group(row, piece.group)
    totals: dict[tuple, float] = defaultdict(float)
    for row in others.values():
        if "section" in row:
            totals[row["material"], row["section"]] += row["length_mm"] * row["count"]
    for row in others.values():
        if "section" in row:
            row["total_mm"] = round(totals[row["material"], row["section"]], 1)
    _name_files(sheets)
    order = {"sheet": 0, "tube": 1, "bar": 2, "bought": 3, "left": 4}
    return sorted([*sheets, *others.values()], key=lambda row: (order[row["kind"]], row["material"].casefold(), row.get("thickness_mm", 0), row.get("section", ""), -row.get("length_mm", 0), row["name"].casefold()))


def _with_group(row: dict[str, Any], group: str) -> None:
    if group and group not in row["_groups"]:
        row["_groups"].append(group)
        row["group"] = ", ".join(row["_groups"])


def _to_sheets(sheets: list[dict[str, Any]], piece: Piece, material: str, plate: Plate, note: str) -> None:
    """Parts with the same drawing become one row, also when one of them is the mirror image of the other."""

    row, over = None, False
    for one in sheets:
        if one["material"] == material and (found := _same_cut(one["_plate"], plate)):
            row, over = one, found == "over"
            break
    if row is None:
        row = {
            "kind": "sheet", "name": piece.name, "group": piece.group, "material": material, "count": 0, "thickness_mm": round(plate.thick + 1e-6, 3), "inch": _inch(plate.thick),
            "size_mm": [round(one, 2) for one in plate.size], "file": "", "pieces": [], "work": _plate_words(plate), "note": note, "_plate": plate, "_groups": [],
        }  # fmt: skip
        sheets.append(row)
    row["count"] += piece.copies
    _with_group(row, piece.group)
    its = next((one for one in row["pieces"] if (one["name"], one["group"], one["turned_over"] > 0) == (piece.name, piece.group, over)), None)
    if its is None:
        row["pieces"].append(its := {"name": piece.name, "group": piece.group, "count": 0, "turned_over": 0})
    its["count"] += piece.copies
    its["turned_over"] += piece.copies * over
    names, turned = list(dict.fromkeys(one["name"] for one in row["pieces"])), sum(one["turned_over"] for one in row["pieces"])
    notes = [note] if note else []
    if len(names) > 1:
        notes.append(f"Also {', '.join(names[1:])}.")
    if turned:
        mirrored = ", ".join(dict.fromkeys(one["name"] for one in row["pieces"] if one["turned_over"]))
        notes.append(f"{turned} of these {'is' if turned == 1 else 'are'} the mirror image ({mirrored}): cut the same file and turn it over{'. What is left to do is then on the other side of the cut piece' if row['work'] else ''}.")
    row["note"] = " ".join(notes)


# Whether two plates are the same


def _same_cut(one: Plate, other: Plate) -> str:
    """``as it is`` or ``over`` when the drawing of one serves for the other, and what is left to do as well. Else nothing."""

    if one is other:
        return "as it is"
    if abs(one.thick - other.thick) > SAME or len(one.cut) != len(other.cut) or len(one.other) != len(other.other) or len(one.work) != len(other.work):
        return ""
    if abs(one.area - other.area) > SAME * sum(map(drawing.length_of, one.cut)) or abs(one.gone - other.gone) > 1e-3 * one.area * one.thick:
        return ""
    if any(abs(a - b) > SAME * 10 for a, b in zip(sorted(map(drawing.length_of, one.cut)), sorted(map(drawing.length_of, other.cut)), strict=True)):
        return ""
    for word, flip in (("as it is", False), ("over", True)):
        for lay in _ways_onto(one, other, flip):
            if _lies_on(one, other, lay):
                return word
    return ""


def _marks(loops: Sequence[list[list]]) -> np.ndarray:
    """Points that are the same however a drawing was put together: corners, and the middles of circles and arcs."""

    some = [np.array([drawing.ends_of(piece)[0] if piece[0] != "c" else piece[1:3] for loop in loops for piece in loop])]
    some.append(np.array([piece[1:3] for loop in loops for piece in loop if piece[0] == "a"]).reshape(-1, 2))
    return np.concatenate(some)


def _middle(plate: Plate) -> np.ndarray:
    """The middle of its outline, by its length: there it doesn't matter where the corners are."""

    points = drawing.Region(plate.cut[:1]).drawn[0]
    after = np.roll(points, -1, axis=0)
    long = np.linalg.norm(after - points, axis=1)
    return ((points + after) / 2 * long[:, None]).sum(axis=0) / long.sum()


def _ways_onto(one: Plate, other: Plate, flip: bool) -> list[drawing.Lay]:
    here, there = _marks(one.cut), _marks(other.cut)
    a, b = _middle(one), _middle(other)
    mirror = np.diag([1.0, -1.0 if flip else 1.0])
    away, far = np.linalg.norm(here - a, axis=1), np.linalg.norm(there - b, axis=1)
    first = int(np.argmax(away))
    if away[first] < 0.1:  # nothing but circles in each other
        return [(mirror, b - mirror @ a)]
    start = mirror @ (here[first] - a)
    ways = []
    for at in np.flatnonzero(np.abs(far - away[first]) < 5 * SAME):
        turn = drawing.rotation(math.atan2(*(there[at] - b)[::-1]) - math.atan2(start[1], start[0])) @ mirror
        ways.append((turn, there[at] - turn @ here[first]))
    return ways[:200]


def _lies_on(one: Plate, other: Plate, lay: drawing.Lay) -> bool:
    turn, by = lay
    back = (turn.T, -turn.T @ by)
    for some, its in ((one.cut, other.cut), ([one.other], [other.other])):
        if not some[0] and not its[0]:
            continue
        here, there = drawing.Region(list(some)), drawing.Region(list(its))
        for a, b, (way, more) in ((here, there, lay), (there, here, back)):
            points = np.concatenate([np.array([drawing.ends_of(piece)[0] for loop in a.loops for piece in loop]), *(points[:: max(1, len(points) // 60)] for points in a.drawn if len(points))])
            if (b.off(points @ way.T + more) > SAME).any():
                return False
    where = [(one_work, np.array(one_work.at) @ turn.T + by) for one_work in one.work]
    left = list(other.work)
    for its, at in where:
        same = next((to for to in left if (its.what, its.side) == (to.what, to.side) and np.abs(np.array([its.deep, its.d, its.to]) - (to.deep, to.d, to.to)).max() < 2 * SAME and np.abs(at - to.at).max() < max(1.0, 0.1 * max(its.size))), None)
        if same is None:
            return False
        left.remove(same)
    return True


# In words


def _mm(value: float) -> str:
    return f"{round(value + math.copysign(1e-6, value), 2) + 0.0:g}" if abs(value) < 1e5 else f"{value:.0f}"


def _inch(mm: float) -> str:
    """The usual size in inches that this is, when it isn't a round number of millimetres."""

    size = min(FRACTIONS, key=lambda one: abs(one * INCH - mm))
    off = abs(size * INCH - mm)
    if off > AS_INCH + 1e-9 or off > abs(mm * 2 - round(mm * 2)) / 2:
        return ""
    return f"{_fraction(size)} in"


def _fraction(size: float) -> str:
    whole, rest = divmod(round(size * 32), 32)
    if not rest:
        return str(whole)
    by = math.gcd(rest, 32)
    return f"{f'{whole} ' if whole else ''}{rest // by}/{32 // by}"


def _section(stock: Stock) -> str:
    across = " × ".join(_mm(one) for one in stock.across)
    wall = f" with a wall of {_mm(stock.wall)}" if stock.wall else ""
    form = {"round": f"round, ⌀{across}", "rectangular": across, "hex": f"hex, {across} across the flats", "angle": f"angle, {across}", "profile": f"profile, {across}"}[stock.form]
    if stock.form == "round" and stock.wall:
        inner = f", ⌀{_mm(stock.across[0] - 2 * stock.wall)} inside"
    elif stock.wall:
        inner = f", {' × '.join(_mm(one - 2 * stock.wall) for one in stock.across)} inside"
    else:
        inner = ""
    corner = f", corners R{_mm(stock.corner)}" if stock.form == "rectangular" and stock.corner > 0.01 else ""
    return f"{form}{wall}{inner}{corner} mm"


def _section_inch(stock: Stock) -> str:
    sizes = [_inch(one) for one in (*stock.across, *([stock.wall] if stock.wall else []))]
    if stock.form == "profile" or not all(sizes):
        return ""
    *across, last = (one.removesuffix(" in") for one in sizes)
    return " × ".join([*across, f"{last} wall" if stock.wall else last]) + " in"


def _many(count: int, one: str, more: str = "") -> str:
    return f"{count} {one if count == 1 else more or one + 's'}"


def _plate_words(plate: Plate) -> list[str]:
    said: Counter[tuple[str, str, str]] = Counter()
    for one in plate.work:
        side = {"A": ", from the A side", "B": ", from the B side", "AB": ", on both sides", "": ""}[one.side]
        said[(*_plate_word(one), side)] += 1
    words = [f"{_many(count, *what.split('|'))}, {rest}{side}" for (what, rest, side), count in said.items()]
    return [*words, *_unsaid(plate.gone, plate.area * plate.thick, bool(plate.work))]


def _plate_word(one: Work) -> tuple[str, str]:
    size, deep = f"{_mm(max(one.size))} × {_mm(min(one.size))} mm", f"{_mm(one.deep)} mm deep"
    match one.what:
        case "countersink":
            return "countersink", f"{_mm(one.d)} to {_mm(one.to)} mm, {deep}" + (f", {_mm(round(one.angle, 1))}°" if one.angle else "")
        case "counterbore":
            return "counterbore", f"{_mm(one.d)} mm, {deep}, around a hole of {_mm(one.to)} mm"
        case "blind":
            return "blind hole", f"{_mm(one.d)} mm, {deep}, not cut through" + (f", {_mm(one.to)} mm at its mouth" if one.to else "")
        case "dimple":
            return "dimple", f"{_mm(one.d)} mm, {deep}, not cut through"
        case "groove":
            return "groove", f"{_mm(one.d)} mm, inside of a hole"
        case "across" if one.slant < 1:
            return "hole", f"{_mm(one.d)} mm, {_mm(one.long)} mm long, into the edge" + ("" if one.through else ", shut at one end") + (f", {_mm(one.to)} mm at its mouth" if one.to else "")
        case "across":
            return "slanted hole", f"{_mm(one.d)} mm, {one.slant:.0f}° to the sheet: only what is open straight through is cut" + (f". {_mm(one.to)} mm at its mouth" if one.to else "")
        case "chamfer":
            return "chamfer", f"{_mm(one.to)} × {_mm(one.deep)} mm, about {one.long:.0f} mm long"
        case "rounded":
            return "rounded edge", f"R{_mm(one.d / 2)}, within {size}"
        case "slope":
            return "sloped side", f"{size}, {deep}"
        case "pocket":
            return "pocket", f"{size}, {deep}"
        case "step":
            return "step", f"at the edge, {size}, {deep}"
    return "other shape", f"{size}, {deep}, see the 3D model"


def _unsaid(gone: float, whole: float, some: bool) -> list[str]:
    """What still has to come off in all. When it is something, and nothing was found, that is said too."""

    if gone < 1e-3 * whole:
        return []
    much = f"{f'{gone / 1000:.1f} cm³' if gone >= 1000 else f'{gone:.0f} mm³'} ({100 * gone / whole:.1f} %)"
    return [f"In all {much} come off after cutting" if some else f"{much} more have to come off, and it isn't known where: see the 3D model"]


def _bar_words(stock: Stock) -> list[str]:
    said: dict[tuple[str, str], list[Work]] = defaultdict(list)
    for one in stock.work:
        said[_bar_word(one, stock)].append(one)
    words = [f"{_many(len(ones), *what.split('|'))}, {rest}{_places(ones)}" for (what, rest), ones in said.items()]
    if stock.bores:
        words = [f"{_many(count, 'hole')}, ⌀{_mm(d)} mm, all the way along" for d, count in Counter(round(one, 2) for one in stock.bores).items()] + words
    if stock.hollows:
        words.append(f"{_many(stock.hollows, 'hollow')} of another shape all the way along")
    return [*words, *_unsaid(stock.gone, stock.area * stock.long, bool(stock.work))]


def _places(ones: list[Work]) -> str:
    """How far from the end where it begins. Not for what is at an end."""

    if any(one.side for one in ones):
        ends = "".join(sorted({side for one in ones for side in one.side}))
        return ", at both ends" if ends == "AB" else ", at one end"
    at = sorted(round((one.low + one.high) / 2, 1) for one in ones)
    more = f" and {len(at) - SHOWN_PLACES} more" if len(at) > SHOWN_PLACES else ""
    return f", {' / '.join(_mm(one) for one in at[:SHOWN_PLACES])}{more} mm from one end"


def _bar_word(one: Work, stock: Stock) -> tuple[str, str]:
    size, deep = f"{_mm(one.high - one.low)} mm along it and {_mm(max(one.size))} mm across", f"{_mm(one.high - one.low)} mm deep"
    match one.what:
        case "across":
            hollow = stock.wall or stock.form == "angle"
            where = ("through both walls" if one.walls > 1 else "through one wall") if hollow else "right through" if one.through else f"{_mm(one.long)} mm deep"
            slant = f", slanted by {one.slant:.0f}°" if one.slant >= 1 else ""
            return "hole", f"⌀{_mm(one.d)} mm {where}{slant}" + (f", {_mm(one.to)} mm at its mouth" if one.to else "")
        case "blind":
            return "hole", f"⌀{_mm(one.d)} mm, {deep}, into the end"
        case "countersink" | "counterbore":
            return f"{one.what}", f"{_mm(one.d)} to {_mm(one.to)} mm, {deep}, in the end"
        case "turned":
            return "place", f"turned down to ⌀{_mm(one.d)} mm for {_mm(one.long)} mm"
        case "mitre":
            return "end", f"cut at {one.angle:.1f}° instead of square"
        case "chamfer":
            return "chamfer", f"{_mm(one.deep)} mm along it and {_mm(one.to)} mm across"
        case "groove":
            return "groove", f"⌀{_mm(one.d)} mm inside, {size}"
    return "opening or cut|openings or cuts", size


# The drawing


def dxf(plate: Plate) -> bytes:
    """Real lines, arcs and circles in millimetres. Other curves are fine polylines. What isn't cut through lies on a layer of its own."""

    import ezdxf
    from ezdxf import units

    doc = ezdxf.new("R2000", units=units.MM)
    doc.header["$MEASUREMENT"] = 1
    doc.layers.add(CUT, color=7)
    doc.layers.add(OTHER, color=1)
    space = doc.modelspace()
    space.reset_extents((0, 0, 0), (*plate.size, 0))
    doc.header["$EXTMIN"], doc.header["$EXTMAX"] = (0, 0, 0), (*plate.size, 0)  # ezdxf takes a corner at 0,0 for none, and leaves these alone
    for layer, pieces in ((CUT, list(itertools.chain(*plate.cut))), (OTHER, plate.other)):
        how = {"layer": layer}
        for kind, *numbers in pieces:
            if kind == "l":
                space.add_line(numbers[:2], numbers[2:], dxfattribs=how)
            elif kind == "c":
                space.add_circle(numbers[:2], numbers[2], dxfattribs=how)
            elif kind == "a":
                x, y, r, begin, sweep = numbers
                a, b = math.degrees(begin), math.degrees(begin + sweep)
                space.add_arc((x, y), r, *((a, b) if sweep > 0 else (b, a)), dxfattribs=how)
            else:
                points = list(itertools.batched(numbers, 2))
                shut = math.dist(points[0], points[-1]) < 1e-6
                space.add_lwpolyline(points[:-1] if shut else points, close=shut, dxfattribs=how)
    out = io.StringIO()
    doc.write(out)
    return out.getvalue().encode("utf-8")


def _name_files(rows: list[dict[str, Any]]) -> None:
    used: set[str] = set()
    for row in rows:
        material = re.search(r"\b\d{4}\b", row["material"])
        short = _plain(material[0] if material else " ".join(row["material"].split()[:2]), 24)
        name = _plain(re.sub(r"\s+0\d$", "", re.sub(r"\s+-\s+", " ", " ".join(row["name"].split()))), LONGEST_NAME) or "part"
        begin, end, more = f"{_mm(row['thickness_mm'])}mm{f' {short}' if short else ''} - {name}", f" - x{row['count']}.dxf", 1
        while (file := f"{begin}{f' ({more})' if more > 1 else ''}{end}").casefold() in used:
            more += 1
        used.add(file.casefold())
        row["file"] = file


def _plain(text: str, longest: int) -> str:
    """Letters, digits and a few signs that every system takes in the name of a file."""

    return " ".join("".join(one if one.isalnum() or one in " -_.,+()" else " " for one in unicodedata.normalize("NFC", text)).split())[:longest].strip(" .-")


# The list


def _cell(value: Any) -> Any:
    """Excel runs what begins with one of these signs. And where it splits at a semicolon, a new cell must not begin inside of a name either."""

    if isinstance(value, (int, float)):
        return value
    text = " ".join("".join(one if one.isprintable() else " " for one in str(value)).replace(";", ",").split())
    return f"'{text}" if unicodedata.normalize("NFKC", text)[:1] in ("=", "+", "-", "@", "|", "%") else text


def _csv(rows: Sequence[dict[str, Any]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(HEAD)
    words = {"sheet": "Sheet", "tube": "Tube", "bar": "Bar", "bought": "Bought", "left": "Not cut"}
    for row in rows:
        size = " × ".join(_mm(one) for one in row["size_mm"]) if "size_mm" in row else row.get("section", "").removesuffix(" mm")
        writer.writerow([_cell(one) for one in (words[row["kind"]], row["name"], row["group"], row["material"], row.get("thickness_mm", ""), row.get("inch", ""), size, row.get("length_mm", ""), row["count"], row.get("total_mm", ""), row.get("file", ""), "  ".join(f"{one}." for one in row["work"]), row["note"])])
    return out.getvalue().encode("utf-8-sig")  # by its first bytes Excel knows how the letters are written


def _read_me(rows: Sequence[dict[str, Any]], title: str) -> bytes:
    def those(kind: str) -> list[dict[str, Any]]:
        return [row for row in rows if row["kind"] == kind]

    sheets, bars, left = those("sheet"), [*those("tube"), *those("bar")], those("left")
    said = [
        f"Files for cutting: {_cell(title).removeprefix(chr(39)) or 'a design'}",
        "",
        f"{_many(len(sheets), 'drawing')} for {_many(sum(row['count'] for row in sheets), 'flat part')}, and a list of all that has to be cut or bought: cut list.csv.",
        "",
        "UNITS. All numbers are millimetres. The drawings are 1:1. If a program asks for the unit of a DXF file, say millimetres.",
        "SIZES. All sizes are the drawn ones. Nothing was added for the width of the cut (kerf): the program of the machine does that. Holes that will be tapped or reamed are drawn as they are in the model.",
        f"LAYERS. {CUT} is what goes right through: the outline and the holes, each at its narrowest place. {OTHER} shows the edges of what is left to do after cutting, such as countersinks and pockets. Don't cut {OTHER}.",
        "SIDES. A drawing shows the part from its A side. The B side lies below.",
        "CURVES. Lines, arcs and circles are real ones. Any other curve is made of short straight steps, within 0.01 mm.",
        "Compare one part with the model before you cut all of them.",
    ]
    if any(one["turned_over"] for row in sheets for one in row["pieces"]):
        said.append("MIRROR IMAGES. Some parts are mirror images of each other. They are in one file. The list says how many of them to turn over.")
    if work := [row for row in sheets if row["work"]]:
        said += ["", "LEFT TO DO AFTER CUTTING", *(f"- {row['file']}: {'; '.join(row['work'])}." for row in work)]
    if bars:
        said += ["", "TUBES AND BARS have no drawing. Their lengths and holes are in the list. Where a hole is, is counted from one end. On which side it is, the 3D model shows."]
    if left:
        said += ["", "NOT IN THESE FILES", *(f"- {row['name']}{f' (x{row["count"]})' if row['count'] > 1 else ''}: {row['note']}" for row in left)]
    if any(not row["material"] for row in [*sheets, *bars]):
        said += ["", "For some parts nobody said a material. It is empty in the list."]
    return "\r\n".join(" ".join("".join(one if one.isprintable() else " " for one in line).split(" ")) for line in said).encode("utf-8") + b"\r\n"
