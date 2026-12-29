"""What the page asks for: ``/api/designs/<design>/<number>/trials``, and ``.../trials/<trial>.bin`` for where everything was at each moment."""

from __future__ import annotations

import json
import re

from ..designs import Designs, inside
from ..engine.errors import MakerError, envelope
from .kept import frames, written

ASKED = re.compile(r"/api/designs/([a-z0-9-]+)/(\d+)/trials(?:/(\d{1,3})\.bin)?\Z")


def answer(designs: Designs, path: str) -> tuple[str, bytes, dict[str, str]] | None:
    asked = ASKED.match(path)
    if not asked:
        return None
    design = designs.open(asked[1])
    version = designs.version(design, int(asked[2]))
    found = written(design, version.number)
    if asked[3] is None:
        data = {"version": found[0] if found else None, "trials": [{key: value for key, value in trial.items() if key != "asked"} for trial in found[1]] if found else []}
        return "application/json; charset=utf-8", json.dumps(envelope(data=data), ensure_ascii=False).encode("utf-8"), {}
    try:
        if found is None or not any(trial["id"] == int(asked[3]) for trial in found[1]):
            raise OSError
        return "application/octet-stream", inside(design.folder, str(found[0]), frames(int(asked[3]))).read_bytes(), {}
    except OSError:
        raise MakerError(404, "no_trial", "There is no such trial.") from None
