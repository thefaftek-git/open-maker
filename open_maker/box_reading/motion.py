"""A machine moves by its motors, and loose things roll, fall and are pushed. In the box, with MuJoCo.

    python motion.py <job>

``job`` holds the bodies, joints, motors and things as numbers, and ``shapes.npz`` beside it the triangles. ``answer`` gets what came out, ``frames`` where
everything is at each moment (and behind that both ends of each spring and of each pair of magnets, as lines to draw), ``frames-again`` the same reckoned with steps half as long, and ``hulls.npz`` the shapes that were split here, so that nobody has to do that again. Lengths come in mm and grams, and
MuJoCo reckons in metres and kilograms.
"""

from __future__ import annotations

import itertools
import json
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

CORES = max(1, min(8, (os.cpu_count() or 2) // 2))
os.environ["OMP_NUM_THREADS"] = "1"  # several shapes are split at once instead
import numpy as np  # noqa: E402

MM, GRAM = 1e-3, 1e-3
STEP = 0.0005
ROBOT, THING, GROUND = 1, 2, 4
STIFF = (0.003, 1.0)  # how fast two that overlap are pushed apart, in seconds, and how damped
SOFT = {"hard": 0.003, "rubber": 0.007, "foam": 0.02}
MOST_HULLS = 24
SPLIT_SHARE, SPLIT_MM3 = 1.25, 5000  # so much more than itself its hull may hold before it is split


class Wrong(Exception):
    """One word that the host knows."""


def main(job: str) -> None:
    here = Path(job).parent
    asked = json.loads(Path(job).read_text(encoding="utf-8"))
    try:
        first = Trial(asked, here)
        said = first.run("frames", STEP)
        said["again"] = first.run("frames-again", STEP / 2)
    except Wrong as exc:
        said = {"wrong": exc.args[0], "about": exc.args[1] if len(exc.args) > 1 else ""}
    except Exception as exc:  # noqa: BLE001 - whatever it is, the host shall hear of it
        said = {"wrong": "model", "about": f"{type(exc).__name__}: {exc}"[:200]}
    (here / "answer").write_text(json.dumps(said), encoding="utf-8")


# Shapes. The engine knows only such without hollows


def hulls_of(triangles: np.ndarray, split: bool) -> list[np.ndarray]:
    from scipy.spatial import ConvexHull, QhullError

    points, index = np.unique(triangles.reshape(-1, 3).round(4), axis=0, return_inverse=True)
    if np.ptp(points, axis=0).min() < 0.3:  # a skin without a thickness
        points = np.concatenate([points - 0.15, points + 0.15])
        split = False
    try:
        hull = ConvexHull(points)
    except QhullError:
        return []
    whole = [points[hull.vertices]]
    if not split:
        return whole
    faces = index.reshape(-1, 3)
    a, b, c = (triangles[:, side] - points[0] for side in range(3))
    own = abs(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum())) / 6
    if hull.volume < SPLIT_SHARE * own or hull.volume - own < SPLIT_MM3:
        return whole
    try:
        import coacd
    except ImportError:  # there is none for this computer. Then its hollows count as filled
        return whole
    faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
    try:
        found = coacd.run_coacd(coacd.Mesh(points, faces), threshold=0.06, max_convex_hull=MOST_HULLS, resolution=1000, mcts_nodes=15, mcts_iterations=60, max_ch_vertex=64)
    except Exception:  # noqa: BLE001 - whatever it has against this shape, the whole hull is better than nothing
        return whole
    return [np.asarray(points, dtype=np.float64) for points, _ in found if len(points) >= 4] or whole


ROUND_SHARE = 0.93  # of the cylinder around it: a hull that fills so much of it is taken as that cylinder, so that a wheel rolls and doesn't hobble on its facets


def round_one(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, float, float] | None:
    """The cylinder that a hull is, if it is one: its middle, the way of its axis, its radius and half its length."""

    from scipy.spatial import ConvexHull, QhullError

    if len(points) < 12:
        return None
    try:
        volume = ConvexHull(points).volume
    except QhullError:
        return None
    middle = points.mean(axis=0)
    _, ways = np.linalg.eigh(np.cov((points - middle).T))
    for way in ways.T:
        along = (points - middle) @ way
        half, centre = float(np.ptp(along)) / 2, middle + way * (along.max() + along.min()) / 2
        beside = (points - centre) - np.outer((points - centre) @ way, way)
        radius = float(np.linalg.norm(beside, axis=1).max())
        if radius > 0.5 and half > 0.1 and volume >= ROUND_SHARE * math.pi * radius * radius * 2 * half:
            return centre, way, radius, half
    return None


def turn_to(way: np.ndarray) -> np.ndarray:
    """A turn that brings z to this way."""

    z = way / np.linalg.norm(way)
    x = np.cross([0.0, 1.0, 0.0] if abs(z[1]) < 0.9 else [1.0, 0.0, 0.0], z)
    x /= np.linalg.norm(x)
    return np.column_stack([x, np.cross(z, x), z])


# What moves


def between(points: list[list[float]], at: float) -> float:
    """Along points in straight lines, and beyond the last one it stays."""

    return float(np.interp(at, [one[0] for one in points], [one[1] for one in points]))


def eased(points: list[list[float]], at: float) -> float:
    """The same, but it sets off and stops softly at each point, as a motor's own program does it."""

    for (begin, low), (end, high) in itertools.pairwise(points):
        if at < begin:
            return low
        if at < end:
            share = (at - begin) / (end - begin)
            return low + (high - low) * share * share * (3 - 2 * share)
    return points[-1][1]


class Trial:
    def __init__(self, asked: dict[str, Any], here: Path) -> None:
        self.asked, self.here = asked, here
        self.parts, self.things = asked["parts"], asked["things"]
        # Of a joint in the numbers of the page, degrees or mm, to those of the engine.
        self.unit = [0.0 if not part["joint"] else math.pi / 180 if part["joint"]["kind"] == "turn" else MM for part in self.parts]

    def run(self, name: str, step: float) -> dict[str, Any]:
        import mujoco

        self.step = step

        self.mj = mujoco
        try:
            if step == STEP:
                self.model = self._spec().compile()
            self.model.opt.timestep = step
        except (ValueError, mujoco.FatalError) as exc:
            raise Wrong("model", str(exc)[:200]) from None
        self.data = mujoco.MjData(self.model)
        self._begin()
        return self._go(name)

    # The model

    def _spec(self):  # noqa: ANN202
        mj = self.mj
        spec = mj.MjSpec()
        spec.option.timestep, spec.option.integrator = STEP, mj.mjtIntegrator.mjINT_IMPLICITFAST
        spec.option.cone, spec.option.impratio = mj.mjtCone.mjCONE_ELLIPTIC, 5
        spec.option.gravity = [0, 0, -9.81]
        spec.compiler.balanceinertia, spec.compiler.degree = True, False
        spec.memory = 512 * 1024**2
        if (air := self.asked.get("air")) is not None:  # it brakes what moves, and a wind carries light things along
            spec.option.density, spec.option.viscosity, spec.option.wind = 1.2, 1.8e-5, air["wind"]
        self._shapes(spec)
        world, ground, base = spec.worldbody, self.asked["ground"], self.asked["base"]
        if ground is not None:
            world.add_geom(name="ground", type=mj.mjtGeom.mjGEOM_PLANE, size=[20, 20, 1], pos=[0, 0, ground["z"] * MM], friction=[ground["grip"], 0.005, 0.0001], contype=GROUND, conaffinity=THING | (ROBOT if base["kind"] == "free" else 0), solref=STIFF)
        whole = world.add_body(name="whole")
        if base["kind"] == "free":
            whole.add_freejoint(name="whole")
        elif base["kind"] == "drives":
            for name, kind, axis in (("x", mj.mjtJoint.mjJNT_SLIDE, [1, 0, 0]), ("y", mj.mjtJoint.mjJNT_SLIDE, [0, 1, 0]), ("turn", mj.mjtJoint.mjJNT_HINGE, [0, 0, 1])):
                whole.add_joint(name=f"base-{name}", type=kind, axis=axis, armature=100)  # nothing that it runs into holds it up
                self._keeps(spec, f"base-{name}")
        bodies: dict[int, Any] = {}
        while len(bodies) < len(self.parts):
            before = len(bodies)
            for at, part in enumerate(self.parts):
                if at in bodies or (part["on"] >= 0 and part["on"] not in bodies):
                    continue
                bodies[at] = body = (whole if part["on"] < 0 else bodies[part["on"]]).add_body(name=f"part-{at}")
                self._joint(body, at, part)
                if part["grams"] <= 0:  # a cord. What it weighs is counted with the part that holds it
                    continue
                xx, yy, zz, xy, xz, yz = (one * GRAM * MM * MM for one in part["inertia"])
                body.explicitinertial, body.mass, body.ipos, body.fullinertia = True, part["grams"] * GRAM, np.array(part["centre"]) * MM, [xx, yy, zz, xy, xz, yz]
            if len(bodies) == before:
                raise Wrong("model", "parts carry each other in a circle")
        touches = THING | (GROUND if base["kind"] == "free" else 0)
        for piece in self.asked["pieces"]:
            turn = np.array(piece["at"], dtype=float)
            quat = np.zeros(4)
            mj.mju_mat2Quat(quat, turn[:, :3].ravel())
            for number in range(self.many[piece["shape"]]):
                same = {"friction": [piece["grip"], 0.005, 0.0001], "contype": ROBOT, "conaffinity": touches, "solref": (SOFT[piece["soft"]], 1.0), "mass": 0}
                if is_round := self.round.get((piece["shape"], number)):
                    centre, way, radius, half = is_round
                    if piece["mirrored"]:
                        centre, way = centre * [-1, 1, 1], way * [-1, 1, 1]
                    its = np.zeros(4)
                    mj.mju_mat2Quat(its, (turn[:, :3] @ turn_to(way)).ravel())
                    bodies[piece["part"]].add_geom(type=mj.mjtGeom.mjGEOM_CYLINDER, size=[radius * MM, half * MM, 0], pos=(turn[:, :3] @ centre + turn[:, 3]) * MM, quat=its, **same)
                    continue
                bodies[piece["part"]].add_geom(type=mj.mjtGeom.mjGEOM_MESH, meshname=f"{'m' if piece['mirrored'] else 's'}{piece['shape']}-{number}", pos=turn[:, 3] * MM, quat=quat, **same)
        self.loose_bodies: dict[int, Any] = {}
        for at, thing in enumerate(self.things):
            self._thing(world, at, thing)
        self._springs(spec, world, bodies)
        self._linked(spec)
        self._motors(spec)
        return spec

    def _shapes(self, spec) -> None:  # noqa: ANN001
        """Each shape once, and once more as in a mirror where a part is there like that."""

        given = np.load(self.here / "shapes.npz", allow_pickle=False)
        fresh = {at: (given[f"mesh-{at}"].reshape(-1, 3, 3).astype(np.float64), shape["split"]) for at, shape in enumerate(self.asked["shapes"]) if not shape["ready"]}
        try:  # once, before several are split at the same time: two that set it up at once end the whole program
            import coacd

            coacd.set_log_level("off")
        except ImportError:
            pass
        with ThreadPoolExecutor(CORES) as some:
            split = dict(zip(fresh, some.map(lambda one: hulls_of(*one), fresh.values()), strict=True))
        self.many: dict[int, int] = {}
        self.round: dict[tuple[int, int], tuple] = {}
        made = {}
        mirrored = {piece["shape"] for piece in self.asked["pieces"] if piece["mirrored"]}
        for at, shape in enumerate(self.asked["shapes"]):
            if shape["ready"]:
                points, ends = given[f"hull-{at}"], given[f"ends-{at}"]
                hulls = [points[begin:end] for begin, end in zip([0, *ends[:-1]], ends, strict=True)]
            else:
                hulls = split[at]
                made[f"hull-{at}"] = np.concatenate(hulls).astype(np.float32) if hulls else np.zeros((0, 3), dtype=np.float32)
                made[f"ends-{at}"] = np.cumsum([len(one) for one in hulls], dtype=np.int64)
            self.many[at] = len(hulls)
            for number, points in enumerate(hulls):
                if (found := round_one(np.asarray(points, dtype=np.float64))) is not None:
                    self.round[at, number] = found
                    continue
                for name, sign in (("s", 1), ("m", -1)):
                    if sign > 0 or at in mirrored:
                        spec.add_mesh(name=f"{name}{at}-{number}", uservert=(points * [sign * MM, MM, MM]).ravel().tolist(), inertia=self.mj.mjtMeshInertia.mjMESH_INERTIA_CONVEX)
        np.savez(self.here / "hulls.npz", **made)

    def _joint(self, body, at: int, part: dict[str, Any]) -> None:  # noqa: ANN001
        joint = part["joint"]
        if not joint:
            return
        turns, unit = joint["kind"] == "turn", self.unit[at]
        ends = [joint["from"] * unit, joint["to"] * unit]
        held = joint["ends"] and not part["leads"]
        body.add_joint(
            name=f"joint-{at}", type=self.mj.mjtJoint.mjJNT_HINGE if turns else self.mj.mjtJoint.mjJNT_SLIDE, pos=np.array(joint["point"]) * MM, axis=joint["along"], limited=held, range=ends if held else [0, 0],
            damping=joint["damping"], stiffness=joint["spring"], springref=joint["rest"] * unit, armature=joint["rotor"], solref_limit=(0.005, 1.0),
        )  # fmt: skip

    def _keeps(self, spec, name: str) -> None:  # noqa: ANN001
        """This joint goes where it is told at each step."""

        spec.add_equality(name=f"keeps-{name}", type=self.mj.mjtEq.mjEQ_JOINT, objtype=self.mj.mjtObj.mjOBJ_JOINT, name1=name, data=[0.0] * self.mj.mjNEQDATA, solref=(2.5 * STEP, 1.0), solimp=[0.99, 0.999, 0.0001, 0.5, 2])

    def _linked(self, spec) -> None:  # noqa: ANN001
        """Gears and belts work both ways: what brakes the last wheel brakes the motor. Where the ratio changes along the way, it only follows."""

        self.follows: list[tuple[int, list]] = []
        driven = {drive["part"] for drive in self.asked["drives"]}
        for at, part in enumerate(self.parts):
            if not part["joint"]:
                continue
            leads = part["leads"]
            if leads and all(isinstance(share, float) for _, share in leads):
                rope = spec.add_tendon(name=f"link-{at}")
                rope.wrap_joint(f"joint-{at}", 1.0)
                for lead, share in leads:
                    rope.wrap_joint(f"joint-{lead}", -share * self.unit[at] / self.unit[lead])
                spec.add_equality(name=f"link-{at}", type=self.mj.mjtEq.mjEQ_TENDON, objtype=self.mj.mjtObj.mjOBJ_TENDON, name1=f"link-{at}", data=[0.0] * self.mj.mjNEQDATA, solref=(4 * STEP, 1.0), solimp=[0.98, 0.999, 0.0001, 0.5, 2])
            elif leads:
                self.follows.append((at, leads))
                self._keeps(spec, f"joint-{at}")
            elif at not in driven and not part["joint"]["loose"]:
                self.follows.append((at, []))
                self._keeps(spec, f"joint-{at}")

    def _motors(self, spec) -> None:  # noqa: ANN001
        for number, drive in enumerate(self.asked["drives"]):
            one = spec.add_actuator(name=f"drive-{number}", target=f"joint-{drive['part']}", trntype=self.mj.mjtTrn.mjTRN_JOINT, gaintype=self.mj.mjtGain.mjGAIN_FIXED, biastype=self.mj.mjtBias.mjBIAS_NONE)
            if drive["most"] is not None:
                one.forcelimited, one.forcerange = True, [-drive["most"], drive["most"]]

    def _springs(self, spec, world, bodies: dict[int, Any]) -> None:  # noqa: ANN001
        """A spring, an elastic band or a cord between two points: a line that pulls at both of them."""

        for number, one in enumerate(self.asked.get("springs") or []):
            rope = spec.add_tendon(name=f"spring-{number}")
            for end, where in (("a", one["from"]), ("b", one["to"])):
                on = bodies[where["part"]] if where["part"] is not None else self.loose_bodies[where["thing"]] if where["thing"] is not None else world
                on.add_site(name=f"spring-{number}-{end}", pos=np.array(where["at"], dtype=float) * MM)
                rope.wrap_site(f"spring-{number}-{end}")
            rest = one["rest"] * MM
            if one["kind"] == "cord":  # as long as it is and no longer, and slack below that
                rope.limited, rope.range, rope.solref_limit = True, [0, rest], (0.004, 1.0)
            else:
                rope.stiffness, rope.damping = [one["stiff"] / MM, 0, 0], [one["damping"] / MM, 0, 0]  # the first of three: what grows evenly with its length
                rope.springlength = [rest, rest] if one["kind"] == "spring" else [0, rest]

    def _thing(self, world, at: int, thing: dict[str, Any]) -> None:  # noqa: ANN001
        mj, half = self.mj, np.array(thing["size"], dtype=float) * MM / 2
        body = world.add_body(name=f"thing-{at}", pos=np.array(thing["at"]) * MM, quat=thing["turned"])
        self.loose_bodies[at] = body
        if not thing.get("fixed"):  # one that stands still is a ramp, a step or a wall
            body.add_freejoint(name=f"thing-{at}")
        kind, size = {"ball": (mj.mjtGeom.mjGEOM_SPHERE, [half[0], 0, 0]), "egg": (mj.mjtGeom.mjGEOM_ELLIPSOID, half), "cylinder": (mj.mjtGeom.mjGEOM_CYLINDER, [half[0], half[2], 0]), "box": (mj.mjtGeom.mjGEOM_BOX, half)}[thing["shape"]]
        body.explicitinertial, body.mass, body.ipos, body.inertia = True, thing["grams"] * GRAM, [0, 0, 0], _inertia(thing["shape"], half, thing["grams"] * GRAM, thing["hollow"])
        rest = thing["bounce"]
        damped = 1.0 if rest <= 0.01 else -math.log(rest) / math.hypot(math.pi, math.log(rest))
        rolls = thing["rolls"] * float(half.min())  # how much it brakes itself by being pressed flat
        body.add_geom(name=f"thing-{at}", type=kind, size=size, friction=[thing["grip"], max(0.002, rolls), max(0.0001, rolls)], contype=THING, conaffinity=ROBOT | THING | GROUND, condim=6, solref=(SOFT[thing["soft"]], damped), mass=0)

    # Playing it

    def _begin(self) -> None:
        mj, model, data = self.mj, self.model, self.data

        def joint(name: str) -> int:
            return mj.mj_name2id(model, mj.mjtObj.mjOBJ_JOINT, name)

        def equality(name: str) -> int:
            return mj.mj_name2id(model, mj.mjtObj.mjOBJ_EQUALITY, f"keeps-{name}")

        self.at = [joint(f"joint-{at}") if part["joint"] else -1 for at, part in enumerate(self.parts)]
        self.where = [int(model.jnt_qposadr[one]) if one >= 0 else -1 for one in self.at]
        self.dof = [int(model.jnt_dofadr[one]) if one >= 0 else -1 for one in self.at]
        for at, begin in enumerate(self.asked["begins"]):
            if self.where[at] >= 0:
                data.qpos[self.where[at]] = begin * self.unit[at]
        self.kept = [(at, leads, equality(f"joint-{at}")) for at, leads in self.follows]
        self.base = [equality(f"base-{name}") for name in ("x", "y", "turn")] if self.asked["base"]["kind"] == "drives" else []
        self.flies = {at: int(model.jnt_dofadr[joint(f"thing-{at}")]) for at, thing in enumerate(self.things) if not thing.get("fixed")}
        for at, first in self.flies.items():
            data.qvel[first : first + 3] = np.array(self.things[at]["speed"]) * MM
        mj.mj_forward(model, data)
        # How hard a motor pulls when it is behind: as hard as it may at a small error, or else so that it gets there within some hundredths of a second.
        full = np.zeros((model.nv, model.nv))
        mj.mj_fullM(model, data, full)
        self.gains = []
        for drive in self.asked["drives"]:
            at = drive["part"]
            heavy = self._felt(at, np.diag(full))
            if drive["kind"] == "to":
                stiff = heavy * (2 * math.pi * 6) ** 2
                if drive["most"] is not None:
                    stiff = max(stiff, drive["most"] / ((2 * math.pi / 180) if self.unit[at] != MM else 0.002))
                self.gains.append((stiff, 2 * math.sqrt(stiff * heavy)))
            else:
                self.gains.append((0.0, heavy / 0.02))

    def _felt(self, at: int, own: np.ndarray, deep: int = 0) -> float:
        """What a motor has to set in motion: its own part with all that it carries, and what hangs on it by gears."""

        total = float(own[self.dof[at]])
        for other, part in enumerate(self.parts):
            for lead, share in part["leads"] if part["joint"] and deep < 6 else ():
                if lead == at and isinstance(share, float):
                    total += (share * self.unit[other] / self.unit[at]) ** 2 * self._felt(other, own, deep + 1)
        return total

    def _tell(self, now: float) -> None:
        """What each motor and each joint that only follows is told for this step."""

        model, data = self.model, self.data
        for number, (drive, (stiff, damped)) in enumerate(zip(self.asked["drives"], self.gains, strict=True)):
            at, unit = drive["part"], self.unit[drive["part"]]
            place, speed = data.qpos[self.where[at]], data.qvel[self.dof[at]]
            if drive["kind"] == "to":
                wanted, soon = eased(drive["plan"], now) * unit, eased(drive["plan"], now + self.step) * unit
                pull = stiff * (wanted - place) + damped * ((soon - wanted) / self.step - speed) + data.qfrc_bias[self.dof[at]]
            else:
                pull = damped * (between(drive["plan"], now) * unit - speed)
            if drive["fastest"] is not None:  # it has all of its force when it stands, and none at its fastest
                share = float(speed) / (drive["fastest"] * unit)
                pull = min(max(pull, -drive["most"] * min(1.0, max(0.0, 1 + share))), drive["most"] * min(1.0, max(0.0, 1 - share)))
            data.ctrl[number] = pull
        for at, leads, one in self.kept:
            far = sum(share * self._stands(lead) if isinstance(share, float) else between(share, self._stands(lead)) for lead, share in leads) if leads else self.asked["begins"][at]
            model.eq_data[one, 0] = far * self.unit[at]
        for one, place in zip(self.base, self._driven_to(now), strict=False):
            model.eq_data[one, 0] = place

    def _stands(self, at: int) -> float:
        return float(self.data.qpos[self.where[at]]) / self.unit[at]

    def _driven_to(self, now: float) -> tuple[float, float, float]:
        plan = self.asked["base"]["plan"] or [[0, 0, 0, 0]]
        x, y, turn = (eased([[one[0], one[side]] for one in plan], now) for side in (1, 2, 3))
        return x * MM, y * MM, math.radians(turn)

    def _go(self, into: str) -> dict[str, Any]:
        mj, model, data = self.mj, self.model, self.data
        seconds, rate = self.asked["seconds"], self.asked["rate"]
        frames, every = round(seconds * rate) + 1, 1 / rate
        parts, things = len(self.parts), len(self.things)
        times, whole, joints, thing = np.zeros(frames), np.zeros((frames, 7)), np.zeros((frames, parts)), np.zeros((frames, things, 7))
        self._pulling()
        ends = [(mj.mj_name2id(model, mj.mjtObj.mjOBJ_SITE, f"spring-{number}-a"), mj.mj_name2id(model, mj.mjtObj.mjOBJ_SITE, f"spring-{number}-b")) for number in range(len(self.ropes))]
        lines = np.zeros((frames, len(self.ropes) + len(self.pairs), 6))
        peaks, marks, met = [0.0] * len(self.asked["drives"]), [], set()
        owner = {int(body): int(name[5:]) for body in range(model.nbody) if (name := model.body(body).name).startswith("part-")}
        loose = {int(body): int(name[6:]) for body in range(model.nbody) if (name := model.body(body).name).startswith("thing-")}
        self.pushes = [(one, model.body(f"part-{one['part']}" if one["part"] is not None else f"thing-{one['thing']}").id) for one in self.asked["pushes"]]
        hardest = [0.0] * things
        drives = len(self.asked["drives"])
        means, work = [0.0] * drives, [0.0] * drives
        turned = [self.dof[drive["part"]] for drive in self.asked["drives"]]
        inside = self._begins_in(owner, loose)
        number, step = 0, 0
        while True:
            now = step * self.step
            if now >= number * every - self.step / 2:
                times[number] = now
                self._frame(whole[number], joints[number], thing[number])
                for at, (a, b) in enumerate(ends):
                    lines[number, at, :3], lines[number, at, 3:] = data.site_xpos[a] / MM, data.site_xpos[b] / MM
                for at, (one, a, b) in enumerate(self.pairs, len(ends)):
                    lines[number, at, :3], lines[number, at, 3:] = self._spot(a, one["from"]["at"]) / MM, self._spot(b, one["to"]["at"]) / MM
                number += 1
                if number == frames:
                    break
            self._tell(now)
            self._push(now)
            self._pulls()
            mj.mj_step(model, data)
            step += 1
            for at, force in enumerate(data.actuator_force):
                peaks[at] = max(peaks[at], abs(float(force)))
                means[at] += abs(float(force)) * self.step / seconds
                work[at] += abs(float(force) * float(data.qvel[turned[at]])) * self.step
            if step % 4 == 0:
                self._stretched()
            if step % 4 == 0 and data.ncon:
                self._meets(now, owner, loose, met, marks, hardest)
            if step % 200 == 0 and (not np.isfinite(data.qpos).all() or np.abs(data.qpos).max() > 1e6 or data.warning[mj.mjtWarning.mjWARN_BADQACC].number):
                raise Wrong("burst")
        with (self.here / into).open("wb") as file:
            file.write(np.array([frames, parts, things, lines.shape[1]], dtype="<u4").tobytes())
            for one in (times, whole, joints, thing, lines):
                file.write(np.ascontiguousarray(one, dtype="<f4").tobytes())
        speeds = [float(data.qvel[one]) / self.unit[at] if one >= 0 else 0.0 for at, one in enumerate(self.dof)]
        return {"peaks": peaks, "marks": marks[:200], "begins_in": inside, "hardest": hardest, "speeds": speeds, "means": means, "work": work, "springs": self.sprung, "magnets": self.drawn_near, "sunk": self.sunk}

    def _begins_in(self, owner: dict[int, int], loose: dict[int, int]) -> list[dict[str, Any]]:
        deepest: dict[tuple, float] = {}
        for contact in self.data.contact:
            bodies = [int(self.model.geom_bodyid[one]) for one in contact.geom]
            its = [loose[body] for body in bodies if body in loose]
            if its and contact.dist < 0:
                key = (its[0], next((owner[body] for body in bodies if body in owner), None), its[1] if len(its) > 1 else None)
                deepest[key] = max(deepest.get(key, 0.0), -float(contact.dist) / MM)
        return [{"thing": thing, "part": part, "other": other, "mm": deep} for (thing, part, other), deep in deepest.items()][:200]

    def _push(self, now: float) -> None:
        data = self.data
        data.xfrc_applied[:] = 0
        for one, body in self.pushes:
            if one["from"] <= now < one["to"]:
                force = np.array(one["force"], dtype=float)
                place = data.xpos[body] + data.xmat[body].reshape(3, 3) @ (np.array(one["at"], dtype=float) * MM)
                data.xfrc_applied[body, :3] += force
                data.xfrc_applied[body, 3:] += np.cross(place - data.xipos[body], force)

    # What pulls without touching: springs are the engine's own, magnets and water are worked out here at each step

    def _pulling(self) -> None:
        mj, model = self.mj, self.model

        def body(where: dict[str, Any]) -> int:
            return model.body(f"part-{where['part']}").id if where["part"] is not None else model.body(f"thing-{where['thing']}").id if where["thing"] is not None else 0

        self.ropes = [(mj.mj_name2id(model, mj.mjtObj.mjOBJ_TENDON, f"spring-{number}"), one) for number, one in enumerate(self.asked.get("springs") or [])]
        self.sprung = [{"longest": 0.0, "shortest": 1e12, "hardest": 0.0} for _ in self.ropes]
        self.pairs = [(one, body(one["from"]), body(one["to"])) for one in self.asked.get("magnets") or []]
        self.drawn_near = [{"nearest": 1e12, "last": 0.0} for _ in self.pairs]
        self.sunk = [0.0] * len(self.things)
        self.wet = []
        if (water := self.asked.get("water")) is not None:
            for at, thing in enumerate(self.things):
                if thing.get("fixed"):
                    continue
                half = np.array(thing["size"], dtype=float) * MM / 2
                volume = {"ball": 4 / 3 * math.pi, "egg": 4 / 3 * math.pi, "cylinder": 2 * math.pi, "box": 8.0}[thing["shape"]] * float(half.prod())
                self.wet.append((at, model.body(f"thing-{at}").id, self.flies[at], half, volume, water["level"] * MM, water["density"]))

    def _spot(self, body: int, at: list[float]) -> np.ndarray:
        return self.data.xpos[body] + self.data.xmat[body].reshape(3, 3) @ (np.array(at, dtype=float) * MM)

    def _pull_at(self, body: int, spot: np.ndarray, force: np.ndarray) -> None:
        if body:  # the room itself doesn't move
            self.data.xfrc_applied[body, :3] += force
            self.data.xfrc_applied[body, 3:] += np.cross(spot - self.data.xipos[body], force)

    def _pulls(self) -> None:
        data = self.data
        for (one, a, b), found in zip(self.pairs, self.drawn_near, strict=True):
            here, there = self._spot(a, one["from"]["at"]), self._spot(b, one["to"]["at"])
            apart = float(np.linalg.norm(there - here))
            gap = apart / MM
            found["nearest"], found["last"] = min(found["nearest"], gap), gap
            if apart > 1e-9:  # all of its pull when they touch, and a quarter of it at its reach
                force = one["pull"] * (one["reach"] / (one["reach"] + gap)) ** 2 * (there - here) / apart
                self._pull_at(a, here, force)
                self._pull_at(b, there, -force)
        for at, body, first, half, volume, level, density in self.wet:
            high = float(np.abs(data.xmat[body].reshape(3, 3)[2]) @ half)  # how far it reaches above and below its middle, as it lies now
            under = min(1.0, max(0.0, (level - (data.xpos[body][2] - high)) / (2 * high)))
            self.sunk[at] = under
            if under <= 0:
                continue
            speed, spin = data.qvel[first : first + 3], data.qvel[first + 3 : first + 6]
            across = math.pi * float(np.sort(half)[1:].prod())
            data.xfrc_applied[body, :3] += [0.0, 0.0, density * 9.81 * volume * under]
            data.xfrc_applied[body, :3] -= 0.4 * density * across * under * float(np.linalg.norm(speed)) * speed
            data.xfrc_applied[body, 3:] -= 0.05 * density * float(half.max()) ** 5 * under * (float(np.linalg.norm(spin)) + 0.5) * (data.xmat[body].reshape(3, 3) @ spin)

    def _stretched(self) -> None:
        mj, data = self.mj, self.data
        for (rope, one), found in zip(self.ropes, self.sprung, strict=True):
            long = float(data.ten_length[rope]) / MM
            found["longest"], found["shortest"] = max(found["longest"], long), min(found["shortest"], long)
            if one["kind"] == "cord":
                pulls = max((float(data.efc_force[row]) for row in range(data.nefc) if data.efc_type[row] == mj.mjtConstraint.mjCNSTR_LIMIT_TENDON and data.efc_id[row] == rope), default=0.0)
            else:
                pulls = one["stiff"] * (long - one["rest"])
                pulls = max(0.0, pulls) if one["kind"] == "elastic" else abs(pulls)
            found["hardest"] = max(found["hardest"], pulls)

    def _meets(self, now: float, owner: dict[int, int], loose: dict[int, int], met: set, marks: list, hardest: list[float]) -> None:
        """When a thing touches a part for the first time, and how hard the hardest knock on it was."""

        model, data = self.model, self.data
        force = np.zeros(6)
        for number in range(data.ncon):
            contact = data.contact[number]
            bodies = [int(model.geom_bodyid[one]) for one in contact.geom]
            its = [loose[body] for body in bodies if body in loose]
            if not its or contact.efc_address < 0:
                continue
            self.mj.mj_contactForce(model, data, number, force)
            for one in its:
                hardest[one] = max(hardest[one], abs(float(force[0])))
            part = next((owner[body] for body in bodies if body in owner), None)
            other = its[1] if len(its) > 1 else None
            key = (its[0], part, other)
            if key not in met and force[0] > 0.05:
                met.add(key)
                marks.append({"at": round(now, 3), "thing": its[0], "part": part, "other": other})

    def _frame(self, whole: np.ndarray, joints: np.ndarray, thing: np.ndarray) -> None:
        data = self.data
        body = data.body("whole")
        whole[:3], whole[3:] = body.xpos / MM, body.xquat
        for at, one in enumerate(self.where):
            if one >= 0:
                joints[at] = data.qpos[one] / self.unit[at]
        for at in range(len(self.things)):
            its = data.body(f"thing-{at}")
            thing[at, :3], thing[at, 3:] = its.xpos / MM, its.xquat


def _inertia(shape: str, half: np.ndarray, mass: float, hollow: bool) -> list[float]:
    """Around its middle. A hollow one has all of its weight in its skin."""

    a, b, c = half
    if shape in ("ball", "egg"):
        if hollow:
            turn, high = np.meshgrid((np.arange(180) + 0.5) * math.pi / 90, (np.arange(180) + 0.5) * math.pi / 180)
            x, y, z = a * np.sin(high) * np.cos(turn), b * np.sin(high) * np.sin(turn), c * np.cos(high)
            skin = np.sin(high) * np.sqrt((b * c * np.sin(high) * np.cos(turn)) ** 2 + (a * c * np.sin(high) * np.sin(turn)) ** 2 + (a * b * np.cos(high)) ** 2)
            xx, yy, zz = (float((skin * side**2).sum() / skin.sum()) for side in (x, y, z))
        else:
            xx, yy, zz = a * a / 5, b * b / 5, c * c / 5
    elif shape == "cylinder":
        side, ends = 2 * a * 2 * c * math.pi, 2 * math.pi * a * a
        if hollow:
            xx = yy = (side * a * a / 2 + ends * a * a / 4) / (side + ends)
            zz = (side * c * c / 3 + ends * c * c) / (side + ends)
        else:
            xx, yy, zz = a * a / 4, a * a / 4, c * c / 3
    else:
        areas = np.array([b * c, a * c, a * b])
        if hollow:
            xx, yy, zz = (float((areas[side] * half[side] ** 2 + (areas.sum() - areas[side]) * half[side] ** 2 / 3) / areas.sum()) for side in range(3))
        else:
            xx, yy, zz = a * a / 3, b * b / 3, c * c / 3
    return [mass * (yy + zz), mass * (xx + zz), mass * (xx + yy)]


if __name__ == "__main__":
    main(sys.argv[1])
