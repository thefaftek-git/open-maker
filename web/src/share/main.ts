/**
 * A design as one page that somebody can send: it opens in any browser, without Open Maker and without the internet.
 *
 * Open Maker puts this script into the page together with what the design is (`open_maker/share.py`): its name, its parts with their
 * colours and joints, and its triangles. The page holds no program of the design and asks nobody for anything.
 */
import { Box3, BufferAttribute, BufferGeometry, Color, DirectionalLight, Group, HemisphereLight, Mesh, MeshStandardMaterial, PerspectiveCamera, Scene, Sphere, Vector3, WebGLRenderer } from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { beginnings, driven, posesOf, shade, type PartOfDesign } from "../parts/pose";
import { about, corners } from "./read";

const USUAL = "#7fb8ad";

function boxOf(vertices: Float32Array, its: Uint32Array): Box3 {
  const box = new Box3();
  const corner = new Vector3();
  for (const at of its) box.expandByPoint(corner.fromArray(vertices, at * 3));
  return box;
}

async function show() {
  const said = about(document.getElementById("about")?.textContent ?? "");
  const view = document.getElementById("view")!;
  const side = document.getElementById("side")!;
  if (!said) return void (view.textContent = "This page holds no design.");
  let shape;
  try {
    shape = await corners(document.getElementById("mesh")?.textContent ?? "");
  } catch {
    return void (view.textContent = "The shape in this page could not be read. A newer browser can.");
  }
  const parts: PartOfDesign[] = said.parts.length ? said.parts : [{ name: said.title, triangles: shape.indices.length / 3, size_mm: said.size_mm, lies_on: "", opens: null }];

  const scene = new Scene();
  const camera = new PerspectiveCamera(35, 1, 0.1, 100000);
  camera.up.set(0, 0, 1);
  const renderer = new WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  view.replaceChildren(renderer.domElement);
  renderer.domElement.setAttribute("aria-label", `${said.title}, in 3D. Drag to turn it, scroll to come closer.`);
  scene.add(new HemisphereLight(0xffffff, 0x8a8f98, 1.1));
  const sun = new DirectionalLight(0xffffff, 1.6);
  scene.add(sun);

  const positions = new BufferAttribute(shape.vertices, 3);
  const begins = beginnings(parts);
  const all = new Group();
  const meshes = parts.map((part, at) => {
    const geometry = new BufferGeometry();
    geometry.setAttribute("position", positions);
    const its = shape.indices.subarray(begins[at]! * 3, (begins[at]! + part.triangles) * 3);
    geometry.setIndex(new BufferAttribute(its, 1));
    // All parts share the corners of the whole, so each one's own box is found from its triangles.
    geometry.boundingBox = boxOf(shape.vertices, its);
    geometry.boundingSphere = geometry.boundingBox.getBoundingSphere(new Sphere());
    const colours = part.colours?.length ? part.colours : ([[shade(said.colours[part.name] ?? said.colour ?? USUAL, said.colours[part.name] ? 0 : at), part.triangles]] as [string, number][]);
    const paints = [...new Set(colours.map(([colour]) => colour || USUAL))];
    let from = 0;
    for (const [colour, many] of colours) {
      geometry.addGroup(from * 3, many * 3, paints.indexOf(colour || USUAL));
      from += many;
    }
    const mesh = new Mesh(geometry, paints.map((colour) => new MeshStandardMaterial({ color: new Color(colour), flatShading: true, roughness: 0.75, metalness: 0.05 })));
    mesh.matrixAutoUpdate = false;
    all.add(mesh);
    return mesh;
  });
  scene.add(all);

  const controls = new OrbitControls(camera, renderer.domElement);
  const draw = () => {
    sun.position.copy(camera.position).add(new Vector3(0, 0, camera.position.distanceTo(controls.target) * 0.6));
    renderer.render(scene, camera);
  };
  controls.addEventListener("change", draw);

  const set = parts.map((part) => part.bends?.at ?? 0);
  const pose = () => {
    const poses = posesOf(parts, undefined, 0, [], driven(parts, set));
    meshes.forEach((mesh, at) => mesh.matrix.copy(poses[at]!));
    all.updateMatrixWorld(true);
  };
  pose();

  const whole = meshes.reduce((box, mesh) => (mesh.geometry.boundingBox!.isEmpty() ? box : box.union(mesh.geometry.boundingBox!.clone().applyMatrix4(mesh.matrix))), new Box3());
  const [middle, size] = [whole.getCenter(new Vector3()), whole.getSize(new Vector3())];
  const far = (Math.max(size.length(), 1) / 2 / Math.tan((camera.fov * Math.PI) / 360)) * 1.15;
  const home = () => {
    controls.target.copy(middle);
    camera.position.copy(middle).add(new Vector3(0.62, -0.68, 0.4).normalize().multiplyScalar(far));
    camera.near = far / 500;
    camera.far = far * 20;
    camera.updateProjectionMatrix();
    controls.update();
    draw();
  };
  const fit = () => {
    const [wide, high] = [view.clientWidth || 1, view.clientHeight || 1];
    renderer.setSize(wide, high);
    camera.aspect = wide / high;
    camera.updateProjectionMatrix();
    draw();
  };
  new ResizeObserver(fit).observe(view);
  fit();
  home();

  const make = (what: string, words = "", kind = "") => {
    const one = document.createElement(what);
    one.textContent = words;
    if (kind) one.className = kind;
    return one;
  };
  const field = (type: string) => Object.assign(document.createElement("input"), { type });
  const number = (value: number) => (Math.round(value * 10) / 10).toString();
  const again = Object.assign(document.createElement("button"), { type: "button", textContent: "Look at all of it", onclick: home });
  side.append(make("h1", said.title), make("p", `${said.size_mm.map(number).join(" × ")} mm${said.number ? `, version ${said.number}` : ""}`, "small"), again);

  const joints = parts.map((part, at) => [part, at] as const).filter(([part]) => part.bends && part.bends.with === undefined);
  if (joints.length) {
    side.append(make("h2", "Move it"));
    for (const [part, at] of joints) {
      const bends = part.bends!;
      const unit = bends.slides ? " mm" : "°";
      const says = make("output", `${number(set[at]!)}${unit}`);
      const slider = Object.assign(field("range"), { min: String(bends.from), max: String(bends.to), step: String(Math.max((bends.to - bends.from) / 200, 0.01)) });
      slider.value = String(set[at]);
      slider.oninput = () => {
        set[at] = Number(slider.value);
        says.textContent = `${number(set[at]!)}${unit}`;
        pose();
        draw();
      };
      const label = make("label", "", "joint");
      label.append(make("span", bends.label || part.name), says, slider);
      side.append(label);
    }
  }
  if (said.parts.length > 1) {
    side.append(make("h2", "Its parts"));
    const list = make("ul");
    parts.forEach((part, at) => {
      const box = Object.assign(field("checkbox"), { checked: true });
      box.onchange = () => {
        meshes[at]!.visible = box.checked;
        draw();
      };
      const row = make("label");
      row.append(box, make("span", part.name));
      const light = (on: boolean) => {
        for (const paint of meshes[at]!.material) paint.emissive.set(on ? 0x2a5f8f : 0x000000);
        draw();
      };
      row.onpointerenter = () => light(true);
      row.onpointerleave = () => light(false);
      box.onfocus = () => light(true);
      box.onblur = () => light(false);
      const item = make("li");
      item.append(row);
      list.append(item);
    });
    side.append(list);
  }
  side.append(make("p", "Made with Open Maker. This page holds the shape and nothing else, and sends nothing anywhere.", "small foot"));
}

void show();
