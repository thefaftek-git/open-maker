import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { saysLong } from "../steps/wires";
import { saysMoves } from "../stress/words";
import { saysGrams } from "../weight/balance";
import { heavy, long, longs, setUnits, units, useUnits } from "./units";
import { measures } from "./words";

afterEach(() => act(() => setUnits("mm")));

describe("the measure in which the page says lengths and weights", () => {
  it("is millimetres and grams until somebody chooses inches and pounds", () => {
    expect([units(), long(60), long(2.44), longs([60, 40, 2.4]), heavy(840), heavy(41_300)]).toEqual(["mm", "60 mm", "2.4 mm", "60 × 40 × 2.4 mm", "840 g", "41.3 kg"]);
    act(() => setUnits("in"));
    expect([units(), long(25.4), long(60), longs([254, 127, 2.4]), heavy(840), heavy(41_300), heavy(200)]).toEqual(["in", "1 in", "2.362 in", "10 × 5 × 0.09 in", "1.85 lb", "91.1 lb", "7.1 oz"]);
    expect(window.localStorage.getItem("open-maker.units")).toBe("in"); // and it is the same the next time
  });

  it("goes for everything that the page says by it", () => {
    expect([measures([60, 40, 2.4]), saysGrams(840), saysLong(236), saysMoves(0.25), saysMoves(0)]).toEqual(["60 × 40 × 2.4 mm", "840 g", "240 mm", "0.25 mm", "Not at all"]);
    act(() => setUnits("in"));
    expect([measures([254, 127, 2.4]), saysGrams(840), saysLong(236), saysMoves(2.54)]).toEqual(["10 × 5 × 0.09 in", "1.85 lb", "9.45 in", "0.1 in"]);
  });

  it("is said anew wherever somebody shows it", () => {
    const Shows = () => (useUnits(), <p>{long(50.8)}</p>);
    render(<Shows />);
    expect(screen.getByText("50.8 mm")).toBeVisible();
    act(() => setUnits("in"));
    expect(screen.getByText("2 in")).toBeVisible();
  });
});
