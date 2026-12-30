import { long, units } from "../lib/units";
import type { IconName } from "../components/Icon";
import { twoDigits } from "./bend";
import type { Test } from "./said";

export const VERDICTS: Record<Test["verdict"], [says: string, sign: IconName]> = {
  holds: ["Holds", "good"],
  close: ["Close to its limit", "look"],
  fails: ["Gives way", "close"],
  unknown: ["Can’t be said", "unsure"],
};

/** Never more than it is: 0.99 times the load isn't once. */
function atMost(times: number): string {
  if (times >= 1000) return "more than 1000";
  const parts = times >= 10 ? 1 : times >= 1 ? 10 : 100;
  return String(Math.floor(times * parts + 1e-6) / parts);
}

/** How many times the load it takes, and what gives way then. The smaller number decides. */
export function takes({ times, bows_times }: Pick<Test, "times" | "bows_times">): { load: string; decides: string } | null {
  const least = Math.min(times ?? Infinity, bows_times ?? Infinity);
  if (least === Infinity) return null;
  const bows = bows_times === least && times !== least;
  const other = bows ? times : bows_times;
  return {
    load: least < 1 ? `Only ${atMost(least)} times this load` : `${atMost(least)} times this load`,
    decides: bows
      ? `It bows out sideways${other === null ? "" : `. The material would yield at ${atMost(other)} times`}`
      : `The material yields${other === null ? "" : `. It would bow out sideways at ${atMost(other)} times`}`,
  };
}

const three = (value: number) => (value >= 1000 ? Math.round(value) : Number(value.toPrecision(3)));
const PSI_IN_A_MPA = 145.0377;
const NEWTONS_IN_A_POUND = 4.448222;

/** "48.2 MPa", or with inches "6.99 ksi": below a thousand pounds on the square inch, "870 psi". */
export function saysMpa(mpa: number): string {
  if (units() !== "in") return `${three(mpa)} MPa`;
  const psi = mpa * PSI_IN_A_MPA;
  return psi < 1000 ? `${three(psi)} psi` : `${three(psi / 1000)} ksi`;
}

export const saysMoves = (mm: number) => (mm === 0 ? "Not at all" : mm < 0.001 ? `Less than ${long(0.001, 3)}` : units() === "in" ? long(mm, 2) : `${mm >= 10 ? Math.round(mm) : twoDigits(mm)} mm`);

/** A force as the page says it: in newtons, or with inches in pounds. */
export const pushes = (newtons: number) => (units() === "in" ? newtons / NEWTONS_IN_A_POUND : newtons);

/** "50 N", or with inches "11.2 lbf" */
export const saysNewtons = (newtons: number) => (units() === "in" ? `${three(newtons / NEWTONS_IN_A_POUND)} lbf` : `${newtons >= 100 ? Math.round(newtons) : Number(newtons.toPrecision(3))} N`);
