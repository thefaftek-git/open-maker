import { useEffect, useState } from "react";
import type { BuiltRevision } from "../api/types";
import type { Parts } from "../parts";
import { said as inWords } from "../state";
import { Bend } from "./bend";
import { surfaceOf, testsOf, type Test, type Tests } from "./said";
import type { Surface } from "./surface";

/** One test as the 3D view shows it. */
export interface Shown {
  /** Another one is flown to anew. */
  key: string;
  test: Test;
  surface: Surface;
  bend: Bend;
}

export interface Stress {
  open: boolean;
  show: (open: boolean) => void;
  /** `null` until they are here. */
  said: Tests | null;
  trouble: string;
  /** The one that is open in the card. */
  test: Test | null;
  choose: (id: number | null) => void;
  /** In the 3D view. While the next one is on its way, that is still the one before. */
  shown: Shown | null;
  /** Why the open one can't be shown there. */
  unseen: string;
}

/** The stress tests of a design out of a STEP file, or `null` for one that isn't. `rests`: an AI is at work, and may be making new ones. */
export function useStress(built: BuiltRevision | null, parts: Parts | null, rests: boolean): Stress | null {
  const [openIn, setOpenIn] = useState<string | null>(null); // the design, so that another one doesn't begin with it
  const [found, setFound] = useState<{ revision: string; said: Tests | null; trouble: string } | null>(null);
  const [chosen, setChosen] = useState<{ kind: string; id: number | null } | null>(null);
  const [drawn, setDrawn] = useState<{ revision: string; test: Test; shown: Shown | null; trouble: string } | null>(null);
  const many = parts?.list.some((part) => part.colours?.length) ? parts.list.length : 0;
  const revision = many && built ? built.revision : null;
  const open = revision !== null && openIn === built?.kind;
  const asks = open ? revision : null;
  useEffect(() => {
    if (!asks) return;
    let here = true;
    // The same answer again changes nothing, so the piece isn't fetched again either.
    const put = (said: Tests | null, trouble = "") => here && setFound((before) => (before?.revision === asks && before.trouble === trouble && JSON.stringify(before.said) === JSON.stringify(said) ? before : { revision: asks, said, trouble }));
    void testsOf(asks, many).then((said) => put(said), (error: unknown) => put(null, inWords(error)));
    return () => void (here = false);
  }, [asks, many, rests]);

  const said = found?.revision === revision ? found.said : null;
  const mine = chosen?.kind === built?.kind ? chosen : null;
  const test = !said || said.version === null || mine?.id === null ? null : (said.tests.find(({ id }) => id === mine?.id) ?? said.tests[0] ?? null);
  useEffect(() => {
    if (!asks || !test) return;
    const stop = new AbortController();
    const put = (shown: Shown | null, trouble = "") => stop.signal.aborted || setDrawn({ revision: asks, test, shown, trouble });
    void surfaceOf(asks, test.id, stop.signal).then((surface) => put({ key: `${asks} ${test.id}`, test, surface, bend: new Bend(surface) }), (error: unknown) => put(null, inWords(error)));
    return () => stop.abort();
  }, [asks, test]);

  if (!parts || !built || !revision) return null;
  return {
    open, said, test,
    show: (yes) => setOpenIn(yes ? built.kind : null),
    trouble: found?.revision === revision ? found.trouble : "",
    choose: (id) => setChosen({ kind: built.kind, id }),
    shown: open && test && drawn?.revision === revision ? drawn.shown : null,
    unseen: drawn?.test === test ? (drawn?.trouble ?? "") : "",
  };
}
