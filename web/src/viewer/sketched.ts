import type { Rough } from "../api/types";

/** What a sketch needs to stand in the picture: how far it is shifted, and how much smaller or larger it is drawn. */
export interface Placed {
  shift: [number, number, number];
  scale: number;
}

/** So wide is the picture when no design is there yet (`View` looks at that much). */
const USUAL = 80;

/** The box around all shapes, in their own millimetres. */
export function reach(shapes: Rough[]): { low: number[]; high: number[] } {
  const [low, high] = [[Infinity, Infinity, Infinity], [-Infinity, -Infinity, -Infinity]];
  for (const { kind, from, to, d = 0 } of shapes) {
    const half = kind === "box" ? 0 : d / 2;
    for (const point of kind === "ball" ? [from] : [from, to]) {
      point.forEach((one, axis) => {
        low[axis] = Math.min(low[axis]!, one - half);
        high[axis] = Math.max(high[axis]!, one + half);
      });
    }
  }
  return { low, high };
}

/**
 * Where a sketch stands. Beside a design it is where the design is, as large as it says: `offset` is how the design was moved to the
 * middle. Without one it stands on the ground in the middle, and as large as the empty picture is wide, since nobody knows yet how far
 * away to stand.
 */
export function placed(shapes: Rough[], offset: { x: number; y: number; z: number } | null): Placed {
  if (offset) return { shift: [offset.x, offset.y, offset.z], scale: 1 };
  const { low, high } = reach(shapes);
  const widest = Math.max(high[0]! - low[0]!, high[1]! - low[1]!, high[2]! - low[2]!);
  if (!Number.isFinite(widest) || widest <= 0) return { shift: [0, 0, 0], scale: 1 };
  const scale = USUAL / widest;
  return { shift: [(-(low[0]! + high[0]!) / 2) * scale, (-(low[1]! + high[1]!) / 2) * scale, -low[2]! * scale], scale };
}
