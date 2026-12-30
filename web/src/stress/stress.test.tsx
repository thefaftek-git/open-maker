import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Vector3 } from "three";
import type { BuiltRevision } from "../api/types";
import type { Parts } from "../parts";
import { posesOf, type PartOfDesign } from "../parts/pose";
import { Stage } from "../viewer/Stage";
import type { ViewProps } from "../viewer/View";
import { Bend } from "./bend";
import { placeOf } from "./place";
import { readTests, type Test, type Tests } from "./said";
import { StressCard } from "./StressCard";
import { readSurface } from "./surface";
import { TONES, topOf } from "./tones";
import { useStress, type Shown, type Stress } from "./useStress";
import { saysMoves, takes } from "./words";

const seen = vi.hoisted(() => ({ props: null as unknown }));
vi.mock("../viewer/View", () => ({ View: (props: unknown) => { seen.props = props; return null; } })); // jsdom has no WebGL

const TEST: Test = {
  id: 1, title: "Holding the arm down", says: "The link is pressed between its two pins.", part: "Link 2", whose: 1, material: "6061-T6 aluminum", sure: false,
  verdict: "holds", why: "The largest stress is 15.3 MPa, and 276 MPa are allowed.", force_n: 395, largest_mpa: 15.3, allowed_mpa: 276, times: 18, moves_mm: 0.005, bows_times: 29.7,
  loads: [{ at: [100, 50, 15], force: [0, 0, -395] }], holds: [{ at: [10, 50, 15], kind: "pin" }], notes: ["The thread was left out."],
};
const FAILS: Test = { ...TEST, id: 2, title: "Lifting it", verdict: "fails", sure: true, largest_mpa: 335, times: 0.829, bows_times: null, why: "335 MPa is more than the 276 MPa allowed." };
const TESTS: Tests = { version: 1, tests: [TEST, FAILS] };

/** A flat piece with four corners, 100 mm long, as the server sends it. */
function bytes({ mpa = [0, 5, 10, 15], xyz = [50, 40, 15, 150, 40, 15, 150, 60, 15, 50, 60, 15], index = [0, 1, 2, 0, 2, 3], corners = 4, triangles = 2 } = {}) {
  const move = [0, 0, 0, 0, 0, -0.005, 0, 0, -0.005, 0, 0, 0];
  const all = new ArrayBuffer(8 + 4 * 28 + 2 * 12);
  const to = new DataView(all);
  [corners, triangles].forEach((one, at) => to.setUint32(at * 4, one, true));
  [...xyz, ...mpa, ...move].forEach((one, at) => to.setFloat32(8 + at * 4, one, true));
  index.forEach((one, at) => to.setUint32(8 + 4 * 28 + at * 4, one, true));
  return all;
}
const surface = readSurface(bytes())!;
const shownOf = (test: Test): Shown => ({ key: `arm/1 ${test.id}`, test, surface, bend: new Bend(surface) });

describe("the surface of the piece", () => {
  it("is read as the server wrote it", () => {
    expect([...surface.mpa]).toEqual([0, 5, 10, 15]);
    expect([...surface.index]).toEqual([0, 1, 2, 0, 2, 3]);
    expect(surface.middle.toArray()).toEqual([100, 50, 15]);
    expect(surface.radius).toBeCloseTo(Math.hypot(50, 10));
    expect(surface.moves).toBeCloseTo(0.005);
  });

  it.each([
    ["nothing", new ArrayBuffer(4)],
    ["one that ends too soon", bytes().slice(0, -4)],
    ["one with something behind it", new Uint8Array([...new Uint8Array(bytes()), 0, 0, 0, 0]).buffer],
    ["one that says it is huge", bytes({ corners: 4_000_000_000 })],
    ["one without triangles", bytes({ triangles: 0 })],
    ["a stress that is no number", bytes({ mpa: [0, NaN, 1, 1] })],
    ["a stress below nothing", bytes({ mpa: [0, -1, 1, 1] })],
    ["a corner without an end", bytes({ xyz: [Infinity, 40, 15, 150, 40, 15, 150, 60, 15, 50, 60, 15] })],
    ["a triangle on a corner that isn't there", bytes({ index: [0, 1, 4, 0, 2, 3] })],
    ["a piece that is one point", bytes({ xyz: Array.from({ length: 12 }, () => 1) })],
  ])("refuses %s", (_, broken) => expect(readSurface(broken)).toBeNull());
});

describe("the tests", () => {
  it("are taken as they are, and there may be none", () => {
    expect(readTests({ ...TESTS, more: 1 }, 2)).toEqual(TESTS);
    expect(readTests({ version: null, tests: [] }, 2)).toEqual({ version: null, tests: [] });
  });

  it.each<[string, unknown]>([
    ["nothing", null],
    ["a part that the design doesn't have", { ...TEST, whose: 2 }],
    ["a verdict that nobody knows", { ...TEST, verdict: "perfect" }],
    ["a load that goes nowhere", { ...TEST, loads: [{ at: [1, 2], force: [0, 0, 1] }] }],
    ["a number that is a word", { ...TEST, largest_mpa: "15" }],
    ["a title that is none", { ...TEST, title: { toString: "x" } }],
  ])("are refused with %s", (_, test) => expect(() => readTests({ version: 1, tests: [test] }, 2)).toThrow("damaged"));

  it("are refused when two have the same number", () => expect(() => readTests({ version: 1, tests: [TEST, TEST] }, 2)).toThrow("damaged"));
});

describe("what it says", () => {
  it("lets the smaller number decide, and never says more than it is", () => {
    expect(takes(TEST)).toEqual({ load: "18 times this load", decides: "The material yields. It would bow out sideways at 29 times" });
    expect(takes({ times: 18, bows_times: 2.39 })).toEqual({ load: "2.3 times this load", decides: "It bows out sideways. The material would yield at 18 times" });
    expect(takes({ times: 0.999, bows_times: null })).toEqual({ load: "Only 0.99 times this load", decides: "The material yields" });
    expect(takes({ times: null, bows_times: null })).toBeNull();
  });

  it("says small movements, too", () => expect([0, 0.0002, 0.005, 1.234, 23.4].map(saysMoves)).toEqual(["Not at all", "Less than 0.001 mm", "0.005 mm", "1.2 mm", "23 mm"]));

  it("has a scale that ends at what is allowed, or at the largest stress when that is more", () => expect([TEST, FAILS, { allowed_mpa: 0, largest_mpa: 0 }].map(topOf)).toEqual([276, 335, 1]));

  it("goes from one colour to the next always darker, or at night always lighter", () => {
    const light = (hex: string) => [0.2126, 0.7152, 0.0722].reduce((sum, much, at) => sum + much * (parseInt(hex.slice(1 + at * 2, 3 + at * 2), 16) / 255) ** 2.2, 0);
    const [day, night] = [TONES.light.map(light), TONES.dark.map(light)];
    expect(day).toEqual([...day].sort((one, other) => other - one));
    expect(night).toEqual([...night].sort((one, other) => one - other));
  });
});

describe("how it bends", () => {
  it("goes from its true size to where one sees it, and tells who listens", () => {
    const bend = new Bend(surface);
    const heard = vi.fn();
    const stop = bend.listen(heard);
    expect(bend.times).toBe(1);
    bend.pull(1);
    expect(bend.times).toBe(bend.most);
    expect(bend.most * surface.moves).toBeCloseTo(0.12 * 2 * surface.radius, 0);
    stop();
    bend.pull(0);
    expect(heard).toHaveBeenCalledOnce();
  });

  it("makes nothing larger that doesn't move, or moves far already", () => expect([0, 1000].map((moves) => new Bend({ moves, radius: 50 }).most)).toEqual([1, 1]));
});

const part = (name: string, more: Partial<PartOfDesign> = {}): PartOfDesign => ({ name, triangles: 1, size_mm: [1, 1, 1], lies_on: "bottom", opens: null, colours: [["#888888", 1]], ...more });
const ARM = [part("Foot"), part("Bar", { on: "Foot", bends: { label: "Lift", round: [[0, 0, 10], [0, -1, 10]], from: 0, to: 90, at: 0 } })];

it("goes with its part when the joint is moved", () => {
  const stands = (bent: number[]) => placeOf({ test: TEST, surface }, { offset: new Vector3(1, 2, 3) }, { far: 1, shift: new Vector3(), poses: posesOf(ARM, undefined, 0, [], bent) }).toArray().map((one) => Number(one.toFixed(3)) + 0);
  expect(stands([0, 0])).toEqual([101, 18, -52]);
  expect(stands([0, 90])).toEqual([-4, 113, -52]); // 100 to the side and 5 over the axis have become 5 to the other side and 100 over it
});

describe("the card", () => {
  const card = (said: Tests | null, more: Partial<Stress> & { rests?: boolean; version?: number } = {}) => {
    const [onAsk, onClose, choose] = [vi.fn(), vi.fn(), vi.fn()];
    const test = more.test === undefined ? (said?.tests[0] ?? null) : more.test;
    const stress: Stress = { open: true, show: () => {}, said, trouble: "", choose, unseen: "", shown: test && shownOf(test), ...more, test };
    render(<StressCard stress={stress} version={more.version ?? 1} right={0} rests={more.rests ?? false} onAsk={onAsk} onClose={onClose} />);
    return { onAsk, onClose, choose, region: screen.getByRole("region", { name: "Stress test" }) };
  };

  it("lets the AI set one up when there is none, and closes with Escape", async () => {
    const { onAsk, onClose } = card({ version: null, tests: [] });
    await userEvent.click(screen.getByRole("button", { name: "Let my AI set one up" }));
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("stress test"));
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("says each verdict in words, and all numbers of the one that is open", async () => {
    const { region, choose } = card(TESTS);
    expect(screen.getByRole("button", { name: /Holding the arm down\s*Holds/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: /Lifting it\s*Gives way/ })).toHaveAttribute("aria-expanded", "false");
    for (const words of ["6061-T6 aluminum (assumed)", "18 times this load", "The material yields", "15.3 MPa", "276 MPa", "0.005 mm", "The thread was left out", "Pushes with 395 N X 0, Y 0, Z -395", "Turns on a pin", "Nothing was tested"]) expect(region).toHaveTextContent(words);
    expect(screen.getByRole("img")).toHaveAccessibleName(/from 0 to 276 MPa/);
    expect(region).not.toHaveTextContent("It came from version");
    expect(screen.queryByRole("button", { name: "Ask my AI what to do" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /Lifting it/ }));
    expect(choose).toHaveBeenLastCalledWith(2);
    await userEvent.click(screen.getByRole("button", { name: /Holding/ }));
    expect(choose).toHaveBeenLastCalledWith(null);
  });

  it("asks about one that fails, and says when it is older", async () => {
    const { region, onAsk } = card(TESTS, { test: FAILS, version: 3 });
    expect(region).toHaveTextContent("It came from version 1");
    expect(region).not.toHaveTextContent("(assumed)");
    expect(screen.getByRole("img")).toHaveAccessibleName(/from 0 to 335 MPa.*276 MPa are allowed/);
    await userEvent.click(screen.getByRole("button", { name: "Ask my AI what to do" }));
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("“Lifting it” says that Link 2 gives way. 335 MPa"));
  });

  it("doesn't ask while an AI is at work", () => {
    card(TESTS, { test: FAILS, rests: true });
    expect(screen.getByRole("button", { name: "Ask my AI what to do" })).toBeDisabled();
  });

  it("says why there is nothing, and why there is no picture", () => {
    card(null, { trouble: "These stress tests are damaged." });
    expect(screen.getByRole("status")).toHaveTextContent("damaged");
  });

  it("says how much larger the movement is drawn", () => {
    const shown = shownOf(TEST);
    card(TESTS, { shown });
    const slider = screen.getByRole("slider", { name: "Show how it bends" });
    expect(slider).toHaveAttribute("aria-valuetext", "At its true size");
    fireEvent.change(slider, { target: { value: "100" } });
    expect(shown.bend.at).toBe(1);
    expect(screen.getByText("× 2400")).toBeInTheDocument();
    expect(slider).toHaveAttribute("aria-valuetext", "2400 times as far as it really bends");
  });

  it("has no slider without a picture", () => {
    card(TESTS, { shown: null, unseen: "The picture of this test is damaged." });
    expect(screen.queryByRole("slider")).toBeNull();
    expect(screen.getByRole("status")).toHaveTextContent("damaged");
  });
});

const says = (data: unknown) => new Response(JSON.stringify({ ok: true, data, error: null }), { headers: { "Content-Type": "application/json" } });
/** What the server answers, and which addresses were asked for. */
function serves(stress: () => unknown, bin: () => Response = () => new Response(bytes())) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    asked.push(path);
    if (path.endsWith("/weight")) return says({ version: null, parts: ARM.map(() => ({ grams: 0, centre: null })), materials: [], assumed: 0, missing: [], missing_names: 0 });
    if (path.endsWith("/steps")) return says({ version: null, steps: ARM.map((_, at) => ({ do: "put", parts: [at], from: null, says: "", careful: "", needs: [] })) });
    if (path.endsWith("/parts")) return says({ parts: ARM.map(() => ({ move: [0, 0, 0], begins: 0, ends: 1, opens: null })), together: [], bed: { fits: true, says: "" } });
    return path.endsWith(".bin") ? bin() : path.endsWith("/stress") ? says(stress()) : says({});
  }));
  return asked;
}
afterEach(() => vi.unstubAllGlobals());

describe("what is asked for", () => {
  const built = { revision: "arm/1", kind: "arm" } as BuiltRevision;
  const parts = (list = ARM) => ({ list, bent: [0, 0] }) as unknown as Parts;
  const hook = () => renderHook(({ rests }) => useStress(built, parts(), rests), { initialProps: { rests: false } });

  it("is nothing before the card is open, and then the first test with its picture", async () => {
    const asked = serves(() => TESTS);
    const { result } = hook();
    expect(asked).toEqual([]);
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.shown?.test).toEqual(TEST));
    expect(asked).toEqual(["/api/designs/arm/1/stress", "/api/designs/arm/1/stress/1.bin"]);
    act(() => result.current!.choose(null));
    expect(result.current!.shown).toBeNull();
    act(() => result.current!.choose(2));
    await waitFor(() => expect(result.current!.shown?.test).toEqual(FAILS));
    act(() => result.current!.show(false));
    expect(result.current!.shown).toBeNull();
  });

  it("is asked for again when an AI is done, and the picture only when something is new", async () => {
    let now: Tests = { version: null, tests: [] };
    const asked = serves(() => now);
    const { result, rerender } = hook();
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.said?.version).toBeNull());
    now = TESTS;
    rerender({ rests: true });
    await waitFor(() => expect(result.current!.shown).not.toBeNull());
    rerender({ rests: false });
    await waitFor(() => expect(asked.filter((path) => path.endsWith("/stress"))).toHaveLength(3));
    await act(async () => {});
    expect(asked.filter((path) => path.endsWith(".bin"))).toHaveLength(1);
  });

  it("shows nothing of a damaged picture, and says so", async () => {
    serves(() => TESTS, () => new Response(bytes({ index: [0, 1, 9, 0, 2, 3] })));
    const { result } = hook();
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.unseen).toContain("damaged"));
    expect(result.current!.shown).toBeNull();
  });

  it("says what the server says when it has no picture", async () => {
    serves(() => TESTS, () => new Response(JSON.stringify({ ok: false, error: { message: "This test isn’t there any more." } }), { status: 404 }));
    const { result } = hook();
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.unseen).toContain("isn’t there any more"));
  });

  it("is there for parts that the program drew itself, and for a design in one piece", () => {
    expect(renderHook(() => useStress(built, parts(ARM.map((one) => ({ ...one, colours: [] }))), false)).result.current).not.toBeNull();
    expect(renderHook(() => useStress(built, null, false)).result.current).not.toBeNull();
    expect(renderHook(() => useStress(null, null, false)).result.current).toBeNull();
  });
});

describe("the bar", () => {
  it("has one card open at a time", async () => {
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} }); // jsdom has none
    serves(() => TESTS);
    const mesh = { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], indices: [0, 1, 2, 0, 1, 3], parts: ARM };
    const built = { revision: "arm/1", kind: "arm", mesh } as BuiltRevision;
    render(<Stage built={built} seen={built} version={1} colour={{ hexes: ["#888888"], finish: "" }} room={{ left: 0, right: 0, top: 0, bottom: 0 }} dimmed={false} area={null} facings={{}} rests={false} forSteps={{ title: "Arm", filament: () => undefined, onAsk: () => {} }} />);
    const view = () => seen.props as ViewProps;
    const cards = () => ["Stress test", "Weight", "How to put it together"].filter((name) => screen.queryByRole("region", { name }));
    const press = (name: string | RegExp) => userEvent.click(within(screen.getByRole("toolbar")).getByRole("button", { name }));
    const find = async (name: RegExp) => {
      await press("Find out");
      await press(name);
    };
    await find(/^Stress/);
    expect(cards()).toEqual(["Stress test"]);
    await waitFor(() => expect(view().stress?.test).toEqual(TEST));
    await find(/^Weight/);
    expect(cards()).toEqual(["Weight"]);
    expect(view().stress).toBeNull();
    await find(/^Stress/);
    expect(cards()).toEqual(["Stress test"]);
    await press("Put it together");
    expect(cards()).toEqual(["How to put it together"]);
    expect(view().stress).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(cards()).toEqual([]);
  });
});
