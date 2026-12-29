import { Matrix3, Matrix4, Vector3, type BufferAttribute } from "three";
import { partGeometry } from "../viewer/geometry";
import { followAll, nearestSpans, placesOf, spansOf, type Cord } from "./cords";
import { eachOf } from "./each";
import type { PartOfDesign } from "./pose";

const part = (name: string, more: Partial<PartOfDesign> = {}): PartOfDesign => ({ name, triangles: 1, size_mm: [1, 1, 1], lies_on: "bottom", opens: null, ...more });
const cord: Cord = { through: [["Frame", [0, 0, 0]], ["Frame", [10, 0, 0]], ["Lift", [20, 0, 0]]], stretches: 0 };
const lift = { label: "Lift", round: [[0, 0, 0], [0, 0, 1]], from: 0, to: 30, at: 0, slides: true };
const PARTS = [part("Frame"), part("Lift", { on: "Frame", bends: lift }), part("Cord", { cord })];

test("a cord goes along with what holds it, and stretches between two parts", () => {
  const [still, stretched] = spansOf(cord, placesOf(PARTS, [0, 10, 0]));
  expect(still!.equals(new Matrix4())).toBe(true);
  const at = (x: number, y = 0) => new Vector3(x, y, 0).applyMatrix4(stretched!).toArray().map((one) => Math.round(one * 1e4) / 1e4 + 0);
  expect(at(10)).toEqual([10, 0, 0]);
  expect(at(20)).toEqual([20, 0, 10]);
  expect(at(15)).toEqual([15, 0, 5]);
  expect(at(10, 1)).toEqual([10, 1, 0]); // as thick as before
});

test("each corner belongs to the stretch that it lies on", () => {
  expect([...nearestSpans(cord, [1, 1, 0, 12, 1, 0, 25, 0, 0], 0, 3)]).toEqual([0, 1, 1]);
});

test("on the screen only the cord's own corners move", () => {
  const mesh = { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 20, 0, 0, 20, 1, 0], indices: [0, 1, 2, 0, 1, 3, 4, 5, 0], parts: PARTS };
  const whole = partGeometry(mesh);
  const before = [...whole.surface.getAttribute("position").array];
  const each = eachOf(whole);
  followAll(PARTS, each, [0, 10, 0]);
  const its = each[2]!.surface.getAttribute("position") as BufferAttribute;
  expect([0, 1, 2].map((corner) => Math.round(its.getZ(corner)))).toEqual([10, 10, 0]);
  expect(each[2]!.own.max.z).toBeCloseTo(10);
  const [place, normal, facing] = [new Vector3(20, 0, 0), new Vector3().fromBufferAttribute(whole.surface.getAttribute("normal"), 6), new Vector3().fromBufferAttribute(each[2]!.surface.getAttribute("normal"), 0)];
  const ways = spansOf(cord, placesOf(PARTS, [0, 10, 0]));
  expect(facing.distanceTo(normal.applyNormalMatrix(new Matrix3().getNormalMatrix(ways[nearestSpans(cord, place.toArray(), 0, 1)[0]!]!)))).toBeLessThan(1e-5);
  const sent = its.version;
  followAll(PARTS, each, [0, 10, 0]);
  expect(its.version).toBe(sent); // nothing has moved it, so nothing is sent to the graphics card again
  followAll(PARTS, each, [0, 0, 0]);
  expect(Math.round(its.getZ(0))).toBe(0);
  expect([...whole.surface.getAttribute("position").array]).toEqual(before);
});
