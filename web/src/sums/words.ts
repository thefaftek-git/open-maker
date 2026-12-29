import type { IconName } from "../components/Icon";
import { reckonAll, type Values, type Why } from "./reckon";
import type { Input, Result, Sum } from "./said";

/** A slider's number as one reads and types it: without the dust that reckoning leaves behind the sixth digit. */
export const saysValue = (value: number) => String(Number(value.toFixed(6)) + 0);

export const withUnit = (number: string, unit: string) => (unit ? `${number} ${unit}` : number);

/** On the slider's own stops, and inside its ends. */
export function onStop(value: number, { min, max, step }: Pick<Input, "min" | "max" | "step">): number {
  const stopped = min + Math.round((value - min) / step) * step;
  return Number(Math.min(max, Math.max(min, stopped)).toFixed(6)) + 0;
}

/** Where every slider stands at first. */
export const startOf = ({ inputs }: Pick<Sum, "inputs">): Values => Object.fromEntries(inputs.map(({ name, value }) => [name, value]));

/** A result as a figure: with as many digits behind the point as were asked for, or else with three telling ones. */
export function figure(value: number, digits: number | null): string {
  const says = digits !== null ? value.toFixed(digits) : Math.abs(value) >= 1000 ? String(Math.round(value)) : String(Number(value.toPrecision(3)));
  return Number(says) === 0 ? says.replace("-", "") : says; // never "-0.00"
}

/** Why there is no figure, for the person. */
export const NO_NUMBER: Record<Why, string> = {
  divided: "No number here: it would divide by nothing",
  outside: "No number here: there is no such root, logarithm or angle",
  endless: "No number here: it gets too large",
  needs: "No number here: it needs one from above",
};

/** Whether the number is where it is good: `low` and `high` are outside of it. `null`: nobody has said what is good. */
export function judged({ good }: Pick<Result, "good">, value: number): "fine" | "low" | "high" | null {
  if (!good || (good.min === null && good.max === null)) return null;
  return good.min !== null && value < good.min ? "low" : good.max !== null && value > good.max ? "high" : "fine";
}

/** What is wrong with a figure, in words: a colour alone says nothing to many. */
export function warns(result: Result, found: number | Why): string {
  if (typeof found !== "number") return NO_NUMBER[found];
  const verdict = judged(result, found);
  if (verdict === "low") return `Less than ${withUnit(figure(result.good!.min!, result.digits), result.unit)}, the least that is good`;
  return verdict === "high" ? `More than ${withUnit(figure(result.good!.max!, result.digits), result.unit)}, the most that is good` : "";
}

export interface Figured {
  result: Result;
  found: number | Why;
  /** Empty when nothing is wrong with it. */
  warns: string;
}

/** All results with the sliders where they stand. */
export function figuresOf({ results }: Pick<Sum, "results">, values: Values): Figured[] {
  const found = reckonAll(results, values);
  return results.map((result, at) => ({ result, found: found[at]!, warns: warns(result, found[at]!) }));
}

/** What the list says about one calculator, with its sliders where they stand. `null`: nothing in it is right or wrong. */
export function verdictOf(figures: Figured[]): [says: string, sign: IconName, kind: "fine" | "warns"] | null {
  if (figures.some(({ warns }) => warns)) return ["Look at it", "look", "warns"];
  return figures.some(({ result, found }) => typeof found === "number" && judged(result, found) === "fine") ? ["Fine", "good", "fine"] : null;
}
