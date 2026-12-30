import { useFrame } from "@react-three/fiber";
import { useRef, useState, type PointerEvent } from "react";
import type { PerspectiveCamera } from "three";
import { pathOf, PEN, RIM, type Line, type Marks } from "./marks";

/** A hand that moved less than this drew nothing new. */
const NEAR = 2;
/** The eye is still where it was: less than a hundredth of a millimetre, of a point or of a dot. */
const STILL = 0.01;

const tenth = (one: number) => Math.round(one * 10) / 10;

/** Lies over the view. With the pen in the hand a drag draws a line, by mouse, finger or pen alike. Without it the lines only show, and the design can be turned. */
export function MarkLayer({ marks }: { marks: Marks }) {
  const hand = useRef<{ id: number; line: Line } | null>(null);
  const [drawing, setDrawing] = useState<Line | null>(null);
  if (!marks.on && !marks.lines.length && !drawing) return null;
  const at = (event: PointerEvent<SVGSVGElement>): [number, number] => {
    const { left, top } = event.currentTarget.getBoundingClientRect();
    return [tenth(event.clientX - left), tenth(event.clientY - top)];
  };
  const end = (event: PointerEvent<SVGSVGElement>) => {
    if (event.pointerId !== hand.current?.id) return;
    marks.draw(hand.current.line);
    hand.current = null;
    setDrawing(null);
  };
  return (
    <svg
      className="pen-marks"
      role="img"
      aria-label="What you drew on the view"
      data-on={marks.on || undefined}
      onPointerDown={(event) => {
        if (!marks.on || hand.current || event.button !== 0) return; // one line at a time, also with two fingers
        event.currentTarget.setPointerCapture(event.pointerId);
        hand.current = { id: event.pointerId, line: [at(event)] };
        setDrawing(hand.current.line);
      }}
      onPointerMove={(event) => {
        if (event.pointerId !== hand.current?.id) return;
        const [here, last] = [at(event), hand.current.line.at(-1)!];
        if (Math.hypot(here[0] - last[0], here[1] - last[1]) < NEAR) return;
        hand.current.line = [...hand.current.line, here];
        setDrawing(hand.current.line);
      }}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
    >
      {[...marks.lines, ...(drawing ? [drawing] : [])].map((line, at) => (
        <g key={at}>
          <path className="rim" d={pathOf(line)} strokeWidth={PEN + 2 * RIM} />
          <path d={pathOf(line)} strokeWidth={PEN} />
        </g>
      ))}
    </svg>
  );
}

/** Lives inside the picture, where the eye is known. Says when the view is another one: turned, moved aside, nearer, or of a new size. */
export function Moves({ onMoved }: { onMoved: () => void }) {
  const from = useRef<number[]>([]);
  useFrame(({ camera, gl }) => {
    const eye = camera as PerspectiveCamera;
    const now = [...eye.position.toArray(), ...eye.quaternion.toArray().map((one) => one * 100), eye.fov, eye.zoom, eye.view?.offsetX ?? 0, eye.view?.offsetY ?? 0, gl.domElement.width, gl.domElement.height];
    if (now.length === from.current.length && now.every((one, at) => Math.abs(one - from.current[at]!) < STILL)) return;
    const first = from.current.length === 0;
    from.current = now;
    if (!first) onMoved();
  });
  return null;
}
