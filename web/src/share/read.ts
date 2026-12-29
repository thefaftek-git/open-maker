import type { PartOfDesign } from "../parts/pose";

/** What a page to send says about its design. `open_maker/share.py` writes it. */
export interface Shared {
  title: string;
  number: number;
  size_mm: number[];
  /** The colour of the whole, when its parts have none of their own. */
  colour: string | null;
  /** Parts that have one of their own, by name. */
  colours: Record<string, string>;
  parts: PartOfDesign[];
}

/** Nothing of it is believed unread: a page may have been changed by whoever passed it on. */
export function about(text: string): Shared | null {
  try {
    const said = JSON.parse(text) as Partial<Shared>;
    if (typeof said.title !== "string" || !Array.isArray(said.parts) || !Array.isArray(said.size_mm)) return null;
    const colour = (one: unknown) => (typeof one === "string" && /^#[0-9a-f]{6}$/i.test(one) ? one : null);
    const parts = said.parts.filter((part) => part && typeof part.name === "string" && Number.isInteger(part.triangles) && part.triangles >= 0).map((part) => ({
      ...part,
      colours: Array.isArray(part.colours) ? part.colours.filter((run) => Array.isArray(run) && Number.isInteger(run[1])).map(([paint, many]): [string, number] => [colour(paint) ?? "", many]) : undefined,
    }));
    return {
      title: said.title.slice(0, 200),
      number: Number.isInteger(said.number) ? said.number! : 0,
      size_mm: said.size_mm.filter((one) => typeof one === "number").slice(0, 3),
      colour: colour(said.colour),
      colours: Object.fromEntries(Object.entries(said.colours ?? {}).flatMap(([name, one]) => (colour(one) ? [[name, colour(one)!]] : []))),
      parts,
    };
  } catch {
    return null;
  }
}

/** The triangles, as they were packed: gzip, in base64. First how many corners and how many numbers of them, then the corners, then for each triangle its three. */
export async function corners(packed: string): Promise<{ vertices: Float32Array; indices: Uint32Array }> {
  const bytes = Uint8Array.from(atob(packed.trim()), (letter) => letter.charCodeAt(0));
  const plain = await new Response(new Response(bytes).body!.pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
  const [points, numbers] = new Uint32Array(plain, 0, 2);
  if (plain.byteLength !== 8 + points! * 12 + numbers! * 4 || numbers! % 3) throw new Error("not a shape");
  const indices = new Uint32Array(plain, 8 + points! * 12, numbers!);
  if (indices.some((one) => one >= points!)) throw new Error("not a shape");
  return { vertices: new Float32Array(plain, 8, points! * 3), indices };
}
