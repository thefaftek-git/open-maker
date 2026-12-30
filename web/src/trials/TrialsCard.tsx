import { useId, type CSSProperties } from "react";
import { Icon, IconButton } from "../components/Icon";
import { useEscape } from "../lib/keyboard";
import { measures } from "../lib/words";
import { saysGrams } from "../weight/balance";
import type { Drive, Trial } from "./said";
import type { Trials } from "./useTrials";
import { kindsOf, needed, saysTime, VERDICTS } from "./words";
import "../steps/steps.css";
import "./trials.css";

export interface TrialsCardProps {
  trials: Trials;
  version: number;
  right: number;
  rests: boolean;
  onAsk: (message: string) => void;
  onClose: () => void;
}

const SET_UP = "Set up a trial of the most important thing that this design has to do, and run it. Say what moves, how far and how fast, what lies around, such as a ball with its size and weight, and what has to come true so that it works. Take the motors, weights and forces that the file and I have said, mark everything else as assumed, and tell me in plain words what came out.";
const askAbout = ({ title, why, drives }: Trial) => {
  const late = drives.filter(({ reached }) => !reached).map(({ joint }) => joint);
  return `The trial “${title}” didn’t work. ${why}${late.length ? ` These didn’t get to where they should go: ${late.join(", ")}.` : ""} Say what the reason is, and how you would change the design so that it works. Tell me first what in the trial is only assumed.`.slice(0, 2500);
};

/** At the right of the design: the trials that an AI has set up, and what came of the one that is open. */
export function TrialsCard({ trials, version, right, rests, onAsk, onClose }: TrialsCardProps) {
  useEscape(onClose);
  const { said, trouble, trial, choose } = trials;
  const id = useId();
  return (
    <section className="card steps trials" aria-label="Try it" data-below={!right || undefined} style={{ right: right || undefined }}>
      <div className="head"><b>Try it</b><IconButton icon="close" label="Close" onClick={onClose} /></div>
      {!said ? <p className="whose" role="status">{trouble || "Looking for trials"}</p>
        : said.version === null || !said.trials.length ? (
          <div className="whose"><p>A trial lets the design move in a simulation, with its motors, its weight and loose things such as balls, and shows what happens.</p><button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(SET_UP)}>Let my AI set one up</button></div>
        ) : (
          <div className="all-trials">
            {said.version === version ? null : <p className="soft older">It came from version {said.version}. What has changed since then isn’t in it.</p>}
            <ul>
              {said.trials.map((one) => {
                const [says, sign] = VERDICTS[one.verdict];
                const open = one === trial;
                return (
                  <li key={one.id}>
                    <button type="button" className="its-title" aria-expanded={open} aria-controls={open ? `${id}${one.id}` : undefined} onClick={() => choose(open ? null : one.id)}>
                      <b>{one.title}</b>
                      <span data-verdict={one.verdict}><Icon name={sign} size="small" /> {says}</span>
                    </button>
                    {open ? <div id={`${id}${one.id}`} className="opened"><Opened trial={one} trials={trials} rests={rests} onAsk={onAsk} /></div> : null}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
    </section>
  );
}

function Opened({ trial, trials: { run, ready, unseen }, rests, onAsk }: Pick<TrialsCardProps, "trials" | "rests" | "onAsk"> & { trial: Trial }) {
  const { kinds } = kindsOf(trial.things);
  return (
    <>
      <p>{trial.says}</p>
      <p className="why">{trial.why}</p>
      {trial.verdict === "fails" ? <button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(askAbout(trial))}>Ask my AI what to do</button> : null}
      {ready ? null : <p className="soft" role="status">{unseen || "Getting its motion"}</p>}
      {trial.marks.length ? (
        <div>
          <h3>What happened</h3>
          <ul className="moments">{trial.marks.map(({ at, says }, one) => <li key={one}><button type="button" disabled={!ready} data-hint="Show this moment" onClick={() => run.pull(at)}><span>{saysTime(at)} s</span> {says}</button></li>)}</ul>
        </div>
      ) : null}
      {trial.found?.length ? <div><h3>What came out</h3><ul className="notes">{trial.found.map((one, at) => <li key={at}>{one}</li>)}</ul></div> : null}
      {trial.drives.length ? <div><h3>The most force that each needed</h3><ul className="drives">{trial.drives.map((drive, one) => <Needs key={one} drive={drive} />)}</ul></div> : null}
      {kinds.length ? (
        <div>
          <h3>What lies around</h3>
          <ul className="things">{kinds.map(({ name, size, shape, grams, fixed, many, tone }, one) => <li key={one}><i style={{ background: tone }} /><span>{many > 1 ? `${many} × ` : ""}{name} <span className="soft">{shape === "ball" ? measures(size.slice(0, 1)) : measures(size)}, {fixed ? "stands still" : saysGrams(grams)}</span></span></li>)}</ul>
        </div>
      ) : null}
      {trial.notes.length ? <div><h3>Good to know</h3><ul className="notes">{trial.notes.map((note, at) => <li key={at}>{note}</li>)}</ul></div> : null}
      <p className="soft">This is a simulation, worked out from the shapes as drawn. Nothing was tried in reality.</p>
    </>
  );
}

function Needs({ drive }: { drive: Drive }) {
  const { joint, peak, allowed, reached } = drive;
  const share = allowed === null ? null : allowed > 0 ? Math.min(1, peak / allowed) : 1;
  return (
    <li>
      <b>{joint}</b>
      <span>{needed(drive)}</span>
      {share === null ? null : <i data-much={share >= 1 || undefined} style={{ "--share": share } as CSSProperties} />}
      {reached ? null : <span className="late"><Icon name="look" size="small" /> Didn’t get there</span>}
    </li>
  );
}
