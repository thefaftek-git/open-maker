import { type RefObject } from "react";
import { Drawn, Icon, type IconName } from "../components/Icon";
import { Pop } from "../components/Pop";

/** With the pen of `components/Icon.tsx`. */
const SIGN = "M16.500 10.500a6 6 0 1 1-12 0 6 6 0 0 1 12 0ZM15 15l5 5";

export interface Finding {
  name: string;
  says: string;
  icon: IconName;
  open: boolean;
  onOpen: () => void;
}

/** What one can find out about a machine. All of it in one list, because the bar has no room for a word each. */
export function FindOut({ all, opener }: { all: Finding[]; opener: RefObject<HTMLButtonElement | null> }) {
  return (
    <span className="with-sign finds" data-on={all.some(({ open }) => open) || undefined}>
      <Pop className="text-button with-sign" listClass="findings" label="Find out" hint="What can be worked out about it" more={all.map(({ name }) => name).join(", ")} opener={opener} button={<><Drawn d={SIGN} /> Find out</>}>
        {(close) => all.map(({ name, says, icon, open, onOpen }) => (
          <button key={name} type="button" aria-pressed={open} onClick={() => { close(); onOpen(); }}><Icon name={icon} /><span className="two-lines"><b>{name}</b> <span className="soft">{says}</span></span></button>
        ))}
      </Pop>
    </span>
  );
}
