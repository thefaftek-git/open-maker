import { useEffect, useState } from "react";
import type { BuiltRevision } from "../api/types";
import { said as inWords } from "../state";
import type { Values } from "./reckon";
import { sumsOf, type Sum, type SumsSaid } from "./said";
import { startOf } from "./words";

export interface Sums {
  open: boolean;
  show: (open: boolean) => void;
  /** `null` until they are here. */
  said: SumsSaid | null;
  trouble: string;
  /** There is at least one. */
  any: boolean;
  /** The one that is open in the card. */
  sum: Sum | null;
  choose: (id: number | null) => void;
  /** Where the sliders of one of them stand. */
  values: (sum: Sum) => Values;
  move: (sum: Sum, name: string, value: number) => void;
  /** All of its sliders back to where they began. */
  reset: (sum: Sum) => void;
}

const same = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other);

/** The calculators of a design, or `null` while there is no design. `rests`: an AI is at work, and may be making new ones. They are asked for at once, so that the bar knows whether there are any. */
export function useSums(built: BuiltRevision | null, rests: boolean): Sums | null {
  const [openIn, setOpenIn] = useState<string | null>(null); // the design, so that another one doesn't begin with it
  const [found, setFound] = useState<{ revision: string; said: SumsSaid | null; trouble: string } | null>(null);
  const [chosen, setChosen] = useState<{ kind: string; id: number | null } | null>(null);
  const [moved, setMoved] = useState<{ of: Sum; values: Values }[]>([]);
  const revision = built?.revision ?? null;
  useEffect(() => {
    if (!revision) return;
    let here = true;
    // One that is the same as before stays that very one, and its sliders stay where somebody left them.
    const put = (said: SumsSaid | null, trouble = "") => here && setFound((before) => {
      const known = before?.said?.sums ?? [];
      return { revision, trouble, said: said && { ...said, sums: said.sums.map((one) => known.find((other) => same(one, other)) ?? one) } };
    });
    void sumsOf(revision).then((said) => put(said), (error: unknown) => put(null, inWords(error)));
    return () => void (here = false);
  }, [revision, rests]);

  if (!built) return null;
  const said = found?.revision === revision ? found.said : null;
  const mine = chosen?.kind === built.kind ? chosen : null;
  const stands = (all: typeof moved, sum: Sum) => all.find(({ of }) => of === sum)?.values ?? startOf(sum);
  /** Those of a calculator that isn't there any more are forgotten along the way. */
  const set = (sum: Sum, next: (now: Values) => Values | null) => setMoved((before) => {
    const values = next(stands(before, sum));
    return [...before.filter(({ of }) => of !== sum && said?.sums.includes(of)), ...(values ? [{ of: sum, values }] : [])];
  });
  return {
    said,
    values: (sum) => stands(moved, sum),
    open: openIn === built.kind,
    show: (yes) => setOpenIn(yes ? built.kind : null),
    trouble: found?.revision === revision ? found.trouble : "",
    any: (said?.sums.length ?? 0) > 0,
    sum: !said || said.version === null || mine?.id === null ? null : (said.sums.find(({ id }) => id === mine?.id) ?? said.sums[0] ?? null),
    choose: (id) => setChosen({ kind: built.kind, id }),
    move: (sum, name, value) => set(sum, (now) => ({ ...now, [name]: value })),
    reset: (sum) => set(sum, () => null),
  };
}
