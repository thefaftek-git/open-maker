import { useCallback, useRef, useState, type ReactNode } from "react";
import type { Mesh } from "three";
import type { AreaSelection, BuiltRevision, Limits, Rough } from "../api/types";
import { Icon, IconButton } from "../components/Icon";
import { Pop } from "../components/Pop";
import type { Paint } from "../filaments/look";
import { useEscape } from "../lib/keyboard";
import { size } from "../lib/sizes";
import { useTall } from "../lib/small";
import { PartsCard, roomBeside, roomToPick, useParts, type PartsCardProps } from "../parts";
import { roomForSteps, StepLine, StepsButton, StepsCard, useSteps, type ForSteps } from "../steps";
import { StressCard, useStress } from "../stress";
import { SafetyCard, useSafety } from "../safety";
import { SumsCard, useSums } from "../sums";
import { TimeLine, TrialsCard, useTrials } from "../trials";
import { useTryIt } from "../tryit";
import { useWeight, WeightCard } from "../weight";
import { useAreaSelection } from "./useAreaSelection";
import type { CutAxis, CutThrough } from "./cutting";
import { FindOut, type Finding } from "./FindOut";
import { MarkLayer } from "./Mark";
import type { Marks } from "./marks";
import { View, type From, type Room } from "./View";

export interface StageProps {
  built: BuiltRevision | null;
  version: number | null;
  colour: Paint;
  room: Room;
  dimmed: boolean;
  area: AreaSelection | null;
  /** Present when an AI is ready: then a spot can be chosen to talk about. */
  onArea?: ((area: AreaSelection) => void) | undefined;
  facings: Limits["facings"];
  /** Somebody else is changing it, or it is being saved. */
  rests: boolean;
  /** The same with the sizes of this moment, once it is drawn finely: spots are chosen on that. */
  seen: BuiltRevision | null;
  /** Reset and Save, when Adjust isn't there to show them. */
  unsaved?: ReactNode;
  /** What one sets for the colour of one part. */
  colouring?: PartsCardProps["colouring"];
  /** One more button in the bar: "In use". */
  more?: ReactNode;
  /** Sends the AI a wish. Not there while something is being made. */
  onAsk?: ((wish: string) => void) | undefined;
  /** A rough picture that the AI gave before its drawing. */
  sketch?: Rough[] | null | undefined;
  /** The pen that draws on the view. Present when an AI is ready that could see the lines. */
  marks?: Marks | undefined;
  forSteps: ForSteps;
}

const VIEWS: [From, string][] = [["corner", "Corner"], ["front", "Front"], ["side", "Side"], ["top", "Top"]];
const CUTS: [CutAxis, string][] = [["x", "Side"], ["y", "Front"], ["z", "Top"]];

/** The design, and the bar underneath with everything that has to do with looking at it. */
export function Stage({ built, version, colour, room: given, dimmed, area, onArea, facings, rests, seen, unsaved, colouring, more, onAsk, sketch, marks, forSteps }: StageProps) {
  const surface = useRef<Mesh>(null);
  const own = useRef<HTMLCanvasElement>(null);
  const canvas = marks?.view ?? own;
  const finder = useRef<HTMLButtonElement>(null);
  const [look, setLook] = useState<{ from: From; turn: number }>({ from: "corner", turn: 0 });
  const [sizes, setSizes] = useState(false);
  const [cut, setCut] = useState<CutThrough | null>(null);
  const [turned, setTurned] = useState(false);
  const wasTurned = useCallback(() => setTurned(true), []);
  const lookFrom = (from: From) => {
    setLook({ from, turn: look.turn + 1 });
    setTurned(from !== "corner");
  };
  const reset = () => {
    parts?.close();
    setCut(null);
    lookFrom("corner");
  };
  const spot = useAreaSelection({ built: seen, version, area, onSelectArea: onArea, surface, facings, canvas });
  useEscape(() => setCut(null), cut !== null);
  const marking = built !== null && marks?.on === true;
  useEscape(() => marks?.pen(false), marking);
  // With little room the words of the bar stand in a second row. The design stands above that as well.
  const phone = given.held === "below";
  const [bar, barRef] = useTall();
  const second = Math.max(0, bar - size("--tool") - 2 * size("--x4"));
  const free = second ? { ...given, bottom: given.bottom + second, ...(phone ? { sheet: (given.sheet ?? 0) + second } : {}) } : given;
  const beside = roomBeside(free, window.innerWidth, true);
  const parts = useParts(built, beside.narrow);
  const steps = useSteps(built, parts, rests);
  const weight = useWeight(built, parts, rests);
  const stress = useStress(built, parts, rests);
  const trials = useTrials(built, parts, rests);
  const sums = useSums(built, rests);
  const safety = useSafety(built, rests);
  const putTogether = (open: boolean) => {
    reset();
    weight?.show(false);
    stress?.show(false);
    trials?.show(false);
    sums?.show(false);
    safety?.show(false);
    steps?.show(open);
  };
  const weigh = (open: boolean) => {
    parts?.close();
    stress?.show(false);
    trials?.show(false);
    sums?.show(false);
    safety?.show(false);
    weight?.show(open);
  };
  const test = (open: boolean) => {
    parts?.close();
    setCut(null);
    weight?.show(false);
    trials?.show(false);
    sums?.show(false);
    safety?.show(false);
    stress?.show(open);
  };
  const tryOut = (open: boolean) => {
    parts?.close();
    setCut(null);
    weight?.show(false);
    stress?.show(false);
    sums?.show(false);
    safety?.show(false);
    trials?.show(open);
    setUnfolded(false);
  };
  const workOut = (open: boolean) => {
    parts?.close();
    weight?.show(false);
    stress?.show(false);
    trials?.show(false);
    safety?.show(false);
    sums?.show(open);
  };
  const lookSafe = (open: boolean) => {
    weight?.show(false);
    stress?.show(false);
    trials?.show(false);
    sums?.show(false);
    safety?.show(open);
  };
  const [picking, setPicking] = useState(false);
  const aside = roomToPick(picking, window.innerWidth);
  // Its sliders rest while a trial is there, so the card with the parts folds away. Whoever wants to hide one unfolds it.
  const [unfolded, setUnfolded] = useState(false);
  const tries = trials?.open === true && trials.trial !== null;
  const inCard = parts && tries ? { ...parts, folded: !unfolded, fold: (folded: boolean) => setUnfolded(!folded) } : parts;
  const usual = parts && !parts.folded ? beside.room : free;
  const withParts = inCard && !inCard.folded ? beside.room : free;
  const around = steps?.open ? roomForSteps(free, window.innerWidth) : weight?.open || stress?.open || trials?.open || sums?.open || safety?.open ? roomForSteps(withParts, window.innerWidth) : withParts;
  const trying = useTryIt(built, { seen, room: { ...around, usual: tries ? usual : undefined, left: around.left + aside, briefly: (around.briefly ?? 0) + aside }, filament: colour, parts, known: weight?.known, rests: !onAsk, onAsk });
  const { room } = trying;
  const playing = trials && trials.parts !== parts && !steps?.open ? trials.run : null; // also while the design goes back to where it stood
  // A machine can always have something worked out. What one prints gets the list once an AI has set up a calculator for it.
  const finds: Finding[] = [
    ...(weight ? [{ name: "Weight", says: "And where it balances", icon: "weight", open: weight.open, onOpen: () => weigh(!weight.open) } satisfies Finding] : []),
    ...(stress ? [{ name: "Stress", says: "What a part carries", icon: "stress", open: stress.open, onOpen: () => test(!stress.open) } satisfies Finding] : []),
    ...(trials ? [
      { name: "Try it", says: "How it moves, and what happens", icon: "play", open: trials.open, onOpen: () => tryOut(!trials.open) },
    ] satisfies Finding[] : []),
    ...(sums && (weight || sums.any || sums.open) ? [{ name: "Work it out", says: "Numbers to move, and what comes of them", icon: "sums", open: sums.open, onOpen: () => workOut(!sums.open) } satisfies Finding] : []),
    ...(safety && (weight || safety.any || safety.open) ? [{ name: "Safety", says: "What could hurt somebody", icon: "safety", open: safety.open, onOpen: () => lookSafe(!safety.open) } satisfies Finding] : []),
  ];

  return (
    <div className="stage">
      <View built={built} colour={colour} room={room} look={look} sizes={sizes} cut={built ? cut : null} onCut={setCut} onTurned={wasTurned} onMoved={marks?.moved} dimmed={dimmed} area={area} surface={surface} canvas={canvas} choosing={spot.selecting} parts={(playing ? trials?.parts : steps?.parts) ?? null} moved={trying.moved} balance={trying.open || steps?.open ? null : weight?.balance} stress={trying.open || steps?.open ? null : stress?.shown} trial={playing} wired={steps?.wired} sketch={sketch}>
        {spot.probe}
        {trying.scene}
      </View>
      {spot.layer}
      {built && marks ? <MarkLayer marks={marks} /> : null}
      {steps?.open ? <StepsCard {...forSteps} steps={steps} right={free.right} rests={rests} onClose={() => putTogether(false)} /> : weight?.open && parts ? <WeightCard weight={weight} parts={parts} version={version ?? 0} right={free.right} rests={rests} onAsk={forSteps.onAsk} onClose={() => weigh(false)} /> : stress?.open ? <StressCard stress={stress} version={version ?? 0} right={free.right} rests={rests} onAsk={forSteps.onAsk} onClose={() => test(false)} /> : trials?.open ? <TrialsCard trials={trials} version={version ?? 0} right={free.right} rests={rests} onAsk={forSteps.onAsk} onClose={() => tryOut(false)} /> : sums?.open ? <SumsCard sums={sums} version={version ?? 0} right={free.right} rests={rests} onAsk={forSteps.onAsk} onClose={() => workOut(false)} /> : safety?.open ? <SafetyCard safety={safety} version={version ?? 0} right={free.right} rests={rests} names={parts?.list.map(({ name }) => name) ?? []} lit={parts?.lit ?? null} onLight={(at) => parts?.light(at)} onAsk={forSteps.onAsk} onClose={() => lookSafe(false)} /> : null}
      {steps?.open ? null : inCard && !beside.none ? <PartsCard parts={inCard} left={beside.left} below={free.left === 0} unsaved={unsaved} rests={rests} plays={tries || playing !== null} colour={colour} colouring={colouring} onPicking={setPicking} /> : null}
      {built ? (
        <div className="foot" style={{ left: room.left, right: room.right }}>
          <div className="foot-row" data-doing={cut !== null || spot.selecting || marking || undefined}>
            <div className="tools">
            {marking ? (
              <div className="card bar" role="group" aria-label="Mark">
                <p>Draw on what you mean</p>
                <button type="button" className="text-button" disabled={!marks.lines.length} onClick={marks.undo}>Undo</button>
                <button type="button" className="text-button" disabled={!marks.lines.length} onClick={marks.clear}>Clear</button>
                <button type="button" className="done" onClick={() => marks.pen(false)}>Done</button>
              </div>
            ) : steps?.open ? <StepLine walk={steps.walk} onDone={() => putTogether(false)} /> : tries && trials.trial ? <TimeLine barRef={barRef} run={trials.run} trial={trials.trial} ready={trials.ready} onDone={() => tryOut(false)} /> : cut ? (
              <div className="card bar" role="group" aria-label="Cut through">
                {CUTS.map(([axis, says]) => (
                  <button key={axis} type="button" className="text-button" aria-pressed={cut.axis === axis} data-hint={cut.axis === axis ? "Press again for the other half" : undefined} onClick={() => setCut(cut.axis === axis ? { ...cut, turned: !cut.turned } : { ...cut, axis })}>
                    {says}
                  </button>
                ))}
                <input type="range" min={2} max={98} value={cut.at * 100} aria-label="How far" style={{ "--at": `${((cut.at * 100 - 2) / 96) * 100}%` } as React.CSSProperties} onChange={(event) => setCut({ ...cut, at: Number(event.target.value) / 100 })} />
                <button type="button" className="done" onClick={() => setCut(null)}>Done</button>
              </div>
            ) : spot.selecting ? (
              <div className="card bar">
                <p>{spot.caption}</p>
                <button type="button" className="done" onClick={spot.toggle}>Done</button>
              </div>
            ) : trying.open ? trying.card : (
              <div ref={barRef} className="card bar" role="toolbar" aria-label="Look at the design">
                <Pop className="icon-button" listClass="views" label="View" more="See it from the front, the side or the top" button={<Icon name="view" />}>
                  {(close) => VIEWS.map(([from, says]) => (
                    <button key={from} type="button" aria-pressed={look.from === from} onClick={() => { close(); lookFrom(from); }}><b>{says}</b></button>
                  ))}
                </Pop>
                <IconButton icon="measure" label="Measure" data-more="Shows how wide, deep and high it is" aria-pressed={sizes} onClick={() => { parts?.measure(!sizes); setSizes(!sizes); }} />
                <IconButton icon="cut" label="Cut through" data-more="See inside. Drag the cut where you want it" onClick={() => setCut({ axis: "x", at: 0.5 })} />
                {onArea ? <IconButton icon="spot" label="Point at a spot" data-more="Mark a place, then say what should change there" onClick={() => spot.toggle()} /> : null}
                {marks ? <IconButton icon="mark" label="Mark" data-more="Draw on the design to show what you mean. It goes with your next message" onClick={() => marks.pen(true)} /> : null}
                {steps ? <StepsButton onOpen={() => putTogether(true)} /> : null}
                {finds.length ? <FindOut opener={trials?.opener ?? finder} all={finds} /> : null}
                {trying.button}
                {more}
              </div>
            )}
              {!trying.open && (turned || cut || parts?.apartOrOpen) ? <button type="button" className="card bar reset" data-hint="Together and whole again, and seen from the corner" onClick={reset}>Reset view</button> : null}
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
