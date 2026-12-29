import { describe, expect, it } from "vitest";
import { about, corners } from "./read";

const pack = async (bytes: Uint8Array) => {
  const packed = new Uint8Array(await new Response(new Response(bytes as BodyInit).body!.pipeThrough(new CompressionStream("gzip"))).arrayBuffer());
  return btoa(String.fromCharCode(...packed));
};
const shape = (points: number[], triangles: number[]) => {
  const bytes = new Uint8Array(8 + points.length * 4 + triangles.length * 4);
  const view = new DataView(bytes.buffer);
  view.setUint32(0, points.length / 3, true);
  view.setUint32(4, triangles.length, true);
  points.forEach((one, at) => view.setFloat32(8 + at * 4, one, true));
  triangles.forEach((one, at) => view.setUint32(8 + points.length * 4 + at * 4, one, true));
  return bytes;
};

describe("a page to send", () => {
  it("reads what it says about its design, and believes nothing else", () => {
    const said = about(JSON.stringify({ title: "Lamp", number: 3, size_mm: [10, 20, 30], colour: "#C0392B", colours: { Foot: "#112233", Arm: "red" }, parts: [{ name: "Foot", triangles: 2, colours: [["#00ff00", 1], ["javascript:1", 1]] }, { name: 5, triangles: 1 }, { name: "Arm", triangles: -1 }] }));
    expect(said).toMatchObject({ title: "Lamp", number: 3, size_mm: [10, 20, 30], colour: "#C0392B", colours: { Foot: "#112233" } });
    expect(said!.parts).toEqual([{ name: "Foot", triangles: 2, colours: [["#00ff00", 1], ["", 1]] }]);
    expect([about("not a page"), about("{}"), about(JSON.stringify({ title: "x", parts: "many", size_mm: [] }))]).toEqual([null, null, null]);
  });

  it("unpacks the triangles", async () => {
    const found = await corners(await pack(shape([0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], [0, 1, 2, 0, 1, 3])));
    expect([...found.vertices.slice(3, 6)]).toEqual([1, 0, 0]);
    expect([...found.indices]).toEqual([0, 1, 2, 0, 1, 3]);
  });

  it("takes no shape that isn't one", async () => {
    await expect(corners(await pack(shape([0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 7])))).rejects.toThrow("not a shape"); // a corner that is not there
    await expect(corners(await pack(shape([0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1])))).rejects.toThrow("not a shape");
    await expect(corners(await pack(new Uint8Array(20)))).rejects.toThrow("not a shape");
  });
});
