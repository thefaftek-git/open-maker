import { Box3, Matrix4, Vector3 } from "three";
import type { Cord } from "./cords";

/** One part as the version tells it. Its triangles stand in the mesh of the whole design, one part after the other. */
export interface PartOfDesign {
  name: string;
  triangles: number;
  size_mm: number[];
  lies_on: string;
  opens: object | null;
  /** The part that carries it: when that one moves, this one goes along. */
  on?: string | null;
  bends?: Bends | null;
  /** What came out of a STEP file has its own colours there: each with so many triangles, one after the other. */
  colours?: [string, number][];
  /** It isn't stiff, and goes through points on other parts. */
  cord?: Cord;
}

/** A joint, by which a part turns on the one that carries it, in degrees from how it is drawn, by the rule of the right hand. One that slides goes along its line, in millimetres. */
export interface Bends {
  label: string;
  /** Two points on its axis, in the program's own millimetres. */
  round: number[][];
  from: number;
  to: number;
  /** How it stands at first. */
  at: number;
  slides?: boolean;
  /** The part whose joint drives this one, as a gear or a belt does, and how much further this one goes than that one. */
  with?: string;
  times?: number;
}

/** How far each joint goes when some of them were moved: `set` has a number for each part, and those that another one drives go along with it. */
export function driven(parts: PartOfDesign[], set: readonly number[]): number[] {
  const names = new Map(parts.map((part, at) => [part.name, at]));
  return parts.map((part, at) => {
    let [one, times]: [number, number] = [at, 1];
    for (let steps = 0; steps < parts.length; steps += 1) {
      const its = parts[one]?.bends;
      const next = its?.with === undefined ? undefined : names.get(its.with);
      if (next === undefined) break;
      [one, times] = [next, times * (its!.times ?? 1)];
    }
    return part.bends ? (set[one] ?? 0) * times : 0;
  });
}

/** How a part moves, as `open_maker/parts/page.py` found it out. In the program's own millimetres, Z up. */
export interface Moves {
  /** Where it is when everything is apart. The part that it sits on goes its own way, and this one goes along with it. */
  move: number[];
  /** It goes there while the slider is between these two. */
  begins: number;
  ends: number;
  opens: { move: number[] } | { turn: number; point: number[]; along: number[] } | null;
}

/** Where a part is: `apart` is the slider, and `open` how far it is opened. Both go from 0 to 1. */
export function poseOf(moves: Moves | undefined, apart: number, open: number): Matrix4 {
  const pose = new Matrix4();
  if (!moves) return pose;
  if (moves.opens && open > 0) {
    if ("turn" in moves.opens) {
      const { turn, point, along } = moves.opens;
      const at = vector(point);
      pose.makeTranslation(at)
        .multiply(new Matrix4().makeRotationAxis(vector(along).normalize(), (turn * open * Math.PI) / 180))
        .multiply(new Matrix4().makeTranslation(at.negate()));
    } else pose.makeTranslation(vector(moves.opens.move).multiplyScalar(open));
  }
  const gone = Math.min(1, Math.max(0, (apart - moves.begins) / (moves.ends - moves.begins || 1)));
  return pose.premultiply(new Matrix4().makeTranslation(vector(moves.move).multiplyScalar(gone)));
}

/** While the slider goes this far, whatever is bent goes back to how it is drawn. Only then the parts come off, each along its own way. */
const STRAIGHTENS = 0.2;

/** How much of its bend is left while everything is pulled apart, from 1 to 0. */
export function stillBent(apart: number): number {
  const straight = Math.min(1, apart / STRAIGHTENS);
  return 1 - straight * straight * (3 - 2 * straight);
}

/** Where all parts are: each opened or bent as far as asked, and carried along by the part that it sits on. `open` and `bent` have one number for each part. */
export function posesOf(parts: PartOfDesign[], moves: Moves[] | undefined, apart: number, open: number[], bent: number[]): Matrix4[] {
  const isBent = parts.some((part, at) => part.bends && bent[at]);
  const away = isBent ? Math.max(0, (apart - STRAIGHTENS) / (1 - STRAIGHTENS)) : apart;
  const left = stillBent(apart);
  const own = parts.map((part, at) => (part.bends ? jointed(part.bends, (bent[at] ?? 0) * left) : poseOf(moves?.[at] && { ...moves[at], move: [0, 0, 0] }, 0, open[at] ?? 0)));
  const names = new Map(parts.map((part, at) => [part.name, at]));
  const off = parts.map((_, at) => (moves?.[at] ? poseOf({ ...moves[at], opens: null }, away, 0) : new Matrix4()));
  return parts.map((_, at) => {
    const [pose, way] = [own[at]!.clone(), off[at]!.clone()];
    let under = names.get(parts[at]!.on ?? "");
    for (let steps = 0; under !== undefined && steps < parts.length; steps += 1) {
      pose.premultiply(own[under]!);
      way.premultiply(off[under]!);
      under = names.get(parts[under]!.on ?? "");
    }
    return pose.premultiply(way);
  });
}

const jointed = ({ round, slides }: Bends, far: number) => (slides ? new Matrix4().makeTranslation(vector(round[1]!).sub(vector(round[0]!)).normalize().multiplyScalar(far)) : turned(round, far));

const turned = ([from, to]: number[][], degrees: number) => {
  const at = vector(from!);
  return new Matrix4().makeTranslation(at)
    .multiply(new Matrix4().makeRotationAxis(vector(to!).sub(at).normalize(), (degrees * Math.PI) / 180))
    .multiply(new Matrix4().makeTranslation(at.negate()));
};

/** The same parts between two drawings, for the time that a hand is on a slider: the joints go along with the shape. */
export const partsBetween = (from: PartOfDesign[], to: PartOfDesign[], share: number) => from.map((part, at): PartOfDesign => {
  const other = to[at]?.bends;
  return part.bends && other ? { ...part, bends: { ...part.bends, round: part.bends.round.map((point, end) => point.map((one, axis) => one + (other.round[end]![axis]! - one) * share)) } } : part;
});

const vector = (three: number[]) => new Vector3(three[0], three[1], three[2]);

/** How much further away one has to stand to see all of them, or how much nearer one may come when an arm is folded, and where the middle is then, seen from the middle before. */
export function spreadOf(boxes: Box3[], poses: Matrix4[], together: Box3): { far: number; shift: Vector3 } {
  const all = boxes.reduce((sum, box, at) => sum.union(box.clone().applyMatrix4(poses[at]!)), new Box3());
  const far = all.getSize(new Vector3()).length() / (together.getSize(new Vector3()).length() || 1);
  return { far, shift: all.getCenter(new Vector3()).sub(together.getCenter(new Vector3())) };
}

/** Pulled apart, a bottom would go down through the table. So all of it is lifted, as far as that needs. */
export function lifted(boxes: Box3[], poses: Matrix4[], table: number): Matrix4[] {
  const lowest = Math.min(...boxes.map((box, at) => box.clone().applyMatrix4(poses[at]!).min.z));
  if (!(lowest < table - 0.01)) return poses;
  const up = new Matrix4().makeTranslation(0, 0, table - lowest);
  return poses.map((pose) => pose.clone().premultiply(up));
}

/** Where each part begins in a list of triangles. */
export const beginnings = (parts: PartOfDesign[]) => parts.map((_, at) => parts.slice(0, at).reduce((sum, part) => sum + part.triangles, 0));

/** Two parts of one colour lie on each other: each next one is a little lighter, or darker where that can't be seen. */
export function shade(colour: string, at: number): string {
  if (at === 0) return colour;
  const channels = [1, 3, 5].map((from) => parseInt(colour.slice(from, from + 2), 16));
  const light = channels.reduce((sum, one) => sum + one, 0) / 3 > 190;
  const much = 0.13 * (1 + ((at - 1) % 3));
  return `#${channels.map((one) => Math.round(one + ((light ? 0 : 255) - one) * much * (light ? 0.7 : 1)).toString(16).padStart(2, "0")).join("")}`;
}
