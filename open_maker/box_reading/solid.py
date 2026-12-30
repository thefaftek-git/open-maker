"""Makes a solid body of a mesh: of the triangles of an STL, 3MF or OBJ file.

A mesh is only a skin of triangles. A CAD kernel wants a body: faces that meet at shared edges and close around a volume. This puts
the corners that lie at the same spot together, makes one face of each triangle, joins the triangles that lie in one flat side to
one face, and closes each skin to a solid. What comes out can be cut, joined and saved as STEP like any other part.

It makes nothing round again: a hole in a mesh is a ring of small flat faces here as well, and nobody can ask for its diameter.

This runs in the box that reads the file (``model.py``). Somebody else made the mesh, so nothing outside ever looks into it.
"""

from __future__ import annotations

import numpy as np

MOST_TRIANGLES = 250_000  # with more, the kernel works on it for many minutes, and every cut afterwards as well
MOST_FOR_FLAT_SIDES = 120_000  # with more, the triangles stay as they are: joining them takes too long
MOST_BODIES = 200
SAME_SPOT = 1e-6  # of the largest side: corners nearer than this are one corner


class NoSolid(ValueError):
    """The mesh can be looked at, and is no closed body. The words are for the AI."""


def welded(corners: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The points, each once, and for each triangle the numbers of its three. Triangles without an area are left out."""

    corners = np.asarray(corners, dtype=np.float64).reshape(-1, 3)
    grid = max(float(np.ptp(corners, axis=0).max()) * SAME_SPOT, 1e-9)
    _, first, which = np.unique(np.round(corners / grid).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    around = which.reshape(-1, 3)
    around = around[(around[:, 0] != around[:, 1]) & (around[:, 1] != around[:, 2]) & (around[:, 0] != around[:, 2])]
    # The same triangle twice, whichever way round, is a skin without thickness. One of them is enough.
    _, once = np.unique(np.sort(around, axis=1), axis=0, return_index=True)
    return corners[first], around[np.sort(once)]


def open_edges(around: np.ndarray) -> tuple[int, int]:
    """How many edges belong to one triangle only, and how many to more than two. A closed skin has neither."""

    sides = np.sort(np.concatenate([around[:, [0, 1]], around[:, [1, 2]], around[:, [2, 0]]]), axis=1)
    _, counts = np.unique(sides, axis=0, return_counts=True)
    return int((counts == 1).sum()), int((counts > 2).sum())


def skins(around: np.ndarray, points: int) -> list[np.ndarray]:
    """The triangles of each skin that hangs together by its corners. The largest first."""

    above = np.arange(points)

    def top(of: np.ndarray) -> np.ndarray:
        while True:
            higher = above[of]
            if np.array_equal(higher, of):
                return of
            of = higher

    while True:  # every corner takes the smallest number among those it shares a triangle with, until nothing changes
        lowest = top(around).min(axis=1)
        before = above.copy()
        for corner in range(3):
            np.minimum.at(above, top(around[:, corner]), lowest)
        above = top(above)
        if np.array_equal(above, before):
            break
    whose = above[around[:, 0]]
    found = [around[whose == one] for one in np.unique(whose)]
    return sorted(found, key=len, reverse=True)


def body(points: np.ndarray, around: np.ndarray, flat_sides: bool = True):  # noqa: ANN201
    """One closed skin as a solid of the kernel."""

    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeShapeOnMesh, BRepBuilderAPI_MakeSolid
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepLib import BRepLib
    from OCP.gp import gp_Pnt
    from OCP.GProp import GProp_GProps
    from OCP.Poly import Poly_Triangle, Poly_Triangulation
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Shell

    used, again = np.unique(around, return_inverse=True)
    mesh = Poly_Triangulation(len(used), len(around), False)
    for at, point in enumerate(points[used], 1):
        mesh.SetNode(at, gp_Pnt(*map(float, point)))
    for at, three in enumerate(again.reshape(-1, 3) + 1, 1):
        mesh.SetTriangle(at, Poly_Triangle(*map(int, three)))
    made = BRepBuilderAPI_MakeShapeOnMesh(mesh)
    made.Build()
    if not made.IsDone():
        raise NoSolid("the CAD kernel could not make faces of its triangles")
    skin = made.Shape()
    if flat_sides:
        joined = ShapeUpgrade_UnifySameDomain(skin, True, True, False)
        joined.SetLinearTolerance(max(float(np.ptp(points[used], axis=0).max()) * 1e-7, 1e-7))
        joined.SetAngularTolerance(1e-4)
        joined.Build()
        skin = joined.Shape()
    shell, builder = TopoDS_Shell(), BRep_Builder()
    each = TopExp_Explorer(skin, TopAbs_SHELL)
    if each.More():
        shell = TopoDS.Shell_s(each.Current())
    else:
        builder.MakeShell(shell)
        each = TopExp_Explorer(skin, TopAbs_FACE)
        while each.More():
            builder.Add(shell, each.Current())
            each.Next()
    solid = BRepBuilderAPI_MakeSolid(shell).Solid()
    BRepLib.OrientClosedSolid_s(solid)
    mass = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid, mass)
    if not mass.Mass() > 0:
        raise NoSolid("its skin closes around no volume")
    if flat_sides and not BRepCheck_Analyzer(solid, True, True).IsValid():
        return body(points, around, flat_sides=False)  # joined sides that the kernel doesn't like: then every triangle stays a face
    return solid


def bodies(corners: np.ndarray) -> list:
    """The solids of a mesh, one for each skin that hangs together. :class:`NoSolid` says in words why there is none."""

    if len(corners) > MOST_TRIANGLES:
        raise NoSolid(f"it has {len(corners):,} triangles, and a solid can be made of {MOST_TRIANGLES:,} at most. A program that makes meshes smaller (MeshLab, Blender, the slicer) can thin it out first")
    points, around = welded(corners)
    if len(around) < 4:
        raise NoSolid("it has too few triangles for a body")
    alone, crowded = open_edges(around)
    if alone or crowded:
        what = [f"{alone:,} edge{'s' if alone != 1 else ''} with a triangle on one side only, so its skin has gaps" if alone else "", f"{crowded:,} edge{'s' if crowded != 1 else ''} where more than two triangles meet" if crowded else ""]
        raise NoSolid(f"its skin isn't closed: {' and '.join(one for one in what if one)}. A program that repairs meshes can close it")
    found = skins(around, len(points))
    if len(found) > MOST_BODIES:
        raise NoSolid(f"it is {len(found):,} separate skins, and {MOST_BODIES} can be taken at most")
    flat = len(around) <= MOST_FOR_FLAT_SIDES
    return [body(points, one, flat) for one in found]
