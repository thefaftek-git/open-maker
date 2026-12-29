import { describe, expect, it } from "vitest";
import { depthOf } from "./eye";

describe("how far the eye sees", () => {
  it("is as before with a design that fits on a printer", () => {
    expect(depthOf(0)).toEqual([1, 6000]);
    expect(depthOf(50)).toEqual([1, 6000]);
  });

  it("goes on behind a whole machine, also when cards lie beside it and one stands far back", () => {
    const radius = 783; // a robot of 1142 x 934 x 525 mm
    const [near, far] = depthOf(radius);
    expect(far).toBeGreaterThan(radius * 14 + radius * 2); // the farthest that a hand can go back, and all that lies behind the middle
    expect(near).toBeLessThan(radius * 0.6 * 0.1); // and the nearest that it can come
  });
});
