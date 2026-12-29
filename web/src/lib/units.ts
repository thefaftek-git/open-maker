import { useSyncExternalStore } from "react";

/**
 * In which measure the page says lengths and weights. A design is always drawn in millimetres, and so are its files and what an AI
 * reads: this only changes what stands on the page. It is kept in this browser.
 */
export type Units = "mm" | "in";

const KEPT = "open-maker.units";
const MM_IN_AN_INCH = 25.4;
const GRAMS_IN_A_POUND = 453.59237;

const read = (): Units => {
  try {
    return window.localStorage.getItem(KEPT) === "in" ? "in" : "mm";
  } catch {
    return "mm"; // a browser that keeps nothing
  }
};

let now: Units = read();
const listening = new Set<() => void>();

export const units = (): Units => now;

export function setUnits(next: Units) {
  if (next === now) return;
  now = next;
  try {
    window.localStorage.setItem(KEPT, next);
  } catch {
    // then only until the page is closed
  }
  listening.forEach((hear) => hear());
}

/** Whoever shows a length or a weight calls this, so that it is said anew when somebody changes the measure. */
export function useUnits(): Units {
  return useSyncExternalStore((hear) => (listening.add(hear), () => void listening.delete(hear)), units, () => "mm");
}

const tidy = (value: number, digits: number) => String(Number(value.toFixed(digits)));

/** A length without its unit: "60" or "2.362". Inches get two digits more, since one of them is 25 times as long. */
export const inUnits = (mm: number, digits = 1) => (now === "in" ? tidy(mm / MM_IN_AN_INCH, digits + 2) : tidy(mm, digits));

/** "mm" or "in" */
export const unit = () => now;

/** "60 mm", "2.362 in" */
export const long = (mm: number, digits = 1) => `${inUnits(mm, digits)} ${now}`;

/** "60 × 40 × 2.4 mm", "2.36 × 1.57 × 0.09 in" */
export const longs = (sides: readonly number[]) => `${sides.map((side) => (now === "in" ? tidy(side / MM_IN_AN_INCH, 2) : tidy(side, 1))).join(" × ")} ${now}`;

/** "840 g", "41.3 kg", or "1.85 lb", "91.1 lb" */
export function heavy(grams: number): string {
  if (now === "mm") return grams < 1000 ? `${Math.round(grams)} g` : `${(grams / 1000).toFixed(grams < 10_000 ? 2 : 1)} kg`;
  const pounds = grams / GRAMS_IN_A_POUND;
  return pounds < 1 ? `${tidy(pounds * 16, 1)} oz` : `${pounds.toFixed(pounds < 10 ? 2 : 1)} lb`;
}
