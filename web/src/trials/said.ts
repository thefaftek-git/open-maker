import { ask, askBytes, Trouble } from "../api/client";
import { below } from "../lib/below";
import { FAR, readMotion, type Motion } from "./motion";

/** Something loose that lies or rolls about in a trial. */
export interface Thing {
  name: string;
  shape: "ball" | "egg" | "cylinder" | "box";
  /** All of it along its own x, y and z, in millimetres. A cylinder lies along z. */
  size: number[];
  grams: number;
  /** It stands where it is, whatever runs into it: a ramp, a step, a wall. */
  fixed?: boolean;
}

/** What moves a joint: the most that it needed, against what it may have. */
export interface Drive {
  joint: string;
  peak: number;
  /** `null`: nobody has said it. */
  allowed: number | null;
  unit: "N·m" | "N";
  /** It got to where it should go. */
  reached: boolean;
}

/** One trial that an AI has set up, and what came of it in the simulation. */
export interface Trial {
  id: number;
  title: string;
  says: string;
  seconds: number;
  frames: number;
  /** How high the ground lies, in the program's own millimetres. `null`: there is none. */
  ground: number | null;
  /** `seen`: nothing was said that has to come true. */
  verdict: "works" | "fails" | "seen";
  why: string;
  things: Thing[];
  drives: Drive[];
  /** What happened when. */
  marks: { at: number; says: string }[];
  notes: string[];
  /** What pulls without touching, and is drawn as a line between its two ends. Older trials have none. */
  lines?: { name: string; kind: "spring" | "elastic" | "cord" | "magnet"; /** Of a magnet, in mm: where a quarter of its pull is left. It is drawn only near that. */ reach?: number }[];
  /** What came out beside the forces, a sentence each: where a base went, what a motor drew, how far a spring was pulled. Older trials have none. */
  found?: string[];
}

export interface TrialsSaid {
  /** The version that they were made for. `null`: nobody has made one. */
  version: number | null;
  trials: Trial[];
}

const DAMAGED = "These trials are damaged. Ask your AI to run them again.";
const MUCH = 1e12;
/** Each is drawn by itself. More of them would only be slow. */
const MOST_THINGS = 500;

const is = {
  text: (one: unknown) => typeof one === "string",
  amount: (one: unknown) => typeof one === "number" && one >= 0 && one <= MUCH,
  whole: (one: unknown) => Number.isSafeInteger(one) && (one as number) >= 0,
  size: (one: unknown) => Array.isArray(one) && one.length === 3 && one.every((side) => typeof side === "number" && side > 0 && side <= FAR),
};
const all = (some: unknown, good: (one: Record<string, unknown>) => boolean) => Array.isArray(some) && some.every((one: unknown) => typeof one === "object" && one !== null && good(one as Record<string, unknown>));

const isTrial = (one: Record<string, unknown>) =>
  is.whole(one.id) && is.whole(one.frames) && [one.title, one.says, one.why].every(is.text)
  && is.amount(one.seconds) && (one.ground === null || (typeof one.ground === "number" && Math.abs(one.ground) <= FAR)) && ["works", "fails", "seen"].includes(one.verdict as string)
  && all(one.things, ({ name, shape, size, grams, fixed }) => is.text(name) && ["ball", "egg", "cylinder", "box"].includes(shape as string) && is.size(size) && is.amount(grams) && (fixed === undefined || fixed === true)) && (one.things as Thing[]).length <= MOST_THINGS
  && all(one.drives, ({ joint, peak, allowed, unit, reached }) => is.text(joint) && is.amount(peak) && (allowed === null || is.amount(allowed)) && ["N·m", "N"].includes(unit as string) && typeof reached === "boolean")
  && all(one.marks, ({ at, says }) => is.amount(at) && is.text(says))
  && Array.isArray(one.notes) && one.notes.every(is.text)
  && (one.found === undefined || (Array.isArray(one.found) && one.found.every(is.text)))
  && (one.lines === undefined || all(one.lines, ({ name, kind, reach }) => is.text(name) && ["spring", "elastic", "cord", "magnet"].includes(kind as string) && (reach === undefined || is.amount(reach))));

/** Nothing is drawn or said before all of it was looked at. */
export function readTrials(answer: unknown): TrialsSaid {
  const { version, trials } = (answer ?? {}) as Record<string, unknown>;
  if (!(version === null || is.whole(version)) || !all(trials, isTrial)) throw new Trouble(DAMAGED);
  if (new Set((trials as Trial[]).map(({ id }) => id)).size < (trials as Trial[]).length) throw new Trouble(DAMAGED);
  return { version: version as number | null, trials: trials as Trial[] };
}

/** Not remembered: an AI may have made new ones. */
export const trialsOf = async (revision: string) => readTrials(await ask<unknown>(`/api/designs/${revision}/trials`));

/** `parts`: so many has the design. */
export async function motionOf(revision: string, { id, frames, things, lines }: Trial, parts: number, signal: AbortSignal): Promise<Motion> {
  const motion = readMotion(await askBytes(below(`/api/designs/${revision}/trials/${id}.bin`), signal));
  if (motion?.frames !== frames || motion.parts !== parts || motion.things !== things.length || motion.lines !== (lines?.length ?? 0)) throw new Trouble("The motion of this trial is damaged. Ask your AI to run it again.");
  return motion;
}
