import { describe, expect, it } from "vitest";
import type { Rough } from "../api/types";
import { placed, reach } from "./sketched";

const BOX: Rough = { kind: "box", from: [0, 0, 10], to: [200, 100, 40] };
const ROD: Rough = { kind: "rod", from: [0, 0, 40], to: [0, 0, 400], d: 20 };
const BALL: Rough = { kind: "ball", from: [300, 0, 50], to: [300, 0, 50], d: 100 };

describe("a rough picture", () => {
  it("knows how far its shapes reach, with how thick they are", () => {
    expect(reach([BOX, ROD, BALL])).toEqual({ low: [-10, -50, 0], high: [350, 100, 410] });
  });

  it("stands where the design is, as large as it says", () => {
    expect(placed([BOX], { x: -5, y: 7, z: 3 })).toEqual({ shift: [-5, 7, 3], scale: 1 });
  });

  it("stands on the ground in the middle when no design is there yet, as large as the empty picture", () => {
    const { shift, scale } = placed([BOX, ROD], null);
    expect(scale).toBeCloseTo(80 / 400); // from the foot of the box to the end of the rod, with half its thickness
    expect(shift[0]).toBeCloseTo(-95 * scale);
    expect(shift[1]).toBeCloseTo(-45 * scale);
    expect(shift[2]).toBeCloseTo(-10 * scale); // its lowest point comes down to the ground
    expect(placed([], null)).toEqual({ shift: [0, 0, 0], scale: 1 });
  });
});
