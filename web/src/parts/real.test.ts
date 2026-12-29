import { Vector3 } from "three";
import { partGeometry } from "../viewer/geometry";
import { ownPaint } from "./own";
import { driven, posesOf, type PartOfDesign } from "./pose";

const part = (name: string, more: Partial<PartOfDesign> = {}): PartOfDesign => ({ name, triangles: 1, size_mm: [1, 1, 1], lies_on: "bottom", opens: null, ...more });
const joint = (more: object) => ({ label: "x", round: [[0, 0, 0], [0, 0, 2]], from: 0, to: 90, at: 0, ...more });

const MACHINE = [
  part("Frame"),
  part("Arm", { on: "Frame", bends: joint({}) }),
  part("Gear", { on: "Frame", bends: joint({ with: "Arm", times: -2 }) }),
  part("Rack", { on: "Frame", bends: joint({ slides: true, with: "Gear", times: 0.1 }) }),
];

test("a joint takes along what it drives, one after the other", () => {
  const bent = driven(MACHINE, [0, 90, 0, 0]);
  expect(bent).toEqual([0, 90, -180, -18]);
  const poses = posesOf(MACHINE, undefined, 0, [], bent);
  const [arm, gear, rack] = [1, 2, 3].map((at) => new Vector3(1, 0, 0).applyMatrix4(poses[at]!));
  expect(arm!.toArray().map((one) => Math.round(one * 1e6) / 1e6 + 0)).toEqual([0, 1, 0]);
  expect(gear!.x).toBeCloseTo(-1);
  expect(rack!.toArray()).toEqual([1, 0, -18]); // along its line, by millimetres
});

test("parts out of a STEP file keep their colours, until somebody chooses one", () => {
  const red = part("Red", { triangles: 2, colours: [["#ff0000", 1], ["#0000ff", 1]] });
  const mesh = { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], indices: [0, 1, 2, 0, 1, 3, 1, 2, 3], parts: [red, part("Own")] };
  const tones = partGeometry(mesh).surface.getAttribute("color");
  expect([0, 3, 6].map((corner) => [tones.getX(corner), tones.getZ(corner)].map((one) => Math.round(one * 100) / 100))).toEqual([[1, 0], [0, 1], [0.75, 0.75]]);
  const paint = { hexes: ["#123456"], finish: "" as const };
  expect(ownPaint(red, paint)).toMatchObject({ hexes: ["#ff0000"], own: true });
  expect(ownPaint(red, { ...paint, chosen: true })).toBeNull();
  expect(ownPaint(part("Own"), paint)).toBeNull();
});

test("a joint follows several others, and along points", () => {
  const list = [part("Arm", { bends: joint({}) }), part("Lift", { bends: joint({ slides: true }) }), part("Wing", { bends: joint({ with: [["Arm", [[0, 0], [30, 60], [90, 60]]], ["Lift", -2]] }) }), part("Tip", { bends: joint({ with: "Wing", times: 0.5 }) })];
  expect([15, 30, 80].map((arm) => driven(list, [arm, 1, 0, 0]).slice(2))).toEqual([[28, 14], [58, 29], [58, 29]]);
  expect(driven(list, [0, 0, 0, 0])).toEqual([0, 0, 0, 0]);
});
