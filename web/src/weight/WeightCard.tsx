import { inUnits, unit, useUnits } from "../lib/units";
import type { CSSProperties } from "react";
import { IconButton } from "../components/Icon";
import { useEscape } from "../lib/keyboard";
import type { Parts } from "../parts";
import { gramsOf, saysGrams } from "./balance";
import type { Weight } from "./useWeight";
import "./weight.css";

export interface WeightCardProps {
  weight: Weight;
  parts: Parts;
  version: number;
  right: number;
  rests: boolean;
  onAsk: (message: string) => void;
  onClose: () => void;
}

const SAY_IT = "Say what each part of this is made of, and what the bought parts weigh, so that I see its weight and where it balances. Take what the file and I have said, mark everything else as assumed, and tell me which numbers I should check first.";
const LISTED = 12;

/** At the right of the design: what it weighs, where it balances while its joints are moved, and of what nobody knows the weight. */
export function WeightCard({ weight, parts, version, right, rests, onAsk, onClose }: WeightCardProps) {
  useUnits();
  useEscape(onClose);
  const { weights, trouble, balance } = weight;
  return (
    <section className="card steps weight" aria-label="Weight" data-below={!right || undefined} style={{ right: right || undefined }}>
      <div className="head"><b>Weight</b><IconButton icon="close" label="Close" onClick={onClose} /></div>
      {!weights ? <p className="whose" role="status">{trouble || "Adding it up"}</p>
        : weights.version === null ? (
          <div className="whose"><p>A STEP file holds shapes and no materials. Your AI can say what each part is made of, and what bought parts weigh.</p><button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(SAY_IT)}>Let my AI say it</button></div>
        ) : (
          <div className="adds-up">
            <p className="total"><b>{saysGrams(gramsOf(weights))}</b>{weights.missing_names ? <span> without what is missing</span> : null}</p>
            {balance ? <p className="soft" data-hint="From the zero point of the file. It moves when you move the joints">Balances at <span className="at">X {inUnits(balance.x, 0)}, Y {inUnits(balance.y, 0)}, Z {inUnits(balance.z, 0)} {unit()}</span></p> : null}
            {weights.assumed > 0 ? <p className="soft">{saysGrams(weights.assumed)} of it rest on assumed materials or weights.</p> : null}
            {weights.version === version ? null : <p className="soft">Said for version {weights.version}. What is new since then may be missing.</p>}
            {weights.missing_names ? (
              <div className="missing">
                <h3>Nobody knows the weight of</h3>
                <ul>{weights.missing.slice(0, LISTED).map(({ name, count }) => <li key={name}>{count > 1 ? `${count} × ` : ""}{name}</li>)}</ul>
                {weights.missing_names > LISTED ? <p className="soft">and {weights.missing_names - LISTED} more</p> : null}
                <button type="button" className="quiet-press" disabled={rests} onClick={() => onAsk(`Say the materials or weights that are still missing: ${weights.missing.map(({ name }) => name).join(", ").slice(0, 2500)}`)}>Ask for them</button>
              </div>
            ) : null}
            <Bars title="Its parts" rows={weights.parts.map(({ grams }, at): [string, number] => [parts.list[at]!.name, grams])} />
            <Bars title="Its materials" rows={weights.materials.map(({ material, grams }): [string, number] => [material, grams])} />
            <p className="soft">Volumes are those of the shapes as drawn. Nothing was put on a scale.</p>
          </div>
        )}
    </section>
  );
}

function Bars({ title, rows }: { title: string; rows: [string, number][] }) {
  useUnits();
  const heavy = rows.filter(([, grams]) => grams > 0).sort((one, other) => other[1] - one[1]);
  if (!heavy.length) return null;
  const others = heavy.slice(LISTED).reduce((sum, [, grams]) => sum + grams, 0);
  return (
    <div className="bars">
      <h3>{title}</h3>
      <ul>
        {[...heavy.slice(0, LISTED), ...(others ? [["All others", others] as [string, number]] : [])].map(([name, grams]) => (
          <li key={name} style={{ "--share": grams / heavy[0]![1] } as CSSProperties}><span>{name}</span><b>{saysGrams(grams)}</b></li>
        ))}
      </ul>
    </div>
  );
}

