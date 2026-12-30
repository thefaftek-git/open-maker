import { act, fireEvent, render, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Design, Health, Version, WholeDesign } from "../api/types";
import { App } from "../App";
import { MARKED, pathOf, useMarks } from "./marks";
import type { ViewProps } from "./View";

// jsdom has no WebGL. What stands in its place is only the picture that the lines lie on, 3200 dots wide on 800 points of the screen.
const seen: { props?: ViewProps } = {};
vi.mock("./View", () => ({ View: (props: ViewProps) => { seen.props = props; return <canvas ref={props.canvas} width={3200} height={1800} />; } }));

/** What a pen on a picture is asked to do, and how large the pictures were that became files. jsdom draws nothing. */
const pen = { fillRect: vi.fn(), drawImage: vi.fn(), beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), stroke: vi.fn() };
const made: [number, number][] = [];
let heavy = 0; // so many pictures come out too heavy for the server
beforeEach(() => {
  vi.clearAllMocks();
  made.length = 0;
  heavy = 0;
  Element.prototype.setPointerCapture = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(pen as unknown as RenderingContext);
  vi.spyOn(HTMLCanvasElement.prototype, "clientWidth", "get").mockReturnValue(800);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation(function (this: HTMLCanvasElement, done) {
    made.push([this.width, this.height]);
    done(new Blob([new Uint8Array(heavy-- > 0 ? 2_000_000 : 10)], { type: "image/png" }));
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("lines on the view", () => {
  const drawn = (keep = vi.fn()) => {
    const hook = renderHook(({ of }) => useMarks(of, keep), { initialProps: { of: "tray" } });
    hook.result.current.view.current = Object.assign(document.createElement("canvas"), { width: 3200, height: 1800 });
    act(() => hook.result.current.pen(true));
    act(() => hook.result.current.draw([[10, 20], [30, 40]]));
    return { ...hook, keep, marks: () => hook.result.current };
  };

  it("are taken back one by one, or all at once", () => {
    const { marks } = drawn();
    act(() => marks().draw([[5, 5]]));
    expect(marks().lines).toEqual([[[10, 20], [30, 40]], [[5, 5]]]);
    act(() => marks().undo());
    expect(marks().lines).toEqual([[[10, 20], [30, 40]]]);
    act(() => marks().draw([[5, 5]]));
    act(() => marks().clear());
    expect(marks().lines).toEqual([]);
    expect(marks().on).toBe(true);
  });

  it("are a path, and a single press is a dot", () => {
    expect(pathOf([[10, 20], [30, 40], [50, 45]])).toBe("M10 20L30 40L50 45");
    expect(pathOf([[10, 20]])).toBe("M10 20L10.01 20");
  });

  it("become a picture of the view as it is, at most 1600 across, with the lines where they lie on the screen", async () => {
    const { marks } = drawn();
    const file = await marks().file();
    expect(file).toMatchObject({ name: MARKED, type: "image/png" });
    expect(MARKED).toBe("Marked view.png");
    expect(made).toEqual([[1600, 900]]);
    expect(pen.drawImage).toHaveBeenLastCalledWith(marks().view.current, 0, 0, 1600, 900);
    expect([pen.moveTo.mock.lastCall, pen.lineTo.mock.lastCall]).toEqual([[20, 40], [60, 80]]); // two dots of the picture for each point of the screen
    expect(pen.stroke).toHaveBeenCalledTimes(2); // its rim, and the pen
    expect(marks().lines).toHaveLength(1); // they stay until the message has them
  });

  it("make no picture when there are none", async () => {
    const { marks } = drawn();
    act(() => marks().clear());
    expect(await marks().file()).toBeNull();
    expect(made).toEqual([]);
  });

  it("make a smaller picture when it is too heavy for the server", async () => {
    const { marks } = drawn();
    heavy = 2;
    expect((await marks().file())?.size).toBe(10);
    expect(made).toEqual([[1600, 900], [1200, 675], [900, 506]]);
  });

  it("leave the view when it moves, and the picture of how it was is kept", async () => {
    const { marks, keep } = drawn();
    expect(pen.drawImage).toHaveBeenCalledOnce(); // the view under the line, kept when it was drawn
    act(() => marks().moved());
    expect(marks().lines).toEqual([]);
    await waitFor(() => expect(keep).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ name: MARKED })));
    expect(pen.drawImage).toHaveBeenCalledOnce(); // and not the view as it is now
    expect(pen.lineTo).toHaveBeenLastCalledWith(60, 80);
    act(() => marks().moved());
    expect(keep).toHaveBeenCalledOnce(); // nothing was drawn on the new view
  });

  it("belong to the design that they were drawn on", () => {
    const { marks, rerender } = drawn();
    rerender({ of: "hook" });
    expect(marks().lines).toEqual([]);
    expect(marks().on).toBe(false);
  });
});

const version = (design: string): Version => ({ design, number: 1, size_mm: [1, 1, 1], sizes: {}, schema: {}, notes: [], code: "", ours: true, why: "First", made_at: "2026-12-26T10:00:00Z", mesh: { vertices: [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1], indices: [0, 1, 2, 0, 1, 3] } });
const design = (id: string): Design => ({ id, title: id, made_at: "2026-12-26T10:00:00Z", shown: 1, versions: [{ number: 1, why: "First", made_at: "2026-12-26T10:00:00Z" }] });
const hook: WholeDesign = { design: design("Hook"), version: version("Hook"), talk: [], busy: false, permission: null };
const health = {
  facings: {}, version: "", source: "", draws: true, why_not: null, designs_folder: "", designs: { folder: "~/Open Maker", there: true, count: 1, moving: null, note: null }, knows: "", knows_chars: 4000, message_chars: 400,
  ais: [{ id: "claude-code", name: "Claude Code", state: "ready", says: "", chosen: true, models: [], tried: true, version: "", model: "", thinking: "", worked_at: null }],
  takes: { files: 10, bytes: { picture: 40_000_000 }, kinds: { png: "picture" }, folder: false }, update: { possible: false, on: false, version: null, what: [], passed: null, looked: null, looking: false, state: "", says: "" }, print_page: null, examples: [], examples_state: "here", examples_on: false, filaments: false,
} as unknown as Health;

describe("the pen in the window", () => {
  /** The whole window with a design in it, and a server that keeps what it was asked. `takes`: whether it takes the picture. */
  async function opened(takes = true, busy = false) {
    const asked: [string, unknown][] = [];
    window.localStorage.setItem("open-maker.design", "Hook");
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    vi.stubGlobal("fetch", vi.fn(async (path: string, how?: RequestInit) => {
      const says = (data: unknown) => new Response(JSON.stringify({ ok: true, data }));
      const body = how?.body;
      asked.push([path, body instanceof Blob ? decodeURIComponent((how!.headers as Record<string, string>)["X-File-Name"]!) : typeof body === "string" ? JSON.parse(body) : null]);
      if (path === "/api/files" && body instanceof Blob) return takes ? says({ file: { id: "m1", name: MARKED, kind: "picture", says: "Picture", trouble: "", picture: true } }) : new Response(JSON.stringify({ ok: false, error: { message: "This picture could not be read." } }), { status: 422 });
      if (path === "/api/say") return new Response(`event: begun\ndata: ${JSON.stringify({ design: hook.design })}\n\nevent: text\ndata: {"piece":"Thicker now."}\n\nevent: over\ndata: ${JSON.stringify({ design: hook.design, seconds: 1, next: [] })}\n\n`);
      if (path === "/api/health") return says(health);
      if (path === "/api/designs/Hook") return says({ ...hook, busy });
      return says({ ais: health.ais, designs: [], roots: [], deleted_ones: 0, reading: false, files: [], deleted: [], plugins: [], filaments: [] });
    }));
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Mark" }));
    return asked;
  }
  const layer = () => screen.queryByRole("img", { name: "What you drew on the view" });
  const lines = () => Array.from(layer()?.querySelectorAll("g") ?? [], (one) => one.lastElementChild!.getAttribute("d"));
  const drag = (...places: [number, number][]) => {
    fireEvent.pointerDown(layer()!, { pointerId: 1, clientX: places[0]![0], clientY: places[0]![1] });
    for (const [clientX, clientY] of places.slice(1)) fireEvent.pointerMove(layer()!, { pointerId: 1, clientX, clientY });
    fireEvent.pointerUp(layer()!, { pointerId: 1 });
  };
  /** The names of the files that the server was given. */
  const files = (asked: [string, unknown][]) => asked.filter(([path, name]) => path === "/api/files" && name !== null).map(([, name]) => name);
  const box = () => within(screen.getByRole("group", { name: "What goes along" }));
  const field = () => screen.getByRole("textbox", { name: "Your message" });
  const say = async (words: string) => {
    await userEvent.type(field(), words);
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
  };

  it("draws where one drags, takes lines back, and Escape puts it down", async () => {
    await opened();
    const bar = within(screen.getByRole("group", { name: "Mark" }));
    expect(screen.queryByRole("toolbar")).toBeNull();
    expect(layer()).toHaveAttribute("data-on");
    expect(bar.getByRole("button", { name: "Undo" })).toBeDisabled();
    drag([40, 10], [41, 10], [60, 30], [80, 30]); // a hand that hardly moved adds nothing
    drag([200, 50]);
    expect(lines()).toEqual(["M40 10L60 30L80 30", "M200 50L200.01 50"]);
    expect(box().getByText(MARKED)).toBeVisible(); // it says that it goes along
    await userEvent.click(bar.getByRole("button", { name: "Undo" }));
    expect(lines()).toEqual(["M40 10L60 30L80 30"]);
    drag([5, 5], [9, 9]);
    fireEvent.keyDown(document.body, { key: "z", ctrlKey: true }); // the keys for Undo take a line, and not a step of the design
    expect(lines()).toEqual(["M40 10L60 30L80 30"]);
    await userEvent.click(bar.getByRole("button", { name: "Clear" }));
    expect(lines()).toEqual([]);
    expect(screen.queryByRole("group", { name: "What goes along" })).toBeNull();
    drag([10, 10], [50, 50]);
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("toolbar")).toBeVisible();
    expect(layer()).not.toHaveAttribute("data-on");
    drag([70, 70], [90, 90]); // without the pen a drag turns the design again
    expect(lines()).toEqual(["M10 10L50 50"]);
    await userEvent.click(screen.getByRole("button", { name: "Mark" }));
    await userEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.getByRole("toolbar")).toBeVisible();
  });

  it("clears the lines when their card is taken away", async () => {
    const asked = await opened();
    drag([10, 10], [50, 50]);
    await userEvent.click(box().getByRole("button", { name: `Take away ${MARKED}` }));
    expect(lines()).toEqual([]);
    expect(files(asked)).toEqual([]); // there was no file yet
  });

  it("brings the picture along with the next message, and the lines are gone", async () => {
    const asked = await opened();
    drag([10, 10], [50, 50]);
    await say("Make this bit thicker");
    await screen.findByText("Thicker now.");
    expect(files(asked)).toEqual([MARKED]);
    expect(asked.find(([path]) => path === "/api/say")?.[1]).toMatchObject({ message: "Make this bit thicker", design: "Hook", files: ["m1"] });
    expect(pen.lineTo).toHaveBeenLastCalledWith(100, 100);
    expect(layer()).toBeNull();
    expect(screen.getByRole("toolbar")).toBeVisible(); // the pen is put down
    expect(screen.queryByRole("group", { name: "What goes along" })).toBeNull();
  });

  it("keeps the words and the lines when the server doesn't take the picture", async () => {
    const asked = await opened(false);
    drag([10, 10], [50, 50]);
    await say("Make this bit thicker");
    expect(await screen.findByText(/This picture could not be read/)).toBeVisible();
    await waitFor(() => expect(field()).toHaveValue("Make this bit thicker"));
    expect(lines()).toEqual(["M10 10L50 50"]);
    expect(asked.some(([path]) => path === "/api/say")).toBe(false);
  });

  it("puts the picture into the box when the view moves, and takes the lines off it", async () => {
    const asked = await opened();
    drag([10, 10], [50, 50]);
    act(() => seen.props!.onMoved!());
    expect(layer()).toHaveAttribute("data-on"); // the pen stays in the hand, for the view as it is now
    expect(lines()).toEqual([]);
    await waitFor(() => expect(box().getByText("Picture")).toBeVisible()); // the server has it: a file like any other
    expect(files(asked)).toEqual([MARKED]);
    await say("And this one");
    await screen.findByText("Thicker now.");
    expect(asked.find(([path]) => path === "/api/say")?.[1]).toMatchObject({ files: ["m1"] });
    expect(files(asked)).toHaveLength(1);
  });

  it("gives them to a message that waits until the AI is done", async () => {
    const asked = await opened(true, true);
    drag([10, 10], [50, 50]);
    await say("Make this bit thicker");
    const waits = await screen.findByRole("group", { name: "What waits" });
    expect(waits).toHaveTextContent("Make this bit thicker");
    expect(within(waits).getByText(MARKED)).toBeVisible();
    expect(files(asked)).toEqual([MARKED]);
    expect(layer()).toBeNull();
    await userEvent.click(within(waits).getByRole("button", { name: "Take it away" })); // the browser keeps what waits, and no other test should find it
  });
});
