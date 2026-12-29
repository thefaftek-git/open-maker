import { BufferAttribute, BufferGeometry, Matrix3, Matrix4, Quaternion, Vector3 } from "three";
import { posesOf, type PartOfDesign } from "./pose";
import type { OfPart } from "./each";

/** What isn't stiff: it goes through points on other parts, each with the name of that part. The server does the same (`open_maker/parts/cords.py`). */
export interface Cord {
  through: [string, number[]][];
  stretches: number;
}

/** For each stretch between two points how its corners go. On one and the same part it goes along with that one. Between two it is drawn straight from the one to the other. */
export function spansOf({ through }: Cord, places: Map<string, Matrix4>): Matrix4[] {
  return through.slice(1).map(([other, end], at) => {
    const [one, begin] = through[at]!;
    const [from, to] = [places.get(one) ?? AS_IT_IS, places.get(other) ?? AS_IT_IS];
    if (one === other) return from.clone();
    const [a, b] = [vector(begin), vector(end)];
    const [there, itsEnd] = [a.clone().applyMatrix4(from), b.clone().applyMatrix4(to)];
    const [old, now] = [b.sub(a), itsEnd.sub(there)];
    const [long, longer] = [old.length(), Math.max(1e-6, now.length())];
    const along = old.divideScalar(long);
    const carried = new Matrix4().extractRotation(from);
    const turn = new Quaternion().setFromUnitVectors(along.clone().applyMatrix4(carried).normalize(), now.divideScalar(longer).normalize());
    const more = longer / long - 1;
    const [x, y, z] = along.toArray();
    const stretch = new Matrix4().set(1 + more * x * x, more * x * y, more * x * z, 0, more * y * x, 1 + more * y * y, more * y * z, 0, more * z * x, more * z * y, 1 + more * z * z, 0, 0, 0, 0, 1);
    const go = new Matrix4().makeRotationFromQuaternion(turn).multiply(carried).multiply(stretch);
    return go.setPosition(there.sub(a.applyMatrix4(go)));
  });
}

/** On which stretch each corner lies, as it is drawn. Of two that are as near, the first one. */
export function nearestSpans({ through }: Cord, corners: ArrayLike<number>, from: number, until: number): Uint8Array {
  const found = new Uint8Array(until - from);
  const [point, foot] = [new Vector3(), new Vector3()];
  const lines = through.slice(1).map(([, end], at) => {
    const begin = vector(through[at]![1]);
    const along = vector(end).sub(begin);
    return { begin, along, square: along.lengthSq() };
  });
  for (let corner = from; corner < until; corner += 1) {
    point.fromArray(corners, corner * 3);
    let least = Infinity;
    lines.forEach(({ begin, along, square }, at) => {
      const far = Math.min(1, Math.max(0, foot.copy(point).sub(begin).dot(along) / square));
      const away = foot.copy(begin).addScaledVector(along, far).distanceTo(point);
      if (away < least - 1e-6) [least, found[corner - from]] = [away, at];
    });
  }
  return found;
}

const drawn = new WeakMap<BufferGeometry, { spans: Uint8Array; first: Float32Array; normals: Float32Array | null; from: number; ways?: Matrix4[] }>();

/** A geometry of its own for a cord: its corners move while a joint does, and those of the whole design stay where they are. */
export function ownCorners(shared: BufferGeometry, cord: Cord): BufferGeometry {
  const own = new BufferGeometry();
  const { start, count } = shared.drawRange;
  for (const [name, all] of Object.entries(shared.attributes)) {
    const { array, itemSize, normalized } = all as BufferAttribute;
    own.setAttribute(name, new BufferAttribute(array.slice(start * itemSize, (start + count) * itemSize), itemSize, normalized));
  }
  const first = own.getAttribute("position").array.slice() as Float32Array;
  const normals = (own.getAttribute("normal")?.array.slice() as Float32Array | undefined) ?? null;
  drawn.set(own, { spans: nearestSpans(cord, first, 0, count), first, normals, from: start });
  return own;
}

/** Puts the corners of a cord where its parts have taken it. */
export function follow(own: BufferGeometry, ways: Matrix4[]): void {
  const kept = drawn.get(own);
  if (!kept || kept.ways?.every((way, span) => way.equals(ways[span]!))) return; // nothing has moved it since the last picture
  kept.ways = ways;
  const positions = own.getAttribute("position") as BufferAttribute;
  // Number by number: a cord may have many thousand corners, and there are fifty pictures in a second.
  const [corners, first] = [positions.array, kept.first];
  const moves = ways.map((way) => way.elements);
  for (let corner = 0, at = 0; corner < kept.spans.length; corner += 1, at += 3) {
    const m = moves[kept.spans[corner]!]!;
    const [x, y, z] = [first[at]!, first[at + 1]!, first[at + 2]!];
    corners[at] = m[0]! * x + m[4]! * y + m[8]! * z + m[12]!;
    corners[at + 1] = m[1]! * x + m[5]! * y + m[9]! * z + m[13]!;
    corners[at + 2] = m[2]! * x + m[6]! * y + m[10]! * z + m[14]!;
  }
  positions.needsUpdate = true;
  const normals = own.getAttribute("normal") as BufferAttribute | undefined;
  if (normals && kept.normals) {
    const turns = ways.map((way) => new Matrix3().getNormalMatrix(way).elements);
    const [across, before] = [normals.array, kept.normals];
    for (let corner = 0, at = 0; corner < kept.spans.length; corner += 1, at += 3) {
      const m = turns[kept.spans[corner]!]!;
      const [x, y, z] = [before[at]!, before[at + 1]!, before[at + 2]!];
      const [a, b, c] = [m[0]! * x + m[3]! * y + m[6]! * z, m[1]! * x + m[4]! * y + m[7]! * z, m[2]! * x + m[5]! * y + m[8]! * z];
      const long = Math.sqrt(a * a + b * b + c * c) || 1;
      across[at] = a / long;
      across[at + 1] = b / long;
      across[at + 2] = c / long;
    }
    normals.needsUpdate = true;
  }
  own.computeBoundingBox();
  own.computeBoundingSphere();
}

/** All cords of a design, with the joints bent so far. `each` are its parts as they are drawn on the screen. */
export function followAll(parts: PartOfDesign[], each: OfPart[], bent: number[]): void {
  if (!parts.some((part) => part.cord)) return;
  const places = placesOf(parts, bent);
  parts.forEach(({ cord }, at) => {
    if (!cord) return;
    const ways = spansOf(cord, places);
    follow(each[at]!.surface, ways);
    follow(each[at]!.edges, ways);
    each[at]!.own.copy(each[at]!.surface.boundingBox!);
  });
}

export function placesOf(parts: PartOfDesign[], bent: number[]): Map<string, Matrix4> {
  const poses = posesOf(parts, undefined, 0, [], bent);
  return new Map(parts.map(({ name }, at) => [name, poses[at]!]));
}

const AS_IT_IS = new Matrix4();
const vector = (three: number[]) => new Vector3(three[0], three[1], three[2]);
