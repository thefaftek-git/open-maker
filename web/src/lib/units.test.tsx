import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Wire } from "../steps/said";
import { saysLong, wiresToBuy } from "../steps/wires";
import { pushes, saysMoves, saysMpa, saysNewtons } from "../stress/words";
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

  it("says stresses, forces and wire to buy in the measures that go with inches", () => {
    const wire = (length: number): Wire => ({ wire: "12 AWG red", colour: null, length, from: { part: "", says: "", at: null }, through: [], to: { part: "", says: "", at: null } }) as unknown as Wire;
    expect([saysMpa(48.2), saysMpa(1200), saysNewtons(50), saysNewtons(4.448222), wiresToBuy([wire(1400)])[0]]).toEqual(["48.2 MPa", "1200 MPa", "50 N", "4.45 N", "12 AWG red: 1.4 m"]);
    act(() => setUnits("in"));
    expect([saysMpa(48.2), saysMpa(1200), saysMpa(5), saysNewtons(50), saysNewtons(4.448222), pushes(-44.48222).toFixed(2)]).toEqual(["6.99 ksi", "174 ksi", "725 psi", "11.2 lbf", "1 lbf", "-10.00"]);
    expect([wiresToBuy([wire(1400)])[0], wiresToBuy([wire(304.8)])[0], wiresToBuy([wire(310)])[0]]).toEqual(["12 AWG red: 5 ft", "12 AWG red: 1 ft", "12 AWG red: 1.5 ft"]); // never less than it takes
  });

  it("is said anew wherever somebody shows it", () => {
    const Shows = () => (useUnits(), <p>{long(50.8)}</p>);
    render(<Shows />);
    expect(screen.getByText("50.8 mm")).toBeVisible();
    act(() => setUnits("in"));
    expect(screen.getByText("2 in")).toBeVisible();
  });
});
