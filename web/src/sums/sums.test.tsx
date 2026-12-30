import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect } from "react";
import type { BuiltRevision } from "../api/types";
import type { PartOfDesign } from "../parts/pose";
import { Stage } from "../viewer/Stage";
import CASES from "./cases.json";
import { plotOf } from "./plot";
import { isTree, reckon, reckonAll, type Tree, type Values, type Why } from "./reckon";
import { readSums, type Sum, type SumsSaid } from "./said";
import { SumsCard } from "./SumsCard";
import { useSums } from "./useSums";
import { figure, figuresOf, judged, onStop, saysValue, startOf, verdictOf } from "./words";

vi.mock("../viewer/View", () => ({ View: () => null })); // jsdom has no WebGL

/** The server reckons the same trees (`open_maker/sums/formula.py`), and its own test reads this very file. */
const cases = CASES as unknown as { says: string; formula: string; tree: Tree; inputs: Values; knows?: string[]; gives: number | Why }[];

const ARM: Sum = {
  id: 1, title: "Motor for the arm", says: "How much torque does the motor of the arm need?",
  inputs: [
    { name: "load", label: "Load at the end", value: 2, min: 0, max: 10, step: 0.1, unit: "kg" },
    { name: "arm", label: "Length of the arm", value: 300, min: 50, max: 800, step: 10, unit: "mm" },
    { name: "ratio", label: "Gear ratio", value: 4, min: 0, max: 20, step: 1, unit: "" },
  ],
  results: [
    { name: "joint", label: "Torque at the joint", formula: "load * 9.81 * arm / 1000", tree: ["/", ["*", ["*", "load", 9.81], "arm"], 1000], unit: "N·m", digits: 2, good: null },
    { name: "motor", label: "Torque at the motor", formula: "joint / ratio", tree: ["/", "joint", "ratio"], unit: "N·m", digits: null, good: { min: null, max: 1.2 } },
    { name: "spare", label: "Times what it needs", formula: "1.2 / motor", tree: ["/", 1.2, "motor"], unit: "", digits: null, good: { min: 2, max: null } },
  ],
  plot: { x: "load", y: ["joint", "motor"] },
  notes: ["The 1.2 N·m of the motor are a guess."],
};
const LID: Sum = { id: 2, title: "Weight of the lid", says: "How heavy is the lid?", inputs: [{ name: "thick", label: "Thickness", value: 3, min: 1, max: 10, step: 0.5, unit: "mm" }], results: [{ name: "grams", label: "Weight", formula: "thick * 12.4", tree: ["*", "thick", 12.4], unit: "g", digits: 0, good: null }], plot: null, notes: [] };
const SAID: SumsSaid = { version: 1, sums: [ARM, LID] };

describe("a formula as a tree", () => {
  it.each(cases)("comes to the same as on the server: $says", ({ tree, inputs, knows, gives }) => {
    expect(isTree(tree, new Set([...Object.keys(inputs), ...(knows ?? [])]))).toBe(true);
    const found = reckon(tree, inputs);
    if (typeof gives === "string") return expect(found).toBe(gives);
    expect(Math.abs((found as number) - gives)).toBeLessThanOrEqual(1e-12 * Math.max(1, Math.abs(gives)));
    expect(Object.is(found, -0)).toBe(false); // a nought has no sign
  });

  it.each<[string, unknown]>([
    ["nothing", null],
    ["a text to run", "alert(1)"],
    ["a name that nobody gave", "weight"],
    ["something that nobody does", ["eval", "load"]],
    ["what every object can do", ["constructor", "load"]],
    ["what every object can do, with nothing", ["toString"]],
    ["a root of two numbers", ["sqrt", 1, 2]],
    ["a sum of one number", ["+", 1]],
    ["an if without its other side", ["if", 1, 2]],
    ["the smallest of nine", ["min", 1, 2, 3, 4, 5, 6, 7, 8, 9]],
    ["a number without an end", ["+", 1, Infinity]],
    ["a number that is none", ["+", 1, NaN]],
    ["a number as a word", ["+", 1, "2"]],
    ["a list without what is done", [1, 2]],
    ["an empty list", []],
    ["an object", { "+": [1, 2] }],
    ["one inside another forty times", Array.from({ length: 40 }).reduce<unknown>((inner) => ["neg", inner], "load")],
    ["one with more than two hundred knots", ["+", ...[0, 1].map(() => Array.from({ length: 7 }).reduce<unknown>((inner) => ["max", inner, inner], 1))]],
  ])("is refused with %s", (_, tree) => expect(isTree(tree, new Set(["load"]))).toBe(false));

  it("may be as deep as the server lets it", () => expect(isTree(Array.from({ length: 39 }).reduce<unknown>((inner) => ["neg", inner], "load"), new Set(["load"]))).toBe(true));

  it("uses the results before it, and one without a number takes the later ones along", () => {
    expect(reckonAll(ARM.results, { load: 2, arm: 300, ratio: 4 }).map((found) => Number((found as number).toFixed(4)))).toEqual([5.886, 1.4715, 0.8155]);
    expect(reckonAll(ARM.results, { load: 2, arm: 300, ratio: 0 }).slice(1)).toEqual(["divided", "needs"]);
    expect(reckonAll(ARM.results, { load: 0, arm: 300, ratio: 4 })).toEqual([0, 0, "divided"]);
    expect(reckon("toString", {})).toBe("needs"); // a name is looked up among the numbers, and nowhere else
  });
});

describe("the calculators", () => {
  it("are taken as they are, and there may be none", () => {
    expect(readSums({ ...SAID, more: 1 })).toEqual(SAID);
    expect(readSums({ version: null, sums: [] })).toEqual({ version: null, sums: [] });
  });

  const result = (more: object) => ({ ...ARM, results: [{ ...ARM.results[0], ...more }], plot: null });
  const input = (more: object) => ({ ...ARM, inputs: [{ ...ARM.inputs[0], ...more }, ...ARM.inputs.slice(1)] });
  it.each<[string, unknown]>([
    ["nothing", null],
    ["a title that is none", { ...ARM, title: 7 }],
    ["no inputs", { ...ARM, inputs: [] }],
    ["nine inputs", { ...ARM, inputs: Array.from({ length: 9 }, (_, at) => ({ ...ARM.inputs[0], name: `load${at}` })), results: ARM.results.slice(0, 0) }],
    ["no results", { ...ARM, results: [], plot: null }],
    ["a slider that begins past its end", input({ value: 11 })],
    ["a slider from nowhere to nowhere", input({ min: 10 })],
    ["a slider without steps", input({ step: 0 })],
    ["a number that is a word", input({ value: "2" })],
    ["a name that is no name", input({ name: "__proto__" })],
    ["two with the same name", input({ name: "arm" })],
    ["a result with the name of an input", result({ name: "load" })],
    ["a formula as a text alone", result({ tree: "load * 2" })],
    ["a formula that does what nobody knows", result({ tree: ["eval", "load"] })],
    ["a formula that uses a later result", result({ tree: ["*", "motor", 2] })],
    ["digits that are a word", result({ digits: "2" })],
    ["too many digits", result({ digits: 7 })],
    ["a limit that is a word", result({ good: { min: "2", max: null } })],
    ["a plot over a result", { ...ARM, plot: { x: "joint", y: ["motor"] } }],
    ["a plot of an input", { ...ARM, plot: { x: "load", y: ["arm"] } }],
    ["a plot of nothing", { ...ARM, plot: { x: "load", y: [] } }],
    ["notes that are none", { ...ARM, notes: "none" }],
  ])("are refused with %s", (_, sum) => expect(() => readSums({ version: 1, sums: [sum] })).toThrow("damaged"));

  it("are refused when two have the same number, or when there are too many", () => {
    expect(() => readSums({ version: 1, sums: [ARM, ARM] })).toThrow("damaged");
    expect(() => readSums({ version: 1, sums: Array.from({ length: 13 }, (_, id) => ({ ...ARM, id })) })).toThrow("damaged");
  });
});

describe("what it says", () => {
  it("writes a figure with the digits that were asked for, or with three telling ones", () => {
    expect([figure(5.886, 2), figure(1.4715, null), figure(0.000123456, null), figure(1234.5, null), figure(-0.001, 2), figure(12, 0), figure(-4.5, null)]).toEqual(["5.89", "1.47", "0.000123", "1235", "0.00", "12", "-4.5"]);
  });

  it("knows where a number is good, and says in words where it isn't", () => {
    const [joint, motor, spare] = ARM.results as [Sum["results"][0], Sum["results"][0], Sum["results"][0]];
    expect([judged(joint, 99), judged(motor, 1.2), judged(motor, 1.21), judged(spare, 1.9), judged(spare, 2), judged({ good: { min: null, max: null } }, 1)]).toEqual([null, "fine", "high", "low", "fine", null]);
    const figures = figuresOf(ARM, startOf(ARM));
    expect(figures.map(({ warns }) => warns)).toEqual(["", "More than 1.2 N·m, the most that is good", "Less than 2, the least that is good"]);
    expect(verdictOf(figures)).toEqual(["Look at it", "look", "warns"]);
    expect(verdictOf(figuresOf(ARM, { load: 2, arm: 300, ratio: 10 }))).toEqual(["Fine", "good", "fine"]);
    expect(verdictOf(figuresOf(LID, startOf(LID)))).toBeNull();
    expect(figuresOf(ARM, { load: 2, arm: 300, ratio: 0 }).map(({ warns }) => warns).slice(1)).toEqual(["No number here: it would divide by nothing", "No number here: it needs one from above"]);
  });

  it("keeps a slider on its stops and between its ends, without the dust of reckoning", () => {
    const load = ARM.inputs[0]!;
    expect([onStop(0.1 + 0.2, load), onStop(2.37, load), onStop(-3, load), onStop(99, load), onStop(-0.01, load)]).toEqual([0.3, 2.4, 0, 10, 0]);
    expect([saysValue(0.1 + 0.2), saysValue(300), saysValue(-0), saysValue(0.000001)]).toEqual(["0.3", "300", "0", "0.000001"]);
  });
});

describe("the picture", () => {
  it("has a line for each result over the whole way of the slider, and a mark where it stands", () => {
    const plot = plotOf(ARM, startOf(ARM))!;
    expect([plot.x.name, plot.lines.map(({ result }) => result.name), plot.low]).toEqual(["load", ["joint", "motor"], 0]);
    expect(plot.high).toBeCloseTo(29.43);
    expect(plot.lines[0]!.d).toMatch(/^M6 114(L[\d.]+ [\d.]+){55}L274 6$/); // from the bottom at the left to the top at the right
    expect(plot.mark).toBeCloseTo(6 + 268 * 0.2);
    expect(plot.lines[0]!.here![1]).toBeCloseTo(114 - 108 * (5.886 / 29.43));
    expect(plot.limits).toEqual([{ y: expect.closeTo(114 - 108 * (1.2 / 29.43), 5) as number, value: 1.2 }]); // where the motor has enough
  });

  it("leaves a gap where there is no number, and is nothing when there is none anywhere", () => {
    const root: Sum = { ...LID, results: [{ ...LID.results[0]!, tree: ["sqrt", ["-", "thick", 5.5]] }], plot: { x: "thick", y: ["grams"] } };
    const plot = plotOf(root, startOf(root))!;
    expect(plot.lines[0]!.d.match(/M/g)).toHaveLength(1);
    expect(plot.lines[0]!.d).toMatch(/^M[\d.]+ 114L.*L274 6$/);
    expect(plot.lines[0]!.d).toMatch(/^M140 114L/); // it begins in the middle, where the root is of nothing
    expect(plot.lines[0]!.here).toBeNull();
    const split: Sum = { ...root, results: [{ ...root.results[0]!, tree: ["/", 1, ["-", "thick", 5.5]] }] };
    expect(plotOf(split, startOf(split))!.lines[0]!.d.match(/M/g)).toHaveLength(2);
    expect(plotOf({ ...root, results: [{ ...root.results[0]!, tree: ["sqrt", ["-", 0, "thick"]] }] }, startOf(root))).toBeNull();
    expect(plotOf(LID, startOf(LID))).toBeNull();
  });

  it("leaves out what is good when that lies far from the lines, and gives a flat line some room", () => {
    const far: Sum = { ...LID, results: [{ ...LID.results[0]!, good: { min: null, max: 5000 } }], plot: { x: "thick", y: ["grams"] } };
    expect(plotOf(far, startOf(far))!.limits).toEqual([]);
    const flat: Sum = { ...far, results: [{ ...far.results[0]!, tree: 7 }] };
    expect([plotOf(flat, startOf(flat))!.low, plotOf(flat, startOf(flat))!.high]).toEqual([3.5, 10.5]);
  });
});

const says = (data: unknown) => new Response(JSON.stringify({ ok: true, data, error: null }), { headers: { "Content-Type": "application/json" } });
const part = (name: string, more: Partial<PartOfDesign> = {}): PartOfDesign => ({ name, triangles: 1, size_mm: [1, 1, 1], lies_on: "bottom", opens: null, colours: [["#888888", 1]], ...more });
const PARTS = [part("Foot"), part("Bar", { on: "Foot" })];
/** What the server answers, and which addresses were asked for. */
function serves(sums: () => unknown) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    asked.push(path);
    if (path.endsWith("/weight")) return says({ version: null, parts: PARTS.map(() => ({ grams: 0, centre: null })), materials: [], assumed: 0, missing: [], missing_names: 0 });
    if (path.endsWith("/steps")) return says({ version: null, steps: PARTS.map((_, at) => ({ do: "put", parts: [at], from: null, says: "", careful: "", needs: [] })) });
    if (path.endsWith("/parts")) return says({ parts: PARTS.map(() => ({ move: [0, 0, 0], begins: 0, ends: 1, opens: null })), together: [], bed: { fits: true, says: "" } });
    if (path.endsWith("/stress")) return says({ version: null, tests: [] });
    if (path.endsWith("/trials")) return says({ version: null, trials: [] });
    return path.endsWith("/sums") ? says(sums()) : says({});
  }));
  return asked;
}
afterEach(() => vi.unstubAllGlobals());
const BUILT = { revision: "arm/1", kind: "arm" } as BuiltRevision;

describe("what is asked for", () => {
  const hook = (built = BUILT) => renderHook(({ rests }) => useSums(built, rests), { initialProps: { rests: false } });

  it("is asked for at once, so that the bar knows whether there are any", async () => {
    const asked = serves(() => SAID);
    const { result } = hook();
    expect([result.current!.said, result.current!.any, result.current!.open]).toEqual([null, false, false]);
    await waitFor(() => expect(result.current!.any).toBe(true));
    expect(asked).toEqual(["/api/designs/arm/1/sums"]);
    act(() => result.current!.show(true));
    expect([result.current!.open, result.current!.sum]).toEqual([true, ARM]);
    act(() => result.current!.choose(2));
    expect(result.current!.sum).toEqual(LID);
    act(() => result.current!.choose(null));
    expect(result.current!.sum).toBeNull();
    expect(asked).toHaveLength(1);
  });

  it("leaves the sliders where they are when an AI is done, unless it has set that one up anew", async () => {
    let now: SumsSaid = SAID;
    const asked = serves(() => now);
    const { result, rerender } = hook();
    await waitFor(() => expect(result.current!.sum).toEqual(ARM));
    const [arm, lid] = result.current!.said!.sums as [Sum, Sum];
    act(() => result.current!.move(arm, "load", 5));
    act(() => result.current!.move(arm, "ratio", 10));
    act(() => result.current!.move(lid, "thick", 4));
    expect([result.current!.values(arm), result.current!.values(lid)]).toEqual([{ load: 5, arm: 300, ratio: 10 }, { thick: 4 }]);
    now = { version: 1, sums: [ARM, { ...LID, says: "How heavy is the lid now?" }] };
    rerender({ rests: true });
    rerender({ rests: false });
    await waitFor(() => expect(result.current!.said!.sums[1]!.says).toContain("now"));
    expect(asked).toHaveLength(3);
    expect(result.current!.said!.sums[0]).toBe(arm);
    expect([result.current!.values(arm), result.current!.values(result.current!.said!.sums[1]!)]).toEqual([{ load: 5, arm: 300, ratio: 10 }, { thick: 3 }]);
    act(() => result.current!.reset(arm));
    expect(result.current!.values(arm)).toEqual({ load: 2, arm: 300, ratio: 4 });
  });

  it("says what is wrong when they are damaged, and is nothing without a design", async () => {
    serves(() => ({ version: 1, sums: [{ ...ARM, results: [{ ...ARM.results[0], tree: ["eval", "load"] }] }] }));
    const { result } = hook();
    await waitFor(() => expect(result.current!.trouble).toContain("damaged"));
    expect([result.current!.said, result.current!.any]).toEqual([null, false]);
    expect(renderHook(() => useSums(null, false)).result.current).toBeNull();
  });
});

describe("the card", () => {
  function Shown({ onAsk, onClose, rests, version }: { onAsk: (wish: string) => void; onClose: () => void; rests: boolean; version: number }) {
    const sums = useSums(BUILT, rests);
    const show = sums?.show;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once
    useEffect(() => show?.(true), []);
    return sums?.open ? <SumsCard sums={sums} version={version} right={0} rests={rests} onAsk={onAsk} onClose={onClose} /> : null;
  }
  const card = async (said: unknown, { rests = false, version = 1 } = {}) => {
    serves(() => said);
    const [onAsk, onClose] = [vi.fn(), vi.fn()];
    render(<Shown onAsk={onAsk} onClose={onClose} rests={rests} version={version} />);
    const region = await screen.findByRole("region", { name: "Work it out" });
    await waitFor(() => expect(screen.queryByText("Looking for calculators")).toBeNull());
    return { onAsk, onClose, region };
  };
  const slider = (name: string) => screen.getByRole("slider", { name: `${name}, slider` });
  const field = (name: string) => screen.getByRole("textbox", { name });
  const figures = () => screen.getAllByRole("listitem").filter((one) => one.parentElement?.className === "figures").map((one) => one.textContent);

  it("lets the AI set one up when there is none, and closes with Escape", async () => {
    const { onAsk, onClose } = await card({ version: null, sums: [] });
    await userEvent.click(screen.getByRole("button", { name: "Let my AI set one up" }));
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("calculator"));
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("shows the question, a slider and a field for each number, and the figures with their units", async () => {
    const { region } = await card(SAID);
    expect(screen.getByRole("button", { name: /Motor for the arm\s*Look at it/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "Weight of the lid" })).toHaveAttribute("aria-expanded", "false");
    expect(region).toHaveTextContent("How much torque does the motor of the arm need?");
    expect([slider("Load at the end"), slider("Length of the arm"), slider("Gear ratio")].map((one) => [one.getAttribute("min"), one.getAttribute("max"), one.getAttribute("step"), one.getAttribute("aria-valuetext")])).toEqual([["0", "10", "0.1", "2 kg"], ["50", "800", "10", "300 mm"], ["0", "20", "1", "4"]]);
    expect([field("Load at the end"), field("Length of the arm"), field("Gear ratio")].map((one) => (one as HTMLInputElement).value)).toEqual(["2", "300", "4"]);
    expect(figures()).toEqual(["Torque at the joint5.89 N·m", "Torque at the motor1.47 N·m More than 1.2 N·m, the most that is good", "Times what it needs0.815 Less than 2, the least that is good"]);
    for (const words of ["The 1.2 N·m of the motor are a guess.", "Torque at the motor = joint / ratio", "ratio is Gear ratio", "Nothing was measured"]) expect(region).toHaveTextContent(words);
    expect(region).not.toHaveTextContent("It was set up for version");
    expect(screen.getByRole("button", { name: "Start values" })).toBeDisabled();
  });

  it("works the figures out anew as a slider moves, and goes back to the start values", async () => {
    await card(SAID);
    fireEvent.change(slider("Gear ratio"), { target: { value: "10" } });
    expect(figures()).toEqual(["Torque at the joint5.89 N·m", "Torque at the motor0.589 N·m", "Times what it needs2.04"]);
    expect(screen.getByRole("button", { name: /Motor for the arm\s*Fine/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask my AI what to do" })).toBeNull();
    fireEvent.change(slider("Load at the end"), { target: { value: "3.3000000000000003" } });
    expect((field("Load at the end") as HTMLInputElement).value).toBe("3.3");
    fireEvent.change(slider("Gear ratio"), { target: { value: "0" } });
    expect(figures().slice(1)).toEqual(["Torque at the motor– No number here: it would divide by nothing", "Times what it needs– No number here: it needs one from above"]);
    await userEvent.click(screen.getByRole("button", { name: "Start values" }));
    expect([slider("Load at the end"), slider("Gear ratio")].map((one) => (one as HTMLInputElement).value)).toEqual(["2", "4"]);
    expect(figures()[1]).toContain("1.47");
  });

  it("takes a typed number, also between two stops, and never past the ends of the slider", async () => {
    await card(SAID);
    const load = field("Load at the end") as HTMLInputElement;
    await userEvent.clear(load);
    await userEvent.type(load, "2,55");
    expect(figures()[0]).toBe("Torque at the joint7.50 N·m"); // while one types
    await userEvent.type(load, "5{Enter}");
    expect([load.value, figures()[0]]).toEqual(["2.555", "Torque at the joint7.52 N·m"]);
    await userEvent.clear(load);
    await userEvent.type(load, "12{Enter}");
    expect([load.value, screen.getAllByRole("status").map((one) => one.textContent).join("")]).toEqual(["10", "Most"]);
    await userEvent.clear(load);
    await userEvent.type(load, "abc");
    await userEvent.tab();
    expect(load.value).toBe("10"); // what is no number changes nothing
  });

  it("steps with the arrow keys in the field, and Escape there takes back what was typed and leaves the card open", async () => {
    const { onClose } = await card(SAID);
    const load = field("Load at the end") as HTMLInputElement;
    load.focus();
    await userEvent.keyboard("{ArrowUp}{ArrowUp}{ArrowDown}");
    expect(load.value).toBe("2.1");
    await userEvent.keyboard("{Shift>}{ArrowUp}{/Shift}");
    expect(load.value).toBe("3.1");
    await userEvent.type(load, "77");
    await userEvent.keyboard("{Escape}");
    expect([load.value, onClose.mock.calls.length]).toEqual(["3.1", 0]);
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("draws the picture, and says in words what it shows", async () => {
    const { region } = await card(SAID);
    expect(screen.getByRole("img")).toHaveAccessibleName("Torque at the joint, Torque at the motor for Load at the end from 0 kg to 10 kg. The picture goes from 0.00 N·m to 29.43 N·m.");
    expect(region).toHaveTextContent("How they change with Load at the end");
    expect(region).toHaveTextContent("What is good ends at 1.20 N·m");
    expect(region.querySelectorAll("svg[role=img] path.line")).toHaveLength(2);
    const mark = () => region.querySelector("svg[role=img] path.mark")!.getAttribute("d");
    expect(mark()).toBe("M59.6 0V120");
    fireEvent.change(slider("Load at the end"), { target: { value: "10" } });
    expect(mark()).toBe("M274 0V120");
    await userEvent.click(screen.getByRole("button", { name: "Weight of the lid" }));
    expect(screen.queryByRole("img")).toBeNull();
    expect(figures()).toEqual(["Weight37 g"]);
  });

  it("asks the AI about what is outside of what is good, with the numbers as they stand", async () => {
    const { onAsk } = await card(SAID);
    fireEvent.change(slider("Load at the end"), { target: { value: "4" } });
    await userEvent.click(screen.getByRole("button", { name: "Ask my AI what to do" }));
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("In the calculator “Motor for the arm”, with Load at the end 4 kg, Length of the arm 300 mm, Gear ratio 4: Torque at the motor is 2.94 N·m: More than 1.2 N·m, the most that is good. Times what it needs is 0.408: Less than 2"));
  });

  it("doesn't ask while an AI is at work, and says when it is older", async () => {
    const { region } = await card(SAID, { rests: true, version: 3 });
    expect(screen.getByRole("button", { name: "Ask my AI what to do" })).toBeDisabled();
    expect(region).toHaveTextContent("It was set up for version 1");
  });

  it("says why there is nothing", async () => {
    await card({ version: 1, sums: [{ ...ARM, inputs: [] }] });
    expect(screen.getByRole("status")).toHaveTextContent("damaged");
  });
});

describe("the bar", () => {
  beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} })); // jsdom has none
  const mesh = (parts: PartOfDesign[]) => ({ vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], indices: [0, 1, 2, 0, 1, 3], parts });
  const show = (parts: PartOfDesign[], rests = false) => {
    const built = { ...BUILT, mesh: mesh(parts) } as BuiltRevision;
    return <Stage built={built} seen={built} version={1} colour={{ hexes: ["#888888"], finish: "" }} room={{ left: 0, right: 0, top: 0, bottom: 0 }} dimmed={false} area={null} facings={{}} rests={rests} forSteps={{ title: "Arm", filament: () => undefined, onAsk: () => {} }} />;
  };
  const bar = () => within(screen.getByRole("toolbar"));
  const cards = () => ["Work it out", "Try it", "Stress test", "Weight", "How to put it together"].filter((name) => screen.queryByRole("region", { name }));
  const find = async (name: string) => {
    await userEvent.click(bar().getByRole("button", { name: "Find out" }));
    await userEvent.click(bar().getByRole("button", { name: new RegExp(`^${name}`) }));
  };

  it("has the calculators as the fourth thing to find out about a machine, and one card open at a time", async () => {
    serves(() => ({ version: null, sums: [] }));
    render(show(PARTS));
    await userEvent.click(bar().getByRole("button", { name: "Find out" }));
    expect(bar().getAllByRole("button", { pressed: false }).map((one) => one.textContent).filter((words) => /^(Weight|Stress|Try it|Work it out)/.test(words ?? ""))).toHaveLength(4);
    await userEvent.click(bar().getByRole("button", { name: /^Work it out/ }));
    expect(cards()).toEqual(["Work it out"]);
    await screen.findByRole("button", { name: "Let my AI set one up" });
    await find("Weight");
    expect(cards()).toEqual(["Weight"]);
    await find("Work it out");
    await find("Stress");
    expect(cards()).toEqual(["Stress test"]);
    await find("Work it out");
    await find("Try it");
    expect(cards()).toEqual(["Try it"]);
    await find("Work it out");
    await userEvent.click(bar().getByRole("button", { name: "Put it together" }));
    expect(cards()).toEqual(["How to put it together"]);
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    await find("Work it out");
    await userEvent.keyboard("{Escape}");
    expect(cards()).toEqual([]);
  });

  it("gives a design that one prints the list once an AI has set up a calculator for it", async () => {
    let now: SumsSaid = { version: null, sums: [] };
    const asked = serves(() => now);
    const { rerender } = render(show([]));
    await waitFor(() => expect(asked).toContain("/api/designs/arm/1/sums"));
    await act(async () => {});
    await userEvent.click(bar().getByRole("button", { name: "Find out" })); // a stress test can be asked for of anything
    expect(bar().getByRole("button", { name: /^Stress/ })).toBeInTheDocument();
    expect(bar().queryByRole("button", { name: /^Work it out/ })).toBeNull();
    await userEvent.keyboard("{Escape}");
    now = SAID;
    rerender(show([], true));
    rerender(show([]));
    await waitFor(() => expect(asked.filter((one) => one === "/api/designs/arm/1/sums").length).toBeGreaterThan(1));
    await act(async () => {});
    if (!bar().queryByRole("button", { name: /^Work it out/ })) await userEvent.click(bar().getByRole("button", { name: "Find out" }));
    expect(bar().queryByRole("button", { name: /^Weight/ })).toBeNull();
    await userEvent.click(bar().getByRole("button", { name: /^Work it out/ }));
    expect(cards()).toEqual(["Work it out"]);
    expect(screen.getByRole("slider", { name: "Gear ratio, slider" })).toBeInTheDocument();
  });
});
