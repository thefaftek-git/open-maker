"""A formula as a small tree, and what comes out of it.

The text is read by Python's own parser and never run. Only what is named here gets into the tree, and only the tree is reckoned:
a number, a name, or a list of what is done and what it is done to, such as ``["/", ["*", "load", 9.81], "ratio"]``.
``web/src/sums/reckon.ts`` reckons the same trees in the same way, and ``web/src/sums/cases.json`` holds both of them to it.
"""

from __future__ import annotations

import ast
import itertools
import math
import re
import warnings
from collections.abc import Callable, Collection, Mapping
from typing import Any

Tree = Any  # a number, a name, or [what is done, then each thing it is done to]

LONGEST, MOST_KNOTS, DEEPEST, MOST_COMPARED = 300, 200, 40, 4
_SIGNS: dict[type, str] = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "**"}
_COMPARES: dict[type, str] = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}
# How many numbers each one takes: the fewest and the most.
TAKES = {
    "sqrt": (1, 1), "sin": (1, 1), "cos": (1, 1), "tan": (1, 1), "asin": (1, 1), "acos": (1, 1), "atan": (1, 1), "atan2": (2, 2), "exp": (1, 1), "log": (1, 1), "log10": (1, 1),
    "abs": (1, 1), "min": (2, 8), "max": (2, 8), "floor": (1, 1), "ceil": (1, 1), "round": (1, 2), "radians": (1, 1), "degrees": (1, 1), "if": (3, 3),
}  # fmt: skip
ALLOWED = (
    "A formula may have numbers, the names of inputs and of results before it, pi, + - * / **, brackets, comparisons such as a < b, which are 1 or 0, "
    f"and {', '.join(name for name in TAKES if name != 'if')} and if(condition, then, otherwise). Angles are in radians."
)
_IF = re.compile(r"\bif\s*\(")
_STANDS_FOR_IF = "__if__"  # Python keeps the word for itself, so another one stands in while it reads


class Odd(ValueError):
    """What is wrong with a formula, as the rest of a sentence that begins with its name."""


class Cannot(ArithmeticError):
    """Why a tree gives no number: ``divided`` by nothing, ``outside`` of what a root or a logarithm takes, ``endless`` for more than a number holds, ``needs`` a result that gave none."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


def tree_of(text: Any, known: Collection[str], later: Collection[str] = ()) -> Tree:
    """``known``: the names that it may use. ``later``: those of results that come after it, to say so."""

    if not isinstance(text, str) or not text.strip() or len(text) > LONGEST:
        raise Odd(f"needs a formula of up to {LONGEST} letters.")
    tree = _tree(_parsed(text.strip()).body, known, later, 0)
    if _deep(tree) > DEEPEST or _knots(tree) > MOST_KNOTS:
        raise Odd("is too long, or has too many brackets inside each other. Split it into two results.")
    return tree


def _parsed(text: str) -> ast.Expression:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for attempt in (text, _IF.sub(f"{_STANDS_FOR_IF}(", text)):
            try:
                return ast.parse(attempt, mode="eval")
            except (SyntaxError, ValueError, RecursionError, MemoryError):
                continue
    raise Odd(f"can't be read. Write it as on a pocket calculator, such as load * 9.81 * arm / 1000. {ALLOWED}")


def _tree(node: ast.AST, known: Collection[str], later: Collection[str], deep: int) -> Tree:
    if deep > 2 * DEEPEST:
        raise Odd("has too many brackets inside each other. Split it into two results.")

    def of(one: ast.AST) -> Tree:
        return _tree(one, known, later, deep + 1)

    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not -1e300 < value < 1e300:
            raise Odd("has something that is no number. For yes and no write 1 and 0." if isinstance(value, bool) else f"has something that is no number to reckon with. {ALLOWED}")
        return float(value) + 0.0
    if isinstance(node, ast.Name):
        return _name(node.id, known, later)
    if isinstance(node, ast.Attribute) and _of_math(node) == "pi":
        return "pi"
    if isinstance(node, ast.BinOp):
        if type(node.op) not in _SIGNS:
            raise Odd("has ^, which is no power here. Write ** for it." if isinstance(node.op, ast.BitXor) else f"has a sign that isn't there. For the whole part of a division write floor(a / b). {ALLOWED}")
        return [_SIGNS[type(node.op)], of(node.left), of(node.right)]
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.Not):
            raise Odd("has “not”, which isn't there. Turn the comparison round, or write 1 - (a < b).")
        if not isinstance(node.op, (ast.USub, ast.UAdd)):
            raise Odd(f"has a sign that isn't there. {ALLOWED}")
        inner = of(node.operand)
        return inner if isinstance(node.op, ast.UAdd) else -inner + 0.0 if isinstance(inner, float) else ["neg", inner]
    if isinstance(node, ast.Compare):
        if not all(type(op) in _COMPARES for op in node.ops):
            raise Odd(f"compares in a way that isn't there. There are < <= > >= == and !=. {ALLOWED}")
        sides = [of(one) for one in (node.left, *node.comparators)]
        if len(sides) > MOST_COMPARED or any(isinstance(side, list) for side in sides[1:-1]):
            raise Odd("compares too much at once. Compare two things at a time: min(a < b, b < c) is 1 when both are true.")
        pairs = [[_COMPARES[type(op)], a, b] for op, (a, b) in zip(node.ops, itertools.pairwise(sides), strict=True)]
        found = pairs.pop()
        while pairs:  # a < b < c: both have to be true
            found = ["if", pairs.pop(), found, 0.0]
        return found
    if isinstance(node, ast.BoolOp):
        raise Odd("has “and” or “or”, which aren't there. min(a < b, c < d) is 1 when both are true, and max(a < b, c < d) when one of them is.")
    if isinstance(node, ast.IfExp):
        return ["if", of(node.test), of(node.body), of(node.orelse)]
    if isinstance(node, ast.Call):
        name = node.func.id if isinstance(node.func, ast.Name) else _of_math(node.func)
        name = "if" if name == _STANDS_FOR_IF else name
        if name not in TAKES or node.keywords or any(isinstance(one, ast.Starred) for one in node.args):
            raise Odd(f"calls “{name}”, which isn't there. {ALLOWED}" if name else f"calls something that isn't there. {ALLOWED}")
        fewest, most = TAKES[name]
        if not fewest <= len(node.args) <= most:
            raise Odd(f"gives {name} {len(node.args)} numbers, and it takes {fewest if fewest == most else f'{fewest} to {most}'}.")
        return [name, *(of(one) for one in node.args)]
    raise Odd(f"has something that isn't allowed in a formula. {ALLOWED}")


def _of_math(node: ast.AST) -> str:
    """``math.sqrt`` is ``sqrt``: whoever writes Python writes it that way."""

    return node.attr if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "math" else ""


def _name(name: str, known: Collection[str], later: Collection[str]) -> str:
    if name == "pi" or name in known:
        return name
    if name in later:
        raise Odd(f"uses “{name}”, a result that comes after it. Put that one first.")
    if name in TAKES:
        raise Odd(f"has “{name}” without what it is taken of. Write {name}(...).")
    raise Odd(f"uses “{name[:40]}”, which is no input and no result before it. It may use {', '.join(known)} and pi.")


def _deep(tree: Tree) -> int:
    return 1 + max(map(_deep, tree[1:]), default=0) if isinstance(tree, list) else 1


def _knots(tree: Tree) -> int:
    return 1 + sum(map(_knots, tree[1:])) if isinstance(tree, list) else 1


# Reckoning. Every step is told apart here and not left to the language, so that the page comes to the very same number, or to the very same reason for none.


def reckon(tree: Tree, values: Mapping[str, float]) -> float:
    """What the tree comes to with these numbers. Of ``if`` only the side that counts is reckoned, so it may keep away from a division by nothing."""

    if isinstance(tree, str):
        if tree == "pi":
            return math.pi
        if tree not in values:
            raise Cannot("needs")
        return values[tree] + 0.0
    if not isinstance(tree, list):
        return float(tree) + 0.0
    what, *of = tree
    if what == "if":
        return reckon(of[1] if reckon(of[0], values) != 0 else of[2], values)
    found = _DOES[what](*(reckon(one, values) for one in of))
    if not math.isfinite(found):
        raise Cannot("endless")
    return found + 0.0  # a nought has no sign: -0 and 0 point atan2 in opposite ways


def _unless(wrong: bool, why: str = "outside") -> None:
    if wrong:
        raise Cannot(why)


def _divide(a: float, b: float) -> float:
    _unless(b == 0, "divided")
    return a / b


def _power(a: float, b: float) -> float:
    _unless(a == 0 and b < 0, "divided")
    _unless(a < 0 and b != math.floor(b))
    try:
        return math.pow(a, b)
    except OverflowError:
        return math.inf


def _exp(a: float) -> float:
    try:
        return math.exp(a)
    except OverflowError:
        return math.inf


def _root(a: float) -> float:
    _unless(a < 0)
    return math.sqrt(a)


def _log(a: float, of: Callable[[float], float]) -> float:
    _unless(a <= 0)
    return of(a)


def _arc(a: float, of: Callable[[float], float]) -> float:
    _unless(abs(a) > 1)
    return of(a)


def _round(a: float, digits: float = 0.0) -> float:
    """A half goes away from nought, as at school, and not to the even neighbour as Python's own does. ``digits``: so many behind the point."""

    _unless(digits != math.floor(digits) or abs(digits) > 9)
    tens = 1.0
    for _ in range(int(abs(digits))):
        tens *= 10.0
    scaled = a / tens if digits < 0 else a * tens
    if not math.isfinite(scaled):
        return math.inf
    whole = math.copysign(float(math.floor(abs(scaled) + 0.5)), scaled)
    return whole * tens if digits < 0 else whole / tens


_DOES: dict[str, Callable[..., Any]] = {
    "+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b, "/": _divide, "**": _power, "neg": lambda a: -a,
    "<": lambda a, b: float(a < b), "<=": lambda a, b: float(a <= b), ">": lambda a, b: float(a > b), ">=": lambda a, b: float(a >= b), "==": lambda a, b: float(a == b), "!=": lambda a, b: float(a != b),
    "sqrt": _root, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": lambda a: _arc(a, math.asin), "acos": lambda a: _arc(a, math.acos), "atan": math.atan, "atan2": math.atan2,
    "exp": _exp, "log": lambda a: _log(a, math.log), "log10": lambda a: _log(a, math.log10), "abs": abs, "min": min, "max": max,
    "floor": lambda a: float(math.floor(a)), "ceil": lambda a: float(math.ceil(a)), "round": _round, "radians": lambda a: a * math.pi / 180.0, "degrees": lambda a: a * 180.0 / math.pi,
}  # fmt: skip
