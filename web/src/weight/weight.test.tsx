import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { BuiltRevision } from "../api/types";
import type { Parts } from "../parts";
import type { PartOfDesign } from "../parts/pose";
import { balanceOf, saysGrams } from "./balance";
import type { Weights } from "./said";
import { useWeight } from "./useWeight";
import { WeightCard } from "./WeightCard";

const part = (name: string, more: Partial<PartOfDesign> = {}): PartOfDesign => ({ name, triangles: 12, size_mm: [1, 1, 1], lies_on: "bottom", opens: null, colours: [["#888888", 12]], ...more });
/** The same foot, bar and cord as in tests/test_weight.py, with the same numbers worked out by hand. */
const ARM = [
  part("Foot"),
  part("Bar", { on: "Foot", bends: { label: "Lift", round: [[0, 0, 10], [0, -1, 10]], from: 0, to: 90, at: 0 } }),
  part("Cord", { cord: { through: [["Foot", [50, 50, 10]], ["Bar", [50, 50, 30]]], stretches: 0 } }),
];
const WEIGHTS: Weights = {
  version: 1, assumed: 54, missing_names: 0, missing: [], materials: [{ material: "steel", grams: 785 }, { material: "6061", grams: 54 }],
  parts: [{ grams: 785, centre: [50, 50, 5] }, { grams: 54, centre: [100, 50, 15] }, { grams: 0, centre: null }],
};
const parts = (bent: number[]) => ({ list: ARM, bent }) as unknown as Parts;
const near = (at: { toArray: () => number[] } | null) => at?.toArray().map((one) => Number(one.toFixed(3)));

describe("where it balances", () => {
  it("is what one works out by hand, straight and with the bar up", () => {
    expect(near(balanceOf(ARM, WEIGHTS, [0, 0, 0]))).toEqual([(785 * 50 + 54 * 100) / 839, 50, (785 * 5 + 54 * 15) / 839].map((one) => Number(one.toFixed(3))));
    expect(near(balanceOf(ARM, WEIGHTS, [0, 90, 0]))).toEqual([(785 * 50 - 54 * 5) / 839, 50, (785 * 5 + 54 * 110) / 839].map((one) => Number(one.toFixed(3))));
  });

  it("carries a cord along with what holds its beginning, and is nowhere when nothing has a weight", () => {
    const cord = { ...WEIGHTS, parts: [{ grams: 0, centre: null }, { grams: 0, centre: null }, { grams: 10, centre: [50, 50, 20] }] };
    expect(near(balanceOf(ARM, cord, [0, 90, 0]))).toEqual([50, 50, 20]);
    expect(balanceOf(ARM, { ...WEIGHTS, parts: WEIGHTS.parts.map(() => ({ grams: 0, centre: null })) }, [0, 0, 0])).toBeNull();
  });

  it("says grams as one reads them", () => {
    expect([12.4, 999, 4321, 41_340].map(saysGrams)).toEqual(["12 g", "999 g", "4.32 kg", "41.3 kg"]);
  });
});

describe("the card", () => {
  const card = (weights: Weights | null, more: { rests?: boolean; trouble?: string; version?: number } = {}) => {
    const onAsk = vi.fn();
    const onClose = vi.fn();
    render(<WeightCard weight={{ open: true, show: () => {}, weights, trouble: more.trouble ?? "", known: weights, balance: weights && balanceOf(ARM, weights, [0, 0, 0]) }} parts={parts([0, 0, 0])} version={more.version ?? 1} right={0} rests={more.rests ?? false} onAsk={onAsk} onClose={onClose} />);
    return { onAsk, onClose };
  };

  it("adds it up, and says what rests on guesses", () => {
    card(WEIGHTS);
    const region = screen.getByRole("region", { name: "Weight" });
    expect(region).toHaveTextContent("839 g");
    expect(region).toHaveTextContent("X 53, Y 50, Z 6 mm");
    expect(region).toHaveTextContent("54 g of it rest on assumed");
    expect(region).toHaveTextContent("Nothing was put on a scale");
    expect(screen.queryByRole("button", { name: "Ask for them" })).toBeNull();
  });

  it("lets the AI say the materials when nobody has, and closes with Escape", async () => {
    const { onAsk, onClose } = card({ ...WEIGHTS, version: null, parts: WEIGHTS.parts.map(() => ({ grams: 0, centre: null })) });
    await userEvent.click(screen.getByRole("button", { name: "Let my AI say it" }));
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("made of"));
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("names what is missing and asks for it, but not while an AI is at work", () => {
    card({ ...WEIGHTS, missing: [{ name: "Motor", count: 3 }, { name: "Board", count: 1 }], missing_names: 14 }, { rests: true, version: 2 });
    const region = screen.getByRole("region", { name: "Weight" });
    expect(region).toHaveTextContent("without what is missing");
    expect(region).toHaveTextContent("3 × Motor");
    expect(region).toHaveTextContent("and 2 more");
    expect(region).toHaveTextContent("Said for version 1");
    expect(screen.getByRole("button", { name: "Ask for them" })).toBeDisabled();
  });

  it("says why when it can't be found out", () => {
    card(null, { trouble: "This version’s mesh is damaged." });
    expect(screen.getByRole("status")).toHaveTextContent("mesh is damaged");
  });
});

describe("what it weighs", () => {
  const built = { revision: "arm/1", kind: "arm" } as BuiltRevision;
  const answers = (data: unknown) => vi.fn(async () => new Response(JSON.stringify({ ok: true, data, error: null }), { headers: { "Content-Type": "application/json" } }));
  afterEach(() => vi.unstubAllGlobals());

  it("is there before the card is opened, asked for again when an AI is done, and moves with the joints", async () => {
    const fetched = answers(WEIGHTS);
    vi.stubGlobal("fetch", fetched);
    const { result, rerender } = renderHook(({ bent, rests }) => useWeight(built, parts(bent), rests), { initialProps: { bent: [0, 0, 0], rests: false } });
    await waitFor(() => expect(result.current!.known).toEqual(WEIGHTS));
    expect(result.current!.balance).toBeNull();
    act(() => result.current!.show(true));
    expect(result.current!.balance).not.toBeNull();
    const before = result.current!.balance!.z;
    rerender({ bent: [0, 90, 0], rests: false });
    expect(result.current!.balance!.z).toBeGreaterThan(before + 5);
    expect(fetched).toHaveBeenCalledOnce();
    rerender({ bent: [0, 90, 0], rests: true });
    await waitFor(() => expect(fetched).toHaveBeenCalledTimes(2));
  });

  it("is there for parts that the program drew itself, and nothing for a design in one piece", () => {
    const printed = { list: ARM.map((one) => ({ ...one, colours: [] })), bent: [0, 0, 0] } as unknown as Parts;
    expect(renderHook(() => useWeight(built, printed, false)).result.current).not.toBeNull();
    expect(renderHook(() => useWeight(built, null, false)).result.current).toBeNull();
  });
});
