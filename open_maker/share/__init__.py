"""A design as one page that somebody can send: it opens in any browser, without Open Maker and without the internet.

In it are the name, the parts with their colours and joints, and the triangles of one version, and a small script that shows them
(``web/src/share``, built into ``viewer.js`` beside this file). The program of the design is not in it, nor anything about the person,
and the page asks nobody for anything.
"""

from __future__ import annotations

import base64
import gzip
import html
import json
import re
import struct
from pathlib import Path
from typing import Any

import numpy as np

from ..designs import Design, Designs, Version
from ..engine.errors import MakerError
from ..parts import named

VIEWER = Path(__file__).with_name("viewer.js")
KEPT = ("name", "triangles", "size_mm", "on", "bends", "colours")  # of each part: what the page needs to show and to move it
_ENDS = re.compile(r"</(script)", re.IGNORECASE)

STYLE = """
:root { color-scheme: light dark; --ground: #f4f3ef; --card: #fffffff0; --ink: #1d1f23; --soft: #5c6068; --line: #d9d7d0; --lit: #2a5f8f; }
@media (prefers-color-scheme: dark) { :root { --ground: #17191d; --card: #22252bf0; --ink: #eceae4; --soft: #a2a6ae; --line: #3a3e46; --lit: #8fc1ec; } }
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body { background: var(--ground); color: var(--ink); font: 15px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; display: flex; }
#view { flex: 1; min-width: 0; position: relative; display: grid; place-items: center; color: var(--soft); }
#view canvas { position: absolute; inset: 0; touch-action: none; }
#side { width: 300px; max-width: 45vw; overflow: auto; padding: 18px; background: var(--card); border-left: 1px solid var(--line); }
h1 { font-size: 19px; margin: 0 0 2px; overflow-wrap: anywhere; }
h2 { font-size: 13px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--soft); margin: 22px 0 8px; }
.small { color: var(--soft); font-size: 13px; margin: 0 0 12px; }
.foot { margin-top: 26px; }
button { font: inherit; color: inherit; background: none; border: 1px solid var(--line); border-radius: 8px; padding: 6px 12px; cursor: pointer; }
button:hover, button:focus-visible { border-color: var(--lit); }
ul { list-style: none; margin: 0; padding: 0; }
li label { display: flex; gap: 8px; align-items: baseline; padding: 3px 0; overflow-wrap: anywhere; }
.joint { display: grid; grid-template-columns: 1fr auto; gap: 2px 8px; margin: 0 0 12px; }
.joint input { grid-column: 1 / -1; width: 100%; accent-color: var(--lit); }
output { color: var(--soft); font-variant-numeric: tabular-nums; }
:focus-visible { outline: 2px solid var(--lit); outline-offset: 2px; }
@media (max-width: 700px) { body { flex-direction: column; } #side { width: auto; max-width: none; max-height: 45vh; border-left: 0; border-top: 1px solid var(--line); } }
"""


def page(designs: Designs, design: Design, version: Version) -> bytes:
    """One version as a page of its own."""

    try:
        script = VIEWER.read_text(encoding="utf-8")
    except OSError:
        raise MakerError(501, "no_page_to_send", "This Open Maker came without the script for a page to send. It is made when the page is built.") from None
    shape = named.mesh(designs.triangles(design, version), version.posed)
    about = {
        "title": design.title,
        "number": version.number,
        "size_mm": [float(side) for side in version.size_mm],
        "colour": _colour(design.filament),
        "colours": {name: colour for name, filament in design.dressed.items() if (colour := _colour(filament))},
        "parts": [{key: part[key] for key in KEPT if part.get(key) is not None} for part in shape.get("parts") or []],
    }
    title = html.escape(design.title)
    return "".join(
        (
            "<!doctype html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n",
            f"<title>{title}</title>\n<meta name=\"generator\" content=\"Open Maker\">\n",
            "<!-- Made with Open Maker, https://github.com/afterlight-engineering/open-maker. The shape is shown with three.js, copyright 2010-2026 three.js authors, MIT License: https://github.com/mrdoob/three.js/blob/dev/LICENSE -->\n",
            f"<style>{STYLE}</style>\n</head>\n<body>\n<main id=\"view\">Drawing…</main>\n<aside id=\"side\"></aside>\n",
            f"<script type=\"application/json\" id=\"about\">{_plain(json.dumps(about, ensure_ascii=False))}</script>\n",
            f"<script type=\"application/octet-stream\" id=\"mesh\">{packed(shape['vertices'], shape['indices'])}</script>\n",
            f"<script>{_ENDS.sub(lambda found: '<\\/' + found[1], script)}</script>\n</body>\n</html>\n",
        )
    ).encode("utf-8")


def packed(vertices: Any, indices: Any) -> str:
    """The triangles for the page: how many corners and how many numbers of them, the corners, and for each triangle its three. Gzip, in base64."""

    points, corners = np.asarray(vertices, dtype="<f4").reshape(-1), np.asarray(indices, dtype="<u4").reshape(-1)
    plain = struct.pack("<II", len(points) // 3, len(corners)) + points.tobytes() + corners.tobytes()
    return base64.b64encode(gzip.compress(plain, compresslevel=6, mtime=0)).decode("ascii")


def _colour(filament: Any) -> str | None:
    hexes = filament.get("hexes") if isinstance(filament, dict) else None
    return hexes[0] if isinstance(hexes, list) and hexes and isinstance(hexes[0], str) and re.fullmatch(r"#[0-9a-fA-F]{6}", hexes[0]) else None


def _plain(text: str) -> str:
    """So that nothing in a name can end the place where it stands in the page."""

    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
