"""What the page asks for: ``/api/designs/<design>/<number>/sums``. It gets the trees of the formulas, and reckons those: no text."""

from __future__ import annotations

import json
import re

from ..designs import Designs
from ..engine.errors import envelope
from .kept import MOST, written

ASKED = re.compile(r"/api/designs/([a-z0-9-]+)/(\d+)/sums\Z")


def answer(designs: Designs, path: str) -> tuple[str, bytes, dict[str, str]] | None:
    asked = ASKED.match(path)
    if not asked:
        return None
    design = designs.open(asked[1])
    version = designs.version(design, int(asked[2]))
    found = written(design, version.number)
    data = {"version": found[0] if found else None, "sums": found[1][-MOST:] if found else []}
    return "application/json; charset=utf-8", json.dumps(envelope(data=data), ensure_ascii=False).encode("utf-8"), {}
