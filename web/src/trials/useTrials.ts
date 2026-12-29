import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type RefObject } from "react";
import type { BuiltRevision } from "../api/types";
import type { Parts } from "../parts";
import { eachOf } from "../parts/each";
import { said as inWords } from "../state";
import { partGeometry } from "../viewer/geometry";
import { useReducedMotion } from "../viewer/motion";
import { Run } from "./run";
import { motionOf, trialsOf, type Trial, type TrialsSaid } from "./said";

export interface Trials {
  open: boolean;
  show: (open: boolean) => void;
  /** `null` until they are here. */
  said: TrialsSaid | null;
  trouble: string;
  /** The one that is open in the card. */
  trial: Trial | null;
  choose: (id: number | null) => void;
  run: Run;
  /** The open one can be played. */
  ready: boolean;
  /** Why it can't. */
  unseen: string;
  /** The parts as the 3D view shows them meanwhile. The same ones when no trial is there. */
  parts: Parts;
  /** The button that opens it, to go back to. */
  opener: RefObject<HTMLButtonElement | null>;
}

const NONE: ReadonlySet<number> = new Set();
const same = (one: unknown, other: unknown) => JSON.stringify(one) === JSON.stringify(other);
const nobody = () => () => undefined;

/** Something of where one is in a trial. It has to be a number or a yes: only when that changes, it is drawn again. */
export const useRun = <T extends number | boolean>(run: Run | null, what: (run: Run) => T, none: T): T => useSyncExternalStore(run?.listen ?? nobody, () => (run ? what(run) : none));

/** The trials of a design out of a STEP file, or `null` for one that isn't. `rests`: an AI is at work, and may be making new ones. */
export function useTrials(built: BuiltRevision | null, parts: Parts | null, rests: boolean): Trials | null {
  const [openIn, setOpenIn] = useState<string | null>(null); // the design, so that another one doesn't begin with it
  const [found, setFound] = useState<{ revision: string; said: TrialsSaid | null; trouble: string } | null>(null);
  const [chosen, setChosen] = useState<{ kind: string; id: number | null } | null>(null);
  const [came, setCame] = useState<{ run: Run; trial: Trial; trouble: string } | null>(null);
  const still = useReducedMotion();
  const list = parts?.list.some((part) => part.colours?.length) ? parts.list : null;
  const revision = list && built ? built.revision : null;
  const mesh = built?.mesh;
  const open = revision !== null && openIn === built?.kind;
  const asks = open ? revision : null;
  // eslint-disable-next-line react-hooks/exhaustive-deps -- another version has another run
  const run = useMemo(() => (list ? new Run(list, still) : null), [list, still, revision]);
  useEffect(() => () => run?.stop(), [run]);

  useEffect(() => {
    if (!asks) return;
    let here = true;
    // One that is the same as before stays that very one, so its motion isn't fetched again, and it doesn't begin to play.
    const put = (said: TrialsSaid | null, trouble = "") => here && setFound((before) => {
      const known = before?.revision === asks ? (before.said?.trials ?? []) : [];
      return { revision: asks, trouble, said: said && { ...said, trials: said.trials.map((one) => known.find((other) => same(one, other)) ?? one) } };
    });
    void trialsOf(asks).then((said) => put(said), (error: unknown) => put(null, inWords(error)));
    return () => void (here = false);
  }, [asks, rests]);

  const said = found?.revision === revision ? found.said : null;
  const mine = chosen?.kind === built?.kind ? chosen : null;
  const trial = !said || said.version === null || mine?.id === null ? null : (said.trials.find(({ id }) => id === mine?.id) ?? said.trials[0] ?? null);
  useEffect(() => {
    if (!run || !mesh || !list) return;
    if (!asks || !trial) return run.leave();
    const stop = new AbortController();
    if (run.goes) run.pause();
    void motionOf(asks, trial, list.length, stop.signal).then((motion) => {
      if (stop.signal.aborted) return;
      const geometry = partGeometry(mesh);
      run.show(trial, motion, eachOf(geometry).map(({ own }) => own), geometry.box);
      setCame({ run, trial, trouble: "" });
    }).catch((error: unknown) => {
      if (stop.signal.aborted) return;
      run.leave();
      setCame({ run, trial, trouble: inWords(error) });
    });
    return () => stop.abort();
  }, [asks, trial, run, mesh, list]);

  const inside = useRun(run, (one) => one.inside, false);
  // The line of time stood where the button was. Whoever came by the keyboard goes on from there.
  const opener = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (!open && wasOpen.current && document.activeElement === document.body) opener.current?.focus({ preventScroll: true });
    wasOpen.current = open;
  }, [open]);

  if (!parts || !built || !run) return null;
  const here = came?.run === run && came.trial === trial ? came : null;
  return {
    open, said, trial, run, opener,
    show: (yes) => setOpenIn(yes ? built.kind : null),
    trouble: found?.revision === revision ? found.trouble : "",
    choose: (id) => setChosen({ kind: built.kind, id }),
    ready: open && here !== null && !here.trouble,
    unseen: here?.trouble ?? "",
    parts: inside ? { ...parts, walk: run, moved: true, apart: 0, open: NONE } : parts,
  };
}
