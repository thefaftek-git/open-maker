import { useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { BoxGeometry, CylinderGeometry, EdgesGeometry, type BufferGeometry, type Group } from "three";
import type { Run } from "./run";
import type { Thing, Trial } from "./said";
import { kindsOf, SEAM } from "./words";

const nothing = () => {};

/** What lies and rolls about in a trial. Each is moved by itself, and React draws none of it again meanwhile. It stands where the design does, in the program's own millimetres. */
export function Things({ run, trial }: { run: Run; trial: Trial }) {
  const invalidate = useThree((state) => state.invalidate);
  const groups = useRef<(Group | null)[]>([]);
  const { kinds, of } = useMemo(() => kindsOf(trial.things), [trial]);
  useEffect(() => {
    const put = () => {
      groups.current.forEach((group, one) => {
        if (!group) return;
        group.visible = run.trial === trial && run.thing(one, group.matrix) !== null;
        group.matrixWorldNeedsUpdate = true;
      });
      invalidate();
    };
    put();
    return run.listen(put);
  }, [run, trial, invalidate]);
  return trial.things.map((thing, one) => (
    <group key={one} ref={(it) => void (groups.current[one] = it)} matrixAutoUpdate={false} visible={false} name="thing">
      {thing.shape === "ball" || thing.shape === "egg" ? <Round size={thing.size} tone={kinds[of[one]!]!.tone} /> : <Straight thing={thing} tone={kinds[of[one]!]!.tone} />}
    </group>
  ));
}

const Skin = ({ tone }: { tone: string }) => <meshStandardMaterial color={tone} roughness={0.7} metalness={0} />;

/** Two seams that cross: whichever way it rolls, one of them is seen to turn. */
function Round({ size, tone }: { size: number[]; tone: string }) {
  return (
    <group scale={size as [number, number, number]}>
      <mesh raycast={nothing}><sphereGeometry args={[0.5, 48, 32]} /><Skin tone={tone} /></mesh>
      {[[0, 0, 0], [Math.PI / 2, 0, 0]].map((turn, one) => <mesh key={one} raycast={nothing} rotation={turn as [number, number, number]}><torusGeometry args={[0.497, 0.012, 8, 64]} /><Skin tone={SEAM} /></mesh>)}
    </group>
  );
}

/** A box or a cylinder, with its edges and a band around it, as a parcel has one. */
function Straight({ thing: { shape, size }, tone }: { thing: Thing; tone: string }) {
  const [x, y, z] = size as [number, number, number];
  const [body, edges] = useMemo((): [BufferGeometry, BufferGeometry] => {
    // three.js draws a cylinder along y
    const made = shape === "box" ? new BoxGeometry(x, y, z) : new CylinderGeometry(0.5, 0.5, 1, 48).rotateX(Math.PI / 2).scale(x, y, z);
    return [made, new EdgesGeometry(made, 30)];
  }, [shape, x, y, z]);
  useEffect(() => () => [body, edges].forEach((one) => one.dispose()), [body, edges]);
  const [wide, proud] = [y * 0.14, Math.min(x, z) * 0.01];
  return (
    <>
      <mesh geometry={body} raycast={nothing}><Skin tone={tone} /></mesh>
      <lineSegments geometry={edges} raycast={nothing}><lineBasicMaterial color="#232321" transparent opacity={0.35} /></lineSegments>
      <mesh raycast={nothing}><boxGeometry args={[x + 2 * proud, wide, z + 2 * proud]} /><Skin tone={SEAM} /></mesh>
    </>
  );
}
