import { Line } from "@react-three/drei";
import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { GreaterDepth } from "three";
import { DRAWN_OVER } from "../viewer/Pointer";
import type { Wire } from "./said";
import { useWalk } from "./useSteps";
import type { Walk } from "./walk";
import { endsOf, useTones, wayOf } from "./wires";

/** In pixels, so that a wire is as thin on a phone as on a desk, however far away one stands. */
const [THIN, LIT] = [2.5, 4.5];
/** What a part covers of a wire still shows through it, so much fainter. */
const BEHIND = 0.35;
const FAINT = 0.3;

const nothing = () => {};

/** What the picture needs of the wiring: the wires, and what says whether they are looked at and which one is lit. */
export interface Wired {
  wires: Wire[];
  walk: Walk;
}

/**
 * The wires, drawn over the design while their list is open: a thin line through the places of each, and a dot at each end that has a place.
 * They stand where the design does, in the program's own millimetres. `reach`: half of the design from corner to corner, for the size of the dots.
 */
export function Wires({ wires, walk, reach }: Wired & { reach: number }) {
  const shown = useWalk(walk, (one) => one.wired, false);
  const lit = useWalk(walk, (one) => one.glows, null);
  const invalidate = useThree((state) => state.invalidate);
  const tones = useTones(wires);
  const drawn = useMemo(() => wires.map((wire, at) => ({ tone: tones[at]!, way: wayOf(wire), ends: endsOf(wire) })), [wires, tones]);
  useEffect(() => {
    invalidate();
    return () => void invalidate();
  }, [shown, lit, drawn, invalidate]);
  if (!shown) return null;
  const dot = Math.max(0.4, reach * 0.014); // small beside the design, whatever its size
  return drawn.map(({ tone, way, ends }, at) => {
    const much = lit === null || lit === at ? 1 : FAINT; // the others step back behind the one that is lit
    const wide = lit === at ? LIT : THIN;
    return (
      <group key={at} name="wire">
        {way ? (
          <>
            <Line points={way} color={tone} lineWidth={wide} transparent opacity={much} raycast={nothing} layers={DRAWN_OVER} renderOrder={7} />
            <Line points={way} color={tone} lineWidth={wide} transparent opacity={much * BEHIND} depthFunc={GreaterDepth} depthWrite={false} raycast={nothing} layers={DRAWN_OVER} renderOrder={7} />
          </>
        ) : null}
        {ends.map((end, one) => (
          <mesh key={one} position={end} scale={lit === at ? 1.5 : 1} raycast={nothing} layers={DRAWN_OVER} renderOrder={8}>
            <sphereGeometry args={[dot, 20, 12]} />
            <meshBasicMaterial color={tone} transparent opacity={much} depthTest={false} />
          </mesh>
        ))}
      </group>
    );
  });
}
