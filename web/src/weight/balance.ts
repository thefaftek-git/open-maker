import { Vector3 } from "three";
import { posesOf, type PartOfDesign } from "../parts/pose";
import type { Weights } from "./said";

export const gramsOf = (weights: Weights): number => weights.parts.reduce((sum, { grams }) => sum + grams, 0);

/** Where each part has its middle while the joints stand like this, in the program's own millimetres. A cord goes with what holds its beginning. The server does the same (`open_maker/made/weigh.py`). */
export function middlesOf(parts: PartOfDesign[], weights: Weights, bent: readonly number[]): (Vector3 | null)[] {
  const poses = posesOf(parts, undefined, 0, [], [...bent]);
  const at = new Map(parts.map((part, one) => [part.name, one]));
  return weights.parts.map(({ grams, centre }, one) => {
    const pose = poses[at.get(parts[one]?.cord?.through[0]?.[0] ?? "") ?? one];
    return centre && pose && grams > 0 ? new Vector3().fromArray(centre).applyMatrix4(pose) : null;
  });
}

/** And where all of it together balances. */
export function balanceOf(parts: PartOfDesign[], weights: Weights, bent: readonly number[]): Vector3 | null {
  const sum = new Vector3();
  let total = 0;
  middlesOf(parts, weights, bent).forEach((middle, one) => {
    if (!middle) return;
    sum.addScaledVector(middle, weights.parts[one]!.grams);
    total += weights.parts[one]!.grams;
  });
  return total > 0 ? sum.divideScalar(total) : null;
}

/** "840 g", "41.3 kg" */
export const saysGrams = (grams: number): string => (grams < 1000 ? `${Math.round(grams)} g` : `${(grams / 1000).toFixed(grams < 10_000 ? 2 : 1)} kg`);
