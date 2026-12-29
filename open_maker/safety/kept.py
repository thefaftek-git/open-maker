"""``safety.json`` beside a version. A later version shows the last one before it, and says for which version it was made."""

from __future__ import annotations

from typing import Any

from ..designs import FORMAT, Design, Designs, as_json, inside, now
from ..words import understood

FILE = "safety.json"


def written(design: Design, number: int) -> tuple[int, dict[str, Any]] | None:
    for one in sorted((version["number"] for version in design.versions if version["number"] <= number), reverse=True):
        try:
            said = understood(inside(design.folder, str(one), FILE).read_text(encoding="utf-8"))
            if isinstance(said.get("hazards"), list) and isinstance(said.get("for"), list) and all(isinstance(hazard, dict) for hazard in said["hazards"]):
                return one, {"for": said["for"], "hazards": said["hazards"], "tested": said.get("tested") if isinstance(said.get("tested"), list) else [], "at": str(said.get("at", ""))}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


def keep(designs: Designs, design: Design, number: int, found: dict[str, Any]) -> None:
    designs.keep_with(design, number, FILE, as_json({"format": FORMAT, **found, "at": now()}))
