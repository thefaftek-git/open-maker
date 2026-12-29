import { useEffect, useRef, type ButtonHTMLAttributes, type CSSProperties, type KeyboardEvent, type Ref } from "react";
import { Drawn } from "../components/Icon";
import type { Run } from "./run";
import type { Trial } from "./said";
import { useRun } from "./useTrials";
import { saysTime } from "./words";
import "../steps/steps.css";
import "./trials.css";

/** With the pen of `components/Icon.tsx`. */
const SIGNS = { begin: "M16.500 6.500 9.500 12l7 5.500ZM6.500 6.500v11", play: "M8 5.500v13L18.500 12Z", pause: "M8.500 6v12M15.500 6v12" } as const;
const SPEEDS = [[1, "1", "As fast as it is"], [0.25, "1/4", "At a quarter of the speed"], [0.1, "1/10", "At a tenth of the speed"]] as const;
/** So far goes a press of an arrow key, in seconds. */
const A_KEY = 0.1;

const Press = ({ sign, label, ...rest }: { sign: keyof typeof SIGNS; label: string } & ButtonHTMLAttributes<HTMLButtonElement> & { ref?: Ref<HTMLButtonElement> }) => (
  <button type="button" className="icon-button" aria-label={label} data-hint={label} {...rest}><Drawn d={SIGNS[sign]} /></button>
);

export interface TimeLineProps {
  run: Run;
  trial: Trial;
  /** It is there, and can be played. */
  ready: boolean;
  onDone: () => void;
  /** For how high it is, on a phone. */
  barRef?: Ref<HTMLDivElement> | undefined;
}

/** The line of time under the design while a trial is open. It stands where the tools were. */
export function TimeLine({ run, trial, ready, onDone, barRef }: TimeLineProps) {
  const goes = useRun(run, (one) => one.goes, false) && ready;
  const speed = useRun(run, (one) => one.speed, 1);
  const lasts = ready ? run.lasts : trial.seconds;
  const line = useRef<HTMLSpanElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const count = useRef<HTMLSpanElement>(null);
  const player = useRef<HTMLButtonElement>(null);

  // With each picture only these few words are written, past React.
  useEffect(() => {
    const put = () => {
      if (!line.current || !input.current || !count.current) return;
      const at = ready ? run.at : 0;
      input.current.value = String(at);
      input.current.setAttribute("aria-valuetext", `${saysTime(at)} of ${saysTime(lasts)} seconds`);
      line.current.style.setProperty("--at", String(lasts > 0 ? at / lasts : 0));
      line.current.querySelectorAll("em").forEach((mark, one) => mark.toggleAttribute("data-done", (trial.marks[one]?.at ?? 0) < at));
      count.current.textContent = saysTime(at);
    };
    put();
    return run.listen(put);
  }, [run, ready, trial, lasts]);

  // The button that opened it is gone. Whoever is writing somewhere else goes on writing.
  useEffect(() => {
    if (ready && document.activeElement === document.body) player.current?.focus({ preventScroll: true });
  }, [ready]);
  useEffect(() => {
    if (!ready) return;
    const press = (event: globalThis.KeyboardEvent) => {
      if (event.key !== " " || event.repeat || event.metaKey || event.ctrlKey || event.altKey || document.activeElement !== document.body || event.defaultPrevented) return;
      event.preventDefault();
      run.turn();
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  }, [run, ready]);

  const press = (event: KeyboardEvent) => {
    const by = { ArrowRight: A_KEY, ArrowUp: A_KEY, ArrowLeft: -A_KEY, ArrowDown: -A_KEY }[event.key];
    if (event.key === " ") run.turn(); // a slider has no use for it
    else if (by) run.pull(run.at + by);
    else return;
    event.preventDefault();
  };
  return (
    <div ref={barRef} className="card bar step-line time-line" role="group" aria-label="The time in this trial">
      <Press sign="begin" label="Back to the start" disabled={!ready} onClick={run.begin} />
      <Press ref={player} sign={goes ? "pause" : "play"} label={goes ? "Pause" : "Play"} disabled={!ready} onClick={run.turn} />
      <span ref={line} className="slide">
        {trial.marks.map(({ at }, one) => <em key={one} style={{ "--step": lasts > 0 ? Math.min(1, at / lasts) : 0 } as CSSProperties} />)}
        <i />
        <input ref={input} type="range" min={0} max={lasts} step="any" defaultValue={0} disabled={!ready} aria-label="Where you are" onChange={(event) => run.pull(Number(event.target.value))} onKeyDown={press} />
      </span>
      <span className="time-count" aria-hidden="true"><b ref={count} /> <span>of {saysTime(lasts)} s</span></span>
      <span className="speeds" role="group" aria-label="Speed">
        {SPEEDS.map(([much, says, label]) => <button key={much} type="button" className="text-button" aria-label={label} data-hint={label} aria-pressed={speed === much} onClick={() => run.pace(much)}>{says}</button>)}
      </span>
      <button type="button" className="done" onClick={onDone}>Done</button>
    </div>
  );
}
