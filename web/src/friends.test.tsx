import { render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

/** What is different where somebody else offers a changed version to their friends (`friends/`, `lib/hosted.ts`). */

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetModules();
  for (const name of ["pieces", "out"]) delete document.documentElement.dataset[name];
});

const card = { id: "a", name: "big.step" };
function answers() {
  const asked = vi.fn<(address: string, asks: RequestInit) => Promise<Response>>(async () => new Response(JSON.stringify({ ok: true, data: { file: card } })));
  vi.stubGlobal("fetch", asked);
  return asked;
}

test("a file that is too large for one go is sent in pieces, and the last one brings the answer", async () => {
  const { bring } = await import("./bring/api");
  const asked = answers();
  document.documentElement.dataset.pieces = "10";
  expect(await bring.file(new File(["x".repeat(25)], "big.step"))).toEqual({ file: card });
  const sent = asked.mock.calls.map(([address, { body, headers }]) => ({ address, size: (body as Blob).size, says: headers as Record<string, string> }));
  expect(sent.map((one) => [one.address, one.size, one.says["X-Piece-At"], one.says["X-Whole-Length"]])).toEqual([["/-/pieces", 10, "0", "25"], ["/-/pieces", 10, "10", "25"], ["/-/pieces", 5, "20", "25"]]);
  expect(new Set(sent.map((one) => one.says["X-Piece-Of"])).size).toBe(1);
  expect(sent[0]!.says["X-Piece-Of"]).toMatch(/^[0-9a-f]{32}$/);
});

test("a smaller one goes as always, and so does each one where nobody asked for pieces", async () => {
  const { bring } = await import("./bring/api");
  const asked = answers();
  await bring.file(new File(["x".repeat(25)], "a.step"));
  document.documentElement.dataset.pieces = "25";
  await bring.file(new File(["x".repeat(25)], "a.step"));
  expect(asked.mock.calls.map(([address]) => address)).toEqual(["/api/files", "/api/files"]);
});

test("where it has another name nothing says that it comes from Afterlight Engineering", async () => {
  vi.stubEnv("VITE_CALLED", "The Workshop");
  const { WhereTheyAre } = await import("./shell/Hosted");
  render(<WhereTheyAre account={{ out: "/-/you" }} ais={[]} />);
  expect(screen.getByText(/on the computer of whoever invited you/)).toBeInTheDocument();
  expect(document.body.textContent).not.toMatch(/Afterlight|our shop/);
});
