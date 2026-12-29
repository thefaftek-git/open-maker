import { reckonAll, type Values } from "./reckon";
import type { Input, Result, Sum } from "./said";

/** How wide and high the picture is drawn, in its own units. The page stretches it to the card. */
export const [WIDE, HIGH] = [280, 120];
/** So many pieces has each line. */
const PIECES = 56;
const EDGE = 6;

export interface Line {
  result: Result;
  /** The line as an SVG path. Where there is no number, it has a gap. */
  d: string;
  /** Where the slider stands on it. `null`: no number there. */
  here: [x: number, y: number] | null;
}

export interface Plotted {
  x: Input;
  lines: Line[];
  /** What the bottom and the top of the picture stand for. */
  low: number;
  high: number;
  /** Where the slider stands, from left to right. */
  mark: number;
  /** What is good ends here: each a height in the picture, and the number. */
  limits: { y: number; value: number }[];
}

/** The results of the plot over the whole way of its input, with every other slider where it stands. `null`: this calculator has no plot, or no number anywhere on it. */
export function plotOf(sum: Sum, values: Values): Plotted | null {
  const x = sum.inputs.find(({ name }) => name === sum.plot?.x);
  const which = (sum.plot?.y ?? []).map((name) => sum.results.findIndex((result) => result.name === name)).filter((at) => at >= 0);
  if (!x || !which.length) return null;
  const along = (at: number) => reckonAll(sum.results, { ...values, [x.name]: at });
  const walked = Array.from({ length: PIECES + 1 }, (_, piece) => along(x.min + ((x.max - x.min) * piece) / PIECES));
  const now = Math.min(x.max, Math.max(x.min, values[x.name] ?? x.value));
  const here = along(now);
  const numbers = [...walked, here].flatMap((found) => which.map((at) => found[at]!)).filter((found): found is number => typeof found === "number");
  if (!numbers.length) return null;
  let [low, high] = [Math.min(...numbers), Math.max(...numbers)];
  // What is good is drawn in when it lies near the lines. Far away it would press them flat.
  const reach = high - low || Math.abs(high) || 1;
  const ends = [...new Set(which.flatMap((at) => [sum.results[at]!.good?.min, sum.results[at]!.good?.max]).filter((end): end is number => typeof end === "number"))].filter((end) => end >= low - reach && end <= high + reach);
  [low, high] = [Math.min(low, ...ends), Math.max(high, ...ends)];
  if (high === low) [low, high] = [low - (Math.abs(low) || 1) / 2, high + (Math.abs(high) || 1) / 2];
  const across = (at: number) => EDGE + ((WIDE - 2 * EDGE) * (at - x.min)) / (x.max - x.min);
  const up = (value: number) => HIGH - EDGE - ((HIGH - 2 * EDGE) * (value - low)) / (high - low);
  const place = (at: number, value: number) => `${Number(across(at).toFixed(1))} ${Number(up(value).toFixed(1))}`;
  const lines = which.map((at): Line => {
    let pen = false; // down on the paper
    const d = walked.map((found, piece) => {
      const value = found[at]!;
      const step = typeof value === "number" ? `${pen ? "L" : "M"}${place(x.min + ((x.max - x.min) * piece) / PIECES, value)}` : "";
      pen = step !== "";
      return step;
    }).join("");
    const value = here[at]!;
    return { result: sum.results[at]!, d, here: typeof value === "number" ? [across(now), up(value)] : null };
  });
  return { x, lines, low, high, mark: across(now), limits: ends.map((value) => ({ y: up(value), value })) };
}
