import type { Paint } from "../filaments/look";
import type { PartOfDesign } from "./pose";

/** Parts out of a STEP file are shown in the colours that they have there, until somebody chooses another one. For a small sample: the one that most of it has. */
export function ownPaint(part: PartOfDesign, paint: Paint): Paint | null {
  if (!part.colours?.length || paint.chosen) return null;
  const much = new Map<string, number>();
  for (const [colour, many] of part.colours) if (colour) much.set(colour, (much.get(colour) ?? 0) + many);
  const [first] = [...much].sort((a, b) => b[1] - a[1]);
  return { hexes: [first?.[0] ?? paint.hexes[0]!], finish: "", own: true };
}
