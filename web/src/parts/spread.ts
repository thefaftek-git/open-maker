import { Vector3, type Box3, type Matrix4 } from "three";

/** How far the parts are spread, for an eye that has to see all of them. */
export interface Spread {
  /** So many times as far away as from the design when it is together. */
  far: number;
  /** Where the middle has gone, in the picture's own directions: Y up. */
  shift: Vector3;
  /** Where each part stands, once they are drawn. */
  poses?: Matrix4[];
}

/** What says from moment to moment where each part is, instead of the slider, the lids and the joints: the steps, or a trial. */
export interface Leads {
  listen: (tell: () => void) => () => void;
  /** `boxes`: around each part. `whole`: around all of it, as it is drawn. `stood`: how the sliders have the joints. */
  stand: (boxes: Box3[], whole: Box3, stood: readonly number[]) => Spread & {
    poses: Matrix4[];
    /** Which parts one sees by now. Without it, all of them. */
    there?: boolean[];
    /** How far each joint is bent, for the cords that go along. Without it, they are as drawn. */
    bent?: number[];
  };
}

export const together = (): Spread => ({ far: 1, shift: new Vector3() });

/**
 * The eye steps back as far as the parts spread, and forward again. Whoever looks from the side or from close by goes on looking
 * from there. `looks` are pairs of what is looked at and from where: the camera now, and where it may be flying to.
 */
export function follow(done: { current: Spread }, spread: Spread, looks: [Vector3, Vector3][]): boolean {
  const before = done.current;
  if (before === spread) return false;
  for (const [at, eye] of looks) {
    eye.sub(at).multiplyScalar(spread.far / before.far);
    at.add(spread.shift).sub(before.shift);
    eye.add(at);
  }
  done.current = spread;
  return true;
}
