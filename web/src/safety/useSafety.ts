import { useEffect, useState } from "react";
import type { BuiltRevision } from "../api/types";
import { said as inWords } from "../state";
import { safetyOf, type SafetySaid } from "./said";

export interface Safety {
  open: boolean;
  show: (open: boolean) => void;
  /** `null` until it is here. */
  said: SafetySaid | null;
  trouble: string;
  /** Somebody went through it, for this version or one before. */
  any: boolean;
}

/** What an AI wrote down about the hazards of a design, or `null` while there is no design. `rests`: an AI is at work, and may be writing it. */
export function useSafety(built: BuiltRevision | null, rests: boolean): Safety | null {
  const [openIn, setOpenIn] = useState<string | null>(null); // the design, so that another one doesn't begin with it
  const [found, setFound] = useState<{ revision: string; said: SafetySaid | null; trouble: string } | null>(null);
  const revision = built?.revision ?? null;
  useEffect(() => {
    if (!revision) return;
    let here = true;
    void safetyOf(revision).then((said) => here && setFound({ revision, said, trouble: "" }), (error: unknown) => here && setFound({ revision, said: null, trouble: inWords(error) }));
    return () => void (here = false);
  }, [revision, rests]);

  if (!built) return null;
  const said = found?.revision === revision ? found.said : null;
  return { said, open: openIn === built.kind, show: (yes) => setOpenIn(yes ? built.kind : null), trouble: found?.revision === revision ? found.trouble : "", any: said !== null && said.version !== null };
}
