import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Profiler } from "react";
import { Box3, Matrix4, Mesh, Quaternion, Vector3 } from "three";
import type { BuiltRevision } from "../api/types";
import type { Parts } from "../parts";
import type { PartOfDesign } from "../parts/pose";
import { Stage } from "../viewer/Stage";
import type { ViewProps } from "../viewer/View";
import { between, jointsAt, lineAt, readMotion, sightOf, thingAt, wholeAt } from "./motion";
import { Run } from "./run";
import { readTrials, type Thing, type Trial, type TrialsSaid } from "./said";
import { stretch } from "./Things";
import { TimeLine } from "./TimeLine";
import { TrialsCard } from "./TrialsCard";
import { useTrials, type Trials } from "./useTrials";
import { kindsOf, needed } from "./words";

const seen = vi.hoisted(() => ({ props: null as unknown }));
vi.mock("../viewer/View", () => ({ View: (props: unknown) => { seen.props = props; return null; } })); // jsdom has no WebGL

const BALL: Thing = { name: "Ball", shape: "ball", size: [20, 20, 20], grams: 435 };
const TRIAL: Trial = {
  id: 1, title: "Taking in a ball", says: "The arm folds down and rolls a ball in.", seconds: 2, frames: 3, ground: 0, verdict: "works", why: "The ball lies in the foot after 1.5 s.",
  things: [BALL], drives: [{ joint: "Lift (motor)", peak: 12.34, allowed: 59, unit: "N·m", reached: true }, { joint: "Slide", peak: 140, allowed: null, unit: "N", reached: true }],
  marks: [{ at: 0.82, says: "Ball touches Bar" }, { at: 1.5, says: "Ball lies in Foot" }], notes: ["The friction is assumed."],
};
const FAILS: Trial = { ...TRIAL, id: 2, title: "Driving off", verdict: "fails", why: "It tips over.", drives: [{ joint: "Wheels", peak: 21, allowed: 18, unit: "N·m", reached: false }] };
const WATCH: Trial = { ...TRIAL, id: 3, title: "Waving", verdict: "seen", marks: [], drives: [], notes: [] };
const SAID: TrialsSaid = { version: 1, trials: [TRIAL, FAILS, WATCH] };

const HALF = Math.SQRT1_2;
const STAYS = [0, 0, 0, 1, 0, 0, 0];
/** Three frames of a design in two parts with one ball, as the server sends them. In the last one all of it is turned by 90° around y. */
function bytes({ head = [3, 2, 1, 0], time = [0, 1, 2], whole = [...STAYS, 100, 0, 0, 1, 0, 0, 0, 200, 0, 0, HALF, 0, HALF, 0], joints = [0, 0, 0, 40, 0, 90], thing = [300, 0, 10, 1, 0, 0, 0, 200, 0, 10, HALF, 0, -HALF, 0, 100, 0, 10, 0, 0, 1, 0] } = {}) {
  const all = new ArrayBuffer(16 + 4 * (3 + 21 + 6 + 21));
  const to = new DataView(all);
  head.forEach((one, at) => to.setUint32(at * 4, one, true));
  [...time, ...whole, ...joints, ...thing].forEach((one, at) => to.setFloat32(16 + at * 4, one, true));
  return all;
}
const motion = readMotion(bytes())!;
const changed = (some: Float32Array, at: number, to: number) => [...some].map((one, which) => (which === at ? to : one));
const round = (some: number[]) => some.map((one) => Number(one.toFixed(3)) + 0);

describe("the motion", () => {
  it("is read as the server wrote it", () => {
    expect([motion.frames, motion.parts, motion.things]).toEqual([3, 2, 1]);
    expect([...motion.time]).toEqual([0, 1, 2]);
    expect([...motion.joints]).toEqual([0, 0, 0, 40, 0, 90]);
    expect(motion.thing[0]).toBe(300);
  });

  it.each<[string, ArrayBuffer]>([
    ["nothing", new ArrayBuffer(8)],
    ["one that ends too soon", bytes().slice(0, -4)],
    ["one with something behind it", new Uint8Array([...new Uint8Array(bytes()), 0, 0, 0, 0]).buffer],
    ["one that says it is huge", bytes({ head: [4_000_000_000, 4_000_000_000, 4_000_000_000, 0] })],
    ["one of another kind", bytes({ head: [3, 2, 1, 7] })],
    ["a time that goes back", bytes({ time: [0, 2, 1] })],
    ["a time that stands still", bytes({ time: [0, 0, 0] })],
    ["a time before the start", bytes({ time: [-1, 1, 2] })],
    ["a time that is no number", bytes({ time: [0, NaN, 2] })],
    ["a joint that is no number", bytes({ joints: [0, 0, 0, NaN, 0, 90] })],
    ["a place without an end", bytes({ thing: changed(motion.thing, 0, Infinity) })],
    ["a turn that makes it larger", bytes({ whole: changed(motion.whole, 3, 2) })],
    ["a turn that is none", bytes({ thing: changed(motion.thing, 3, 0) })],
  ])("refuses %s", (_, broken) => expect(readMotion(broken)).toBeNull());

  it("has both ends of a spring in each frame, and where they are in between", () => {
    const plain = new Uint8Array(bytes({ head: [3, 2, 1, 1] }));
    const ends = new Float32Array([0, 0, 100, 0, 0, 50, 0, 0, 100, 0, 0, 40, 0, 0, 100, 20, 0, 40]); // one end stays, the other sinks and then goes aside
    const sprung = readMotion(new Uint8Array([...plain, ...new Uint8Array(ends.buffer)]).buffer)!;
    expect([sprung.lines, sprung.line.length]).toEqual([1, 18]);
    const [from, to] = [new Vector3(), new Vector3()];
    lineAt(sprung, 0, between(sprung, 0.5), from, to);
    expect([from.toArray(), to.toArray()]).toEqual([[0, 0, 100], [0, 0, 45]]);
    lineAt(sprung, 0, between(sprung, 1.5), from, to);
    expect(to.toArray()).toEqual([10, 0, 40]);
    expect(readMotion(new Uint8Array([...plain, ...new Uint8Array(ends.buffer).slice(4)]).buffer)).toBeNull();
    const bar = new Mesh();
    stretch(bar, new Vector3(0, 0, 100), new Vector3(0, 0, 20));
    expect([bar.position.toArray(), round(bar.scale.toArray())]).toEqual([[0, 0, 60], [1, 80, 1]]);
    expect(round(new Vector3(0, 1, 0).applyQuaternion(bar.quaternion).toArray())).toEqual([0, 0, -1]);
  });

  it("has what lies between two frames", () => {
    expect([-1, 0, 0.25, 1, 1.5, 2, 9].map((at) => between(motion, at)).map(({ first, second, share }) => [first, second, share])).toEqual([[0, 1, 0], [0, 1, 0], [0, 1, 0.25], [1, 2, 0], [1, 2, 0.5], [1, 2, 1], [1, 2, 1]]);
    expect(jointsAt(motion, between(motion, 1.5))).toEqual([0, 65]);
    const whole = wholeAt(motion, between(motion, 1.5));
    expect(round(whole.at.toArray())).toEqual([150, 0, 0]);
    expect((new Quaternion().angleTo(whole.turn) * 180) / Math.PI).toBeCloseTo(45, 3);
  });

  it("goes the short way round, also when the next turn is written with the other sign", () => {
    for (const sign of [1, -1]) {
      const one = readMotion(bytes({ thing: [300, 0, 10, 1, 0, 0, 0, 200, 0, 10, HALF * sign, 0, -HALF * sign, 0, 100, 0, 10, 1, 0, 0, 0] }))!;
      const { at, turn } = thingAt(one, 0, between(one, 0.5));
      expect(at.x).toBe(250);
      expect(round(new Vector3(0, 0, 1).applyQuaternion(turn).toArray())).toEqual(round([-HALF, 0, HALF])); // half of the 90° around -y
    }
  });
});

describe("the trials", () => {
  it("are taken as they are, and there may be none", () => {
    expect(readTrials(SAID)).toEqual(SAID);
    expect(readTrials({ version: null, trials: [] })).toEqual({ version: null, trials: [] });
  });

  it.each<[string, unknown]>([
    ["nothing", null],
    ["a ground that is nowhere", { ...TRIAL, ground: "low" }],
    ["a verdict that nobody knows", { ...TRIAL, verdict: "perfect" }],
    ["a thing of a strange shape", { ...TRIAL, things: [{ ...BALL, shape: "cloud" }] }],
    ["a thing without a size", { ...TRIAL, things: [{ ...BALL, size: [20, 0, 20] }] }],
    ["more things than anybody can draw", { ...TRIAL, things: Array(501).fill(BALL) }],
    ["a force that is a word", { ...TRIAL, drives: [{ ...TRIAL.drives[0], peak: "12" }] }],
    ["a unit that nobody knows", { ...TRIAL, drives: [{ ...TRIAL.drives[0], unit: "lb" }] }],
    ["a moment before the start", { ...TRIAL, marks: [{ at: -1, says: "x" }] }],
    ["a title that is none", { ...TRIAL, title: { toString: "x" } }],
    ["something that came out and is no sentence", { ...TRIAL, found: ["It drove 600 mm.", 7] }],
    ["a thing that half stands still", { ...TRIAL, things: [{ ...BALL, fixed: "yes" }] }],
  ])("are refused with %s", (_, trial) => expect(() => readTrials({ version: 1, trials: [trial] })).toThrow("damaged"));

  it("are refused when two have the same number", () => expect(() => readTrials({ version: 1, trials: [TRIAL, TRIAL] })).toThrow("damaged"));

  it("say what each drive needed, and count things that are alike together", () => {
    expect([...TRIAL.drives, { ...TRIAL.drives[0]!, peak: 0.001 }].map(needed)).toEqual(["12.3 of 59 N·m", "140 N, and nobody has said how much it may have", "less than 0.01 of 59 N·m"]);
    const { kinds, of } = kindsOf([BALL, { ...BALL, name: "Cube", shape: "box" }, BALL]);
    expect([of, kinds.map(({ name, many }) => [name, many]), kinds[0]!.tone !== kinds[1]!.tone]).toEqual([[0, 1, 0], [["Ball", 2], ["Cube", 1]], true]);
  });
});

const part = (name: string, more: Partial<PartOfDesign> = {}): PartOfDesign => ({ name, triangles: 1, size_mm: [1, 1, 1], lies_on: "bottom", opens: null, colours: [["#888888", 1]], ...more });
/** The bar turns up around an axis at x = 0, z = 10. */
const ARM = [part("Foot"), part("Bar", { on: "Foot", bends: { label: "Lift", round: [[0, 0, 10], [0, -1, 10]], from: 0, to: 90, at: 0 } })];
const block = (low: [number, number, number], high: [number, number, number]) => new Box3(new Vector3(...low), new Vector3(...high));
const boxes = [block([-20, -20, 0], [20, 20, 10]), block([0, -5, 10], [100, 5, 20])];
const drawn = block([-20, -20, 0], [100, 20, 20]);

describe("playing it", () => {
  beforeEach(() => vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "performance"] }));
  afterEach(() => vi.useRealTimers());
  const pass = (seconds: number) => act(() => void vi.advanceTimersByTime(seconds * 1000));
  const begun = (still = false) => {
    const run = new Run(ARM, still);
    run.show(TRIAL, motion, boxes, drawn);
    return run;
  };
  const stands = (run: Run, stood = [0, 0]) => run.stand(boxes, drawn, stood);
  /** The end of the bar. */
  const end = (run: Run) => round(new Vector3(100, 0, 10).applyMatrix4(stands(run).poses[1]!).toArray());

  it("comes in, plays once by itself, and stops at the end", () => {
    const run = begun();
    expect([run.at, run.goes, run.inside, run.lasts]).toEqual([0, true, true, 2]);
    pass(0.4);
    expect(run.at).toBe(0); // the design goes to where it begins first
    pass(1.1);
    expect(run.at).toBeCloseTo(1, 1);
    pass(3);
    expect([run.at, run.goes]).toEqual([2, false]);
    run.play(); // from the start again
    pass(0.5);
    expect(run.at).toBeCloseTo(0.5, 1);
    run.stop();
  });

  it("goes slower when one wants it, stops where one says, and goes on from there", () => {
    const run = begun();
    pass(0.6);
    run.begin();
    run.pace(0.25);
    pass(2);
    expect(run.at).toBeCloseTo(0.5, 1);
    run.pace(0.1);
    const before = run.at;
    pass(1);
    expect(run.at - before).toBeCloseTo(0.1, 1);
    run.pull(1.5);
    pass(1);
    expect([run.at, run.goes]).toEqual([1.5, false]);
    run.pull(99);
    expect(run.at).toBe(2);
    run.begin();
    pass(1);
    expect([run.at, run.goes]).toEqual([0, false]);
    run.stop();
  });

  it("doesn't play by itself where nothing should move, but when one presses it", () => {
    const run = begun(true);
    pass(1);
    expect([run.at, run.goes, run.inside]).toEqual([0, false, true]);
    run.play();
    pass(1);
    expect(run.at).toBeGreaterThan(0.8);
    run.stop();
  });

  it("moves the joints and all of it, and the things", () => {
    const run = begun(true);
    pass(0.1);
    run.pull(1);
    const angle = (40 * Math.PI) / 180;
    expect(end(run)).toEqual(round([100 + 100 * Math.cos(angle), 0, 10 + 100 * Math.sin(angle)]));
    run.pull(2);
    expect(end(run)).toEqual([310, 0, 0]); // 100 over its axis, and then all of it turned by 90° and 200 further
    expect(stands(run).bent).toEqual([0, 90]);
    expect(round(run.thing(0, new Matrix4())!.elements.slice(12, 15))).toEqual([100, 0, 10]);
    run.stop();
  });

  it("comes from where the sliders have it, and goes back there", () => {
    const run = new Run(ARM, false);
    const stood = [0, 60];
    run.show(TRIAL, motion, boxes, drawn);
    expect(round(stands(run, stood).bent!)).toEqual(stood);
    pass(1);
    run.pull(2);
    expect(round(stands(run, stood).bent!)).toEqual([0, 90]);
    run.leave();
    expect(run.thing(0, new Matrix4())).toBeNull(); // the things are gone at once
    pass(0.25);
    expect(run.inside).toBe(true);
    pass(1);
    expect(run.inside).toBe(false);
    const { bent, poses } = stands(run, stood);
    expect([round(bent!), round(poses[0]!.elements)]).toEqual([stood, new Matrix4().elements]);
    run.stop();
  });

  it("goes from one trial to the next without standing up between", () => {
    const run = begun();
    pass(1);
    run.pull(2);
    const before = stands(run);
    run.show(WATCH, motion, boxes, drawn);
    const after = stands(run);
    expect([after.bent, after.far, round(after.poses[1]!.elements)]).toEqual([before.bent, before.far, round(before.poses[1]!.elements)]);
    run.stop();
  });

  it("is seen in all of it from one place, and what rolls away for good isn't followed", () => {
    const run = begun(true);
    pass(0.1);
    const looks = [0, 0.7, 1.3, 2].map((at) => {
      run.pull(at);
      const { far, shift } = stands(run);
      return [far, ...shift.toArray()];
    });
    expect(new Set(looks.map(String)).size).toBe(1);
    expect(looks[0]![0]).toBeGreaterThan(1.5);
    const away = readMotion(bytes({ thing: changed(motion.thing, 14, 900_000) }))!;
    expect(sightOf(away, ARM, boxes, drawn, [BALL.size]).far).toBeLessThan(10);
    run.stop();
  });

  const line = (run: Run, ready = true) => {
    const commits = vi.fn();
    render(<Profiler id="line" onRender={commits}><TimeLine run={run} trial={TRIAL} ready={ready} onDone={vi.fn()} /></Profiler>);
    return { commits, slider: screen.getByRole("slider", { name: "Where you are" }) };
  };
  const button = (name: string) => screen.getByRole("button", { name });

  it("has a line that goes along, without React drawing anything meanwhile", () => {
    const run = begun();
    const { commits, slider } = line(run);
    pass(0.6);
    commits.mockClear();
    pass(1);
    expect(commits).not.toHaveBeenCalled();
    expect(run.at).toBeGreaterThan(0.8);
    expect(slider).toHaveValue(String(run.at));
    expect(slider).toHaveAttribute("aria-valuetext", `${run.at.toFixed(2)} of 2.00 seconds`);
    expect(slider.parentElement!.style.getPropertyValue("--at")).toBe(String(run.at / 2));
    expect([...slider.parentElement!.querySelectorAll("em")].map((mark) => [mark.style.getPropertyValue("--step"), mark.hasAttribute("data-done")])).toEqual([["0.41", true], ["0.75", false]]);
    act(() => run.stop());
  });

  it("goes with its buttons, a hand on the line, the arrows and the space bar", () => {
    const run = begun();
    const { slider } = line(run);
    pass(1);
    expect(button("Pause")).toHaveFocus(); // the button that opened it is gone
    act(() => button("Pause").click());
    expect(run.goes).toBe(false);
    fireEvent.change(slider, { target: { value: "1.2" } });
    expect(run.at).toBe(1.2);
    fireEvent.keyDown(slider, { key: "ArrowLeft" });
    expect(run.at).toBeCloseTo(1.1);
    fireEvent.keyDown(slider, { key: " " });
    expect(run.goes).toBe(true);
    act(() => button("At a tenth of the speed").click());
    expect(run.speed).toBe(0.1);
    expect(button("At a tenth of the speed")).toHaveAttribute("aria-pressed", "true");
    act(() => button("Back to the start").click());
    expect([run.at, run.goes]).toEqual([0, true]);
    act(() => (document.activeElement as HTMLElement).blur());
    fireEvent.keyDown(document.body, { key: " " });
    expect(run.goes).toBe(false);
    fireEvent.keyDown(document.body, { key: " " });
    expect(run.goes).toBe(true);
    act(() => run.stop());
  });

  it("leaves the space bar to whatever has the focus", () => {
    const run = begun();
    render(<textarea aria-label="Words" />);
    screen.getByRole("textbox").focus();
    line(run);
    expect(screen.getByRole("textbox")).toHaveFocus(); // whoever writes goes on writing
    fireEvent.keyDown(screen.getByRole("textbox"), { key: " " });
    expect(run.goes).toBe(true);
    act(() => run.stop());
  });

  it("rests until its motion is there", () => {
    const { slider } = line(new Run(ARM, false), false);
    for (const one of [slider, button("Play"), button("Back to the start")]) expect(one).toBeDisabled();
  });
});

describe("the card", () => {
  const card = (said: TrialsSaid | null, more: Partial<Trials> & { rests?: boolean; version?: number } = {}) => {
    const [onAsk, onClose, choose, pull] = [vi.fn(), vi.fn(), vi.fn(), vi.fn()];
    const run = Object.assign(new Run(ARM, true), { pull });
    const { rests = false, version = 1, ...others } = more;
    const trials: Trials = { open: true, show: () => {}, said, trouble: "", choose, run, ready: true, unseen: "", parts: {} as Parts, opener: { current: null }, trial: said?.trials[0] ?? null, ...others };
    render(<TrialsCard trials={trials} version={version} right={0} rests={rests} onAsk={onAsk} onClose={onClose} />);
    return { onAsk, onClose, choose, pull, region: screen.getByRole("region", { name: "Try it" }) };
  };

  it("lets the AI set one up when there is none, and closes with Escape", async () => {
    const { onAsk, onClose } = card({ version: null, trials: [] });
    await userEvent.click(screen.getByRole("button", { name: "Let my AI set one up" }));
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("Set up a trial"));
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("says each verdict in words, and all of the one that is open", async () => {
    const { region, choose, pull } = card(SAID);
    expect(screen.getByRole("button", { name: /Taking in a ball\s*Works/ })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: /Driving off\s*Doesn’t work/ })).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("button", { name: /Waving\s*Just to watch/ })).toBeInTheDocument();
    for (const words of ["The arm folds down", "after 1.5 s", "12.3 of 59 N·m", "nobody has said how much it may have", "Ball 20 mm, 435 g", "The friction is assumed", "This is a simulation", "Nothing was tried in reality"]) expect(region).toHaveTextContent(words);
    for (const words of ["It came from version", "Didn’t get there"]) expect(region).not.toHaveTextContent(words);
    expect(screen.queryByRole("button", { name: "Ask my AI what to do" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /0\.82 s\s*Ball touches Bar/ }));
    expect(pull).toHaveBeenCalledExactlyOnceWith(0.82);
    await userEvent.click(screen.getByRole("button", { name: /Driving off/ }));
    expect(choose).toHaveBeenLastCalledWith(2);
    await userEvent.click(screen.getByRole("button", { name: /Taking in/ }));
    expect(choose).toHaveBeenLastCalledWith(null);
  });

  it("says what came out beside the forces, and what stands still", () => {
    const sill = { name: "Sill", shape: "box" as const, size: [20, 400, 6], grams: 1000, fixed: true as const };
    const drove = { ...TRIAL, things: [BALL, sill], found: ["The base ended 640 mm along x and 2 mm along y from where it began.", "Drive drew up to 12 A and 4 A on average."] };
    expect(readTrials({ version: 1, trials: [drove] }).trials[0]).toEqual(drove);
    const { region } = card({ version: 1, trials: [drove] });
    for (const words of ["What came out", "The base ended 640 mm along x", "Drive drew up to 12 A", "Sill 20 × 400 × 6 mm, stands still", "Ball 20 mm, 435 g"]) expect(region).toHaveTextContent(words);
  });

  it("asks about one that failed, and says when it is older", async () => {
    const { region, onAsk } = card(SAID, { trial: FAILS, version: 3 });
    expect(region).toHaveTextContent("It came from version 1");
    expect(region).toHaveTextContent(/21 of 18 N·m\s*Didn’t get there/);
    await userEvent.click(screen.getByRole("button", { name: "Ask my AI what to do" }));
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("“Driving off” didn’t work. It tips over. These didn’t get to where they should go: Wheels."));
  });

  it("doesn't ask while an AI is at work", () => {
    card(SAID, { trial: FAILS, rests: true });
    expect(screen.getByRole("button", { name: "Ask my AI what to do" })).toBeDisabled();
  });

  it("says why there is nothing", () => {
    card(null, { trouble: "These trials are damaged." });
    expect(screen.getByRole("status")).toHaveTextContent("damaged");
  });

  it("says why it can't be played, and then no moment can be shown", () => {
    card(SAID, { ready: false, unseen: "The motion of this trial is damaged." });
    expect(screen.getByRole("status")).toHaveTextContent("damaged");
    expect(screen.getByRole("button", { name: /Ball touches Bar/ })).toBeDisabled();
  });
});

const says = (data: unknown) => new Response(JSON.stringify({ ok: true, data, error: null }), { headers: { "Content-Type": "application/json" } });
/** What the server answers, and which addresses were asked for. */
function serves(trials: () => unknown, bin: () => Response = () => new Response(bytes())) {
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    asked.push(path);
    if (path.endsWith("/weight")) return says({ version: null, parts: ARM.map(() => ({ grams: 0, centre: null })), materials: [], assumed: 0, missing: [], missing_names: 0 });
    if (path.endsWith("/stress")) return says({ version: null, tests: [] });
    if (path.endsWith("/steps")) return says({ version: null, steps: ARM.map((_, at) => ({ do: "put", parts: [at], from: null, says: "", careful: "", needs: [] })) });
    if (path.endsWith("/parts")) return says({ parts: ARM.map(() => ({ move: [0, 0, 5], begins: 0, ends: 1, opens: null })), together: [], bed: { fits: true, says: "" } });
    return path.endsWith(".bin") ? bin() : path.endsWith("/trials") ? says(trials()) : says({});
  }));
  return asked;
}
afterEach(() => vi.unstubAllGlobals());
const mesh = { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], indices: [0, 1, 2, 0, 1, 3], parts: ARM };
const built = { revision: "arm/1", kind: "arm", mesh, of: { design: "arm", number: 1, mesh, sizes: {}, schema: {} } } as unknown as BuiltRevision;

describe("what is asked for", () => {
  const parts = (list = ARM) => ({ list, bent: [0, 0], apart: 0 }) as unknown as Parts;
  const some = parts();
  const hook = () => renderHook(({ rests }) => useTrials(built, some, rests), { initialProps: { rests: false } });

  it("is nothing before the card is open, and then the first trial with its motion", async () => {
    const asked = serves(() => SAID);
    const { result } = hook();
    expect([asked, result.current!.parts]).toEqual([[], some]);
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.ready).toBe(true));
    expect(asked).toEqual(["/api/designs/arm/1/trials", "/api/designs/arm/1/trials/1.bin"]);
    expect(result.current!.parts).toMatchObject({ walk: result.current!.run, moved: true, apart: 0 });
    act(() => result.current!.choose(2));
    expect(result.current!.ready).toBe(false);
    await waitFor(() => expect(result.current!.ready).toBe(true));
    expect(result.current!.run.trial).toEqual(FAILS);
    act(() => result.current!.show(false));
    await waitFor(() => expect(result.current!.parts).toBe(some)); // once it stands again as it did
  });

  it("is asked for again when an AI is done, and the motion only of what is new", async () => {
    let now: TrialsSaid = { version: null, trials: [] };
    const asked = serves(() => now);
    const { result, rerender } = hook();
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.said?.version).toBeNull());
    now = { version: 1, trials: [TRIAL] };
    rerender({ rests: true });
    await waitFor(() => expect(result.current!.ready).toBe(true));
    now = SAID;
    rerender({ rests: false });
    await waitFor(() => expect(result.current!.said?.trials).toHaveLength(3));
    expect(asked.filter((path) => path.endsWith(".bin"))).toHaveLength(1);
    now = { version: 1, trials: [{ ...TRIAL, why: "The ball got stuck.", verdict: "fails" }] };
    rerender({ rests: true });
    await waitFor(() => expect(asked.filter((path) => path.endsWith(".bin"))).toHaveLength(2));
  });

  it.each<[string, TrialsSaid, () => Response, string]>([
    ["is damaged", SAID, () => new Response(bytes({ time: [0, 9, 1] })), "damaged"],
    ["has other things than the trial", { version: 1, trials: [{ ...TRIAL, things: [] }] }, () => new Response(bytes()), "damaged"],
    ["isn't there", SAID, () => new Response(JSON.stringify({ ok: false, error: { message: "This trial isn’t there any more." } }), { status: 404 }), "isn’t there any more"],
  ])("shows nothing of a motion that %s, and says so", async (_, said, bin, words) => {
    serves(() => said, bin);
    const { result } = hook();
    act(() => result.current!.show(true));
    await waitFor(() => expect(result.current!.unseen).toContain(words));
    expect([result.current!.ready, result.current!.parts]).toEqual([false, some]);
  });

  it("is there for parts that the program drew itself, and nothing for a design in one piece", () => {
    const printed = parts(ARM.map((one) => ({ ...one, colours: [] })));
    expect(renderHook(() => useTrials(built, printed, false)).result.current).not.toBeNull();
    expect(renderHook(() => useTrials(built, null, false)).result.current).toBeNull();
  });
});

describe("the bar", () => {
  beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} })); // jsdom has none
  const view = () => seen.props as ViewProps;
  const cards = () => ["Try it", "Stress test", "Weight", "How to put it together"].filter((name) => screen.queryByRole("region", { name }));
  const bar = () => within(screen.getByRole("toolbar"));
  const find = async (name: string) => {
    await userEvent.click(bar().getByRole("button", { name: "Find out" }));
    await userEvent.click(bar().getByRole("button", { name: new RegExp(`^${name}`) }));
  };
  const show = () => render(<Stage built={built} seen={built} version={1} colour={{ hexes: ["#888888"], finish: "" }} room={{ left: 0, right: 0, top: 0, bottom: 0 }} dimmed={false} area={null} facings={{}} rests={false} forSteps={{ title: "Arm", filament: () => undefined, onAsk: () => {} }} />);

  it("has one card open at a time, and the line of time in its place while there is a trial", async () => {
    let now: TrialsSaid = { version: null, trials: [] };
    serves(() => now);
    show();
    await find("Try it");
    expect(cards()).toEqual(["Try it"]);
    await screen.findByRole("button", { name: "Let my AI set one up" });
    await find("Weight");
    expect(cards()).toEqual(["Weight"]);
    await find("Stress");
    expect(cards()).toEqual(["Stress test"]);
    await find("Try it");
    await userEvent.click(bar().getByRole("button", { name: "Put it together" }));
    expect(cards()).toEqual(["How to put it together"]);
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    now = SAID;
    await find("Weight");
    await find("Try it");
    expect(cards()).toEqual(["Try it"]);
    await waitFor(() => expect(view().trial?.trial).toEqual(TRIAL));
    expect(screen.queryByRole("toolbar")).toBeNull();
    expect(screen.getByRole("group", { name: "The time in this trial" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(cards()).toEqual([]);
    expect(bar().getByRole("button", { name: "Find out" })).toHaveFocus();
    await waitFor(() => expect(view().trial).toBeNull());
  });

  it("can be used by the keyboard alone", async () => {
    serves(() => ({ version: null, trials: [] }));
    show();
    bar().getByRole("button", { name: "Find out" }).focus();
    await userEvent.keyboard("{Enter}{ArrowDown}{ArrowDown}{Enter}");
    expect(cards()).toEqual(["Try it"]);
    expect(bar().getByRole("button", { name: "Find out" })).toHaveFocus();
  });

  it("lets the sliders of the joints rest meanwhile, and leaves them as they were", async () => {
    serves(() => SAID);
    show();
    const slider = () => screen.getByRole("slider", { name: "Lift" });
    fireEvent.change(slider(), { target: { value: "30" } });
    const before = view().parts!.bent;
    expect(before).toEqual([0, 30]);
    await find("Try it");
    await waitFor(() => expect(view().trial?.trial).toEqual(TRIAL));
    expect(screen.queryByRole("slider", { name: "Lift" })).toBeNull(); // the card has folded away
    await userEvent.click(screen.getByRole("button", { name: "2 parts" }));
    expect(slider()).toBeDisabled();
    act(() => view().trial!.pull(2));
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(view().trial).toBeNull());
    expect(slider()).toBeEnabled();
    expect(slider()).toHaveValue("30");
    expect([view().parts!.bent, view().parts!.walk]).toEqual([before, undefined]);
  });
});
