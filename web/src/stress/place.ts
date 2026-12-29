import { Vector3 } from "three";
import type { Spread } from "../parts";
import type { PartGeometry } from "../viewer/geometry";
import type { Shown } from "./useStress";

/** Around a piece there are the arrows of what pushes on it. */
export const reachOf = ({ surface }: Pick<Shown, "surface">) => surface.radius * 1.3;

/** The middle of a tested piece while the joints stand like this, in the picture's own directions: Y up. */
export function placeOf({ test, surface }: Pick<Shown, "test" | "surface">, { offset }: Pick<PartGeometry, "offset">, { poses }: Spread): Vector3 {
  const at = surface.middle.clone();
  const pose = poses?.[test.whose];
  if (pose) at.applyMatrix4(pose);
  at.add(offset);
  return new Vector3(at.x, at.z, -at.y);
}
