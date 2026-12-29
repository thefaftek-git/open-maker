import { useEffect, useId, useRef, useState, type CSSProperties, type KeyboardEvent } from "react";
import { Icon, IconButton } from "../components/Icon";
import { useEscape } from "../lib/keyboard";
import { HIGH, plotOf, WIDE } from "./plot";
import type { Values } from "./reckon";
import type { Input, Sum } from "./said";
import type { Sums } from "./useSums";
import { figure, figuresOf, onStop, saysValue, startOf, verdictOf, withUnit, type Figured } from "./words";
import "../components/adjust.css";
import "../steps/steps.css";
import "./sums.css";

export interface SumsCardProps {
  sums: Sums;
  version: number;
  right: number;
  rests: boolean;
  onAsk: (message: string) => void;
  onClose: () => void;
}

const SET_UP = "Set up a calculator for the number that matters most in this design, such as how strong its motor has to be, how fast it goes or how much it carries. Give me a slider for each number that I may want to change, say where each start value comes from, mark everything that is only assumed, and tell me in plain words what comes out.";
const askAbout = ({ title, inputs }: Sum, values: Values, figures: Figured[]) => {
  const stand = inputs.map(({ name, label, unit }) => `${label} ${withUnit(saysValue(values[name]!), unit)}`).join(", ");
  const wrong = figures.filter(({ warns }) => warns).map(({ result, found, warns }) => `${result.label}${typeof found === "number" ? ` is ${withUnit(figure(found, result.digits), result.unit)}` : ""}: ${warns}`).join(". ");
  return `In the calculator “${title}”, with ${stand}: ${wrong}. Say what this means for the design, and what you would change. Tell me first which of these numbers are only assumed.`.slice(0, 2500);
};

/** At the right of the design: the calculators that an AI has set up, and the sliders and figures of the one that is open. */
export function SumsCard({ sums, version, right, rests, onAsk, onClose }: SumsCardProps) {
  useEscape(onClose);
  const { said, trouble, sum, choose } = sums;
  const id = useId();
  return (
    <section className="card steps sums" aria-label="Work it out" data-below={!right || undefined} style={{ right: right || undefined }}>
      <div className="head"><b>Work it out</b><IconButton icon="close" label="Close" onClick={onClose} /></div>
      {!said ? <p className="whose" role="status">{trouble || "Looking for calculators"}</p>
        : said.version === null || !said.sums.length ? (
          <div className="whose"><p>A calculator has a slider for each number that an answer depends on, and shows what comes out as you move one.</p><button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(SET_UP)}>Let my AI set one up</button></div>
        ) : (
          <div className="all-sums">
            {said.version === version ? null : <p className="soft older">It was set up for version {said.version}. What has changed since then isn’t in its start values.</p>}
            <ul>
              {said.sums.map((one) => {
                const figures = figuresOf(one, sums.values(one));
                const verdict = verdictOf(figures);
                const open = one === sum;
                return (
                  <li key={one.id}>
                    <button type="button" className="its-title" aria-expanded={open} aria-controls={open ? `${id}${one.id}` : undefined} onClick={() => choose(open ? null : one.id)}>
                      <b>{one.title}</b>
                      {verdict ? <span data-verdict={verdict[2]}><Icon name={verdict[1]} size="small" /> {verdict[0]}</span> : null}
                    </button>
                    {open ? <div id={`${id}${one.id}`} className="opened"><Opened sum={one} sums={sums} figures={figures} rests={rests} onAsk={onAsk} /></div> : null}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
    </section>
  );
}

function Opened({ sum, sums, figures, rests, onAsk }: Pick<SumsCardProps, "sums" | "rests" | "onAsk"> & { sum: Sum; figures: Figured[] }) {
  const values = sums.values(sum);
  const start = startOf(sum);
  const letters = Math.max(3, ...sum.inputs.flatMap(({ min, max, step, value }) => [min, max, value, min + step].map((one) => saysValue(one).length)));
  return (
    <>
      <p>{sum.says}</p>
      <div className="inputs" style={{ "--digits": letters } as CSSProperties}>
        {sum.inputs.map((input) => <Slider key={input.name} input={input} value={values[input.name]!} onMove={(value) => sums.move(sum, input.name, value)} />)}
      </div>
      <button type="button" className="quiet-press" disabled={sum.inputs.every(({ name }) => values[name] === start[name])} onClick={() => sums.reset(sum)}>Start values</button>
      <ul className="figures">
        {figures.map(({ result, found, warns }) => (
          <li key={result.name} data-warns={warns ? true : undefined}>
            <span className="soft">{result.label}</span>
            <b>{typeof found === "number" ? <>{figure(found, result.digits)}{result.unit ? <small> {result.unit}</small> : null}</> : "–"}</b>
            {warns ? <span className="late"><Icon name="look" size="small" /> {warns}</span> : null}
          </li>
        ))}
      </ul>
      {figures.some(({ warns }) => warns) ? <button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(askAbout(sum, values, figures))}>Ask my AI what to do</button> : null}
      <Plot sum={sum} values={values} />
      {sum.notes.length ? <div><h3>Good to know</h3><ul className="notes">{sum.notes.map((note, at) => <li key={at}>{note}</li>)}</ul></div> : null}
      <details>
        <summary>How it is worked out</summary>
        <ul className="formulas">{sum.results.map(({ name, label, formula }) => <li key={name}><span>{label}</span> <code>= {formula}</code></li>)}</ul>
        <ul className="formulas">{sum.inputs.map(({ name, label }) => <li key={name}><code>{name}</code> <span>is {label}</span></li>)}{sum.results.map(({ name, label }) => <li key={name}><code>{name}</code> <span>is {label}</span></li>)}</ul>
      </details>
      <p className="soft">Worked out from these numbers alone. Nothing was measured.</p>
    </>
  );
}

const read = (text: string) => (text.trim() ? Number(text.trim().replace(",", ".")) : NaN);

/** One number to move: its name, a field to type it in, and a slider. What is typed may lie between two stops of the slider, but never past its ends. */
function Slider({ input, value, onMove }: { input: Input; value: number; onMove: (value: number) => void }) {
  const [typed, setTyped] = useState<string | null>(null);
  const [limit, setLimit] = useState("");
  const began = useRef<number | null>(null); // where it stood before somebody typed
  const id = useId();
  useEffect(() => {
    if (!limit) return;
    const timer = window.setTimeout(() => setLimit(""), 2200);
    return () => window.clearTimeout(timer);
  }, [limit]);

  /** Never refused: brought to the nearest that is possible, and said so. */
  const within = (asked: number) => {
    setLimit(asked > input.max ? "Most" : asked < input.min ? "Least" : "");
    return Number(Math.min(input.max, Math.max(input.min, asked)).toFixed(6)) + 0;
  };
  const type = (text: string) => {
    began.current ??= value;
    setTyped(text);
    setLimit("");
    const asked = read(text);
    if (asked >= input.min && asked <= input.max) onMove(within(asked));
  };
  const take = () => {
    if (typed === null) return;
    const asked = read(typed);
    setTyped(null);
    began.current = null;
    if (Number.isFinite(asked)) onMove(within(asked));
  };
  const back = () => {
    setTyped(null);
    if (began.current !== null) onMove(began.current);
    began.current = null;
  };
  const press = (event: KeyboardEvent<HTMLInputElement>) => {
    const way = { ArrowUp: 1, ArrowDown: -1 }[event.key];
    if (way) {
      event.preventDefault();
      const from = typed !== null && Number.isFinite(read(typed)) ? read(typed) : value;
      setTyped(null);
      began.current = null;
      onMove(onStop(within(from + way * input.step * (event.shiftKey ? 10 : 1)), input));
    } else if (event.key === "Enter") take();
    else if (event.key === "Escape" && typed !== null) {
      event.stopPropagation(); // what was typed goes, and the card stays
      back();
    }
  };
  const says = saysValue(value);
  return (
    <div className="size">
      <label className="name" htmlFor={id}>{input.label}</label>
      <span className="limit" role="status">{limit}</span>
      <span className="entry">
        <input id={id} inputMode="decimal" autoComplete="off" value={typed ?? says} onFocus={(event) => event.target.select()} onChange={(event) => type(event.target.value)} onBlur={take} onKeyDown={press} />
        {input.unit ? <em>{input.unit}</em> : null}
      </span>
      <input type="range" aria-label={`${input.label}, slider`} aria-valuetext={withUnit(says, input.unit)} min={input.min} max={input.max} step={input.step} value={value} style={{ "--at": `${((value - input.min) / (input.max - input.min)) * 100}%` } as CSSProperties} onChange={(event) => { setTyped(null); began.current = null; onMove(onStop(Number(event.target.value), input)); }} />
    </div>
  );
}

/** Lines are told apart by how they are drawn, and not by their colour alone. */
const DRAWN = [undefined, "7 4", "2 4"];

/** The results over the whole way of one slider, and a mark where it stands. */
function Plot({ sum, values }: { sum: Sum; values: Values }) {
  const plot = plotOf(sum, values);
  if (!plot) return null;
  const { x, lines, low, high, mark, limits } = plot;
  const { unit, digits } = lines[0]!.result;
  const says = (value: number) => withUnit(figure(value, digits), unit);
  const names = lines.map(({ result }) => result.label);
  return (
    <figure className="plot">
      <figcaption>{names.length > 1 ? "How they change" : `How ${names[0]} changes`} with {x.label}</figcaption>
      <span className="top">{says(high)}</span>
      <svg viewBox={`0 0 ${WIDE} ${HIGH}`} role="img" aria-label={`${names.join(", ")} for ${x.label} from ${withUnit(saysValue(x.min), x.unit)} to ${withUnit(saysValue(x.max), x.unit)}. The picture goes from ${says(low)} to ${says(high)}.`}>
        {limits.map(({ y, value }) => <path key={value} className="limit" d={`M0 ${Number(y.toFixed(1))}H${WIDE}`} />)}
        <path className="mark" d={`M${Number(mark.toFixed(1))} 0V${HIGH}`} />
        {lines.map(({ result, d }, at) => <path key={result.name} className="line" data-line={at} d={d} strokeDasharray={DRAWN[at]} />)}
        {lines.map(({ result, here }, at) => (here ? <circle key={result.name} data-line={at} cx={Number(here[0].toFixed(1))} cy={Number(here[1].toFixed(1))} r={3.5} /> : null))}
      </svg>
      <span className="bottom">{says(low)}</span>
      <span className="ends"><span>{withUnit(saysValue(x.min), x.unit)}</span><span>{x.label}</span><span>{withUnit(saysValue(x.max), x.unit)}</span></span>
      {lines.length > 1 || limits.length ? (
        <ul>
          {lines.length > 1 ? lines.map(({ result }, at) => <li key={result.name}><svg viewBox="0 0 24 6" aria-hidden="true"><path className="line" data-line={at} d="M1 3H23" strokeDasharray={DRAWN[at]} /></svg>{result.label}</li>) : null}
          {limits.map(({ value }) => <li key={value}><svg viewBox="0 0 24 6" aria-hidden="true"><path className="limit" d="M1 3H23" /></svg>What is good ends at {says(value)}</li>)}
        </ul>
      ) : null}
    </figure>
  );
}
