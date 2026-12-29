/** A formula as the server has read it (`open_maker/sums/formula.py`): a number, a name, or what is done and then each thing it is done to, such as `["/", ["*", "load", 9.81], "ratio"]`. The page reckons these trees, and never a text. */
export type Tree = number | string | readonly [string, ...Tree[]];

/** Why a tree gives no number: it divides by nothing, it is outside of what a root or a logarithm takes, it is more than a number holds, or it needs a result that gave none. */
export type Why = "divided" | "outside" | "endless" | "needs";

export type Values = Readonly<Record<string, number>>;

class Cannot extends Error {
  constructor(readonly why: Why) {
    super(why);
  }
}

const unless = (wrong: boolean, why: Why = "outside") => {
  if (wrong) throw new Cannot(why);
};

/** A half goes away from nought, as at school. `digits`: so many behind the point. */
function round(a: number, digits = 0): number {
  unless(digits !== Math.floor(digits) || Math.abs(digits) > 9);
  let tens = 1;
  for (let at = 0; at < Math.abs(digits); at++) tens *= 10;
  const scaled = digits < 0 ? a / tens : a * tens;
  if (!Number.isFinite(scaled)) return Infinity;
  const whole = Math.sign(scaled) * Math.floor(Math.abs(scaled) + 0.5);
  return digits < 0 ? whole * tens : whole / tens;
}

const one = (does: (a: number) => number): [number, number, (...of: number[]) => number] => [1, 1, (a) => does(a)];
const two = (does: (a: number, b: number) => number): [number, number, (...of: number[]) => number] => [2, 2, (a, b) => does(a, b)];

/** Everything that a tree may do: how many numbers it takes at least and at most, and what comes of them. Step for step as the server does it, so that both come to the same number, or to the same reason for none. */
const DOES = new Map<string, [fewest: number, most: number, does: (...of: number[]) => number]>([
  ["+", two((a, b) => a + b)],
  ["-", two((a, b) => a - b)],
  ["*", two((a, b) => a * b)],
  ["/", two((a, b) => (unless(b === 0, "divided"), a / b))],
  ["**", two((a, b) => (unless(a === 0 && b < 0, "divided"), unless(a < 0 && b !== Math.floor(b)), Math.pow(a, b)))],
  ["neg", one((a) => -a)],
  ["<", two((a, b) => Number(a < b))],
  ["<=", two((a, b) => Number(a <= b))],
  [">", two((a, b) => Number(a > b))],
  [">=", two((a, b) => Number(a >= b))],
  ["==", two((a, b) => Number(a === b))],
  ["!=", two((a, b) => Number(a !== b))],
  ["sqrt", one((a) => (unless(a < 0), Math.sqrt(a)))],
  ["sin", one(Math.sin)],
  ["cos", one(Math.cos)],
  ["tan", one(Math.tan)],
  ["asin", one((a) => (unless(Math.abs(a) > 1), Math.asin(a)))],
  ["acos", one((a) => (unless(Math.abs(a) > 1), Math.acos(a)))],
  ["atan", one(Math.atan)],
  ["atan2", two(Math.atan2)],
  ["exp", one(Math.exp)],
  ["log", one((a) => (unless(a <= 0), Math.log(a)))],
  ["log10", one((a) => (unless(a <= 0), Math.log10(a)))],
  ["abs", one(Math.abs)],
  ["min", [2, 8, Math.min]],
  ["max", [2, 8, Math.max]],
  ["floor", one(Math.floor)],
  ["ceil", one(Math.ceil)],
  ["round", [1, 2, (a, digits) => round(a, digits)]],
  ["radians", one((a) => (a * Math.PI) / 180)],
  ["degrees", one((a) => (a * 180) / Math.PI)],
  ["if", [3, 3, () => NaN]], // only the side that counts is reckoned: see `at`
]);

const DEEPEST = 40;
const MOST_KNOTS = 200;
const LARGEST = 1e300;

/** Whether this is a tree that can be reckoned, with nothing in it but what is known here. `names`: the inputs, and the results before it. */
export function isTree(tree: unknown, names: ReadonlySet<string>): tree is Tree {
  let knots = 0;
  const good = (one: unknown, deep: number): boolean => {
    if (++knots > MOST_KNOTS || deep > DEEPEST) return false;
    if (typeof one === "number") return Math.abs(one) < LARGEST;
    if (typeof one === "string") return one === "pi" || names.has(one);
    if (!Array.isArray(one) || typeof one[0] !== "string") return false;
    const takes = DOES.get(one[0]);
    return takes !== undefined && one.length - 1 >= takes[0] && one.length - 1 <= takes[1] && one.slice(1).every((each) => good(each, deep + 1));
  };
  return good(tree, 1);
}

function at(tree: Tree, values: Values): number {
  if (typeof tree === "string") {
    if (tree === "pi") return Math.PI;
    if (!Object.hasOwn(values, tree)) throw new Cannot("needs");
    return values[tree]! + 0;
  }
  if (typeof tree === "number") return tree + 0;
  const [what, ...of] = tree;
  if (what === "if") return at(at(of[0]!, values) !== 0 ? of[1]! : of[2]!, values);
  const found = DOES.get(what)![2](...of.map((each) => at(each, values)));
  if (!Number.isFinite(found)) throw new Cannot("endless");
  return found + 0; // a nought has no sign: -0 and 0 point atan2 in opposite ways
}

/** What the tree comes to with these numbers, or why it comes to none. The tree has been through `isTree`. */
export function reckon(tree: Tree, values: Values): number | Why {
  try {
    return at(tree, values);
  } catch (error) {
    if (error instanceof Cannot) return error.why;
    throw error;
  }
}

/** Each result with these inputs, one after the other: its number, or why there is none. One without a number takes along those that use it. */
export function reckonAll(results: readonly { name: string; tree: Tree }[], values: Values): (number | Why)[] {
  const known: Record<string, number> = { ...values };
  return results.map(({ name, tree }) => {
    const found = reckon(tree, known);
    if (typeof found === "number") known[name] = found;
    else delete known[name];
    return found;
  });
}
