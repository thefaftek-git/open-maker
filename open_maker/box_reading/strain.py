"""How a part of a STEP file stands a load, as an exact shape cut into tetrahedra. In the box.

    python strain.py <job>

Small strains, one material that is the same in all directions, and nothing that slides or lifts off. N, mm and MPa throughout. ``answer`` gets the
numbers, and ``surface`` what the page shows: corners, stresses and how far each goes. What goes wrong is said in ``answer`` too, in one of a few words.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"  # more of them only wait for each other here, and warm the computer
import numpy as np  # noqa: E402

EDGES = ((0, 1), (1, 2), (0, 2), (0, 3), (2, 3), (1, 3))  # which corners the six points in the middle lie between
A, B = (5 + 3 * 5**0.5) / 20, (5 - 5**0.5) / 20
INSIDE, SHARE = np.array([[A, B, B], [B, A, B], [B, B, A], [B, B, B]]), 1 / 24
CORNERS = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
MOST_NODES, BOW_NODES = 130_000, 30_000
AT_ONCE = 4000
LOOSE = 0.01  # so much of the load may push it where nothing holds it
NEAR_MM = 5.0
FLAT = 0.01  # of the volume that a regular tetrahedron has
BOW_STEPS, SOFTEST = 40, 1e-3


class Wrong(Exception):
    """One word that the host knows, and what it is about."""


def main(job: str) -> None:
    here = Path(job).parent
    asked = json.loads(Path(job).read_text(encoding="utf-8"))
    try:
        said = Test(asked, here).run()
    except Wrong as exc:
        said = {"wrong": exc.args[0], "about": exc.args[1] if len(exc.args) > 1 else ""}
    (here / "answer").write_text(json.dumps(said), encoding="utf-8")


def mesher():  # noqa: ANN201
    """Gmsh lies beside this job (engine/strain.py). It wants two libraries for windows that it never uses here, and that not every computer has: then those lie here too."""

    here = Path(__file__).resolve().parent
    for name in ("libOpenGL.so.0", "libGLU.so.1"):  # the second needs the first
        if (here / name).is_file():
            ctypes.CDLL(str(here / name), mode=ctypes.RTLD_GLOBAL)
    sys.path.insert(0, str(here))
    import gmsh

    gmsh.initialize(readConfigFiles=False, interruptible=False)
    gmsh.option.setNumber("General.Terminal", 0)
    return gmsh


# The part as tetrahedra


class Mesh:
    def __init__(self, gmsh, file: Path, size: float, turns: int, way: int) -> None:  # noqa: ANN001
        gmsh.clear()
        gmsh.model.occ.importShapes(str(file), highestDimOnly=True)
        gmsh.model.occ.synchronize()
        if len(gmsh.model.getEntities(3)) != 1:
            raise Wrong("bodies")
        for name, value in {"MeshSizeMax": size, "MeshSizeMin": size / 12, "MeshSizeFromCurvature": turns, "ElementOrder": 2, "HighOrderOptimize": 2, "Algorithm3D": way, "Optimize": 1}.items():
            gmsh.option.setNumber(f"Mesh.{name}", value)
        try:
            gmsh.model.mesh.generate(3)
        except Exception:  # noqa: BLE001 - it has one kind of exception for everything
            raise Wrong("mesh") from None
        tags, points, _ = gmsh.model.mesh.getNodes()
        number = np.full(int(tags.max()) + 1, -1)
        number[tags.astype(int)] = np.arange(len(tags))
        inside = number[gmsh.model.mesh.getElementsByType(11)[1].astype(int)].reshape(-1, 10)
        used = np.unique(inside)  # what belongs to nothing solid would hang in the air
        again = np.full(len(tags), -1)
        again[used] = np.arange(len(used))
        self.x, self.tets = points.reshape(-1, 3)[used], again[inside]
        self.sides = {}
        for _, side in gmsh.model.getEntities(2):
            some = gmsh.model.mesh.getElementsByType(9, side)[1]
            if len(some):
                self.sides[side] = again[number[some.astype(int)]].reshape(-1, 6)
        if not len(self.tets) or self._flattest() < FLAT:
            raise Wrong("mesh")

    def _flattest(self) -> float:
        """The volume of each tetrahedron against that of a regular one with edges as long, at its worst place. One that is squashed flat has none, is
        stiffer than all others by many powers of ten, and spoils the whole answer without anybody noticing."""

        worst = np.inf
        for at in range(0, len(self.tets), AT_ONCE):
            x = self.x[self.tets[at : at + AT_ONCE]]
            long = np.sqrt(np.mean([((x[:, a] - x[:, b]) ** 2).sum(axis=1) for a, b in EDGES], axis=0))
            worst = min(worst, *(float((_slopes(x, place, invert=False)[1] * 2**0.5 / long**3).min()) for place in INSIDE))
        return worst


def _shape(at: np.ndarray) -> np.ndarray:
    one = np.array([1 - at.sum(), *at])
    along = np.array([[-1.0, -1, -1], [1, 0, 0], [0, 1, 0], [0, 0, 1]])
    return np.vstack([(4 * one[:, None] - 1) * along, [4 * (one[a] * along[b] + one[b] * along[a]) for a, b in EDGES]])


def _slopes(x: np.ndarray, at: np.ndarray, invert: bool = True) -> tuple[np.ndarray, np.ndarray]:
    slopes = _shape(at)
    turn = np.einsum("ni,enj->eij", slopes, x)
    if not invert:
        return slopes, np.linalg.det(turn)
    return np.einsum("ni,eji->enj", slopes, np.linalg.inv(turn)), np.linalg.det(turn)


def _strains(slopes: np.ndarray) -> np.ndarray:
    many, nodes, _ = slopes.shape
    found, (x, y, z) = np.zeros((many, 6, 3 * nodes)), np.moveaxis(slopes, 2, 0)
    for row, side, value in ((0, 0, x), (1, 1, y), (2, 2, z), (3, 0, y), (3, 1, x), (4, 1, z), (4, 2, y), (5, 0, z), (5, 2, x)):
        found[:, row, side::3] = value
    return found


def _stiffness(e: float, nu: float) -> np.ndarray:
    first, second = e * nu / ((1 + nu) * (1 - 2 * nu)), e / (2 * (1 + nu))
    found = np.diag([2 * second] * 3 + [second] * 3)
    found[:3, :3] += first
    return found


def mises(stress: np.ndarray) -> np.ndarray:
    x, y, z, xy, yz, zx = np.moveaxis(stress, -1, 0)
    return np.sqrt(0.5 * ((x - y) ** 2 + (y - z) ** 2 + (z - x) ** 2) + 3 * (xy**2 + yz**2 + zx**2))


class Body:
    """Its stiffness, and its stresses once it is known how far each point goes."""

    def __init__(self, x: np.ndarray, tets: np.ndarray, e: float, nu: float) -> None:
        self.x, self.tets, self.law = x, tets, _stiffness(e, nu)

    def _assembled(self, of_some):  # noqa: ANN001, ANN202
        import scipy.sparse as sparse

        size, whole = 3 * len(self.x), None
        for at in range(0, len(self.tets), AT_ONCE):
            some = self.tets[at : at + AT_ONCE]
            its = (3 * some[:, :, None] + np.arange(3)).reshape(len(some), -1)
            part = sparse.csr_matrix((of_some(at, some).ravel(), (np.repeat(its, 30, axis=1).ravel(), np.tile(its, (1, 30)).ravel())), shape=(size, size))
            whole = part if whole is None else whole + part
        return whole

    def stiffness(self):  # noqa: ANN201
        def of(_at: int, some: np.ndarray) -> np.ndarray:
            total = np.zeros((len(some), 30, 30))
            for at in INSIDE:
                slopes, large = _slopes(self.x[some], at)
                strains = _strains(slopes)
                total += np.einsum("eki,kl,elj,e->eij", strains, self.law, strains, large * SHARE, optimize=True)
            return total

        return self._assembled(of)

    def stresses(self, moved: np.ndarray, places: np.ndarray = CORNERS) -> np.ndarray:
        found = []
        for at in range(0, len(self.tets), AT_ONCE):
            some = self.tets[at : at + AT_ONCE]
            its = moved[some].reshape(len(some), -1)
            found.append(np.stack([np.einsum("kl,eli,ei->ek", self.law, _strains(_slopes(self.x[some], place)[0]), its, optimize=True) for place in places], axis=1))
        return np.concatenate(found)

    def pressed(self, moved: np.ndarray):  # noqa: ANN201
        """How the stress inside makes it stiffer or softer against bending aside: what a strut bows by."""

        stresses = self.stresses(moved, INSIDE)

        def of(at: int, some: np.ndarray) -> np.ndarray:
            total = np.zeros((len(some), 10, 10))
            for number, place in enumerate(INSIDE):
                slopes, large = _slopes(self.x[some], place)
                stress = stresses[at : at + len(some), number][:, [0, 3, 5, 3, 1, 4, 5, 4, 2]].reshape(-1, 3, 3)
                total += np.einsum("eni,eij,emj,e->enm", slopes, stress, slopes, large * SHARE, optimize=True)
            whole = np.zeros((len(some), 30, 30))
            for side in range(3):
                whole[:, side::3, side::3] = total
            return whole

        return self._assembled(of)


class Solver:
    """Conjugate gradients on two levels. The exact solution for the corners alone shows the way, and a few cheap steps smooth out the rest."""

    STEPS = 3

    def __init__(self, stiff, tets: np.ndarray, basis) -> None:  # noqa: ANN001
        import scipy.sparse as sparse
        from scipy.sparse.linalg import LinearOperator, eigsh, splu

        nodes = stiff.shape[0] // 3
        corners = np.unique(tets[:, :4])
        new = np.full(nodes, -1)
        new[corners] = np.arange(len(corners))
        between = np.vstack([np.c_[tets[:, 4 + at], tets[:, a], tets[:, b]] for at, (a, b) in enumerate(EDGES)])
        between = between[np.unique(between[:, 0], return_index=True)[1]]
        rows, columns = np.concatenate([corners, between[:, 0], between[:, 0]]), np.concatenate([new[corners], new[between[:, 1]], new[between[:, 2]]])
        values = np.concatenate([np.ones(len(corners)), np.full(2 * len(between), 0.5)])
        fine = basis.T @ sparse.kron(sparse.csr_matrix((values, (rows, columns)), shape=(nodes, len(corners))), sparse.identity(3), format="csr")
        self.basis, self.k = basis, (basis.T @ stiff @ basis).tocsr()
        self.up = fine[:, np.flatnonzero(np.diff(fine.tocsc().indptr))].tocsr()
        self.down = self.up.T.tocsr()
        coarse = (self.down @ self.k @ self.up).tocsc()
        coarse = coarse + sparse.identity(coarse.shape[0], format="csc") * (1e-10 * coarse.diagonal().max())
        self.exact = splu(coarse.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0, options={"SymmetricMode": True})
        self.over = 1 / self.k.diagonal()
        # The stiffest way in it, which one badly shaped tetrahedron can have all alone. Taken too small, smoothing would make it worse.
        root = np.sqrt(self.over)
        alike = LinearOperator(self.k.shape, matvec=lambda one: root * (self.k @ (root * np.asarray(one).ravel())), dtype=np.float64)
        self.top = 1.05 * float(eigsh(alike, k=1, which="LA", tol=1e-2, return_eigenvectors=False, v0=np.random.default_rng(0).normal(size=len(root)))[0])

    def _smooth(self, right: np.ndarray, x: np.ndarray | None) -> np.ndarray:
        high, low = self.top, self.top / 12
        middle, half = (high + low) / 2, (high - low) / 2
        rest = right if x is None else right - self.k @ x
        x = np.zeros_like(right) if x is None else x
        step, before = self.over * rest / middle, half / middle
        for number in range(self.STEPS):
            x = x + step
            if number < self.STEPS - 1:
                rest = rest - self.k @ step
                now = 1 / (2 * middle / half - before)
                step, before = now * before * step + 2 * now / half * (self.over * rest), now
        return x

    def _guess(self, right: np.ndarray) -> np.ndarray:
        x = self._smooth(right, None)
        return self._smooth(right, x + self.up @ self.exact.solve(self.down @ (right - self.k @ x)))

    def solve(self, right: np.ndarray, close: float = 1e-8, most: int = 600) -> np.ndarray:
        x, rest = np.zeros_like(right), right.copy()
        guess = way = self._guess(rest)
        product, size = float(rest @ guess), float(np.linalg.norm(right)) or 1.0
        for _ in range(most):
            pushed = self.k @ way
            far = product / float(way @ pushed)
            x += far * way
            rest -= far * pushed
            if float(np.linalg.norm(rest)) < close * size:
                return x
            guess = self._guess(rest)
            new = float(rest @ guess)
            way, product = guess + new / product * way, new
        raise Wrong("unsolved")

    def bows(self, pressed) -> tuple[float | None, bool]:  # noqa: ANN001
        """At how many times the load it gives way sideways, and whether that is certain. ``None``: it takes more than a thousand times as much, or is
        only pulled, and then never does. By the way of Lanczos: each step adds one direction, and the largest value among them settles soon."""

        softer = -(self.basis.T @ pressed @ self.basis).tocsr()
        way = self.solve(softer @ self.solve(np.random.default_rng(1).normal(size=self.k.shape[0]), 1e-4), 1e-4)
        ways, stiff, largest = [], [], []
        table = np.zeros((BOW_STEPS, BOW_STEPS))
        for step in range(BOW_STEPS):
            pushed = self.k @ way
            size = float(way @ pushed) ** 0.5
            if not size > 1e-300:
                break
            ways.append(way / size)
            stiff.append(pushed / size)
            right = softer @ ways[-1]
            table[step, : step + 1] = table[: step + 1, step] = [float(one @ right) for one in ways]
            largest.append(float(np.linalg.eigvalsh(table[: step + 1, : step + 1])[-1]))
            if step >= 8 and (abs(largest[-1] - largest[-4]) < 0.002 * abs(largest[-1]) or (step >= 14 and largest[-1] < SOFTEST)):
                break
            way = self.solve(right, 1e-5)
            for _ in range(2):  # twice, or what is rounded off comes back
                for one, its in zip(ways, stiff, strict=True):
                    way = way - one * float(its @ way)
        if not largest or largest[-1] < SOFTEST:
            return None, True
        return 1 / largest[-1], len(largest) < BOW_STEPS


# What holds it and what pushes


class Test:
    def __init__(self, asked: dict, here: Path) -> None:
        self.asked, self.here = asked, here
        self.e, self.nu = asked["e_mpa"], asked["nu"]

    def run(self) -> dict:
        from OCP.BinTools import BinTools
        from OCP.BRepGProp import BRepGProp
        from OCP.BRepTools import BRepTools
        from OCP.GProp import GProp_GProps
        from OCP.TopoDS import TopoDS_Shape

        with zipfile.ZipFile(self.asked["file"]) as inside:
            (self.here / "shape").write_bytes(inside.read(f"shapes/{self.asked['part']}.bin"))
            about = next(one for one in json.loads(inside.read("index.json"))["parts"] if one["part"] == self.asked["part"])
        shape, volume, area = TopoDS_Shape(), GProp_GProps(), GProp_GProps()
        BinTools.Read_s(shape, str(self.here / "shape"))
        BRepGProp.VolumeProperties_s(shape, volume)
        BRepGProp.SurfaceProperties_s(shape, area)
        mm3, mm2 = abs(volume.Mass()), area.Mass()
        if about["solids"] != 1 or mm3 <= 0:
            raise Wrong("bodies")
        file = self.here / "shape.brep"
        BRepTools.Write_s(shape, str(file))
        self.rounds, thick = about["rounds"], 2 * mm3 / mm2
        self.gmsh = mesher()
        fine = max(0.9 * thick, (mm3 / 9000) ** (1 / 3) / 2.2)  # so that a plate has one or two layers of them, and a block not too many
        # Roughly first. How much the largest stress changes with finer ones says how far it can be trusted.
        first = self._answer(self._mesh(file, 1.7 * fine, 10, BOW_NODES))
        body, solver, moved = first["all"]
        bows, certain = solver.bows(body.pressed(moved)) if self.asked["bows"] else (None, False)
        found = self._answer(self._mesh(file, fine, 30, MOST_NODES))
        return {
            **{key: value for key, value in found.items() if key not in ("all", "mesh", "mpa")},
            "bows_times": bows, "bows_certain": certain, "rough_mpa": first["largest_mpa"], "rough_elsewhere_mpa": first["elsewhere_mpa"],
            "mm3": mm3, "mesh_mm3": self._write(found["mesh"], found["mpa"], found["all"][2]), "thick_mm": thick,
        }  # fmt: skip

    def _mesh(self, file: Path, size: float, turns: int, most: int) -> Mesh:
        for _ in range(7):
            mesh = self._sound(file, size, turns)
            if len(mesh.x) <= most:
                return mesh
            size, turns = size * 1.3, max(5, int(turns / 1.25))
        raise Wrong("large")

    def _sound(self, file: Path, size: float, turns: int) -> Mesh:
        """Another way or another size gives other tetrahedra, when some came out flat."""

        for way, share in ((10, 1), (1, 1), (10, 0.93), (1, 0.9), (10, 0.8), (1, 1.12)):
            try:
                return Mesh(self.gmsh, file, size * share, turns, way)
            except Wrong as exc:
                if exc.args[0] != "mesh":
                    raise
        raise Wrong("mesh")

    def _answer(self, mesh: Mesh) -> dict:
        body, nodes = Body(mesh.x, mesh.tets, self.e, self.nu), len(mesh.x)
        load, touched, total = np.zeros((nodes, 3)), np.zeros(nodes, dtype=bool), 0.0
        held: defaultdict[int, list[np.ndarray]] = defaultdict(list)  # the ways in which a node may not go
        for one in self.asked["holds"]:
            sides, hole, out = self._where(mesh, one)
            its = np.unique(sides)
            touched[its] = True
            self._hold(mesh.x, its, hole, out, one, held)
        for one in self.asked["loads"]:
            sides, hole, _ = self._where(mesh, one)
            touched[np.unique(sides)] = True
            force = np.array(one["force"], dtype=float)
            load += self._spread(mesh, sides, hole, force)
            total += float(np.linalg.norm(force))
        basis = _basis(nodes, held)
        free = _free(mesh.x, basis)
        if free is not None:
            if float(np.abs(free.T @ load.ravel()).max()) > LOOSE * total:
                raise Wrong("loose")
            load = (load.ravel() - free @ (free.T @ load.ravel())).reshape(-1, 3)
            basis = _pinned(basis, free, mesh.tets)  # the loads hold each other, so nothing pulls at these few points
        solver = Solver(body.stiffness(), mesh.tets, basis)
        moved = basis @ solver.solve(basis.T @ load.ravel())
        if free is not None:
            moved = moved - free @ (free.T @ moved)  # seen from its own middle
        moved = moved.reshape(-1, 3)
        if not np.isfinite(moved).all():
            raise Wrong("unsolved")
        corners = mesh.tets[:, :4].ravel()
        mpa = np.bincount(corners, mises(body.stresses(moved)).ravel(), minlength=nodes) / np.maximum(np.bincount(corners, minlength=nodes), 1)
        for at, (a, b) in enumerate(EDGES):
            mpa[mesh.tets[:, 4 + at]] = (mpa[mesh.tets[:, a]] + mpa[mesh.tets[:, b]]) / 2
        top, away = int(np.argmax(mpa)), np.where(touched, 0, mpa)
        return {
            "largest_mpa": float(mpa[top]), "largest_at": mesh.x[top].tolist(), "at_a_hold": bool(touched[top]),
            "elsewhere_mpa": float(away.max()), "elsewhere_at": mesh.x[int(np.argmax(away))].tolist(),
            "moves_mm": float(np.linalg.norm(moved, axis=1).max()), "nodes": nodes, "all": (body, solver, moved), "mesh": mesh, "mpa": mpa,
        }  # fmt: skip

    def _where(self, mesh: Mesh, one: dict) -> tuple[np.ndarray, dict | None, np.ndarray | None]:
        """The triangles of the surface that is meant, and the hole if it is one, or else which way the surface looks."""

        at = np.array(one["at"], dtype=float)
        if not one["hole"]:
            far = {side: float(np.linalg.norm(mesh.x[some].reshape(-1, 3) - at, axis=1).min()) for side, some in mesh.sides.items()}
            near = min(far, key=lambda side: far[side])
            if far[near] > max(NEAR_MM, 2 * float(np.ptp(mesh.x, axis=0).max()) / 100):
                raise Wrong("no face", one["name"])
            # Of several that meet in this point, the one that lies in it best: its nearest triangle is the closest, seen from its middle.
            alike = [side for side in far if far[side] < far[near] + 0.05]
            near = min(alike, key=lambda side: float(np.linalg.norm(mesh.x[mesh.sides[side][:, 3:]].mean(axis=1) - at, axis=1).min()))
            some = mesh.sides[near]
            a, b, c = (mesh.x[some[:, side]] for side in range(3))
            out = np.cross(b - a, c - a).sum(axis=0)
            return some, None, out / (float(np.linalg.norm(out)) or 1.0)
        best = None
        for _is_hole, wide, on, along, long in self.rounds:
            line = np.array(along, dtype=float) / np.linalg.norm(along)
            aside = at - np.array(on)
            far = float(np.linalg.norm(aside - line * float(aside @ line))) + max(0.0, abs(float(aside @ line)) - long / 2)
            if best is None or far < best[0] - 1e-6 or (far < best[0] + 1e-6 and wide < best[1]):
                best = far, wide, np.array(on, dtype=float), line
        if best is None or best[0] > max(2.0, best[1] / 2):
            raise Wrong("no hole", one["name"])
        _, wide, on, line = best
        sides = []
        for some in mesh.sides.values():
            its = mesh.x[some].reshape(-1, 3) - on
            if float(np.abs(np.linalg.norm(its - np.outer(its @ line, line), axis=1) - wide / 2).max()) < 0.02 + 0.004 * wide:
                sides.append(some)
        if not sides:
            raise Wrong("no hole", one["name"])
        return np.concatenate(sides), {"at": on, "along": line, "wide": wide}, None

    @staticmethod
    def _hold(x: np.ndarray, its: np.ndarray, hole: dict | None, out: np.ndarray | None, one: dict, held: dict[int, list[np.ndarray]]) -> None:
        if one["kind"] == "fixed":
            for node in its:
                held[int(node)] += list(np.eye(3))
        elif one["kind"] == "hinge" and hole:
            # A pin on which it may tilt: only the two points beside the middle of the hole, along the pin and across the load.
            across = np.cross(hole["along"], np.array(one["toward"], dtype=float))
            across /= np.linalg.norm(across)
            for sign in (1, -1):
                node = int(its[np.argmin(np.linalg.norm(x[its] - hole["at"] - sign * across * hole["wide"] / 2, axis=1))])
                held[node] += [hole["along"], across]
        elif hole:  # it turns on a pin, and does nothing else
            away = x[its] - hole["at"]
            for node, far in zip(its, away, strict=True):
                held[int(node)].append(far - hole["along"] * float(far @ hole["along"]))
            held[int(its[np.argmin(np.abs(away @ hole["along"]))])].append(hole["along"])
        else:  # a flat face that slides
            for node in its:
                held[int(node)].append(out)  # type: ignore[arg-type]

    @staticmethod
    def _spread(mesh: Mesh, sides: np.ndarray, hole: dict | None, force: np.ndarray) -> np.ndarray:
        """Evenly over a face. In a hole a pin leans on the half that it is pushed against, most in the middle of it."""

        a, b, c = (mesh.x[sides[:, side]] for side in range(3))
        large = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        across = force if hole is None else force - hole["along"] * float(force @ hole["along"])
        size = float(np.linalg.norm(across))
        if hole is None or size < 0.2 * float(np.linalg.norm(force)):
            each = np.outer(large / large.sum(), force)
        else:
            out = (a + b + c) / 3 - hole["at"]
            out -= np.outer(out @ hole["along"], hole["along"])
            out /= np.linalg.norm(out, axis=1)[:, None]
            leans = np.maximum(out @ (across / size), 0) * large
            each = out * leans[:, None]
            each *= size / float((each @ (across / size)).sum())
            each += np.outer(large / large.sum(), force - across)
        load = np.zeros((len(mesh.x), 3))
        for middle in (3, 4, 5):
            np.add.at(load, sides[:, middle], each / 3)
        return load

    def _write(self, mesh: Mesh, mpa: np.ndarray, moved: np.ndarray) -> float:
        """Only the skin, each of its triangles cut into four, since the points in their middles lie on the true surface. Gives back the volume in it."""

        skin = np.concatenate(list(mesh.sides.values()))
        nodes, again = np.unique(skin, return_inverse=True)
        skin = again.reshape(skin.shape)
        small = np.concatenate([skin[:, some] for some in ((0, 3, 5), (3, 1, 4), (5, 4, 2), (3, 4, 5))])
        x = mesh.x[nodes]
        a, b, c = (x[small[:, side]] - x[0] for side in range(3))
        volume = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)
        if volume < 0:
            small = small[:, ::-1]
        with (self.here / "surface").open("wb") as file:
            file.write(np.array([len(x), len(small)], dtype="<u4").tobytes())
            for one, kind in ((x, "<f4"), (mpa[nodes], "<f4"), (moved[nodes], "<f4"), (small, "<u4")):
                file.write(np.ascontiguousarray(one, dtype=kind).tobytes())
        return abs(volume)


def _basis(nodes: int, held: dict[int, list[np.ndarray]]):  # noqa: ANN202
    """Its columns are the ways in which the nodes may still go: all three, two along a surface, one, or none."""

    import scipy.sparse as sparse

    alone = np.ones(nodes, dtype=bool)
    alone[list(held)] = False
    free = (3 * np.flatnonzero(alone)[:, None] + np.arange(3)).ravel()
    rows, columns, values, many = [free], [np.arange(len(free))], [np.ones(len(free))], len(free)
    for node, ways in held.items():
        _, sizes, all_ways = np.linalg.svd(np.array([way / np.linalg.norm(way) for way in ways]))
        for way in all_ways[int((sizes > 1e-4).sum()) :]:
            rows.append(3 * node + np.arange(3))
            columns.append(np.full(3, many))
            values.append(way)
            many += 1
    return sparse.csr_matrix((np.concatenate(values), (np.concatenate(rows), np.concatenate(columns))), shape=(3 * nodes, many))


def _pinned(basis, free: np.ndarray, tets: np.ndarray):  # noqa: ANN001, ANN202
    """Without as many ways as it could still go as a whole: those that hold it best, far from each other. Only at corners, which both levels of the solver know."""

    from scipy.linalg import qr

    nodes = np.zeros(basis.shape[0] // 3)
    nodes[np.unique(tets[:, :4])] = 1
    _, _, order = qr((basis.T @ (free * np.repeat(nodes, 3)[:, None])).T, mode="economic", pivoting=True)
    left = np.ones(basis.shape[1], dtype=bool)
    left[order[: free.shape[1]]] = False
    return basis[:, np.flatnonzero(left)]


def _free(x: np.ndarray, basis) -> np.ndarray | None:  # noqa: ANN001
    """The ways in which it can still go as a whole, as if it were stiff: columns at right angles to each other. ``None`` when it is held."""

    from_middle = x - x.mean(axis=0)
    ways = np.zeros((x.size, 6))
    for side in range(3):
        ways[side::3, side] = 1
        turn = np.cross(np.eye(3)[side], from_middle)
        ways[:, 3 + side] = turn.ravel()
    ways, _ = np.linalg.qr(ways)
    lost = ways - basis @ (basis.T @ ways)
    _, sizes, mixes = np.linalg.svd(lost, full_matrices=False)
    left = mixes[sizes < 1e-7].T
    return np.linalg.qr(ways @ left)[0] if left.shape[1] else None


if __name__ == "__main__":
    main(sys.argv[1])
