import { IconButton } from "../components/Icon";
import { useEscape } from "../lib/keyboard";
import { ANSWER, FOR, HOW_BAD, inOrder, stillOpen, type Hazard } from "./said";
import type { Safety } from "./useSafety";
import "../steps/steps.css";
import "./safety.css";

export interface SafetyCardProps {
  safety: Safety;
  version: number;
  right: number;
  rests: boolean;
  /** The names of the parts, to light the ones that a hazard is at. */
  names: string[];
  lit: number | null;
  onLight: (at: number | null) => void;
  onAsk: (message: string) => void;
  onClose: () => void;
}

const GO_THROUGH = "Go through what could hurt somebody with this design, and write it down with the safety check: who uses it and who comes near it, where fingers get caught, what is sharp, whether it tips or breaks, what holds energy, what gets hot, and what a child could do with it. Take away what the shape can take away. Then tell me what is still open, the worst first.";
const AGAIN = "The design has changed since you went through what could hurt somebody. Go through all of it again with the safety check, and tell me what is different now.";
const about = ({ what, says }: Hazard) => `About this hazard: “${what}”. You wrote: “${says}”. What would you change in the design so that the shape itself is meant to prevent it? Say what that costs, and change nothing yet.`.slice(0, 2500);

/** At the right of the design: what an AI found that could hurt somebody. A first look, and never an approval. */
export function SafetyCard({ safety, version, right, rests, names, lit, onLight, onAsk, onClose }: SafetyCardProps) {
  useEscape(onClose);
  const { said, trouble } = safety;
  const open = said ? stillOpen(said.hazards) : [];
  return (
    <section className="card steps safety" aria-label="Safety" data-below={!right || undefined} style={{ right: right || undefined }}>
      <div className="head"><b>Safety</b><IconButton icon="close" label="Close" onClick={onClose} /></div>
      {!said ? <p className="whose" role="status">{trouble || "Looking for what was found"}</p>
        : said.version === null ? (
          <div className="whose"><p>Your AI can go through what could hurt somebody: where fingers get caught, what tips, breaks or gets hot, and what a child could do with it.</p><button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(GO_THROUGH)}>Let my AI go through it</button></div>
        ) : (
          <div className="found">
            <p className="first-look">A first look by an AI, and no approval. Nothing here has been built or tested. Have somebody qualified check the design before it is used.</p>
            {said.version === version ? null : <p className="older">This was version {said.version}. The design has changed since. <button type="button" className="link" disabled={rests} onClick={() => onAsk(AGAIN)}>Go through it again</button></p>}
            {said.for.length ? <p className="soft">{said.for.map((one) => FOR[one] ?? one).join(" · ")}</p> : null}
            <p role="status"><b>{said.hazards.length ? `${said.hazards.length} found${open.length ? `, ${open.length} still open` : ""}` : "Nothing found that could hurt somebody"}</b></p>
            <ul>
              {inOrder(said.hazards).map((hazard, at) => {
                const where = hazard.parts.map((name) => names.indexOf(name)).filter((one) => one >= 0);
                return (
                  <li key={at} data-bad={hazard.how_bad} data-answer={hazard.answer}>
                    <b>{hazard.what}</b>
                    <span className="marks"><em>{HOW_BAD[hazard.how_bad]}</em><em>{ANSWER[hazard.answer]}</em></span>
                    <p>{hazard.says}</p>
                    {hazard.check ? <p className="soft">Before use: {hazard.check}</p> : null}
                    <span className="does">
                      {where.map((part) => <button key={part} type="button" className="link" aria-pressed={lit === part} onClick={() => onLight(lit === part ? null : part)}>{names[part]}</button>)}
                      {hazard.answer === "open" || hazard.answer === "warned" ? <button type="button" className="link" disabled={rests} onClick={() => onAsk(about(hazard))}>Ask my AI what to change</button> : null}
                    </span>
                  </li>
                );
              })}
            </ul>
            {said.tested.length ? <div className="soft"><p>What stands behind it, each an estimate:</p><ul className="tested">{said.tested.map((one, at) => <li key={at}>{one}</li>)}</ul></div> : null}
          </div>
        )}
    </section>
  );
}
