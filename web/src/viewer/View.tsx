import { long, useUnits } from "../lib/units";
import { ContactShadows, Grid, Html, Line, OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useStore, useThree } from "@react-three/fiber";
import { memo, useEffect, useMemo, useRef, type ReactNode, type RefObject } from "react";
import { Color, CustomBlending, DoubleSide, FrontSide, type Material, type Mesh, OneFactor, OneMinusSrcAlphaFactor, type PerspectiveCamera, SrcAlphaFactor, Vector3 } from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { AreaSelection, BuiltRevision, Rough } from "../api/types";
import { lit } from "../filaments/lit";
import { useMaterial, type Paint } from "../filaments/look";
import { SHADE } from "../atwork/arrival";
import { AtWork } from "../atwork/AtWork";
import { asItStands, follow, Several, together, type Parts, type ShapeProps, type Spread } from "../parts";
import { useDark } from "../start/look";
import { useScene } from "../themes/on";
import type { Moved } from "../tryit";
import { AreaBox } from "./AreaProbe";
import { CutAway, CutHandle, SeesAll } from "./Cut";
import { planeOf, type CutThrough } from "./cutting";
import { Held } from "./Held";
import { Moves } from "./Mark";
import { Turned } from "./Turned";
import { useMovingGeometry } from "../live/useMovingGeometry";
import { DRAWN_OVER } from "./Pointer";
import { sizeOf, type PartGeometry } from "./geometry";
import { Balance } from "../weight/Balance";
import { Wires, type Wired } from "../steps";
import { placeOf, reachOf, Stressed, type Shown } from "../stress";
import { Things, type Run } from "../trials";
import { Sketched } from "./Sketched";
import { depthOf, seenBy } from "./eye";
import { easeOutQuint, useReducedMotion } from "./motion";

export type From = "corner" | "front" | "side" | "top";

/** How much of each edge is covered by what floats there. The design is framed in what is left. */
export interface Room {
  left: number;
  right: number;
  top: number;
  bottom: number;
  /** So much of the left is only covered for a moment, by a card that somebody opened. */
  briefly?: number;
  /** What it is otherwise, while a trial is looked at: one steps back until all of that is seen in the room that is left, and forward again afterwards. */
  usual?: Room | undefined;
  /** The same for the bottom: on a phone, the sheet or what stays below the design. Whatever its height becomes, the design is as large as it fits over it. */
  sheet?: number;
  /** Only on a phone: where its sheet comes from, which says how it is held. */
  held?: string;
}

export interface ViewProps {
  built: BuiltRevision | null;
  colour: Paint;
  room: Room;
  /** Each new `turn` looks at the design from there again. */
  look: { from: From; turn: number };
  sizes: boolean;
  cut: CutThrough | null;
  onCut: (cut: CutThrough) => void;
  /** Somebody turned it or went nearer. */
  onTurned: () => void;
  /** The view is another one now, whoever moved it. Lines that a hand drew on it no longer fit. */
  onMoved?: (() => void) | undefined;
  dimmed: boolean;
  area: AreaSelection | null;
  surface: RefObject<Mesh | null>;
  canvas: RefObject<HTMLCanvasElement | null>;
  /** While a spot is being chosen, a drag draws a box and does not turn the design. */
  choosing: boolean;
  /** When the design is in several parts: which of them are shown, and where. */
  parts?: Parts | null;
  /** Where it balances, while one looks at its weight. */
  balance?: Vector3 | null | undefined;
  /** The stress test that one looks at: only its piece is there then, and a shade of the rest. */
  stress?: Shown | null | undefined;
  /** The trial that is looked at: the parts go by it, and it has loose things of its own. */
  trial?: Run | null | undefined;
  /** The wiring that goes with the steps. It is drawn over the design while its list is open. */
  wired?: Wired | null | undefined;
  /** A rough picture that the AI gave before its drawing: faint, where the design stands or will stand. */
  sketch?: Rough[] | null | undefined;
  /** Present while a hand may push the design (tryit): what moves it, and how far one stands back for it. */
  moved?: Moved | null;
  /** Whatever else has to live inside the picture. */
  children?: ReactNode;
}

const EYES: Record<From, Vector3> = {
  corner: new Vector3(0.62, 0.62, 1).normalize(),
  front: new Vector3(0, 0.12, 1).normalize(),
  side: new Vector3(1, 0.12, 0).normalize(),
  top: new Vector3(0, 1, 0.001).normalize(),
};
const FLY_SECONDS = 0.45;
const FIELD = 30;
const STEP = 1.3;

const comesTo = (orbit: OrbitControlsImpl, least: number) => void (orbit.minDistance = least);

const nothing = () => {};

/** Puts the design in the middle of what is free, from where it was asked for. Draws only while it moves. */
function Camera({ of, geometry, room, look, still, stands, spread, near, sees }: { near: Shown | null; /** So many times as far as the design it has to see. */ sees: number; of: string; geometry: PartGeometry | null; room: Room; look: ViewProps["look"]; still: boolean; stands: number; spread: RefObject<Spread> }) {
  const { camera, controls, size, invalidate } = useThree();
  const store = useStore();
  const flight = useRef<{ from: [Vector3, Vector3]; to: [Vector3, Vector3]; t: number } | null>(null);
  const whole = `${look.from}|${look.turn}|${geometry ? of : "none"}|${room.held ? `${room.held} ${size.width > size.height}` : ""}`; // another design is looked at anew, and so is one on a phone that was turned, once the picture has its new shape
  const key = `${whole}|${near?.key ?? ""}`;
  const shown = useRef("");
  const before = useRef<{ whole: string; back: number; look: [Vector3, Vector3] } | null>(null); // from where one looked before one went near a piece
  const piece = useRef(new Vector3()); // and where that is
  const offset = useRef<{ x: number; y: number } | null>(null);
  const stepped = useRef(1);
  const seen = useRef(together()); // how far apart the parts of the design are, as the camera knows it
  const fits = (left: number, bottom = room.bottom, leastWide = 0.3, right = room.right) => Math.min(Math.max(leastWide, (size.width - left - right) / size.width) * (size.width / size.height), Math.max(room.usual ? 0.15 : 0.3, (size.height - room.top - bottom) / size.height));
  const free = fits(room.left, room.bottom, near || room.usual ? 0.15 : 0.3); // a small piece between two cards should be seen from end to end, and so should a trial
  const least = 0.6 * (near ? near.surface.radius : geometry ? Math.max(sizeOf(geometry.box).length() / 2, 8) : 50); // as near as a hand may go
  // The lines of the sizes stand around the design, and a card that is open for a moment takes room beside it. So one takes a step back, and the same step forward again.
  const { left, right, bottom, briefly = 0, sheet = 0 } = room.usual ?? room;
  const back = stands * (briefly || sheet || room.usual ? fits(left - briefly, bottom - sheet, 0.3, right) / (room.usual ? free : fits(left)) : 1);

  useEffect(() => {
    const [near, far] = depthOf(geometry ? (sizeOf(geometry.box).length() / 2) * sees : 0);
    Object.assign(camera, { near, far }).updateProjectionMatrix();
    invalidate();
  }, [camera, geometry, sees, invalidate]);

  useEffect(() => {
    const eye = camera as PerspectiveCamera;
    // The picture is moved so that its middle lies in the middle of what is free.
    const to = { x: (room.right - room.left) / 2, y: (room.bottom - room.top) / 2 };
    const place = ({ width, height }: { width: number; height: number }) => {
      const { x, y } = offset.current ?? to;
      eye.setViewOffset(width, height, x, y, width, height);
    };
    // A panel was drawn wider, folded or opened: the design glides to its new middle.
    const from = offset.current ?? to;
    const far = Math.hypot(to.x - from.x, to.y - from.y);
    const began = performance.now();
    let frame = 0;
    const glide = (time: number) => {
      const t = still || far < 1 ? 1 : Math.min(1, Math.max(0, (time - began) / 260));
      const eased = easeOutQuint(t);
      offset.current = { x: from.x + (to.x - from.x) * eased, y: from.y + (to.y - from.y) * eased };
      place(store.getState().size);
      invalidate();
      if (t < 1) frame = window.requestAnimationFrame(glide);
    };
    glide(began);
    // With a new size the picture is empty until it is drawn. Drawn at once, nobody sees that.
    const stop = store.subscribe((now, before) => {
      if (now.size.width === before.size.width && now.size.height === before.size.height) return;
      place(now.size);
      now.gl.render(now.scene, now.camera);
    });
    return () => {
      window.cancelAnimationFrame(frame);
      stop();
    };
  }, [camera, store, still, room.left, room.right, room.top, room.bottom, invalidate]);

  useEffect(() => seenBy(() => {
    const orbit = controls as unknown as OrbitControlsImpl | null;
    return orbit && offset.current ? { position: camera.position.clone(), target: orbit.target.clone(), field: (camera as PerspectiveCamera).fov, aside: { ...offset.current } } : null;
  }), [camera, controls]);

  useEffect(() => {
    const orbit = controls as unknown as OrbitControlsImpl | null;
    if (!orbit || shown.current === key) return;
    const first = shown.current === "";
    shown.current = key;
    const from: [Vector3, Vector3] = [orbit.target.clone(), camera.position.clone()];
    if (near && !before.current) before.current = { whole, back: stepped.current, look: flight.current?.to ?? [from[0].clone(), from[1].clone()] };
    stepped.current = back;
    const left = near ? null : before.current;
    if (left) before.current = null;
    if (left?.whole === whole) {
      left.look[1].sub(left.look[0]).multiplyScalar(back / left.back).add(left.look[0]);
      flight.current = { from, to: left.look, t: still ? 1 : 0 };
      return invalidate();
    }
    const sides = geometry ? sizeOf(geometry.box) : new Vector3(80, 80, 60);
    const radius = Math.max(near ? reachOf(near) : sides.length() / 2, 8);
    const away = (radius * (room.held === "below" ? 1 : 1.12)) / (Math.tan((FIELD * Math.PI) / 360) * free) * stands * (near ? 1 : seen.current.far);
    if (near && geometry) piece.current = placeOf(near, geometry, spread.current);
    const target = near ? piece.current.clone() : new Vector3(0, sides.z / 2, 0).add(seen.current.shift);
    flight.current = { from, to: [target, target.clone().addScaledVector(EYES[look.from], away)], t: still || first ? 1 : 0 };
    invalidate();
  }, [back, camera, controls, free, geometry, invalidate, key, look.from, near, room.held, spread, stands, still, whole]);

  useEffect(() => {
    const orbit = controls as unknown as OrbitControlsImpl | null;
    if (!orbit || !geometry || stepped.current === back) return;
    const step = back / stepped.current;
    stepped.current = back;
    const target = (flight.current?.to[0] ?? orbit.target).clone();
    const from = (flight.current?.to[1] ?? camera.position).clone();
    flight.current = { from: [orbit.target.clone(), camera.position.clone()], to: [target, target.clone().addScaledVector(from.sub(target), step)], t: still ? 1 : 0 };
    invalidate();
  }, [back, camera, controls, geometry, invalidate, still]);

  useFrame((_, delta) => {
    const orbit = controls as unknown as OrbitControlsImpl | null;
    const going = flight.current;
    if (!orbit) return;
    comesTo(orbit, going ? 0 : least); // on its way it may be nearer than a hand may bring it
    const looks: [Vector3, Vector3][] = [[orbit.target, camera.position], ...(going ? [going.from, going.to] : [])];
    if (near && geometry) {
      // The piece goes with its joint, and the eye goes along. What the eye sees of the whole waits until it is back.
      follow(seen, spread.current, before.current ? [before.current.look] : []);
      const now = placeOf(near, geometry, spread.current);
      const by = now.clone().sub(piece.current);
      piece.current = now;
      for (const one of looks.flat()) one.add(by);
      if (by.length() > 0) orbit.update();
    } else if (follow(seen, spread.current, looks)) orbit.update();
    if (!going) return;
    going.t = Math.min(1, going.t + Math.min(delta, 0.05) / FLY_SECONDS);
    const eased = going.t >= 1 ? 1 : easeOutQuint(going.t);
    orbit.target.lerpVectors(going.from[0], going.to[0], eased);
    camera.position.lerpVectors(going.from[1], going.to[1], eased);
    orbit.update();
    if (going.t >= 1) {
      flight.current = null;
      comesTo(orbit, least);
    }
    invalidate();
  });
  return null;
}

function Shape({ geometry, surface, colour, cut, dimmed, dark }: ShapeProps) {
  const scene = useScene(dark);
  const { key, ...material } = useMaterial(colour, geometry, dimmed);
  const planes = useMemo(() => (cut ? [planeOf(cut, geometry)] : []), [cut, geometry]);
  const faint = dimmed === "faint";
  const { invalidate } = useThree();
  useEffect(() => invalidate(), [geometry, invalidate]); // the corners may have moved without anything new being there
  const deep = new Color(colour.hexes[0]).getHSL({ h: 0, s: 0, l: 0 }).l < 0.34; // a dark plastic: at night its edges are drawn light
  return (
    <group scale={geometry.stretch as [number, number, number]}>
      {/* first only how far away it is: so one sees one skin of it, and not all that lies behind each other */}
      {faint ? <mesh geometry={geometry.surface} raycast={nothing} layers={DRAWN_OVER} renderOrder={2}><meshBasicMaterial colorWrite={false} transparent side={planes.length ? FrontSide : DoubleSide} clippingPlanes={planes} polygonOffset polygonOffsetFactor={1} polygonOffsetUnits={1} /></mesh> : null}
      <mesh ref={surface} geometry={geometry.surface} castShadow renderOrder={faint ? 3 : 0}>
        <meshStandardMaterial key={key} {...material} side={planes.length ? FrontSide : DoubleSide} clippingPlanes={planes} polygonOffset polygonOffsetFactor={1} polygonOffsetUnits={1} />
      </mesh>
      {planes[0] && !faint ? <CutAway geometry={geometry} plane={planes[0]} colour={lit(colour.hexes[0]!)} several={colour.parts !== undefined} /> : null}
      <lineSegments geometry={geometry.edges} renderOrder={faint ? 4 : 0}>
        <lineBasicMaterial color={dark && deep ? scene.edge : "#232321"} transparent opacity={faint ? 0.09 : dimmed ? 0.12 : dark && deep ? 0.4 : 0.28} clippingPlanes={planes} />
      </lineSegments>
    </group>
  );
}

function SizeLines({ geometry, colour }: { geometry: PartGeometry; colour: string }) {
  useUnits();
  const { min, max } = geometry.box;
  const gap = Math.max(max.x - min.x, max.y - min.y) * 0.1 + 3;
  const front = min.y - gap;
  const right = max.x + gap;
  const lines: { from: [number, number, number]; to: [number, number, number]; says: string }[] = [
    { from: [min.x, front, min.z], to: [max.x, front, min.z], says: long(max.x - min.x) },
    { from: [right, min.y, min.z], to: [right, max.y, min.z], says: long(max.y - min.y) },
    { from: [min.x - gap, front, min.z], to: [min.x - gap, front, max.z], says: long(max.z - min.z) },
  ];
  return (
    <>
      {lines.map(({ from, to, says }) => (
        <group key={from.join()}>
          <Line points={[from, to]} color={colour} lineWidth={1.2} transparent opacity={0.6} />
          <Html position={[(from[0] + to[0]) / 2, (from[1] + to[1]) / 2, (from[2] + to[2]) / 2]} center zIndexRange={[3, 0]} className="size-mark">
            {says}
          </Html>
        </group>
      ))}
    </>
  );
}

/** At night the lamp lights the ground around a design. Mixed with a little noise, so that no rings show. */
function Pool({ colour, reach }: { colour: string; reach: number }) {
  const uniforms = useMemo(() => ({ uColour: { value: new Color(colour) } }), [colour]);
  return (
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.4, 0]} renderOrder={-2}>
      <planeGeometry args={[reach * 11, reach * 11]} />
      <shaderMaterial blending={CustomBlending} blendSrc={SrcAlphaFactor} blendDst={OneMinusSrcAlphaFactor} blendSrcAlpha={OneFactor} blendDstAlpha={OneMinusSrcAlphaFactor} depthWrite={false} uniforms={uniforms}
        vertexShader="varying vec2 vAt; void main() { vAt = uv * 2. - 1.; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }"
        fragmentShader={`uniform vec3 uColour; varying vec2 vAt;
          float grain(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
          void main() {
            float far = length(vAt);
            float lit = pow(max(0., 1. - far), 1.7) * 0.95 + (grain(gl_FragCoord.xy) - 0.5) * 0.02;
            gl_FragColor = vec4(uColour, clamp(lit, 0., 1.) * step(far, 1.));
            #include <colorspace_fragment>
          }`} />
    </mesh>
  );
}

/**
 * The ground is drawn before everything that stands on it, so no line of it can ever show on a piece. three.js draws all that is
 * transparent last, so to it the grid is solid, and it blends by itself. It lies under the shadow too, which would leave its lines out.
 */
const under = (grid: Mesh | null) => {
  if (!grid) return;
  grid.renderOrder = -1;
  Object.assign(grid.material as Material, {
    depthWrite: false, transparent: false, blending: CustomBlending,
    blendSrc: SrcAlphaFactor, blendDst: OneMinusSrcAlphaFactor, blendSrcAlpha: OneFactor, blendDstAlpha: OneMinusSrcAlphaFactor,
  });
};

/** Its shadow, made from the whole design, and again for each shape that a slider gives it. Not with each word of the chat: a new design may be rising just then. */
const Shade = memo(function Shade({ dark, faint, colour, reach, ground, floor, moves }: { of: PartGeometry; dark: boolean; faint: boolean; colour: string; reach: number; ground: number; floor: number; moves: boolean }) {
  return <ContactShadows name={SHADE} frames={moves ? Infinity : 1} position={[0, floor - 0.1, 0]} opacity={(dark ? 0.6 : 0.34) * (faint ? 0.35 : 1)} scale={ground} blur={(2.2 * reach * 5) / ground} color={colour} far={Math.max(10, ground / 5)} resolution={512} />;
});

export function View({ built, colour, room, look, sizes, cut, onCut, onTurned, onMoved, dimmed, area, surface, canvas, choosing, parts = null, moved = null, children, balance, stress = null, trial = null, wired = null, sketch = null }: ViewProps) {
  const { own, geometry } = useMovingGeometry(built);
  const still = useReducedMotion();
  const dark = useDark();
  const scene = useScene(dark);
  const sides = own ? sizeOf(own.box) : null;
  const reach = sides ? Math.max(sides.length() / 2, 8) : 50;
  // A trial may need more ground than the design stands on.
  const sees = trial ? Math.max(1, trial.sight.far) : 1;
  const wide = reach * sees;
  const cell = trial && reach > 250 ? 50 : 10; // from so far away finer lines are none, and one would not see a machine drive
  const ground = Math.max(reach * 5, trial ? 2.2 * (wide + trial.sight.shift.length()) : 0); // its shadow has to stay around the middle: ContactShadows blurs it only there
  // A trial says how high its ground lies. It isn't always the lowest point of the design as it is drawn.
  const floor = geometry && trial?.trial?.ground != null ? trial.trial.ground + geometry.offset.z : 0;
  const spread = useRef(together());
  const spot = area && !area.feature ? <AreaBox area={area} color={scene.measure} /> : null;
  return (
    <Held>
      <Canvas ref={canvas} className="canvas" frameloop="demand" dpr={[1, 2]} gl={{ antialias: true, localClippingEnabled: true, preserveDrawingBuffer: true, alpha: true }} camera={{ fov: FIELD, near: depthOf(0)[0], far: depthOf(0)[1], position: [150, 150, 240] }} aria-hidden="true">
        <hemisphereLight args={dark ? ["#ffffff", "#7f8aa8", 1.7] : ["#ffffff", "#b9b09a", 1.5]} />
        {/* at night two lights from behind draw a rim around the piece, so that dark plastic doesn't sink into the ground */}
        {dark ? <><directionalLight position={[-90, 14, -120]} intensity={1.7} color={scene.cool} /><directionalLight position={[130, 10, -70]} intensity={1.2} color={scene.warm} /></> : null}
        <directionalLight position={[60, 140, 90]} intensity={1.7} />
        <directionalLight position={[-90, 50, 40]} intensity={0.5} />
        <directionalLight position={[20, -120, 40]} intensity={0.5} />
        {geometry && built ? (
          <group ref={moved?.piece} rotation={[-Math.PI / 2, 0, 0]} onPointerDown={moved?.onTake}>
            <group position={[geometry.offset.x, geometry.offset.y, geometry.offset.z + 0.05]}>
              {parts && geometry.parts.length === parts.list.length ? (
                <Several key={built.kind} geometry={geometry} parts={parts} colour={colour} dimmed={stress ? "faint" : dimmed} cut={cut} dark={dark} surface={surface} spreadRef={spread} area={area} spot={spot} shape={Shape} within={stress && { at: stress.test.whose, it: <Stressed {...stress} dark={dark} /> }} />
              ) : (
                <><Shape geometry={geometry} surface={surface} colour={colour} cut={cut} dimmed={stress ? "faint" : dimmed} dark={dark} />{stress ? <Stressed {...stress} dark={dark} /> : null}{spot}</>
              )}
              {sizes && !parts?.moved && !moved ? <SizeLines geometry={geometry} colour={scene.measure} /> : null}
              {trial?.trial ? <Things key={trial.trial.id} run={trial} trial={trial.trial} /> : null}
              {wired ? <Wires {...wired} reach={reach} /> : null}
              {balance ? <Balance at={balance} ground={geometry.box.min.z} reach={reach} colour={scene.measure} /> : null}
              {cut ? <CutHandle geometry={geometry} cut={cut} surface={surface} onCut={onCut} /> : null}
            </group>
          </group>
        ) : null}
        {sketch?.length ? <Sketched shapes={sketch} offset={geometry && built ? geometry.offset : null} tone={scene.measure} /> : null}
        {dark ? <Pool key={scene.pool} colour={scene.pool} reach={wide} /> : null}
        {/* Beside a tested piece its lines would only be in the way. It grows by its fading distance, so 2.2 is all that can be seen. Much more, and the graphics card draws its lines through the foot of a piece */}
        <Grid ref={under} visible={stress === null} args={[2.2, 2.2]} position={[0, floor - 0.2, 0]} cellSize={cell} cellThickness={0.8} cellColor={scene.cell} sectionSize={cell * 5} sectionThickness={1.2} sectionColor={scene.section} fadeDistance={Math.max(300, trial ? wide * 16 : reach * 9)} fadeStrength={1.5} infiniteGrid />
        {geometry && built ? <Shade key={`${built.revision}${dark}`} of={geometry} colour={scene.shadow} dark={dark} faint={stress !== null} reach={reach} ground={ground} floor={floor} moves={parts !== null || moved !== null} /> : null}
        {children}
        <AtWork geometry={own && asItStands(own)} surface={surface} dark={dark} colour={scene.measure} room={room} />
        <SeesAll />
        <Turned onTurned={onTurned} />
        <OrbitControls makeDefault enabled={!choosing} enableDamping={false} maxDistance={wide * 14} />
        <Camera of={built?.kind ?? ""} geometry={geometry} room={room} look={look} still={still} stands={moved?.away ?? (sizes ? STEP : 1)} spread={spread} near={stress} sees={sees} />
        {onMoved ? <Moves onMoved={onMoved} /> : null}
      </Canvas>
    </Held>
  );
}
