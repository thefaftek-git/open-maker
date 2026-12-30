import { useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { bring } from "../bring/api";
import type { Brought, Shown } from "../bring/useBrought";

/** One line as the hand drew it: places on the view, in points from its top left corner. */
export type Line = [number, number][];

/** The name of the picture. The AI is told what a picture of this name is: open_maker/ai/instructions.md. */
export const MARKED = "Marked view.png";
/** Its longer side, at most. */
const MOST = 1600;
/** How wide the pen is on the screen, and the rim on each side of it. */
export const PEN = 3;
export const RIM = 1.5;
/** A server that can't make a picture smaller takes one of 2 MB (engine/reading.py). A heavier one is made smaller here. */
const FITS = 1_800_000;
const NONE: Line[] = [];

/** The pen for the view: what was drawn with it, and what becomes of that. */
export interface Marks {
  /** The lines on the view, the oldest first. */
  lines: Line[];
  /** The pen is in the hand: a drag draws a line, and doesn't turn the design. */
  on: boolean;
  /** The picture of the design that the lines lie on. */
  view: RefObject<HTMLCanvasElement | null>;
  pen: (on: boolean) => void;
  draw: (line: Line) => void;
  /** Takes the last line away. */
  undo: () => void;
  clear: () => void;
  /** The view is another one now, so the lines no longer lie where they were drawn. They leave it, and what they showed is kept as a picture. */
  moved: () => void;
  /** The view as it is now, with the lines on it. Nothing when there are none. */
  file: () => Promise<File | null>;
}

/** A picture of the view, and how many of its dots one point of the screen is. */
interface Copy {
  picture: HTMLCanvasElement;
  per: number;
}

/** A colour of the page, as it is where the view stands. */
const tint = (view: Element, name: string, or: string) => getComputedStyle(view).getPropertyValue(name).trim() || or;

/** A single place is a dot: a line so short that only its round ends show. */
const whole = (line: Line): Line => (line.length === 1 ? [line[0]!, [line[0]![0] + 0.01, line[0]![1]]] : line);

/** The line as an SVG path. */
export const pathOf = (line: Line) => whole(line).map(([x, y], at) => `${at ? "L" : "M"}${x} ${y}`).join("");

/** The view as it is drawn right now, on the ground of the page, with its longer side at most `MOST`. */
function copyOf(view: HTMLCanvasElement): Copy {
  const fit = Math.min(1, MOST / Math.max(1, view.width, view.height));
  const picture = document.createElement("canvas");
  picture.width = Math.max(1, Math.round(view.width * fit));
  picture.height = Math.max(1, Math.round(view.height * fit));
  const to = picture.getContext("2d");
  if (to) {
    to.fillStyle = tint(view, "--stage", "#eeebe2"); // the view itself is clear where nothing is drawn
    to.fillRect(0, 0, picture.width, picture.height);
    to.drawImage(view, 0, 0, picture.width, picture.height);
  }
  return { picture, per: picture.width / Math.max(1, view.clientWidth || view.width) };
}

/** The lines on that copy, as they lie on the screen: for each first its rim, then the pen. */
function drawOn({ picture, per }: Copy, lines: Line[], view: Element): HTMLCanvasElement {
  const to = picture.getContext("2d");
  if (!to) return picture;
  const thick = Math.max(per, 2 / PEN); // on a small picture of a large screen the pen stays two dots wide
  to.lineCap = "round";
  to.lineJoin = "round";
  for (const line of lines) {
    to.beginPath();
    whole(line).forEach(([x, y], at) => (at ? to.lineTo(x * per, y * per) : to.moveTo(x * per, y * per)));
    for (const [colour, wide] of [[tint(view, "--paper", "#fffefb"), PEN + 2 * RIM], [tint(view, "--red", "#c02a1f"), PEN]] as const) {
      to.strokeStyle = colour;
      to.lineWidth = wide * thick;
      to.stroke();
    }
  }
  return picture;
}

const png = (picture: HTMLCanvasElement) => new Promise<Blob | null>((done) => picture.toBlob(done, "image/png"));

/** The picture as a file. One that is too heavy is made smaller until it fits. */
async function fileOf(picture: HTMLCanvasElement): Promise<File | null> {
  let blob = await png(picture);
  for (let tries = 0; blob && blob.size > FITS && tries < 3; tries += 1) {
    const less = document.createElement("canvas");
    less.width = Math.max(1, Math.round(picture.width * 0.75));
    less.height = Math.max(1, Math.round(picture.height * 0.75));
    less.getContext("2d")?.drawImage(picture, 0, 0, less.width, less.height);
    picture = less;
    blob = await png(picture);
  }
  return blob ? new File([blob], MARKED, { type: "image/png" }) : null;
}

/**
 * Lines that somebody draws on the view, to show an AI what they mean. They lie on the screen and not on the design. So they are only true for
 * the view they were drawn on: when that moves they leave it, and `keep` gets the picture of how it was. `of` is the design: another one has none.
 */
export function useMarks(of: string | null, keep: (file: File) => void): Marks {
  const [lines, setLines] = useState(NONE);
  const [on, setOn] = useState(false);
  const [was, setWas] = useState(of);
  if (was !== of) {
    setWas(of);
    setLines(NONE);
    setOn(false);
  }
  const view = useRef<HTMLCanvasElement>(null);
  const under = useRef<Copy | null>(null); // the view as it was when the last line was drawn
  const kept = useRef(keep);
  useEffect(() => {
    kept.current = keep;
  });
  return useMemo<Marks>(() => ({
    lines,
    on,
    view,
    pen: setOn,
    draw: (line) => {
      under.current = view.current && copyOf(view.current);
      setLines((before) => [...before, line]);
    },
    undo: () => setLines((before) => before.slice(0, -1)),
    clear: () => setLines(NONE),
    moved: () => {
      const copy = under.current;
      if (!lines.length) return;
      setLines(NONE);
      if (copy && view.current) void fileOf(drawOn(copy, lines, view.current)).then((file) => file && kept.current(file));
    },
    file: async () => (lines.length && view.current ? fileOf(drawOn(copyOf(view.current), lines, view.current)) : null),
  }), [lines, on]);
}

/** Its card in the box, while the lines are on the view: the picture is only made when the message goes. */
const CARD: Shown = { key: "marked-view", id: "", name: MARKED, kind: "picture", says: "The view with your lines", trouble: "", picture: false };

/** What the box shows: with lines on the view, one more card. Its cross takes the lines away. */
export const shownWith = (brought: Brought, marks: Marks): Brought =>
  marks.lines.length ? { ...brought, waiting: [...brought.waiting, CARD], remove: (key) => (key === CARD.key ? marks.clear() : brought.remove(key)) } : brought;

/**
 * Just before a message goes: the view with its lines becomes one more file in the box, and the lines are gone. When the server doesn't take
 * the picture, this throws what it says, and the lines stay.
 */
export async function bringMarked(marks: Marks, brought: Pick<Brought, "giveBack">): Promise<void> {
  const file = await marks.file();
  if (!file) return;
  const { file: card } = await bring.file(file);
  brought.giveBack([{ ...card, key: card.id }]);
  marks.clear();
  marks.pen(false);
}
