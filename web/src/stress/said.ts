import { ask, askBytes, Trouble } from "../api/client";
import { below } from "../lib/below";
import { FAR, readSurface, type Surface } from "./surface";

/** One test that an AI has defined, and what came of it, as `open_maker/made` gives it. In the program's own millimetres, Z up, as the design is drawn. */
export interface Test {
  id: number;
  title: string;
  says: string;
  part: string;
  /** Its place in the list of the parts. */
  whose: number;
  material: string;
  /** The material was said by somebody, or stands in the file. */
  sure: boolean;
  verdict: "holds" | "close" | "fails" | "unknown";
  why: string;
  force_n: number;
  largest_mpa: number;
  allowed_mpa: number;
  /** So many times this load, and the material yields. */
  times: number | null;
  moves_mm: number;
  /** So many times this load, and it bows out sideways. */
  bows_times: number | null;
  loads: { at: number[]; force: number[] }[];
  holds: { at: number[]; kind: "fixed" | "pin" | "slides" }[];
  notes: string[];
}

export interface Tests {
  /** The version that they were made for. `null`: nobody has made one. */
  version: number | null;
  tests: Test[];
}

const DAMAGED = "These stress tests are damaged. Ask your AI to run them again.";
const MUCH = 1e12;

const is = {
  text: (one: unknown) => typeof one === "string",
  amount: (one: unknown) => typeof one === "number" && one >= 0 && one <= MUCH,
  whole: (one: unknown) => Number.isSafeInteger(one) && (one as number) >= 0,
  point: (one: unknown) => Array.isArray(one) && one.length === 3 && one.every((side) => typeof side === "number" && Math.abs(side) <= FAR),
  force: (one: unknown) => Array.isArray(one) && one.length === 3 && one.every((side) => typeof side === "number" && Math.abs(side) <= MUCH),
};
const all = (some: unknown, good: (one: Record<string, unknown>) => boolean) => Array.isArray(some) && some.every((one: unknown) => typeof one === "object" && one !== null && good(one as Record<string, unknown>));

const isTest = (parts: number) => (one: Record<string, unknown>) =>
  is.whole(one.id) && is.whole(one.whose) && (one.whose as number) < parts
  && [one.title, one.says, one.part, one.material, one.why].every(is.text)
  && typeof one.sure === "boolean" && ["holds", "close", "fails", "unknown"].includes(one.verdict as string)
  && [one.force_n, one.largest_mpa, one.allowed_mpa, one.moves_mm].every(is.amount)
  && [one.times, one.bows_times].every((times) => times === null || is.amount(times))
  && all(one.loads, ({ at, force }) => is.point(at) && is.force(force))
  && all(one.holds, ({ at, kind }) => is.point(at) && ["fixed", "pin", "slides"].includes(kind as string))
  && Array.isArray(one.notes) && one.notes.every(is.text);

/** Nothing is drawn or said before all of it was looked at. `parts`: so many has the design. */
export function readTests(answer: unknown, parts: number): Tests {
  const { version, tests } = (answer ?? {}) as Record<string, unknown>;
  if (!(version === null || is.whole(version)) || !all(tests, isTest(parts))) throw new Trouble(DAMAGED);
  if (new Set((tests as Test[]).map(({ id }) => id)).size < (tests as Test[]).length) throw new Trouble(DAMAGED);
  return { version: version as number | null, tests: tests as Test[] };
}

/** Not remembered: an AI may have made new ones. */
export const testsOf = async (revision: string, parts: number) => readTests(await ask<unknown>(`/api/designs/${revision}/stress`), parts);

export async function surfaceOf(revision: string, id: number, signal: AbortSignal): Promise<Surface> {
  const surface = readSurface(await askBytes(below(`/api/designs/${revision}/stress/${id}.bin`), signal));
  if (!surface) throw new Trouble("The picture of this test is damaged. Ask your AI to run it again.");
  return surface;
}
