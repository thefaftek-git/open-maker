"""What a message to the AI, and the page, need of a design whether it is in one part or in several. So nobody else has to ask which."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from .. import checks, files
from ..brought import files_of
from ..designs import Design, Designs, Version
from ..engine import picture
from ..engine.geometry import binary_stl
from ..engine.stl import Corners, Triangle
from ..made import look as weight
from ..made.weigh import weighed
from ..spot import Spot
from . import apart, clash, look, rays, save
from .measure import measured
from .named import Part, of

ONE_SAYS = "Top left: from the front and right. Top right: the front. Bottom left: the right side. Bottom right: from the back."
ORTHO_SAYS = "Top left: the front straight on. Top right: from straight above. Bottom left: the right side straight on. Bottom right: from straight below."


def _parts(designs: Designs, design: Design, version: Version) -> tuple[Part, ...]:
    return of(version.posed, designs.triangles(design, version)) if version.parts else ()


def told(version: Version) -> dict[str, Any]:
    """What the AI hears of the parts after a drawing."""

    return {"parts": [{"name": part["name"], "size_mm": part["size_mm"], **_told_of(part)} for part in version.parts]} if version.parts else {}


def _told_of(part: dict[str, Any]) -> dict[str, Any]:
    if not part.get("colours"):
        return {"lies_on": part["lies_on"]}
    return {**({"on": part["on"]} if part["on"] else {}), **({"joint": {key: part["bends"][key] for key in ("label", "from", "to", "at", "with", "times") if key in part["bends"]}} if part["bends"] else {})}


def rows(designs: Designs, design: Design, version: Version) -> list[dict[str, str]]:
    """Will it print?"""

    parts = _parts(designs, design, version)
    if any(part.is_real for part in parts):
        found = clash.rows(version, designs.triangles(design, version), files_of(design), lambda name, content: designs.keep_with(design, version.number, name, content))
        return [*weight.rows(weighed(design, version, designs.triangles(design, version))), *found]
    return look.rows(parts, measured(design.id, version.number, parts)) if parts else checks.look(designs.triangles(design, version))


def sheet(designs: Designs, design: Design, version: Version, *, orthographic: bool = False) -> tuple[bytes, str]:
    """A picture of the design from several sides, and what is where in it."""

    parts = _parts(designs, design, version)
    if orthographic:
        if parts:
            measured_parts = measured(design.id, version.number, parts)
            whole: list[Triangle] = [((a[0], a[1], a[2]), (b[0], b[1], b[2]), (c[0], c[1], c[2])) for one in apart.posed(parts, measured_parts.corners, apart.at_first(parts)) for a, b, c in one.tolist()]
            return picture.sheet_png(whole, tile=420, views=picture.ORTHO), ORTHO_SAYS
        return picture.sheet_png(designs.triangles(design, version), tile=420, views=picture.ORTHO), ORTHO_SAYS
    if parts:
        return look.sheet_png(parts, measured(design.id, version.number, parts), tile=420), look.SHEET_SAYS
    return picture.sheet_png(designs.triangles(design, version), tile=420), ONE_SAYS


def at_the_spot(designs: Designs, design: Design, version: Version, spot: Spot) -> tuple[str, Sequence[Triangle]]:
    """On which part the spot is, in words, and that part alone: with the others around it one might not see the spot."""

    parts = _parts(designs, design, version)
    if not parts:
        return "", designs.triangles(design, version)
    low, high = np.array(spot.low) - 0.05, np.array(spot.high) + 0.05

    def there(part: Part) -> int:
        """How many lines through the box around the spot meet the surface of this part inside it."""

        met, corners = 0, np.asarray(part.triangles, dtype=np.float64)
        for axis in range(3):
            lines = rays.grid(axis, low, high, 24)
            for ends in (inside := rays.through(corners, lines)).begin, inside.end:
                met += int(np.count_nonzero((ends >= low[axis]) & (ends <= high[axis])))
        return met

    part = max(parts, key=there)
    return f" It is on the part “{part.name}”.", part.triangles


def stands(designs: Designs, design: Design, version: Version) -> bytes:
    """The design as one sees it when it is opened, each joint as it stands at first: for the small pictures of the page."""

    parts = _parts(designs, design, version)
    if not any(part.bends for part in parts) or sum(len(part.triangles) for part in parts) > 1_500_000:
        return version.stl
    there = apart.posed(parts, [np.asarray(part.triangles, dtype=np.float64) for part in parts], apart.at_first(parts))
    return binary_stl(Corners.joined(there))


SMALL_PICTURE = 120_000  # triangles. It is as large as a thumb


def in_small(designs: Designs, design: Design, version: Version) -> tuple[bytes, list[list[Any]]]:
    """The same for a picture as large as a thumb: also which triangles have which colour. Of a machine only its large parts, by colour."""

    parts = _parts(designs, design, version)
    if not any(part.is_real for part in parts):
        return stands(designs, design, version), [[part["name"], part["triangles"]] for part in version.parts]
    there = apart.posed(parts, [np.asarray(part.triangles, dtype=np.float64) for part in parts], apart.at_first(parts))
    runs: list[tuple[float, str, np.ndarray]] = []
    for part, its, corners in zip(parts, version.with_real, there, strict=True):
        start = 0
        for one in its.get("real") or ({"triangles": len(corners)},):
            mine, start = corners[start : start + one["triangles"]], start + one["triangles"]
            if len(mine):
                runs.append((float(np.linalg.norm(np.ptp(mine.reshape(-1, 3), axis=0))), part.name if part.name in design.dressed else str(one.get("colour") or ""), mine))
    runs.sort(key=lambda run: -run[0])
    kept, many = [], 0
    for run in runs:
        if many + len(run[2]) <= SMALL_PICTURE or not kept:
            kept.append(run)
            many += len(run[2])
    kept.sort(key=lambda run: run[1])
    groups: list[list[Any]] = []
    for _, whose, mine in kept:
        if groups and groups[-1][0] == whose:
            groups[-1][1] += len(mine)
        else:
            groups.append([whose, len(mine)])
    return binary_stl(Corners.joined(mine for *_, mine in kept)), groups


def three_mf(designs: Designs, design: Design, version: Version) -> bytes:
    parts = _parts(designs, design, version)
    return save.three_mf(parts, design.title, filament=design.filament, dressed=design.dressed) if parts else files.three_mf(designs.triangles(design, version), design.title, design.filament)
