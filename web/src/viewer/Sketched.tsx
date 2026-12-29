import { useThree } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { Quaternion, Vector3 } from "three";
import type { Rough } from "../api/types";
import { placed } from "./sketched";

const nothing = () => {};
const UP = new Vector3(0, 1, 0);

/**
 * A rough picture that the AI gave before its drawing: a few plain shapes, faint, where the design will stand. In the program's own
 * millimetres, Z up. `offset`: how the design that is there was moved to the middle, or `null` when there is none yet.
 */
export function Sketched({ shapes, offset, tone }: { shapes: Rough[]; offset: { x: number; y: number; z: number } | null; tone: string }) {
  const invalidate = useThree((state) => state.invalidate);
  const { shift, scale } = useMemo(() => placed(shapes, offset), [shapes, offset]);
  useEffect(() => {
    invalidate();
    return () => void invalidate();
  }, [shapes, shift, scale, invalidate]);
  return (
    <group rotation={[-Math.PI / 2, 0, 0]} name="sketch">
      <group position={shift} scale={scale}>
        {shapes.map((shape, at) => <One key={at} shape={shape} tone={shape.colour ?? tone} />)}
      </group>
    </group>
  );
}

function One({ shape: { kind, from, to, d = 1 }, tone }: { shape: Rough; tone: string }) {
  const [a, b] = [new Vector3(...from), new Vector3(...to)];
  const middle = a.clone().add(b).multiplyScalar(0.5);
  const skin = <meshStandardMaterial color={tone} transparent opacity={0.42} depthWrite={false} roughness={0.9} metalness={0} />;
  if (kind === "ball") return <mesh position={a} raycast={nothing}><sphereGeometry args={[d / 2, 32, 20]} />{skin}</mesh>;
  if (kind === "rod") {
    const along = b.clone().sub(a);
    return <mesh position={middle} quaternion={new Quaternion().setFromUnitVectors(UP, along.clone().normalize())} raycast={nothing}><cylinderGeometry args={[d / 2, d / 2, along.length(), 28]} />{skin}</mesh>;
  }
  return <mesh position={middle} raycast={nothing}><boxGeometry args={[Math.abs(b.x - a.x), Math.abs(b.y - a.y), Math.abs(b.z - a.z)]} />{skin}</mesh>;
}
