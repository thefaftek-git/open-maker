import { Box3, Sphere, Vector3 } from "three";

/** The outside of the tested piece: for each corner where it is, the stress there, and how far it moves at the true load. */
export interface Surface {
  xyz: Float32Array;
  mpa: Float32Array;
  move: Float32Array;
  index: Uint32Array;
  middle: Vector3;
  radius: number;
  /** So far moves the corner that moves most. */
  moves: number;
}

/** A kilometre, in millimetres. Whatever is further away is no design. */
export const FAR = 1e6;
/** How far the corner nearest to a point moves: a load goes along with the place that it pushes on. */
export function movesAt({ xyz, move }: Surface, [x, y, z]: number[]): Vector3 {
  let [best, least] = [0, Infinity];
  for (let at = 0; at < xyz.length; at += 3) {
    const far = (xyz[at]! - x!) ** 2 + (xyz[at + 1]! - y!) ** 2 + (xyz[at + 2]! - z!) ** 2;
    if (far < least) [best, least] = [at, far];
  }
  return new Vector3().fromArray(move, best);
}

/** So many corners or triangles are enough for any piece. More would only fill the graphics card. */
const MOST = 4_000_000;
const HEAD = 8;

/** `null` when a length or a number in it can't be right. The solver writes it as little endian, as every computer that has a browser today does. */
export function readSurface(bytes: ArrayBuffer): Surface | null {
  if (bytes.byteLength < HEAD) return null;
  const [corners, triangles] = new Uint32Array(bytes, 0, 2) as unknown as [number, number];
  if (corners < 3 || triangles < 1 || corners > MOST || triangles > MOST || bytes.byteLength !== HEAD + corners * 28 + triangles * 12) return null;
  const xyz = new Float32Array(bytes, HEAD, corners * 3);
  const mpa = new Float32Array(bytes, HEAD + corners * 12, corners);
  const move = new Float32Array(bytes, HEAD + corners * 16, corners * 3);
  const index = new Uint32Array(bytes, HEAD + corners * 28, triangles * 3);
  // Asked this way round, a number that is none fails too.
  if (!xyz.every((one) => Math.abs(one) <= FAR) || !move.every((one) => Math.abs(one) <= FAR) || !mpa.every((one) => one >= 0 && one < Infinity) || !index.every((one) => one < corners)) return null;
  const [box, corner] = [new Box3(), new Vector3()];
  let moves = 0;
  for (let at = 0; at < xyz.length; at += 3) {
    box.expandByPoint(corner.fromArray(xyz, at));
    moves = Math.max(moves, Math.hypot(move[at]!, move[at + 1]!, move[at + 2]!));
  }
  const { center, radius } = box.getBoundingSphere(new Sphere());
  return radius > 0 ? { xyz, mpa, move, index, middle: center, radius, moves } : null;
}
