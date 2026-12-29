import type { Vector3 } from "three";

/** From where somebody looks at the design: also what stands in its place for a while has to begin there. */
export interface Eye {
  position: Vector3;
  target: Vector3;
  /** How wide it sees, in degrees from top to bottom. */
  field: number;
  /** So far the picture is moved, in points: its middle lies in the middle of what is free. */
  aside: { x: number; y: number };
}

let ask: () => Eye | null = () => null;

/** The view says how one finds out. What comes back takes that away again. */
export function seenBy(one: () => Eye | null) {
  ask = one;
  return () => void (ask = ask === one ? () => null : ask);
}

export const eyeNow = () => ask();

/**
 * From where to where the eye sees, in millimetres, for a design with this radius. A whole machine is looked at from many metres away when cards
 * lie beside it. And the nearer it begins, the less it can tell apart far away: screws show through the plate in front of them.
 */
export const depthOf = (radius: number): [near: number, far: number] => [Math.max(1, radius / 50), Math.max(6000, radius * 30)];
