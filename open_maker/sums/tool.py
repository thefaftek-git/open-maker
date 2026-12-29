"""The one tool that an AI has for setting up a calculator."""

from __future__ import annotations

from typing import Any

from ..designs import Design, Designs, Version
from .formula import ALLOWED
from .said import FINEST, MOST_INPUTS, MOST_LINES, MOST_NOTES, MOST_RESULTS, read
from .work import set_up

_NAME = {"type": "string", "description": "What the formulas call it, such as arm_mm: letters, digits and _, a letter first."}

TOOL: dict[str, Any] = {
    "name": "work_out",
    "description": "Set up a small calculator for the person: a slider for each number that an answer depends on, and results that change as they move one. They find it under Find out, Work it out. Use it when they ask how much, how fast or how strong something has to be, and may want to try other numbers. You give the inputs and the formulas as plain data, and nothing of it is run as a program. The answer says what each result comes to at the start values, and where between the ends of the sliders one gives no number: look whether that is what you expect. One with the same title takes the place of the one before.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "says", "inputs", "results"],
        "properties": {
            "title": {"type": "string", "description": "What is worked out, in a few words: “Motor for the arm”."},
            "says": {"type": "string", "description": "One sentence for the person: the question that it answers."},
            "inputs": {
                "type": "array", "minItems": 1, "maxItems": MOST_INPUTS, "description": "The numbers that the person may move.",
                "items": {
                    "type": "object", "additionalProperties": False, "required": ["name", "label", "value", "min", "max"],
                    "properties": {
                        "name": _NAME, "label": {"type": "string", "description": "As the person reads it: “Length of the arm”."},
                        "value": {"type": "number", "description": "Where the slider stands at first. Say in notes where it comes from."}, "min": {"type": "number"}, "max": {"type": "number"},
                        "step": {"type": "number", "description": "How far one stop of the slider goes. Without it, about a hundredth of the way."}, "unit": {"type": "string", "description": "mm, kg, N·m, rpm. Leave it out for a ratio or a count."},
                    },
                },
            },
            "results": {
                "type": "array", "minItems": 1, "maxItems": MOST_RESULTS, "description": "What comes out, the most important first. Each may use the inputs and the results before it.",
                "items": {
                    "type": "object", "additionalProperties": False, "required": ["name", "label", "formula"],
                    "properties": {
                        "name": _NAME, "label": {"type": "string", "description": "As the person reads it: “Torque at the joint”."},
                        "formula": {"type": "string", "description": f"Such as load * 9.81 * arm_mm / 1000 / ratio. {ALLOWED} Mind the units: the formula has to turn mm into m itself."},
                        "unit": {"type": "string"}, "digits": {"type": "integer", "description": f"How many stand behind the point, 0 to {FINEST}. Without it, three telling digits."},
                        "good": {"type": "object", "additionalProperties": False, "properties": {"min": {"type": "number"}, "max": {"type": "number"}}, "description": "Where the number is fine: at least min, at most max, or both. Outside of it the page shows a warning. Leave it out where nothing is right or wrong."},
                    },
                },
            },
            "plot": {
                "type": "object", "additionalProperties": False, "required": ["x", "y"],
                "properties": {"x": {"type": "string", "description": "The name of one input."}, "y": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MOST_LINES, "description": "Names of results with the same unit."}},
                "description": "A small picture of these results over the whole way of one slider, with a mark where it stands.",
            },
            "notes": {"type": "array", "items": {"type": "string"}, "maxItems": MOST_NOTES, "description": "Short sentences for the small print: where each start value comes from, which ones are guesses, and what the formulas leave out."},
        },
    },
}  # fmt: skip


def use(designs: Designs, design: Design, version: Version, given: dict[str, Any]) -> tuple[str, str]:
    """What the AI is told, and the line that the person sees."""

    found = set_up(designs, design, version, read(given))
    lines = [f"“{found['title']}” is kept for version {found['version']}. The person finds it under Find out, Work it out.", "At the start values: " + "; ".join(map(_figure, found["figures"])) + "."]
    if found["weak"]:
        lines += [*found["weak"], "The page shows no number there. Narrow the slider or change the formula, unless that is as it should be."]
    lines.append("Look whether these numbers are what you expect before you tell them. A calculator is only as good as its formulas: nobody has measured anything.")
    return "\n".join(lines), f"Set up the calculator “{found['title']}”"


def _figure(one: dict[str, Any]) -> str:
    good = one["good"] or {}
    least, most = (None if side is None else f"{side:g}" for side in (good.get("min"), good.get("max")))
    wanted = f"from {least} to {most}" if least and most else f"at least {least}" if least else f"at most {most}"
    judged = "" if one["fine"] is None else " (fine)" if one["fine"] else f" (NOT fine: good is {wanted})"
    return f"{one['label']} = {one['value']:.6g}{' ' + one['unit'] if one['unit'] else ''}{judged}"
