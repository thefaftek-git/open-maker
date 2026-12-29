import { ask, Trouble } from "../api/client";
import { isTree, type Tree } from "./reckon";

/** A number that one may move. */
export interface Input {
  /** What the formulas call it. */
  name: string;
  label: string;
  /** Where it stands at first. */
  value: number;
  min: number;
  max: number;
  step: number;
  /** May be empty, for a ratio or a count. */
  unit: string;
}

export interface Result {
  name: string;
  label: string;
  /** As the AI wrote it, to read. Never reckoned. */
  formula: string;
  /** The same as the server read it. This is reckoned. */
  tree: Tree;
  unit: string;
  /** So many behind the point. `null`: three telling digits. */
  digits: number | null;
  /** Where the number is fine. `null`: nothing is right or wrong. */
  good: { min: number | null; max: number | null } | null;
}

/** One calculator that an AI has set up, as `open_maker/sums` gives it. */
export interface Sum {
  id: number;
  title: string;
  /** The question that it answers. */
  says: string;
  inputs: Input[];
  /** Each may use the inputs and the results before it. */
  results: Result[];
  /** These results over the whole way of one input. */
  plot: { x: string; y: string[] } | null;
  notes: string[];
}

export interface SumsSaid {
  /** The version that they were made for. `null`: nobody has made one. */
  version: number | null;
  sums: Sum[];
}

const DAMAGED = "These calculators are damaged. Ask your AI to set them up again.";
const MUCH = 1e12;
const NAME = /^[A-Za-z][A-Za-z0-9_]{0,23}$/;
const [MOST, MOST_INPUTS, MOST_RESULTS, MOST_LINES, MOST_NOTES] = [12, 8, 10, 3, 6];

const is = {
  text: (one: unknown) => typeof one === "string" && one.length <= 1000,
  amount: (one: unknown) => typeof one === "number" && Math.abs(one) <= MUCH,
  whole: (one: unknown) => Number.isSafeInteger(one) && (one as number) >= 0,
  end: (one: unknown) => one === null || (typeof one === "number" && Number.isFinite(one)),
};
type Row = Record<string, unknown>;
const rows = (some: unknown, most: number): some is Row[] => Array.isArray(some) && some.length >= 1 && some.length <= most && some.every((one: unknown) => typeof one === "object" && one !== null);

const isInput = ({ name, label, value, min, max, step, unit }: Row) =>
  typeof name === "string" && NAME.test(name) && [label, unit].every(is.text) && [value, min, max, step].every(is.amount)
  && (min as number) < (max as number) && (min as number) <= (value as number) && (value as number) <= (max as number) && (step as number) > 0;

const isGood = (good: unknown) => good === null || (typeof good === "object" && is.end((good as Row).min) && is.end((good as Row).max));

function isSum({ id, title, says, inputs, results, plot, notes }: Row): boolean {
  if (!is.whole(id) || ![title, says].every(is.text) || !rows(inputs, MOST_INPUTS) || !rows(results, MOST_RESULTS) || !inputs.every(isInput)) return false;
  // Each formula may use what stands before it, and nothing else. A name twice would say two things.
  const known = new Set(inputs.map(({ name }) => name as string));
  for (const { name, label, formula, tree, unit, digits, good } of results) {
    if (typeof name !== "string" || !NAME.test(name) || known.has(name) || ![label, formula, unit].every(is.text) || !isTree(tree, known)) return false;
    if (!(digits === null || (is.whole(digits) && (digits as number) <= 6)) || !isGood(good)) return false;
    known.add(name);
  }
  if (known.size < inputs.length + results.length) return false;
  if (plot !== null) {
    const { x, y } = (typeof plot === "object" ? plot : {}) as Row;
    if (!inputs.some(({ name }) => name === x) || !Array.isArray(y) || !y.length || y.length > MOST_LINES || !y.every((line) => results.some(({ name }) => name === line))) return false;
  }
  return Array.isArray(notes) && notes.length <= MOST_NOTES && notes.every(is.text);
}

/** Nothing is shown or reckoned before all of it was looked at. */
export function readSums(answer: unknown): SumsSaid {
  const { version, sums } = (answer ?? {}) as Row;
  const some = Array.isArray(sums) ? (sums as unknown[]) : null;
  if (!(version === null || is.whole(version)) || !some || some.length > MOST || !some.every((one) => typeof one === "object" && one !== null && isSum(one as Row))) throw new Trouble(DAMAGED);
  if (new Set((some as Sum[]).map(({ id }) => id)).size < some.length) throw new Trouble(DAMAGED);
  return { version: version as number | null, sums: some as Sum[] };
}

/** Not remembered: an AI may have made new ones. */
export const sumsOf = async (revision: string) => readSums(await ask<unknown>(`/api/designs/${revision}/sums`));
