import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SafetyCard } from "./SafetyCard";
import { inOrder, readSafety, stillOpen, type SafetySaid } from "./said";
import type { Safety } from "./useSafety";

const SAID: SafetySaid = readSafety({
  version: 3,
  for: ["could_injure", "something else"],
  hazards: [
    { what: "A scratch on the edge of the lid", parts: ["Lid"], how_bad: "minor", answer: "open", says: "The edge is not rounded yet." },
    { what: "Fingers between the arm and the frame", parts: ["Arm", "Frame", "Gone"], how_bad: "serious", answer: "warned", says: "Only the label is meant to keep hands away.", check: "Try it with a pencil." },
    { what: "The battery gets hot", parts: [], how_bad: "deadly", answer: "guarded", says: "A fuse is meant to cut the current." },
    { what: "No such kind", how_bad: "terrible", answer: "open", says: "x" },
  ],
  tested: ["Stress test “Arm held down”: should hold, 3 times"],
});

const card = (said: SafetySaid | null, more: Partial<Parameters<typeof SafetyCard>[0]> = {}) => {
  const safety: Safety = { open: true, show: vi.fn(), said, trouble: "", any: said?.version != null };
  const does = { onAsk: vi.fn(), onLight: vi.fn(), onClose: vi.fn() };
  render(<SafetyCard safety={safety} version={3} right={0} rests={false} names={["Frame", "Arm", "Lid"]} lit={null} {...does} {...more} />);
  return does;
};

describe("what could hurt somebody", () => {
  it("is read so that nothing is believed, and never shown as less than it is", () => {
    expect(SAID.hazards.map(({ what }) => what)).toEqual(["A scratch on the edge of the lid", "Fingers between the arm and the frame", "The battery gets hot"]); // one that can't be read is left out
    expect(SAID.for).toEqual(["could_injure"]); // and no word that Open Maker doesn’t know
    expect(inOrder(SAID.hazards).map(({ how_bad }) => how_bad)).toEqual(["deadly", "serious", "minor"]);
    expect(stillOpen(SAID.hazards).map(({ what }) => what)).toEqual(["Fingers between the arm and the frame"]);
    expect(readSafety("nothing")).toEqual({ version: null, for: [], hazards: [], tested: [] });
  });

  it("says first that it is no approval, then the worst, and what is still open", async () => {
    const does = card(SAID);
    const all = within(screen.getByRole("region", { name: "Safety" }));
    expect(all.getByText(/A first look by an AI, and no approval\. Nothing here has been built or tested\. Have somebody qualified check the design before it is used\./)).toBeVisible();
    expect(all.getByRole("status")).toHaveTextContent("3 found, 1 still open");
    expect(all.getAllByRole("listitem").slice(0, 3).map((one) => one.querySelector("b")!.textContent)).toEqual(["The battery gets hot", "Fingers between the arm and the frame", "A scratch on the edge of the lid"]);
    expect(all.getByText("Before use: Try it with a pencil.")).toBeVisible();
    expect(all.getByText("Could hurt somebody badly")).toBeVisible();
    expect(all.queryByRole("button", { name: "Gone" })).toBeNull(); // a part that is not there any more
    await userEvent.click(all.getByRole("button", { name: "Arm" }));
    expect(does.onLight).toHaveBeenCalledExactlyOnceWith(1);
    await userEvent.click(all.getAllByRole("button", { name: "Ask my AI what to change" })[0]!);
    expect(does.onAsk.mock.calls[0]![0]).toContain("“Fingers between the arm and the frame”");
    await userEvent.keyboard("{Escape}");
    expect(does.onClose).toHaveBeenCalled();
  });

  it("says when the design has changed since, and offers to go through it again", async () => {
    const does = card(SAID, { version: 5 });
    expect(screen.getByText(/This was version 3\. The design has changed since\./)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Go through it again" }));
    expect(does.onAsk.mock.calls[0]![0]).toContain("Go through all of it again");
  });

  it("offers the check when nobody has gone through it, and waits while an AI is at work", async () => {
    const does = card(readSafety({ version: null }));
    await userEvent.click(screen.getByRole("button", { name: "Let my AI go through it" }));
    expect(does.onAsk.mock.calls[0]![0]).toContain("Go through what could hurt somebody");
  });

  it("says so when nothing was found, and still that nothing has been tested", () => {
    card(readSafety({ version: 3, for: [], hazards: [] }));
    expect(screen.getByRole("status")).toHaveTextContent("Nothing found that could hurt somebody");
    expect(screen.getByText(/no approval/)).toBeVisible();
  });
});
