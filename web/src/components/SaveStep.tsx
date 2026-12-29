import { useRef, useState } from "react";
import { Trouble } from "../api/client";
import type { Version } from "../api/types";
import { said } from "../state";
import { below } from "../lib/below";

/** It is made at the first press, and then the browser fetches it under its own name. */
async function makeAndSave(address: string, trouble: string) {
  const answer = await fetch(address);
  if (!answer.ok) throw new Trouble(((await answer.json()) as { error?: { message?: string } }).error?.message ?? trouble);
  await answer.arrayBuffer();
  saveFile(address);
}

export const saveStep = (design: string, number: number) => makeAndSave(below(`/api/designs/${design}/${number}.step`), "The STEP file could not be made.");
const saveCut = (design: string, number: number) => makeAndSave(below(`/api/designs/${design}/${number}/cut.zip`), "The files to cut could not be made.");

export function saveFile(address: string) {
  const link = document.createElement("a");
  link.href = address;
  link.download = "";
  link.click();
}

interface SaveProps {
  version: Version;
  /** Gives the version that is on the screen. */
  onSave: () => Promise<Version | null>;
  onTrouble: (message: string) => void;
  onDone: () => void;
}

/** The exact shape, for other CAD programs and for workshops. It is made at the first press, which takes as long as a drawing. */
export const SaveStep = (props: SaveProps) => <Made onSave={props.onSave} onTrouble={props.onTrouble} onDone={props.onDone} kind="STEP" make={saveStep} says={props.version.ours ? "For CAD programs and workshops" : "Only for designs made in this Open Maker"} meanwhile="Making it, a few seconds" off={!props.version.ours} />;

/** Of a machine out of a STEP file: a drawing for each flat part, and a list of all that is cut and bought. */
export const SaveCut = (props: Omit<SaveProps, "version">) => <Made {...props} kind="DXF" make={saveCut} says="Flat parts to cut, and a cut list, in a ZIP" meanwhile="Looking at each part, up to a minute" />;

function Made({ onSave, onTrouble, onDone, kind, make, says, meanwhile, off = false }: Omit<SaveProps, "version"> & { kind: string; make: (design: string, number: number) => Promise<void>; says: string; meanwhile: string; off?: boolean }) {
  const [making, setMaking] = useState(false);
  const row = useRef<HTMLButtonElement>(null);
  const save = async () => {
    if (making) return;
    setMaking(true);
    try {
      const made = await onSave();
      if (made) await make(made.design, made.number);
    } catch (error) {
      onTrouble(said(error));
    }
    setMaking(false);
    if (row.current) onDone(); // the list may be shut already, and then nothing takes the focus from what one is doing
  };
  return (
    <button ref={row} type="button" disabled={off} aria-busy={making} onClick={() => void save()}>
      <b>{kind} {making ? <i className="dots" aria-hidden="true"><i /><i /><i /></i> : null}</b>
      <span>{making ? meanwhile : says}</span>
    </button>
  );
}
