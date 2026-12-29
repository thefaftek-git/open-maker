import { heard } from "./state";

it("a quiet line about who answers belongs to the answer, and the words come after it", () => {
  const nothing = { talk: [{ who: "you", text: "A box" }] } as unknown as Parameters<typeof heard>[0];
  const now = [{ kind: "model", name: "Brio" } as const, { kind: "note", says: "Brio goes on from here." } as const, { kind: "text", piece: "I draw it." } as const, { kind: "after", says: "And Ada from there." } as const].reduce(heard, nothing);
  expect(now.talk).toEqual([{ who: "you", text: "A box" }, { who: "ai", text: "I draw it.", model: "Brio", note: "Brio goes on from here.", after: "And Ada from there." }]);
});

it("a rough picture stays until the drawing is there, the AI has finished or something went wrong", () => {
  const nothing = { talk: [{ who: "you", text: "A lamp" }] } as unknown as Parameters<typeof heard>[0];
  const shapes = [{ kind: "box" as const, from: [0, 0, 0] as [number, number, number], to: [10, 10, 10] as [number, number, number] }];
  const sketched = heard(nothing, { kind: "sketch", says: "A lamp", shapes });
  expect(sketched.sketch).toBe(shapes);
  expect(heard(sketched, { kind: "text", piece: "I draw it." }).sketch).toBe(shapes);
  const design = { id: "lamp-1", title: "Lamp" } as unknown as NonNullable<Parameters<typeof heard>[0]["design"]>;
  expect(heard(sketched, { kind: "version", design, version: { number: 1 } as never }).sketch).toBeNull();
  expect(heard(sketched, { kind: "over", design, seconds: 3, next: [] }).sketch).toBeNull();
  expect(heard(sketched, { kind: "trouble", message: "No." }).sketch).toBeNull();
});
