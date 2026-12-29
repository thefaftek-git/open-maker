"""What the page asks for: ``/api/designs/<design>/<number>/weight``."""

from __future__ import annotations

import json
import re
from collections import defaultdict

from ..designs import Designs
from ..engine.errors import MakerError, envelope
from .weigh import of_each, open_ones, weighed

ASKED = re.compile(r"/api/designs/([a-z0-9-]+)/(\d+)/weight\Z")
MOST_NAMES = 40


def answer(designs: Designs, path: str) -> tuple[str, bytes, dict[str, str]] | None:
    asked = ASKED.match(path)
    if not asked:
        return None
    design = designs.open(asked[1])
    version = designs.version(design, int(asked[2]))
    found = weighed(design, version, designs.triangles(design, version))
    if not found.parts:
        raise MakerError(404, "no_parts", "This design is in one part.")
    by_material: defaultdict[str, float] = defaultdict(float)
    for one in found.pieces:
        if one.grams and one.row:
            by_material[one.row["material"] or ("Bought parts" if one.row["how"] == "bought" else "Said in grams")] += one.grams
    missing = open_ones(found.pieces)
    data = {
        "version": found.version,
        # Each as it is drawn, so that the page can move it with its joints.
        "parts": [{"grams": round(one.grams, 3), "centre": None if one.centre is None else [round(side, 4) for side in one.centre]} for one in of_each(found.parts, found.pieces)],
        "materials": [{"material": name, "grams": round(grams, 1)} for name, grams in sorted(by_material.items(), key=lambda one: -one[1])],
        "assumed": round(sum(one.grams or 0.0 for one in found.pieces if one.row and not one.row["sure"]), 1),
        "missing": [{"name": name, "count": count} for name, count, _ in missing[:MOST_NAMES]],
        "missing_names": len(missing),
    }  # fmt: skip
    return "application/json; charset=utf-8", json.dumps(envelope(data=data), ensure_ascii=False).encode("utf-8"), {}
