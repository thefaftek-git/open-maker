import { render } from "@testing-library/react";
import { PerspectiveCamera } from "three";
import { Moves } from "./Mark";

// Without a picture nobody calls it for each frame. So the test does.
const each: { frame?: (state: object) => void } = {};
vi.mock("@react-three/fiber", () => ({ useFrame: (frame: (state: object) => void) => void (each.frame = frame) }));

it("says when the view is another one, and not while it stands", () => {
  const onMoved = vi.fn();
  const camera = new PerspectiveCamera(30, 16 / 9, 1, 6000);
  const picture = { width: 1600, height: 900 };
  const frame = () => each.frame!({ camera, gl: { domElement: picture } });
  camera.position.set(150, 150, 240);
  camera.lookAt(0, 0, 0);
  camera.setViewOffset(800, 450, 120, -30, 800, 450);
  render(<Moves onMoved={onMoved} />);
  frame(); // from here it is looked at
  frame();
  camera.position.x += 1e-9; // what is left of a sum, and no hand
  frame();
  expect(onMoved).not.toHaveBeenCalled();

  const moves: (() => void)[] = [
    () => { camera.position.set(100, 150, 240); camera.lookAt(0, 0, 0); }, // turned
    () => camera.position.multiplyScalar(0.8), // nearer
    () => camera.setViewOffset(800, 450, 90, -30, 800, 450), // a card opened beside it
    () => void (picture.width = 1200), // the window is narrower
  ];
  moves.forEach((move, at) => {
    move();
    frame();
    expect(onMoved).toHaveBeenCalledTimes(at + 1);
    frame();
    expect(onMoved).toHaveBeenCalledTimes(at + 1); // and it stands again
  });
});
