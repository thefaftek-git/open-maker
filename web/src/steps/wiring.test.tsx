import { act, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BuiltRevision } from "../api/types";
import type { Parts } from "../parts";
import type { PartOfDesign } from "../parts/pose";
import { Stage } from "../viewer/Stage";
import { contrast } from "../themes/oklch";
import type { ViewProps } from "../viewer/View";
import { asText, needsOf } from "./needs";
import type { Said, Step, Wire } from "./said";
import { StepsCard } from "./StepsCard";
import { useSteps } from "./useSteps";
import { Walk } from "./walk";
import { endsOf, saysLong, tonesOf, wayOf, wiresToBuy } from "./wires";

const seen = vi.hoisted(() => ({ props: null as unknown }));
vi.mock("../viewer/View", () => ({ View: (props: unknown) => { seen.props = props; return null; } })); // jsdom has no WebGL

const step = (more: Partial<Step>): Step => ({ do: "put", parts: [0], from: null, says: "", careful: "", needs: [], ...more });
const STEPS = [step({ says: "Stand the foot on the table." }), step({ do: "slide", parts: [1], from: [0, 0, 30], says: "Slide the post in.", needs: [{ what: "Screw", size: "M3 × 12", number: 2, tool: false }] })];

/** A lamp: the battery lies in the foot, and the switch and the light sit on the post. */
const wire = (more: Partial<Wire>): Wire => ({ from: { what: "Battery +", part: "Foot", at: [5, 5, 5] }, to: { what: "Switch, in", part: "Post", at: [15, 15, 40] }, wire: "22 AWG red", colour: null, through: [[15, 15, 5]], says: "", length: 94.4, ...more });
const RED = wire({});
const ON = wire({ from: { what: "Switch, out", part: "Post", at: [15, 15, 40] }, to: { what: "Light +", part: "Post", at: [15, 15, 48] }, wire: "22 awg RED", through: [], length: 58 });
const BLACK = wire({ from: { what: "Battery −", part: "", at: null }, to: { what: "Light −", part: "Post", at: [15, 15, 48] }, wire: "22 AWG black", through: [], says: "Leave a loop so that the post can turn.", length: null });
const PLUG = wire({ from: { what: "Charger", part: "", at: null }, to: { what: "Battery box", part: "", at: null }, wire: "USB-C, 1 m", colour: "#2e86c1", through: [], length: null });
const WIRES = [RED, ON, BLACK, PLUG];

describe("the wires", () => {
  it("have their own colour, or else one for each kind of wire", () => {
    const [red, on, black, plug] = tonesOf(WIRES);
    expect([red === on, red === black, plug]).toEqual([true, false, "#2e86c1"]);
    expect(tonesOf([PLUG, RED])[1]).toBe(red); // one with a colour of its own takes none away
    expect(new Set(tonesOf(["a", "b", "c", "d", "e", "f"].map((name) => wire({ wire: name })))).size).toBe(5); // after five kinds they begin again
  });

  it("can be told from the ground by day and by night", () => {
    const three = ["#000000", "#ffffff", "#2e86c1"].map((colour) => wire({ colour })); // a black one, a white one and a blue one
    const [night, day] = [tonesOf(three, "#060b18", true), tonesOf(three, "#f3f1ea", false)];
    expect([night[1], night[2], day[0], day[2]]).toEqual(["#ffffff", "#2e86c1", "#000000", "#2e86c1"]); // what is seen stays as it was said
    expect([contrast(night[0]!, "#060b18") >= 3, contrast(day[1]!, "#f3f1ea") >= 3]).toEqual([true, true]);
    expect([night[0], day[1]].every((grey) => new Set([grey!.slice(1, 3), grey!.slice(3, 5), grey!.slice(5)]).size === 1)).toBe(true); // lighter and darker, and still without a hue
  });

  it("go from end to end through their places, and one without both ends is not drawn", () => {
    expect(wayOf(RED)).toEqual([[5, 5, 5], [15, 15, 5], [15, 15, 40]]);
    expect([wayOf(BLACK), wayOf(PLUG)]).toEqual([null, null]);
    expect([endsOf(RED).length, endsOf(BLACK), endsOf(PLUG)]).toEqual([2, [[15, 15, 48]], []]);
  });

  it("say what to cut in whole centimetres, and what to buy in tenths of a metre", () => {
    expect([94.4, 100, 1234].map(saysLong)).toEqual(["100 mm", "100 mm", "1240 mm"]);
    expect(wiresToBuy(WIRES)).toEqual(["22 AWG red: 0.2 m", "22 AWG black", "USB-C, 1 m"]); // 94.4 mm and 58 mm of the same wire
    expect(wiresToBuy([wire({ length: 1400 }), wire({ length: null }), PLUG, PLUG])).toEqual(["22 AWG red: 1.4 m, and 1 more without a length", "2 × USB-C, 1 m"]);
    expect(wiresToBuy([wire({ length: 700.2 }), wire({ length: 700.2 }), wire({ wire: "Hose", length: 1401 })])).toEqual(["22 AWG red: 1.4 m", "Hose: 1.5 m"]);
  });

  it("stand in the list of what one needs, after what the steps take", () => {
    const groups = needsOf(STEPS, [{ name: "Foot" }], () => undefined, WIRES);
    expect(groups[0]).toEqual(["To buy", ["2 × Screw, M3 × 12", "22 AWG red: 0.2 m", "22 AWG black", "USB-C, 1 m"]]);
    expect(asText("Lamp", 1, groups)).toContain("2 × Screw, M3 × 12\n22 AWG red: 0.2 m\n");
    expect(needsOf([step({})], [{ name: "Foot" }], () => undefined, [PLUG]).map(([says]) => says)).toEqual(["To buy", "To print"]);
  });
});

describe("looking at the wires", () => {
  it("lets all of the design stand there, and going to a step puts them away", () => {
    const walk = new Walk([...STEPS, step({ parts: [2], from: [9, 0, 0] })], false);
    const told = vi.fn();
    walk.listen(told);
    walk.enter();
    walk.light(1);
    expect([walk.wired, walk.glows]).toEqual([false, null]); // nothing is lit while they aren't there
    walk.wire(true);
    walk.light(1);
    expect([walk.at, walk.wired, walk.glows]).toEqual([3, true, 1]);
    for (const away of [() => walk.go(2), () => walk.pull(1.5), () => walk.play(), () => walk.onward(-1), () => walk.leave(), () => walk.wire(false)]) {
      walk.wire(true);
      walk.light(0);
      told.mockClear();
      away();
      expect([walk.wired, walk.glows, told.mock.calls.length > 0]).toEqual([false, null, true]);
    }
    walk.wire(true);
    walk.wire(false);
    expect(walk.at).toBe(3); // it stays whole
    walk.stop();
  });
});

describe("the wiring in the list", () => {
  const card = (wiring?: Wire[]) => {
    const walk = new Walk(STEPS, true);
    render(<StepsCard steps={{ open: true, show: vi.fn(), said: { steps: STEPS, version: 3, ...(wiring ? { wiring } : {}) }, trouble: "", version: 3, names: ["Foot", "Post"], walk, parts: {} as Parts, wired: null }} right={0} rests={false} onClose={vi.fn()} title="Lamp" filament={() => undefined} onAsk={vi.fn()} />);
    return walk;
  };
  const title = () => screen.getByRole("button", { name: /^Wiring/ });
  const row = (name: RegExp) => screen.getByRole("button", { name });

  it("isn't there when nobody has said one", () => {
    card();
    expect(screen.queryByRole("button", { name: /^Wiring/ })).toBeNull();
    card([]);
    expect(screen.queryByRole("button", { name: /^Wiring/ })).toBeNull();
  });

  it("comes after the last step, and opens with a press", async () => {
    const walk = card(WIRES);
    expect(title()).toHaveTextContent("Wiring4 wires");
    expect(title()).toHaveAttribute("aria-expanded", "false");
    expect(title().compareDocumentPosition(row(/Slide the post in/)) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy();
    expect(row(/Stand the foot/)).toHaveAttribute("aria-current", "step");
    await userEvent.click(title());
    expect([title().getAttribute("aria-expanded"), walk.wired, walk.at]).toEqual(["true", true, 2]);
    expect(screen.queryByRole("button", { current: "step" })).toBeNull(); // no step is the one of the moment
    expect(row(/Battery \+ → Switch, in/)).toHaveTextContent("Battery + → Switch, in22 AWG red · 100 mm · Foot to Post");
    expect(row(/Switch, out/)).toHaveTextContent("22 awg RED · 60 mm · Post");
    expect(row(/Battery − → Light −/)).toHaveTextContent("22 AWG black · length not known · Post Leave a loop so that the post can turn.");
    expect(row(/Charger → Battery box/)).toHaveTextContent("Charger → Battery boxUSB-C, 1 m · length not known");
    expect(screen.getByText(/This is no circuit diagram/)).toBeVisible();

    await userEvent.click(row(/Slide the post in/)); // a step is looked at again
    expect([title().getAttribute("aria-expanded"), walk.wired, screen.queryByRole("button", { name: /Charger/ })]).toEqual(["false", false, null]);
    await userEvent.click(title());
    await userEvent.click(title());
    expect([title().getAttribute("aria-expanded"), walk.wired, walk.at]).toEqual(["false", false, 2]);
    walk.stop();
  });

  it("lights the wire of the row that the pointer is on, and a press keeps it lit", async () => {
    const user = userEvent.setup();
    const walk = card(WIRES);
    await user.click(title());
    await user.hover(row(/Switch, out/));
    expect([walk.glows, row(/Switch, out/).dataset.lit]).toEqual([1, "true"]);
    await user.unhover(row(/Switch, out/));
    expect([walk.glows, row(/Switch, out/).dataset.lit]).toEqual([null, undefined]);
    await user.click(row(/Battery \+/));
    await user.hover(row(/Charger/));
    expect(walk.glows).toBe(3);
    await user.unhover(row(/Charger/));
    expect([walk.glows, row(/Battery \+/).getAttribute("aria-pressed")]).toEqual([0, "true"]);
    await user.click(row(/Battery \+/)); // and another press lets it go
    await user.unhover(row(/Battery \+/));
    expect([walk.glows, row(/Battery \+/).getAttribute("aria-pressed")]).toEqual([null, "false"]);
    await user.click(row(/Battery \+/));
    await user.click(title());
    await user.click(title());
    expect([walk.glows, row(/Battery \+/).getAttribute("aria-pressed")]).toEqual([null, "false"]); // opened again, nothing is held
    walk.stop();
  });

  it("goes with the keyboard alone", async () => {
    const user = userEvent.setup();
    const walk = card(WIRES);
    title().focus();
    await user.keyboard("{Enter}");
    expect(walk.wired).toBe(true);
    await user.tab();
    expect([document.activeElement, walk.glows]).toEqual([row(/Battery \+/), 0]);
    await user.tab();
    expect(walk.glows).toBe(1);
    await user.keyboard(" ");
    await user.tab();
    await user.tab();
    await user.tab();
    expect([walk.glows, row(/Switch, out/).getAttribute("aria-pressed")]).toEqual([1, "true"]); // it stays lit when one goes on
    walk.stop();
  });

  it("gives its lengths to what one needs", async () => {
    card(WIRES).stop();
    await userEvent.click(screen.getByRole("button", { name: "What you need" }));
    expect(screen.getByText("22 AWG red: 0.2 m")).toBeVisible();
    expect(screen.queryByRole("button", { name: /^Wiring/ })).toBeNull();
  });
});

const part = (name: string): PartOfDesign => ({ name, triangles: 1, size_mm: [1, 1, 1], lies_on: "bottom", opens: null, colours: [] });
const LAMP = [part("Foot"), part("Post")];
const mesh = { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], indices: [0, 1, 2, 0, 1, 3], parts: LAMP };
const built = { revision: "lamp/1", kind: "lamp", mesh, of: { design: "lamp", number: 1, mesh, sizes: {}, schema: {} } } as unknown as BuiltRevision;
const says = (data: unknown) => new Response(JSON.stringify({ ok: true, data, error: null }), { headers: { "Content-Type": "application/json" } });
const serves = (said: Said) => vi.stubGlobal("fetch", vi.fn(async (path: string) => {
  if (path.endsWith("/steps")) return says(said);
  if (path.endsWith("/parts")) return says({ parts: LAMP.map(() => ({ move: [0, 0, 5], begins: 0, ends: 1, opens: null })), together: [], bed: { fits: true, says: "" } });
  return says({});
}));
afterEach(() => vi.unstubAllGlobals());

describe("the wiring of the open design", () => {
  const parts = { list: LAMP, bent: [0, 0], apart: 0 } as unknown as Parts;

  it("is given to the 3D view only while the steps are open, and only if there are wires", async () => {
    serves({ version: 1, steps: STEPS, wiring: WIRES });
    const { result, unmount } = renderHook(() => useSteps(built, parts, false));
    expect(result.current!.wired).toBeNull();
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.wired).toEqual({ wires: WIRES, walk: result.current!.walk }));
    const before = result.current!.wired;
    act(() => result.current!.walk!.wire(true));
    expect(result.current!.wired).toBe(before); // nothing new for the view when they are looked at: it listens by itself
    act(() => result.current!.show(false));
    expect(result.current!.wired).toBeNull();
    unmount();

    serves({ version: 1, steps: STEPS });
    const without = renderHook(() => useSteps(built, parts, false));
    act(() => without.result.current!.show(true));
    await waitFor(() => expect(without.result.current!.walk).not.toBeNull());
    expect(without.result.current!.wired).toBeNull();
    without.unmount();
  });
});

describe("the wiring under the design", () => {
  beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} })); // jsdom has none
  const view = () => seen.props as ViewProps;
  const show = () => render(<Stage built={built} seen={built} version={1} colour={{ hexes: ["#888888"], finish: "" }} room={{ left: 0, right: 0, top: 0, bottom: 0 }} dimmed={false} area={null} facings={{}} rests={false} forSteps={{ title: "Lamp", filament: () => undefined, onAsk: () => {} }} />);

  it("is drawn while its list is open, with the design whole and its joints at rest", async () => {
    serves({ version: 1, steps: STEPS, wiring: WIRES });
    show();
    expect(view().wired).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Put it together" }));
    const list = within(await screen.findByRole("region", { name: "How to put it together" }));
    await userEvent.click(await list.findByRole("button", { name: /^Wiring/ }));
    const { wires, walk } = view().wired!;
    expect([wires, walk.wired, walk.at, view().parts?.walk]).toEqual([WIRES, true, 2, walk]);
    expect([view().parts?.apart, view().cut, view().stress, view().trial]).toEqual([0, null, null, null]);
    await userEvent.hover(list.getByRole("button", { name: /Switch, out/ }));
    expect(walk.glows).toBe(1);
    await userEvent.click(screen.getByRole("button", { name: "One step back" }));
    expect([walk.wired, list.queryByRole("button", { name: /Switch, out/ })]).toEqual([false, null]);
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(view().wired).toBeNull();
  });
});
