import { useUnits } from "../lib/units";
import { useEffect, useId, useRef, useState } from "react";
import { Icon } from "../components/Icon";
import type { Wire } from "./said";
import { useWalk } from "./useSteps";
import type { Walk } from "./walk";
import { saysLong, useTones } from "./wires";

/** After the last step: which thing is wired to which. While it is open, the wires are drawn over the design, which stands there whole. */
export function Wiring({ walk, wires }: { walk: Walk; wires: Wire[] }) {
  const open = useWalk(walk, (one) => one.wired, false);
  const id = useId();
  const all = useRef<HTMLElement>(null);
  useEffect(() => void (open && all.current?.scrollIntoView?.({ block: "nearest" })), [open]);
  return (
    <section ref={all} className="wiring">
      <button type="button" className="its-title" aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => walk.wire(!open)}>
        <b>Wiring</b>
        <span>{wires.length === 1 ? "1 wire" : `${wires.length} wires`}</span>
        <Icon name={open ? "down" : "fold"} size="small" />
      </button>
      {open ? <Rows id={id} walk={walk} wires={wires} /> : null}
    </section>
  );
}

/** The pointer or the keyboard on a row lights its wire. A press keeps it lit, for a finger and for whoever wants to turn the design meanwhile. */
function Rows({ id, walk, wires }: { id: string; walk: Walk; wires: Wire[] }) {
  useUnits();
  const lit = useWalk(walk, (one) => one.glows, null);
  const [held, setHeld] = useState<number | null>(null);
  const tones = useTones(wires);
  const hold = (at: number) => {
    const now = held === at ? null : at;
    setHeld(now);
    walk.light(now);
  };
  return (
    <div id={id}>
      <ul>
        {wires.map(({ from, to, wire, length, says }, at) => (
          <li key={at}>
            <button type="button" aria-pressed={held === at} data-lit={lit === at || undefined} onClick={() => hold(at)} onPointerEnter={() => walk.light(at)} onPointerLeave={() => walk.light(held)} onFocus={() => walk.light(at)} onBlur={() => walk.light(held)}>
              <i style={{ background: tones[at] }} data-nowhere={(!from.at && !to.at) || undefined} />
              <span>
                {from.what} → {to.what}
                <small>{[wire, length === null ? "length not known" : saysLong(length), [...new Set([from.part, to.part].filter(Boolean))].join(" to ")].filter(Boolean).join(" · ")}</small>
                {says ? <span className="careful"><Icon name="look" size="small" /> {says}</span> : null}
              </span>
            </button>
          </li>
        ))}
      </ul>
      <p>Each length follows the way that is drawn, with some to spare. This is no circuit diagram, and nobody has checked a current: choose the gauge and the fuse yourself.</p>
    </div>
  );
}
