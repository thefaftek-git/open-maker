import { useEffect, useState, type ReactNode } from "react";
import { aboutParts, type About } from "./about";
import type { PartOfDesign } from "./pose";

/** What one saves of a design in several parts: all of them on the bed, each as a file of its own, or only one. `file`: a row for a file, by how its address ends. `revision`: what is known of it, or nothing while its sizes are others. `cut`: the row for what is cut from sheets, for a machine. `children`: what is the same for every design. */
export function SaveParts({ revision, parts, file, cut, children }: { revision: string | null; parts: PartOfDesign[]; file: (ending: string, says: ReactNode) => ReactNode; cut?: ReactNode; children?: ReactNode }) {
  const [bed, setBed] = useState<About["bed"] | null>(null);
  useEffect(() => {
    if (!revision) return;
    let here = true;
    void aboutParts(revision).then((about) => here && setBed(about?.bed ?? null));
    return () => void (here = false);
  }, [revision]);
  return (
    <>
      {file(".3mf", <><b>3MF</b> <span>All parts side by side on the bed, each with its name</span></>)}
      {file("/parts.zip", <><b>STL</b> <span>A file for each part, together in a ZIP</span></>)}
      {children}
      {parts.some((part) => part.colours?.length) ? cut : null}
      {revision && bed && !bed.fits ? <p role="status" className="too-much">{bed.says}</p> : null}
      <hr />
      <p>Only one part, as an STL</p>
      <div className="only-one">
        {parts.map((part, at) => file(`/parts/${at + 1}.stl`, part.name))}
      </div>
    </>
  );
}
