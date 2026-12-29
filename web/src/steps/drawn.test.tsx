import { createRoot, extend, type RootState } from "@react-three/fiber";
import { act } from "@testing-library/react";
import * as THREE from "three";
import type { Mesh, Object3D } from "three";
import type { Step, Wire } from "./said";
import { Walk } from "./walk";
import { Wires } from "./Wires";

const step = (more: Partial<Step>): Step => ({ do: "put", parts: [0], from: null, says: "", careful: "", needs: [], ...more });
const wire = (more: Partial<Wire>): Wire => ({ from: { what: "Battery +", part: "", at: [5, 5, 5] }, to: { what: "Switch, in", part: "", at: [15, 15, 40] }, wire: "22 AWG red", colour: "#c0392b", through: [[15, 15, 5]], says: "", length: 94.4, ...more });

extend(THREE as never); // what the picture does by itself

/** jsdom has no WebGL. What draws is left out, and the things that would be drawn are looked at. */
const paper = { render: () => undefined, setSize: () => undefined, setPixelRatio: () => undefined, shadowMap: {}, xr: { addEventListener: () => undefined, removeEventListener: () => undefined }, dispose: () => undefined };

describe("the wires in the picture", () => {
  beforeEach(() => void vi.spyOn(console, "warn").mockImplementation(() => undefined)); // three.js says there that a clock of the picture is an old one
  afterEach(() => vi.restoreAllMocks());

  it("are there while their list is open: a line through the places of each, and a dot at each end with a place", async () => {
    const walk = new Walk([step({}), step({ parts: [1], from: [0, 0, 9] })], true);
    const wires = [wire({}), wire({ from: { what: "Battery −", part: "", at: null }, colour: null }), wire({ from: { what: "Charger", part: "", at: null }, to: { what: "Box", part: "", at: null } })];
    const root = createRoot(document.createElement("canvas"));
    let state!: RootState;
    await act(async () => {
      await root.configure({ gl: () => paper as never, frameloop: "never", size: { width: 300, height: 200, top: 0, left: 0 }, onCreated: (it) => void (state = it) });
      root.render(<Wires wires={wires} walk={walk} reach={50} />);
    });
    const all = () => {
      const found: Object3D[] = [];
      state.scene.traverse((one) => void (one.name === "wire" && found.push(one)));
      return found;
    };
    const isLine = (one: Object3D): one is Mesh => "isLine2" in one;
    const lines = (of: Object3D) => of.children.filter(isLine);
    const dots = (of: Object3D) => of.children.filter((one) => !isLine(one));
    expect(all()).toEqual([]);

    act(() => walk.wire(true));
    expect(all().map((one) => [lines(one).length, dots(one).length])).toEqual([[2, 2], [0, 1], [0, 0]]); // what a part covers is drawn again, fainter
    const widths = () => all().map((one) => lines(one).map((line) => (line.material as unknown as { linewidth: number; opacity: number })).map(({ linewidth, opacity }) => [linewidth, Number(opacity.toFixed(2))]));
    expect(widths()[0]).toEqual([[2.5, 1], [2.5, 0.35]]);
    expect(dots(all()[0]!).map((dot) => dot.position.toArray())).toEqual([[5, 5, 5], [15, 15, 40]]);
    const [front, behind] = lines(all()[0]!).map((line) => line.material as THREE.Material);
    expect([front!.depthFunc, behind!.depthFunc, behind!.depthWrite]).toEqual([THREE.LessEqualDepth, THREE.GreaterDepth, false]);
    expect(all().flatMap((one) => one.children).every((one) => one.layers.isEnabled(1))).toBe(true); // drawn over the design: no shadow

    act(() => walk.light(1));
    expect(widths()[0]).toEqual([[2.5, 0.3], [2.5, 0.1]]); // another one is lit, so this one steps back
    act(() => walk.light(0));
    expect([widths()[0], dots(all()[0]!)[0]!.scale.x]).toEqual([[[4.5, 1], [4.5, 0.35]], 1.5]);

    act(() => walk.go(1));
    expect(all()).toEqual([]);
    await act(async () => root.unmount());
    walk.stop();
  });
});
