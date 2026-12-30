import { Vector3, type Box3, type Matrix4 } from "three";
import type { Leads } from "../parts";
import { posesOf, spreadOf, type PartOfDesign } from "../parts/pose";
import { approach, easeInOut } from "../viewer/motion";
import { asMatrix, between, jointsAt, lineAt, sightOf, standing, thingAt, towards, wholeAt, type Motion, type Place, type Sight } from "./motion";
import type { Trial } from "./said";

/** In seconds: the design goes to where the trial begins, and the eye steps back. At the end both come back. */
const ENTERS = 0.5;

interface Moment extends Sight {
  bent: number[];
  whole: Place;
}

/**
 * Where one is in a trial, and what brings one further. It lives outside of React, as the steps do: the line, the 3D view and the things listen to
 * it by themselves, and nothing else has to be drawn again with each picture.
 */
export class Run {
  trial: Trial | null = null;
  sight: Sight = { far: 1, shift: new Vector3() };
  /** In seconds. */
  at = 0;
  goes = false;
  /** So many seconds of the trial pass in one. */
  speed = 1;
  /** From 0 to 1: how far one has come in. */
  private seen = 0;
  private wants = 0;
  private motion: Motion | null = null;
  /** How it stood in the trial before this one. `null`: it comes from where the sliders have it, and goes back there. */
  private from: Moment | null = null;
  private last: Moment | null = null;
  private frame = 0;
  private time = 0;
  private readonly hearing = new Set<() => void>();

  constructor(private readonly parts: PartOfDesign[], private readonly still: boolean) {}

  readonly listen = (tell: () => void) => {
    this.hearing.add(tell);
    return () => void this.hearing.delete(tell);
  };

  /** The 3D view goes by this, and not by the sliders. */
  get inside() {
    return this.wants > 0 || this.seen > 0;
  }

  get lasts() {
    return this.motion?.time[this.motion.frames - 1] ?? 0;
  }

  /** Another trial. It plays once by itself, unless somebody wants nothing to move. `boxes`: around each part as it is drawn. */
  show(trial: Trial, motion: Motion, boxes: Box3[], drawn: Box3) {
    this.from = this.inside ? this.last : null;
    Object.assign(this, { trial, motion, sight: sightOf(motion, this.parts, boxes, drawn, trial.things.map(({ size }) => size)), at: 0, goes: !this.still, seen: 0, wants: 1 });
    this.go();
  }
  /** Everything goes back to where it stood. */
  leave() {
    if (!this.inside) return;
    this.from = null;
    this.goes = false;
    this.wants = 0;
    this.go();
  }

  readonly play = () => {
    if (this.at >= this.lasts) this.at = 0;
    this.goes = true;
    this.go();
  };
  readonly pause = () => this.pull(this.at);
  readonly turn = () => (this.goes ? this.pause() : this.play());
  /** Back to the start. If it plays, it goes on from there. */
  readonly begin = () => {
    this.at = 0;
    this.go();
  };
  /** Somebody pulls the line, or wants to see one moment. */
  readonly pull = (at: number) => {
    this.at = Math.min(this.lasts, Math.max(0, at));
    this.goes = false;
    this.go();
  };
  readonly pace = (speed: number) => {
    this.speed = speed;
    this.tell();
  };
  readonly stop = () => {
    window.cancelAnimationFrame(this.frame);
    this.frame = 0;
  };

  private go() {
    this.stop();
    this.time = performance.now();
    this.frame = window.requestAnimationFrame(this.tick);
    this.tell();
  }

  private readonly tell = () => this.hearing.forEach((one) => one());

  private readonly tick = (time: number) => {
    const passed = Math.min(0.1, Math.max(0, time - this.time) / 1000);
    this.time = time;
    if (this.seen !== this.wants) this.seen = this.still ? this.wants : approach(this.seen, this.wants, passed, ENTERS);
    else if (this.goes) this.at = Math.min(this.lasts, this.at + passed * this.speed);
    if (this.at >= this.lasts) this.goes = false;
    this.frame = this.goes || this.seen !== this.wants ? window.requestAnimationFrame(this.tick) : 0;
    this.tell();
  };

  /** Where a thing is. `null` while they aren't there: the design is only coming back. */
  thing(one: number, into: Matrix4): Matrix4 | null {
    return this.motion && this.wants ? asMatrix(thingAt(this.motion, one, between(this.motion, this.at)), into) : null;
  }

  /** Both ends of a spring, a cord or a pair of magnets. `false` while they aren't there. */
  line(one: number, from: Vector3, to: Vector3): boolean {
    if (!this.motion || !this.wants || one >= this.motion.lines) return false;
    lineAt(this.motion, one, between(this.motion, this.at), from, to);
    return true;
  }

  /** How it stands now. `stood`: how the sliders have the joints. */
  readonly stand: Leads["stand"] = (boxes, drawn, stood) => {
    const moment = this.moment(boxes, drawn, stood);
    this.last = moment;
    return { bent: moment.bent, poses: standing(this.parts, moment.bent, moment.whole), far: moment.far, shift: moment.shift };
  };

  private moment(boxes: Box3[], drawn: Box3, stood: readonly number[]): Moment {
    const when = between(this.motion!, this.at);
    const now: Moment = { bent: jointsAt(this.motion!, when), whole: wholeAt(this.motion!, when), ...this.sight };
    if (this.seen === 1) return now;
    const from = this.from ?? { bent: [...stood], whole: { at: new Vector3(), turn: now.whole.turn.clone().identity() }, ...spreadOf(boxes, posesOf(this.parts, undefined, 0, [], [...stood]), drawn) };
    const share = easeInOut(this.seen);
    return {
      bent: from.bent.map((far, one) => far + (now.bent[one]! - far) * share),
      whole: towards({ at: from.whole.at.clone(), turn: from.whole.turn.clone() }, now.whole, share),
      far: from.far + (now.far - from.far) * share,
      shift: from.shift.clone().lerp(now.shift, share),
    };
  }
}
