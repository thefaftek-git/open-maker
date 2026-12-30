import { Box3, Matrix4, Quaternion, Vector3 } from "three";
import { posesOf, spreadOf, type PartOfDesign } from "../parts/pose";

/** What moved in a trial, frame by frame, as the server's simulation wrote it. In the program's own millimetres, Z up, and in degrees. */
export interface Motion {
  frames: number;
  parts: number;
  things: number;
  /** In seconds. */
  time: Float32Array;
  /** How the design as a whole has moved from how it is drawn: where to, and a turn as w, x, y, z. */
  whole: Float32Array;
  /** For each named part how far its joint is from how it is drawn, as in `Parts.bent`. */
  joints: Float32Array;
  /** Where the middle of each thing is, and how it is turned. */
  thing: Float32Array;
  /** Springs, cords and pairs of magnets: so many, and in each frame both ends of each, x, y, z twice. */
  lines: number;
  line: Float32Array;
}

/** A kilometre, in millimetres. Nothing in a trial gets further away. */
export const FAR = 1e6;
const HEAD = 16;
/** Where it is and how it is turned. */
const PLACE = 7;
/** Both ends of a line. */
const ENDS = 6;

/** `null` when a length or a number in it can't be right. It is written as little endian, as every computer that has a browser today does. */
export function readMotion(bytes: ArrayBuffer): Motion | null {
  if (bytes.byteLength < HEAD) return null;
  const [frames, parts, things, lines] = new Uint32Array(bytes, 0, 4) as unknown as [number, number, number, number];
  if (frames < 2 || parts < 1 || bytes.byteLength !== HEAD + 4 * frames * (1 + PLACE + parts + PLACE * things + ENDS * lines)) return null;
  let from = HEAD;
  const next = (many: number) => {
    const some = new Float32Array(bytes, from, many);
    from += many * 4;
    return some;
  };
  const motion = { frames, parts, things, lines, time: next(frames), whole: next(PLACE * frames), joints: next(frames * parts), thing: next(PLACE * frames * things), line: next(ENDS * frames * lines) };
  // Asked this way round, a number that is none fails too.
  if (![motion.whole, motion.joints, motion.thing, motion.line].every((some) => some.every((one) => Math.abs(one) <= FAR))) return null;
  if (!motion.time.every((one, at) => one >= (at ? motion.time[at - 1]! : 0) && one <= FAR) || !(motion.time[frames - 1]! > 0)) return null;
  return turnsOnly(motion.whole) && turnsOnly(motion.thing) ? motion : null;
}

/** A turn has the length 1. With any other, a thing would be drawn larger or not at all. */
function turnsOnly(places: Float32Array): boolean {
  for (let at = 3; at < places.length; at += PLACE) if (!(Math.abs(Math.hypot(places[at]!, places[at + 1]!, places[at + 2]!, places[at + 3]!) - 1) < 0.01)) return false;
  return true;
}

export interface Place {
  at: Vector3;
  turn: Quaternion;
}

/** Between which frames a moment lies, and how far from the first of them to the second. */
interface Between {
  first: number;
  second: number;
  share: number;
}

export function between({ time, frames }: Pick<Motion, "time" | "frames">, at: number): Between {
  let [low, high] = [0, frames - 1];
  while (high - low > 1) {
    const middle = (low + high) >> 1;
    if (time[middle]! <= at) low = middle;
    else high = middle;
  }
  const lasts = time[high]! - time[low]!;
  return { first: low, second: high, share: lasts > 0 ? Math.min(1, Math.max(0, (at - time[low]!) / lasts)) : 1 };
}

export const jointsAt = ({ joints, parts }: Motion, { first, second, share }: Between): number[] =>
  Array.from({ length: parts }, (_, one) => joints[first * parts + one]! + (joints[second * parts + one]! - joints[first * parts + one]!) * share);

const place = (): Place => ({ at: new Vector3(), turn: new Quaternion() });
const other = place();

function read(places: Float32Array, from: number, into: Place) {
  into.at.fromArray(places, from);
  into.turn.set(places[from + 4]!, places[from + 5]!, places[from + 6]!, places[from + 3]!).normalize();
}

/** One of `each` places in every frame. The same turn may be written with the other sign in the next one: then it still goes the short way round. */
function placeAt(places: Float32Array, each: number, one: number, { first, second, share }: Between, into: Place): Place {
  read(places, (first * each + one) * PLACE, into);
  read(places, (second * each + one) * PLACE, other);
  return towards(into, other, share);
}

export function towards(from: Place, to: Place, share: number): Place {
  from.at.lerp(to.at, share);
  from.turn.slerp(to.turn, share);
  return from;
}

export const wholeAt = ({ whole }: Motion, when: Between, into = place()): Place => placeAt(whole, 1, 0, when, into);
export const thingAt = ({ thing, things }: Motion, one: number, when: Between, into = place()): Place => placeAt(thing, things, one, when, into);

/** Both ends of a spring, a cord or a pair of magnets at this moment. */
export function lineAt({ line, lines }: Motion, one: number, { first, second, share }: Between, from: Vector3, to: Vector3): void {
  const [a, b] = [(first * lines + one) * ENDS, (second * lines + one) * ENDS];
  from.fromArray(line, a).lerp(other.at.fromArray(line, b), share);
  to.fromArray(line, a + 3).lerp(other.at.fromArray(line, b + 3), share);
}

const ONE = new Vector3(1, 1, 1);
export const asMatrix = ({ at, turn }: Place, into = new Matrix4()) => into.compose(at, turn, ONE);

/** Where the parts are with their joints like this, once all of it has moved, too. */
export function standing(parts: PartOfDesign[], bent: number[], whole: Place): Matrix4[] {
  const moved = asMatrix(whole);
  return posesOf(parts, undefined, 0, [], bent).map((pose) => pose.premultiply(moved));
}

/** What the eye has to see: so many times as far away as from the design as it is drawn, and where the middle is then. */
export interface Sight {
  far: number;
  shift: Vector3;
}

/** So many moments are enough to know how far it goes. */
const LOOKS = 90;
/** A thing that rolls away for good isn't followed: beyond so many times the size of all the rest it leaves the picture. */
const AWAY = 3;

/** All that is ever seen of a trial. The eye steps back once for it, and is calm while it plays. `boxes`: around each part as it is drawn. `sizes`: of the things. */
export function sightOf(motion: Motion, parts: PartOfDesign[], boxes: Box3[], drawn: Box3, sizes: number[][]): Sight {
  const all = new Box3();
  const step = Math.max(1, Math.floor((motion.frames - 1) / LOOKS));
  for (let frame = 0; frame < motion.frames; frame += step) {
    const when = { first: frame, second: frame, share: 0 };
    standing(parts, jointsAt(motion, when), wholeAt(motion, when)).forEach((pose, one) => all.union(boxes[one]!.clone().applyMatrix4(pose)));
  }
  const [middle, near] = [all.getCenter(new Vector3()), (AWAY * all.getSize(new Vector3()).length()) / 2];
  const [spot, reach] = [new Vector3(), new Vector3()];
  sizes.forEach((size, one) => {
    reach.setScalar(Math.hypot(...size) / 2);
    for (let frame = 0; frame < motion.frames; frame += 1) {
      spot.fromArray(motion.thing, (frame * motion.things + one) * PLACE);
      if (spot.distanceTo(middle) <= near) all.union(new Box3(spot.clone().sub(reach), spot.clone().add(reach)));
    }
  });
  return spreadOf([all], [new Matrix4()], drawn);
}
