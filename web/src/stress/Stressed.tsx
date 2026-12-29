import { useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type ReactNode } from "react";
import { BufferAttribute, BufferGeometry, DoubleSide, GreaterDepth, LessEqualDepth, Quaternion, Sphere, Vector3, type Group, type ShaderMaterial, type WebGLRenderer } from "three";
import { DRAWN_OVER, useTint } from "../viewer/Pointer";
import { movesAt } from "./surface";
import { TONES, topOf } from "./tones";
import type { Shown } from "./useStress";

/** The colour is worked out as the legend's is, in the numbers of the screen. The light on it is weak, so that one finds it there again. */
const VERTEX = `
  attribute float mpa; attribute vec3 move;
  uniform float uTimes, uTop;
  varying float vMuch; varying vec3 vSeen;
  void main() {
    vec4 seen = modelViewMatrix * vec4(position + move * uTimes, 1.);
    vMuch = mpa / uTop;
    vSeen = seen.xyz;
    gl_Position = projectionMatrix * seen;
  }`;
const FRAGMENT = `
  uniform vec3 uTones[4];
  varying float vMuch; varying vec3 vSeen;
  void main() {
    float at = clamp(vMuch, 0., 1.) * 3.;
    vec3 tone = mix(uTones[0], uTones[1], min(at, 1.));
    tone = mix(tone, uTones[2], clamp(at - 1., 0., 1.));
    tone = mix(tone, uTones[3], clamp(at - 2., 0., 1.));
    vec3 across = normalize(cross(dFdx(vSeen), dFdy(vSeen)));
    float light = max(0., dot(across, normalize(vec3(0.35, 0.7, 0.9))));
    gl_FragColor = vec4(tone * (0.72 + 0.28 * light), 1.);
  }`;

const nothing = () => {};
/** The others are only a shade around it, and nothing of them covers it. */
const inFront = (gl: WebGLRenderer) => gl.clearDepth();

/** The tested piece in the colours of its stress, with what pushes on it and what holds it. It stands inside its part, so it goes where that goes. */
export function Stressed({ test, surface, bend, dark }: Shown & { dark: boolean }) {
  const invalidate = useThree((state) => state.invalidate);
  const ink = useTint("--ink");
  const material = useRef<ShaderMaterial>(null);
  const signs = useRef<(Group | null)[]>([]);
  const places = useMemo(() => [...test.loads, ...test.holds].map(({ at }) => ({ at: new Vector3(...at), by: movesAt(surface, at) })), [test, surface]);
  const geometry = useMemo(() => {
    const made = new BufferGeometry();
    made.setAttribute("position", new BufferAttribute(surface.xyz, 3));
    made.setAttribute("mpa", new BufferAttribute(surface.mpa, 1));
    made.setAttribute("move", new BufferAttribute(surface.move, 3));
    made.setIndex(new BufferAttribute(surface.index, 1));
    made.boundingSphere = new Sphere(surface.middle, surface.radius);
    return made;
  }, [surface]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  const top = topOf(test);
  const uniforms = useMemo(() => ({ uTimes: { value: 1 }, uTop: { value: top }, uTones: { value: TONES[dark ? "dark" : "light"].map(ofScreen) } }), [top, dark]);
  useEffect(() => {
    const put = () => {
      if (material.current) material.current.uniforms.uTimes!.value = bend.times;
      places.forEach(({ at, by }, one) => signs.current[one]?.position.copy(at).addScaledVector(by, bend.times));
      invalidate();
    };
    put();
    return bend.listen(put);
  }, [bend, places, uniforms, invalidate]);

  const { middle, radius } = surface;
  const most = Math.max(...test.loads.map(({ force }) => Math.hypot(...force)));
  return (
    <group name="stress">
      <mesh geometry={geometry} raycast={nothing} layers={DRAWN_OVER} renderOrder={5} frustumCulled={false} onBeforeRender={inFront}>
        <shaderMaterial key={`${top}${dark}`} ref={material} uniforms={uniforms} vertexShader={VERTEX} fragmentShader={FRAGMENT} side={DoubleSide} transparent />
      </mesh>
      {test.loads.map(({ force }, one) => (
        <group key={one} ref={(it) => void (signs.current[one] = it)} name="load">
          <Arrow from={places[one]!.at.clone().sub(middle)} force={new Vector3(...force)} share={Math.hypot(...force) / most} reach={radius} colour={ink} />
        </group>
      ))}
      {test.holds.map(({ kind }, one) => (
        <group key={one} ref={(it) => void (signs.current[test.loads.length + one] = it)} name={kind}>
          <Sign colour={ink}>{kind === "fixed" ? <boxGeometry args={[radius * 0.07, radius * 0.07, radius * 0.07]} /> : kind === "pin" ? <sphereGeometry args={[radius * 0.045, 20, 14]} /> : <octahedronGeometry args={[radius * 0.055]} />}</Sign>
        </group>
      ))}
    </group>
  );
}

/** It ends where it pushes. `from`: where that is, seen from the middle of the piece. One that pulls the piece away begins there, so that it doesn't lie inside. A weaker load has a shorter one. */
function Arrow({ from, force, share, reach, colour }: { from: Vector3; force: Vector3; share: number; reach: number; colour: string }) {
  if (!(share > 0)) return null;
  const long = reach * (0.25 + 0.35 * share);
  const [head, along] = [reach * 0.14, force.clone().normalize()];
  const pulls = from.dot(along) > 0;
  return (
    <group position={along.clone().multiplyScalar(pulls ? 0 : -long)} quaternion={new Quaternion().setFromUnitVectors(new Vector3(0, 1, 0), along)}>
      <Sign colour={colour} up={(long - head) / 2}><cylinderGeometry args={[reach * 0.014, reach * 0.014, long - head, 12]} /></Sign>
      <Sign colour={colour} up={long - head / 2}><coneGeometry args={[reach * 0.045, head, 20]} /></Sign>
    </group>
  );
}

/** Where the piece covers it, it shines through. */
function Sign({ colour, up = 0, children }: { colour: string; up?: number; children: ReactNode }) {
  return [LessEqualDepth, GreaterDepth].map((depth) => (
    <mesh key={depth} position={[0, up, 0]} raycast={nothing} layers={DRAWN_OVER} renderOrder={6}>
      {children}
      <meshBasicMaterial color={colour} toneMapped={false} transparent opacity={depth === GreaterDepth ? 0.3 : 1} depthFunc={depth} depthWrite={false} />
    </mesh>
  ));
}

const ofScreen = (hex: string) => new Vector3(...([1, 3, 5].map((from) => parseInt(hex.slice(from, from + 2), 16) / 255) as [number, number, number]));
