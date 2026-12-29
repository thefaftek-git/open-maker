import { useEffect } from "react";
import { Box3, BufferAttribute, BufferGeometry, Color, DynamicDrawUsage, Sphere, Vector3 } from "three";
import type { BuiltRevision, Mesh } from "../api/types";
import { lit } from "../filaments/lit";
import { partsBetween, type PartOfDesign } from "../parts/pose";
import { ends, fill, sharpSides, solidOf, type Solid } from "./solid";

export type Three = readonly [number, number, number];

export interface PartGeometry {
  mesh: Mesh;
  solid: Solid;
  surface: BufferGeometry;
  edges: BufferGeometry;
  /** The sides that `edges` draws, in the order of the triangles. */
  sides: Int32Array;
  /** Whose the triangles are, one part after the other. Empty when it is in one. */
  parts: PartOfDesign[];
  box: Box3;
  /** Offset that puts the part centred on the plate with its base at z = 0 (model units). */
  offset: Vector3;
  /** How much longer it is shown than its mesh is, along each axis. */
  stretch: Three;
}

const AS_IT_IS: Three = [1, 1, 1];
const made = new WeakMap<Mesh, PartGeometry>();

/** Flat-shaded triangles read as machined CAD; feature edges add the drawn line. Made once for each mesh. */
export function partGeometry(mesh: Mesh): PartGeometry {
  const before = made.get(mesh);
  if (before) return before;
  const solid = solidOf(mesh);
  const { surface, positions, normals } = surfaceFor(mesh.indices.length);
  fill(mesh.indices, mesh.vertices, positions, normals);
  const sides = sharpSides(solid, normals);
  const edges = new BufferGeometry();
  edges.setAttribute("position", new BufferAttribute(ends(sides, mesh.indices, mesh.vertices), 3));
  paintOwn(surface, mesh.parts ?? []);
  const part = placed({ mesh, solid, surface, edges, sides, parts: mesh.parts ?? [] }, boxOf(mesh.vertices));
  made.set(mesh, part);
  return part;
}

/** Parts out of a STEP file bring their colours along. In 16 bits, because in a line of light 8 are too few for the dark ones. */
function paintOwn(surface: BufferGeometry, parts: PartOfDesign[]) {
  if (!parts.some((part) => part.colours?.length)) return;
  const tones = new Uint16Array(surface.getAttribute("position").count * 3).fill(0xc000);
  const [colour, known] = [new Color(), new Map<string, number[]>()];
  let at = 0;
  for (const part of parts) {
    const end = at + part.triangles * 9;
    for (const [hex, many] of part.colours ?? []) {
      if (!hex) {
        at += many * 9;
        continue;
      }
      let tone = known.get(hex);
      if (!tone) known.set(hex, (tone = colour.set(lit(hex)).toArray().map((one) => Math.round(one * 0xffff))));
      for (const until = at + many * 9; at < until; at += 3) [tones[at], tones[at + 1], tones[at + 2]] = [tone[0]!, tone[1]!, tone[2]!];
    }
    at = end;
  }
  surface.setAttribute("color", new BufferAttribute(tones, 3, true));
}

function surfaceFor(corners: number) {
  const [positions, normals, surface] = [new Float32Array(corners * 3), new Float32Array(corners * 3), new BufferGeometry()];
  surface.setAttribute("position", new BufferAttribute(positions, 3));
  surface.setAttribute("normal", new BufferAttribute(normals, 3));
  return { surface, positions, normals };
}

function boxOf(vertices: ArrayLike<number>): Box3 {
  const box = new Box3();
  if (!vertices.length) return box;
  const [low, high] = [[Infinity, Infinity, Infinity], [-Infinity, -Infinity, -Infinity]];
  for (let at = 0; at < vertices.length; at += 1) {
    const value = vertices[at]!;
    if (value < low[at % 3]!) low[at % 3] = value;
    if (value > high[at % 3]!) high[at % 3] = value;
  }
  return box.set(new Vector3(...low), new Vector3(...high));
}

function placed(drawn: Omit<PartGeometry, "box" | "offset" | "stretch">, box: Box3, stretch = AS_IT_IS): PartGeometry {
  const round = box.getBoundingSphere(new Sphere());
  if (stretch === AS_IT_IS) for (const one of [drawn.surface, drawn.edges]) [one.boundingBox, one.boundingSphere] = [box, round];
  const middle = box.getCenter(new Vector3());
  return { ...drawn, box, offset: new Vector3(-middle.x, -middle.y, box.isEmpty() ? 0 : -box.min.z), stretch };
}

/** The same shape, drawn out along its axes. Nothing is made anew for it: the picture is only stretched. */
export function stretched(part: PartGeometry, by: Three): PartGeometry {
  const factor = new Vector3(...by);
  return placed(part, new Box3(part.box.min.clone().multiply(factor), part.box.max.clone().multiply(factor)), by);
}

/** Between two shapes with the same corners, or a little beyond them. Each new one is written over the last. */
export function blender() {
  let of: { from: Mesh; to: Mesh; vertices: Float32Array; sides: Int32Array; surface: BufferGeometry; positions: Float32Array; normals: Float32Array; edges: BufferGeometry } | null = null;
  return {
    at(from: Mesh, to: Mesh, share: number): PartGeometry {
      const first = partGeometry(from);
      if (of?.from !== from || of.to !== to) {
        const drawn = surfaceFor(from.indices.length);
        const sides = sharpSides(first.solid, first.surface.getAttribute("normal").array as Float32Array);
        const edges = new BufferGeometry();
        edges.setAttribute("position", new BufferAttribute(new Float32Array(sides.length * 6), 3));
        for (const one of [drawn.surface, edges]) for (const what of Object.values(one.attributes)) (what as BufferAttribute).setUsage(DynamicDrawUsage);
        const tones = first.surface.getAttribute("color");
        if (tones) drawn.surface.setAttribute("color", tones);
        of = { from, to, vertices: new Float32Array(from.vertices.length), sides, edges, ...drawn };
      }
      const { vertices, positions, normals, surface, edges, sides } = of;
      for (let at = 0; at < vertices.length; at += 1) vertices[at] = from.vertices[at]! + (to.vertices[at]! - from.vertices[at]!) * share;
      fill(from.indices, vertices, positions, normals);
      ends(sides, from.indices, vertices, edges.getAttribute("position").array as Float32Array<ArrayBuffer>);
      for (const one of [surface, edges]) for (const what of Object.values(one.attributes)) what.needsUpdate = true;
      return placed({ mesh: from, solid: first.solid, surface, edges, sides, parts: partsBetween(first.parts, to.parts ?? [], share) }, boxOf(vertices));
    },
  };
}

export function sizeOf(box: Box3): Vector3 {
  return box.getSize(new Vector3());
}

/** The shown part's geometry, built once per mesh and released when the mesh changes. */
export function usePartGeometry(built: BuiltRevision | null): PartGeometry | null {
  const geometry = built ? partGeometry(built.mesh) : null;
  useEffect(
    () => () => {
      geometry?.surface.dispose();
      geometry?.edges.dispose();
    },
    [geometry],
  );
  return geometry;
}
