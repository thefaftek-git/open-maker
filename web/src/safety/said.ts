import { ask } from "../api/client";

export type HowBad = "minor" | "serious" | "deadly";
export type Answered = "designed_out" | "guarded" | "warned" | "open";

/** One way in which a design could hurt somebody, as an AI wrote it down (`open_maker/safety`). */
export interface Hazard {
  what: string;
  /** The named parts where it is. */
  parts: string[];
  how_bad: HowBad;
  answer: Answered;
  /** What the design is meant to do about it, or what is still open. */
  says: string;
  /** What a person has to look at before it is used. */
  check?: string;
}

export interface SafetySaid {
  /** The version that was gone through. `null`: nobody has. */
  version: number | null;
  /** Whom it is for, and what it could do: child, carries_people, could_injure. */
  for: string[];
  hazards: Hazard[];
  tested: string[];
}

const BAD: HowBad[] = ["minor", "serious", "deadly"];
const ANSWERS: Answered[] = ["designed_out", "guarded", "warned", "open"];
const text = (one: unknown, most: number) => (typeof one === "string" ? one.slice(0, most) : "");
const texts = (some: unknown, most: number, each: number) => (Array.isArray(some) ? some.filter((one): one is string => typeof one === "string").slice(0, most).map((one) => one.slice(0, each)) : []);

/** Nothing of it is believed unread. A hazard that can't be read is left out, and never shown as a lesser one. */
export function readSafety(given: unknown): SafetySaid {
  const said = (given && typeof given === "object" ? given : {}) as Record<string, unknown>;
  const hazards = (Array.isArray(said.hazards) ? said.hazards : []).flatMap((one: unknown): Hazard[] => {
    const it = (one && typeof one === "object" ? one : {}) as Record<string, unknown>;
    const [what, says, check] = [text(it.what, 200), text(it.says, 400), text(it.check, 300)];
    if (!what || !BAD.includes(it.how_bad as HowBad) || !ANSWERS.includes(it.answer as Answered)) return [];
    return [{ what, says, parts: texts(it.parts, 12, 80), how_bad: it.how_bad as HowBad, answer: it.answer as Answered, ...(check ? { check } : {}) }];
  });
  return { version: Number.isInteger(said.version) ? (said.version as number) : null, for: texts(said.for, 8, 20).filter((one) => one in FOR), hazards: hazards.slice(0, 20), tested: texts(said.tested, 8, 300) };
}

export const safetyOf = async (revision: string) => readSafety(await ask<unknown>(`/api/designs/${revision}/safety`));

/** The worst first, and among those what nothing answers yet. */
export const inOrder = (hazards: Hazard[]) => [...hazards].sort((one, other) => BAD.indexOf(other.how_bad) - BAD.indexOf(one.how_bad) || ANSWERS.indexOf(other.answer) - ANSWERS.indexOf(one.answer));

/** Those that could hurt somebody badly and that only a warning answers, or nothing. */
export const stillOpen = (hazards: Hazard[]) => hazards.filter(({ how_bad, answer }) => how_bad !== "minor" && (answer === "open" || answer === "warned"));

export const HOW_BAD: Record<HowBad, string> = { minor: "Could hurt a little", serious: "Could hurt badly", deadly: "Could kill, or start a fire" };
export const ANSWER: Record<Answered, string> = { designed_out: "The shape is meant to prevent it", guarded: "A guard or a stop is meant to prevent it", warned: "Only care prevents it", open: "Nothing is done about it yet" };
export const FOR: Record<string, string> = { child: "For a child, or near children", carries_people: "Carries somebody, or hangs above people", could_injure: "Could hurt somebody badly" };
