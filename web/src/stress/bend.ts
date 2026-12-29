import { useSyncExternalStore } from "react";
import type { Surface } from "./surface";

/** At the end of the slider the piece moves by this share of its own length. */
const SEEN = 0.12;

/** How many times larger than it is the movement is drawn. It stands beside React: a hand on the slider changes one number on the graphics card, and nothing else is made anew. */
export class Bend {
  /** From 0, which is its true size, to 1. */
  at = 0;
  /** So many times at the end of the slider. 1: there is nothing to make larger. */
  readonly most: number;
  private readonly hearing = new Set<() => void>();

  constructor({ moves, radius }: Pick<Surface, "moves" | "radius">) {
    this.most = moves > 0 ? Math.max(1, twoDigits((SEEN * 2 * radius) / moves)) : 1;
  }

  get times() {
    return 1 + this.at * (this.most - 1);
  }

  readonly pull = (at: number) => {
    this.at = Math.min(1, Math.max(0, at));
    for (const tell of this.hearing) tell();
  };

  readonly listen = (tell: () => void) => {
    this.hearing.add(tell);
    return () => void this.hearing.delete(tell);
  };
}

export const useBend = (bend: Bend) => useSyncExternalStore(bend.listen, () => bend.at);

export const twoDigits = (one: number) => Number(one.toPrecision(2));
