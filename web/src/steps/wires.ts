import { long, units } from "../lib/units";
import { useMemo } from "react";
import { useDark } from "../start/look";
import { isHex, reach } from "../themes/oklch";
import { onIn, useThemes } from "../themes/on";
import { TONES } from "../trials/words";
import type { Wire } from "./said";

const kindOf = ({ wire }: Wire) => wire.toLowerCase();

/** A line has to be told from what it is drawn on as well as large letters are. */
const SEEN = 3;

/**
 * How each wire is drawn: in its own colour, or else in one of the calm ones for loose things, the same for all of its kind, so that all of
 * "12 AWG red" look alike. A black wire would sink into the `ground` at night, and a white one by day: such a one is drawn lighter or darker, in its own hue.
 */
export function tonesOf(wires: Wire[], ground = "", dark = false): string[] {
  const kinds = [...new Set(wires.filter((wire) => !wire.colour).map(kindOf))];
  const seen = (own: string) => (isHex(own) && isHex(ground) ? reach(own.toLowerCase(), [ground.toLowerCase()], SEEN, dark ? "lighter" : "darker") : own);
  return wires.map((wire) => (wire.colour ? seen(wire.colour) : TONES[kinds.indexOf(kindOf(wire)) % TONES.length]!));
}

/** The same on the ground of this moment: by day or by night, in whatever theme is on. The list and the picture show a wire alike. */
export function useTones(wires: Wire[]): string[] {
  const dark = useDark();
  const look = dark ? "dark" : "light";
  const { ground } = onIn(look, useThemes()).theme[look];
  return useMemo(() => tonesOf(wires, ground, dark), [wires, ground, dark]);
}

type Place = [x: number, y: number, z: number];

/** The way of a wire from end to end, through its places. `null` when an end has no place: then it stands in the list only. */
export const wayOf = ({ from, through, to }: Wire): Place[] | null => (from.at && to.at ? ([from.at, ...through, to.at] as Place[]) : null);

/** The ends that have a place. Each gets a dot. */
export const endsOf = ({ from, to }: Wire): Place[] => [from.at, to.at].filter((at) => at !== null) as Place[];

/** “380 mm”: what to cut, rounded up to a whole centimetre. */
export const saysLong = (mm: number) => long(Math.ceil(Math.round(mm) / 10) * 10, 0);

/** What one buys: rounded up to a tenth of a metre. The server says the same (`open_maker/steps/wires.py`). With inches it is half a foot. */
const metres = (mm: number) => Math.ceil(Math.round(mm) / 100) / 10;
const toBuy = (mm: number) => (units() === "in" ? `${Math.ceil(mm / 152.4 - 1e-6) / 2} ft` : `${metres(mm)} m`);

/** “12 AWG red: 1.4 m”. Wires with the same words are added up, like the things that the steps need. One whose length nobody knows is counted. */
export function wiresToBuy(wires: Wire[]): string[] {
  const all = new Map<string, { name: string; long: number; measured: number; others: number }>();
  for (const wire of wires) {
    const kind = all.get(kindOf(wire)) ?? { name: wire.wire, long: 0, measured: 0, others: 0 };
    all.set(kindOf(wire), wire.length === null ? { ...kind, others: kind.others + 1 } : { ...kind, long: kind.long + wire.length, measured: kind.measured + 1 });
  }
  return [...all.values()].map(({ name, long, measured, others }) => {
    if (!measured) return `${others > 1 ? `${others} × ` : ""}${name}`;
    return `${name}: ${toBuy(long)}${others ? `, and ${others} more without a length` : ""}`;
  });
}
