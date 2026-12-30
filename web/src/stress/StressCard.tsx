import { useUnits } from "../lib/units";
import { useId, type CSSProperties, type ReactNode } from "react";
import { Icon, IconButton } from "../components/Icon";
import { useEscape } from "../lib/keyboard";
import { useDark } from "../start/look";
import { twoDigits, useBend, type Bend } from "./bend";
import type { Test } from "./said";
import { TONES, topOf } from "./tones";
import type { Stress } from "./useStress";
import { pushes, saysMoves, saysMpa, saysNewtons, takes, VERDICTS } from "./words";
import "./stress.css";

export interface StressCardProps {
  stress: Stress;
  version: number;
  right: number;
  rests: boolean;
  onAsk: (message: string) => void;
  onClose: () => void;
}

const SET_UP = "Set up a stress test for the part of this design that has to carry the most. Say which part it is, where it is held, what pushes on it and how hard. Take the loads and materials that the file and I have said, mark everything else as assumed, and tell me in plain words whether it holds.";
const askAbout = ({ title, part, verdict, why }: Test) => `The stress test “${title}” says that ${part} ${verdict === "fails" ? "gives way" : "comes close to its limit"}. ${why} Say what this means for the design, and how you would make it hold. Tell me first which loads or materials are only assumed.`.slice(0, 2500);
const HOLDS = { fixed: "Held firmly", pin: "Turns on a pin", slides: "Can slide" } as const;
const LISTED = 6;

/** At the right of the design: the tests that an AI has set up, and what came of the one that is open. */
export function StressCard({ stress, version, right, rests, onAsk, onClose }: StressCardProps) {
  useUnits();
  useEscape(onClose);
  const { said, trouble, test, choose } = stress;
  const id = useId();
  return (
    <section className="card steps stress" aria-label="Stress test" data-below={!right || undefined} style={{ right: right || undefined }}>
      <div className="head"><b>Stress test</b><IconButton icon="close" label="Close" onClick={onClose} /></div>
      {!said ? <p className="whose" role="status">{trouble || "Looking for tests"}</p>
        : said.version === null || !said.tests.length ? (
          <div className="whose"><p>A stress test works out how far a part bends under a load, and how much more it would take until it gives way.</p><button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(SET_UP)}>Let my AI set one up</button></div>
        ) : (
          <div className="tests">
            {said.version === version ? null : <p className="soft older">It came from version {said.version}. What has changed since then isn’t in it.</p>}
            <ul>
              {said.tests.map((one) => {
                const [says, sign] = VERDICTS[one.verdict];
                const open = one === test;
                return (
                  <li key={one.id}>
                    <button type="button" className="its-title" aria-expanded={open} aria-controls={open ? `${id}${one.id}` : undefined} onClick={() => choose(open ? null : one.id)}>
                      <b>{one.title}</b>
                      <span data-verdict={one.verdict}><Icon name={sign} size="small" /> {says}</span>
                    </button>
                    {open ? <div id={`${id}${one.id}`} className="opened"><Opened test={one} stress={stress} rests={rests} onAsk={onAsk} /></div> : null}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
    </section>
  );
}

function Opened({ test, stress: { shown, unseen }, rests, onAsk }: Pick<StressCardProps, "stress" | "rests" | "onAsk"> & { test: Test }) {
  const load = takes(test);
  const here = shown?.test === test ? shown : null;
  return (
    <>
      <p>{test.says}</p>
      <p className="why">{test.why}</p>
      {test.verdict === "fails" || test.verdict === "close" ? <button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(askAbout(test))}>Ask my AI what to do</button> : null}
      <Scale test={test} />
      {here ? <Bends bend={here.bend} /> : <p className="soft" role="status">{unseen || "Getting its picture"}</p>}
      <dl>
        <Row says="Part">{test.part}</Row>
        <Row says="Material">{test.material}{test.sure ? "" : " (assumed)"}</Row>
        <Row says="Load">{saysNewtons(test.force_n)}</Row>
        <Row says="It takes">{load ? <b>{load.load}</b> : "Nobody can say how much"}</Row>
        {load ? <Row says="What decides">{load.decides}</Row> : null}
        <Row says="Largest stress">{saysMpa(test.largest_mpa)} of {saysMpa(test.allowed_mpa)} allowed</Row>
        <Row says="Moves by">{saysMoves(test.moves_mm)}</Row>
      </dl>
      <Signs test={test} />
      {test.notes.length ? <div><h3>Good to know</h3><ul className="notes">{test.notes.map((note, at) => <li key={at}>{note}</li>)}</ul></div> : null}
      <p className="soft">This is an estimate, worked out from the shape as drawn. Nothing was tested.</p>
    </>
  );
}

const Row = ({ says, children }: { says: string; children: ReactNode }) => <div><dt>{says}</dt><dd>{children}</dd></div>;

/** Which colour is how much. The arrow stands at the largest stress of this test, the line at what is allowed when there is more than that. */
function Scale({ test }: { test: Test }) {
  const tones = TONES[useDark() ? "dark" : "light"];
  const top = topOf(test);
  const over = test.allowed_mpa < top;
  return (
    <div className="scale" role="img" aria-label={`The colours go from 0 to ${saysMpa(top)}. The largest stress here is ${saysMpa(test.largest_mpa)}, and ${saysMpa(test.allowed_mpa)} are allowed.`}>
      <i style={{ background: `linear-gradient(to right, ${tones.join(", ")})` }}>
        <em className="largest" style={{ "--at": test.largest_mpa / top } as CSSProperties} />
        {over ? <em className="allowed" style={{ "--at": test.allowed_mpa / top } as CSSProperties} /> : null}
      </i>
      <span>0</span><span>{saysMpa(top)}{over ? "" : " allowed"}</span>
      <span className="marks"><em className="largest" /> {saysMpa(test.largest_mpa)}, the largest here</span>
      {over ? <span className="marks"><em className="allowed" /> {saysMpa(test.allowed_mpa)}, allowed</span> : null}
    </div>
  );
}

function Bends({ bend }: { bend: Bend }) {
  const at = useBend(bend);
  const id = useId();
  if (bend.most <= 1) return null; // it doesn't move, or one sees it as it is
  const times = twoDigits(bend.times);
  const says = at === 0 ? "true size" : `× ${times}`;
  return (
    <div className="bends">
      <label htmlFor={id}>Show how it bends</label><output htmlFor={id}>{says}</output>
      <input id={id} type="range" min={0} max={100} value={at * 100} aria-valuetext={at === 0 ? "At its true size" : `${times} times as far as it really bends`} style={{ "--at": `${at * 100}%` } as CSSProperties} onChange={(event) => bend.pull(Number(event.target.value) / 100)} />
    </div>
  );
}

/** What the arrows and the small signs in the picture mean. */
function Signs({ test: { loads, holds } }: { test: Test }) {
  const kinds = (["fixed", "pin", "slides"] as const).map((kind) => [kind, holds.filter((one) => one.kind === kind).length] as const).filter(([, many]) => many);
  if (!loads.length && !kinds.length) return null;
  return (
    <div>
      <h3>In the picture</h3>
      <ul className="signs">
        {loads.slice(0, LISTED).map(({ force }, at) => <li key={at}><Sign d="M4 12h15M14 7l5 5-5 5" /><span>Pushes with {saysNewtons(Math.hypot(...force))} <span className="soft">{["X", "Y", "Z"].map((axis, side) => `${axis}\u00a0${round(pushes(force[side]!))}`).join(", ")}</span></span></li>)}
        {loads.length > LISTED ? <li><Sign d="M4 12h15M14 7l5 5-5 5" />and {loads.length - LISTED} more</li> : null}
        {kinds.map(([kind, many]) => <li key={kind}><Sign d={SIGNS[kind]} full />{HOLDS[kind]}{many > 1 ? `, at ${many} places` : ""}</li>)}
      </ul>
    </div>
  );
}

/** As the box, the ball and the lozenge look in the picture. */
const SIGNS = { fixed: "M6 6h12v12H6Z", pin: "M18.500 12a6.500 6.500 0 1 1-13 0 6.500 6.500 0 0 1 13 0Z", slides: "M12 4l8 8-8 8-8-8Z" };
const Sign = ({ d, full = false }: { d: string; full?: boolean }) => <svg className="icon" data-size="small" data-full={full || undefined} viewBox="0 0 24 24" aria-hidden="true"><path d={d} /></svg>;

const round = (side: number) => Math.round(side) + 0;
