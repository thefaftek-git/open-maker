import { useEffect, useState } from "react";
import type { Vector3 } from "three";
import type { BuiltRevision } from "../api/types";
import type { Parts } from "../parts";
import { said as inWords } from "../state";
import { balanceOf, gramsOf } from "./balance";
import { weightsOf, type Weights } from "./said";

export interface Weight {
  open: boolean;
  show: (open: boolean) => void;
  /** `null` until it is here. */
  weights: Weights | null;
  trouble: string;
  /** The same once somebody has said what it is made of: "Push it" goes by it too. */
  known: Weights | null;
  /** With the joints as they stand now. `null` while it isn't open, or nothing has a weight. */
  balance: Vector3 | null;
}

/** What a design of several parts weighs, or `null` for one in one piece. `rests`: an AI is at work, and may be saying the materials. */
export function useWeight(built: BuiltRevision | null, parts: Parts | null, rests: boolean): Weight | null {
  const [openIn, setOpenIn] = useState<string | null>(null); // the design, so that another one doesn't begin with it
  const [found, setFound] = useState<{ revision: string; weights: Weights | null; trouble: string } | null>(null);
  const machine = (parts?.list.length ?? 0) > 0;
  const revision = machine && built ? built.revision : null;
  const open = revision !== null && openIn === built?.kind;
  useEffect(() => {
    if (!revision) return;
    let here = true;
    void weightsOf(revision).then((weights) => here && setFound({ revision, weights, trouble: "" }), (error: unknown) => here && setFound({ revision, weights: null, trouble: inWords(error) }));
    return () => void (here = false);
  }, [revision, rests]);
  if (!parts || !built || !machine) return null;
  const weights = found?.revision === revision ? found.weights : null;
  const fits = weights !== null && Array.isArray(weights.parts) && weights.parts.length === parts.list.length;
  return {
    open, weights,
    show: (yes) => setOpenIn(yes ? built.kind : null),
    trouble: found?.revision === revision ? found.trouble : "",
    known: fits && weights.version !== null && gramsOf(weights) > 0 ? weights : null,
    balance: open && fits ? balanceOf(parts.list, weights, parts.bent) : null,
  };
}
