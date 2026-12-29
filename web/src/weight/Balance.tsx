import type { Vector3 } from "three";

/** The point where the design balances, seen through everything, and a line from it down to the ground: whoever tips it over looks at where that line ends. */
export function Balance({ at, ground, reach, colour }: { at: Vector3; ground: number; reach: number; colour: string }) {
  const high = Math.max(0.01, at.z - ground);
  const seen = { color: colour, depthTest: false, depthWrite: false, transparent: true } as const;
  return (
    <group position={[at.x, at.y, at.z]} name="balance">
      <mesh renderOrder={9}><sphereGeometry args={[reach * 0.022, 24, 16]} /><meshBasicMaterial {...seen} /></mesh>
      <mesh renderOrder={8} position={[0, 0, -high / 2]} rotation={[Math.PI / 2, 0, 0]}><cylinderGeometry args={[reach * 0.004, reach * 0.004, high, 8]} /><meshBasicMaterial {...seen} opacity={0.75} /></mesh>
      <mesh renderOrder={8} position={[0, 0, -high]}><ringGeometry args={[reach * 0.02, reach * 0.03, 32]} /><meshBasicMaterial {...seen} opacity={0.75} /></mesh>
    </group>
  );
}
