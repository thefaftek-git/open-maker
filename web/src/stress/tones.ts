import type { Test } from "./said";

/**
 * The colours from no stress to the most, by day and by night. From one to the next each is darker, or at night lighter, so that also those who can't tell
 * red from green see which is more, and the most always stands out from the ground. Neighbours stay apart for them, too.
 */
export const TONES = {
  light: ["#b2c4de", "#df953c", "#c04519", "#6f0b20"],
  dark: ["#4a66a0", "#cf6138", "#f0a24a", "#ffeba6"],
} as const;

/** Where the scale ends: at what is allowed, or at the largest stress when that is more. */
export const topOf = ({ allowed_mpa, largest_mpa }: Pick<Test, "allowed_mpa" | "largest_mpa">) => Math.max(allowed_mpa, largest_mpa) || 1;
