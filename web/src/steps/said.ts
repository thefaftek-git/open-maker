import { ask } from "../api/client";

/** One step, as `open_maker/steps` gives it. */
export interface Step {
  do: "put" | "slide" | "press" | "screw" | "glue" | "fasten";
  /** Which parts, by their place in the list. With `fasten` none of them moves. */
  parts: number[];
  /** So far away from its place it begins, in the program's own millimetres, Z up. `null`: it stands there. */
  from: number[] | null;
  /** Empty when nobody has written the steps. */
  says: string;
  careful: string;
  needs: Need[];
}

export interface Need {
  what: string;
  size: string;
  number: number;
  /** It is there again afterwards. */
  tool: boolean;
}

/** One end of a wire. */
export interface End {
  /** The terminal, in words. */
  what: string;
  /** The named part that it is on. Empty when it is on none. */
  part: string;
  /** Where it is, in the program's own millimetres, Z up. `null`: nobody has said. */
  at: number[] | null;
}

/** One wire, as `open_maker/steps/wires.py` gives it. Wires aren't drawn as parts, so an AI says them. */
export interface Wire {
  from: End;
  to: End;
  /** What to use, as one would buy it. */
  wire: string;
  /** How it is drawn, as #rrggbb. `null`: each kind of wire gets a colour by itself. */
  colour: string | null;
  /** The places that it passes between its ends. */
  through: number[][];
  says: string;
  /** In millimetres, with what is to spare. `null`: an end has no place. */
  length: number | null;
}

export interface Said {
  steps: Step[];
  /** The version that an AI wrote them for. `null`: worked out from the shapes. */
  version: number | null;
  /** Which thing is wired to which. Nothing, when nobody has said. */
  wiring?: Wire[];
}

/** Not remembered: an AI may have written them anew. */
export const stepsOf = (revision: string) => ask<Said>(`/api/designs/${revision}/steps`);
