import type { IconName } from "../components/Icon";
import type { Drive, Thing, Trial } from "./said";

export const VERDICTS: Record<Trial["verdict"], [says: string, sign: IconName]> = {
  works: ["Works", "good"],
  fails: ["Doesn’t work", "close"],
  seen: ["Just to watch", "view"],
};

export const saysMuch = (much: number) => (much === 0 ? "0" : much >= 100 ? String(Math.round(much)) : much < 0.01 ? "less than 0.01" : String(Number(much.toPrecision(3))));

/** The most force that a drive needed, against what it may have. */
export const needed = ({ peak, allowed, unit }: Drive) => (allowed === null ? `${saysMuch(peak)} ${unit}, and nobody has said how much it may have` : `${saysMuch(peak)} of ${saysMuch(allowed)} ${unit}`);

export const saysTime = (seconds: number) => seconds.toFixed(2);

/** Colours for loose things, and for wires. They are the same by day and by night, and none of them is that of a verdict. */
export const TONES = ["#e08a35", "#4a86c5", "#8a68b8", "#3f9c93", "#c46a93"];
export const SEAM = "#fff6e4";

export interface Kind extends Thing {
  many: number;
  tone: string;
}

/** Things that are alike have one colour, and one line in the list. `of` says for each thing which kind it is. */
export function kindsOf(things: Thing[]): { kinds: Kind[]; of: number[] } {
  const known = new Map<string, number>();
  const kinds: Kind[] = [];
  const of = things.map((thing) => {
    const key = JSON.stringify([thing.name, thing.shape, thing.size, thing.grams, thing.fixed === true]);
    let at = known.get(key);
    if (at === undefined) {
      known.set(key, (at = kinds.length));
      kinds.push({ ...thing, many: 0, tone: TONES[at % TONES.length]! });
    }
    kinds[at]!.many += 1;
    return at;
  });
  return { kinds, of };
}
