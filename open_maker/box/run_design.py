"""Runs one design's program inside its box, and writes the shape.

It lies in a folder of its own because the program can read that folder. Put nothing beside it but ``real.py``, ``reshape.py`` and ``flat.py``, which are parts of it.
"""

from __future__ import annotations

import builtins
import itertools
import json
import os
import platform
import sys
import time
import traceback
import types
from pathlib import Path


def _imports(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002 - builtins hook signature
    if level == 0 and name in {"build123d", "math"}:
        return builtins.__import__(name, globals, locals, fromlist, level)
    raise ImportError("Only build123d and math may be imported.")


SAFE_BUILTINS = {
    "__import__": _imports,
    "abs": abs,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "float": float,
    "int": int,
    "len": len,
    "list": list,
    "max": max,
    "min": min,
    "range": range,
    "round": round,
    "set": set,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "ValueError": ValueError,
    # Pure helpers everyday CAD code reaches for; none can reach files, processes or the network.
    "all": all,
    "any": any,
    "divmod": divmod,
    "filter": filter,
    "isinstance": isinstance,
    "map": map,
    "pow": pow,
    "reversed": reversed,
    "sorted": sorted,
    "str": str,
}


# How finely a part is exported, finest first: how far a flat triangle may sit from the true curve, in millimetres, and
# the largest angle between neighbouring triangles, in radians. Printers resolve about 0.05 mm, so even the last step is
# finer than a print shows. Many small curved faces (a tyre tread) can still make hundreds of thousands of triangles,
# which take minutes to check, so a dense part gets the next step down.
EXPORT_STEPS = ((0.01, 0.1), (0.02, 0.2), (0.03, 0.35))
PLENTY_OF_TRIANGLES = 60_000
ROUGH = (0.06, 0.35)  # while somebody moves a slider: seen for a moment, and never kept


def _mesh(part, deviation: float, angle: float) -> int:  # noqa: ANN001
    """Mesh the part anew, and return how many triangles it has.

    build123d's export_stl scales its tolerance with each edge, so it can't promise a distance.
    """

    from OCP.BRep import BRep_Tool
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRepTools import BRepTools
    from OCP.TopLoc import TopLoc_Location

    BRepTools.Clean_s(part.wrapped)  # the kernel would otherwise keep a finer mesh it already has
    BRepMesh_IncrementalMesh(part.wrapped, deviation, False, angle, True)
    meshes = (BRep_Tool.Triangulation_s(face.wrapped, TopLoc_Location()) for face in part.faces())
    return sum(mesh.NbTriangles() for mesh in meshes if mesh is not None)


def _export(part, path: str, rough: bool = False, plenty: int = PLENTY_OF_TRIANGLES) -> bool:  # noqa: ANN001
    """Write a binary STL in the finest step that is not too dense, or else in the coarsest.

    From the coarsest up: the finest mesh of a rippled pot takes 9 seconds, and all others together 1.
    """

    from OCP.StlAPI import StlAPI_Writer

    if rough:
        _mesh(part, *ROUGH)
        return _written(StlAPI_Writer(), part, path)
    chosen, before = EXPORT_STEPS[-1], plenty
    for step in reversed(EXPORT_STEPS):
        triangles = _mesh(part, *step)
        if triangles > plenty:
            break
        chosen = step
        if triangles > 0.6 * plenty and triangles > 1.1 * before:
            break  # a round shape: the next step makes about twice as many, so it would only be thrown away
        before = triangles  # a shape of flat faces has as many at every step, and gets the finest
    if step != chosen:
        _mesh(part, *chosen)
    return _written(StlAPI_Writer(), part, path)


def _written(writer, part, path: str) -> bool:  # noqa: ANN001
    writer.ASCIIMode = False
    return writer.Write(part.wrapped, path)  # fails when the file passes the sandbox's size limit


def _step(shapes: list, path: str) -> bool:
    """The exact shapes, each with its name, for other CAD programs and for workshops that mill, cut or bend."""

    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    writer = STEPControl_Writer()
    Interface_Static.SetCVal_s("write.step.unit", "MM")
    for name, shape in shapes:
        Interface_Static.SetCVal_s("write.step.product.name", name)
        if writer.Transfer(shape.wrapped, STEPControl_AsIs) != IFSelect_ReturnStatus.IFSelect_RetDone:
            return False
    return writer.Write(path) == IFSelect_ReturnStatus.IFSelect_RetDone


def _step_of_a_machine(given: dict, path: str, name: str) -> bool:
    """An assembly for each named part, and in it what came out of the STEP file: each part once with all its copies, their names and colours."""

    from OCP.IFSelect import IFSelect_ReturnStatus
    from OCP.Interface import Interface_Static
    from OCP.Quantity import Quantity_Color, Quantity_TOC_sRGB
    from OCP.STEPCAFControl import STEPCAFControl_Writer
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.TDataStd import TDataStd_Name
    from OCP.TDocStd import TDocStd_Document
    from OCP.TopLoc import TopLoc_Location
    from OCP.XCAFApp import XCAFApp_Application
    from OCP.XCAFDoc import XCAFDoc_ColorSurf, XCAFDoc_DocumentTool

    document = TDocStd_Document(TCollection_ExtendedString("design"))
    XCAFApp_Application.GetApplication_s().NewDocument(TCollection_ExtendedString("MDTV-XCAF"), document)
    shapes, colours = XCAFDoc_DocumentTool.ShapeTool_s(document.Main()), XCAFDoc_DocumentTool.ColorTool_s(document.Main())
    known: dict = {}

    def called(label, words: str):  # noqa: ANN001, ANN202
        TDataStd_Name.Set_s(label, TCollection_ExtendedString(words, True))
        return label

    whole = called(shapes.NewShape(), name)
    for its, one in given.items():
        group = called(shapes.NewShape(), str(its))
        for some in _each(one["shape"] if isinstance(one, dict) else one):
            if not hasattr(some, "runs"):
                shapes.AddComponent(group, called(shapes.AddShape(_solid(some).wrapped, False), str(its)), TopLoc_Location())
                continue
            for number, words, colour, shape, where in some.placed():
                if number not in known:
                    known[number] = called(shapes.AddShape(shape, False), words)
                    if colour:
                        red, green, blue = (int(colour[at : at + 2], 16) / 255 for at in (1, 3, 5))
                        colours.SetColor(known[number], Quantity_Color(red, green, blue, Quantity_TOC_sRGB), XCAFDoc_ColorSurf)
                called(shapes.AddComponent(group, known[number], where), words)
        called(shapes.AddComponent(whole, group, TopLoc_Location()), str(its))
    shapes.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    Interface_Static.SetIVal_s("write.surfacecurve.mode", 0)  # each edge once and not again on each of its surfaces: every program works that out, and the file is a third as large
    writer.SetNameMode(True)
    writer.SetColorMode(True)
    return bool(writer.Transfer(document)) and writer.Write(path) == IFSelect_ReturnStatus.IFSelect_RetDone


def _named(given, name: str) -> list:  # noqa: ANN001
    """For the STEP file, whose names are plain letters: "Lamp-v2", or "Lamp-v2 Foot" and "Lamp-v2 Lower arm"."""

    if not isinstance(given, dict):
        return [(name, _solid(given))]
    plain = ["".join(letter for letter in str(one) if letter.isascii() and (letter.isalnum() or letter in " -")).strip() or f"part {at}" for at, one in enumerate(given, 1)]
    return [(f"{name} {its}", _solid(one["shape"] if isinstance(one, dict) else one)) for its, one in zip(plain, given.values(), strict=True)]


def _solid(shape, whose: str = "build(p) must return"):  # noqa: ANN001, ANN202
    """Whatever build123d calls it: a shape with a volume. It may be several solids, one beside or inside the other."""

    from build123d import BuildPart, Compound, Part, Solid

    if hasattr(shape, "runs"):
        shape = shape.shape  # parts of a STEP file
    if isinstance(shape, BuildPart):
        shape = shape.part  # a builder context: take what it built
    if isinstance(shape, (list, tuple)) and shape:
        shape = Compound([_solid(one, whose) for one in shape])
    if isinstance(shape, (Solid, Compound)) and not isinstance(shape, Part):
        shape = Part((shape if isinstance(shape, Compound) else Compound([shape])).wrapped)  # any 3D shape prints as a part
    if not isinstance(shape, Part) or not shape.volume > 0:
        raise ValueError(f"{whose} a solid build123d Part, got {type(shape).__name__}")
    return shape


MOST_PARTS = 200
SAID = ("lies_on", "opens", "on", "bends", "slides", "cord")  # about a part, beside its shape


def _export_parts(given: dict, output: str, rough: bool = False) -> list:
    """Several parts, each with its name, one after the other in one file. What is said about each goes back beside it.

    ``{"Box": box, "Lid": {"shape": lid, "lies_on": "top", "opens": {"up": 40}}}``. Open Maker itself looks whether that makes sense.
    """

    if not 1 <= len(given) <= MOST_PARTS:
        raise ValueError(f"A design has 1 to {MOST_PARTS} parts, not {len(given)}")
    told, triangles = [], []
    for at, (name, one) in enumerate(given.items()):
        more = one if isinstance(one, dict) else {"shape": one}
        if "shape" not in more or set(more) - {"shape", *SAID}:
            raise ValueError(f'The part "{name}" is either a shape, or {{"shape": ...}} with any of these: {", ".join(SAID)}')
        alone, some = f"{output}.{at}", _with_real_ones(more["shape"])
        if some:
            corners, runs = _real(some, alone, name, rough)
            triangles.append(corners)
            told.append({"name": str(name), "triangles": len(corners) // 50, "real": runs, **{one: _plain(more.get(one)) for one in SAID}})
            continue
        if not _export(_solid(more["shape"], f'The part "{name}" must be'), alone, rough, min(PLENTY_OF_TRIANGLES, 2 * PLENTY_OF_TRIANGLES // len(given))):
            raise ValueError("build123d could not write the STL")
        corners = Path(alone).read_bytes()[84:]
        os.unlink(alone)
        triangles.append(corners)
        told.append({"name": str(name), "triangles": len(corners) // 50, **{one: _plain(more.get(one)) for one in SAID}})
    with open(output, "wb") as file:
        file.write(b"\0" * 80 + sum(one["triangles"] for one in told).to_bytes(4, "little"))
        file.writelines(triangles)
    return told


def _drawn_cord(one):  # noqa: ANN001, ANN202
    if not isinstance(one, dict) or "cord" not in one or "shape" in one:
        return one
    return {"shape": _cord(one["cord"], one.get("thick", 2)), **{word: its for word, its in one.items() if word != "thick"}}


def _cord(said, thick):  # noqa: ANN001, ANN202  # noqa: ANN001
    """A cord that is only described: round, from point to point."""

    from build123d import Align, Cylinder, Plane, Sphere, Vector

    through = [Vector(*point) for _, point in (said["through"] if isinstance(said, dict) else said)]
    if not isinstance(thick, (int, float)) or not 0.1 <= thick <= 200:
        raise ValueError("thick is how thick a cord is, in millimetres from 0.1 to 200")
    found = [Plane(origin=at) * Sphere(thick / 2) for at in through[1:-1]]
    for begin, end in itertools.pairwise(through):
        way = end - begin
        if way.length < 1e-6:
            raise ValueError("a cord goes through different points, one after the other")
        found.append(Plane(origin=begin, z_dir=way) * Cylinder(thick / 2, way.length, align=(Align.CENTER, Align.CENTER, Align.MIN)))
    whole = found[0]
    for one in found[1:]:
        whole = whole + one
    return whole


def _with_real_ones(shape) -> list | None:  # noqa: ANN001
    """What a part is made of, if parts of a STEP file are among it."""

    some = list(_each(shape))
    return some if any(hasattr(one, "runs") for one in some) else None


def _each(shape):  # noqa: ANN001, ANN202
    if isinstance(shape, (list, tuple)):
        for one in shape:
            yield from _each(one)
    else:
        yield shape


def _real(some: list, alone: str, name: str, rough: bool) -> tuple[bytes, list]:
    """The parts of a STEP file as they are, and beside them whatever the program drew itself."""

    import numpy as np

    found, runs = [], []
    for one in some:
        if hasattr(one, "runs"):
            if not len(one):
                continue
            its = one.triangles()
            facets = np.zeros(len(its), dtype=[("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("more", "<u2")])
            facets["corners"] = its
            found.append(facets.tobytes())
            runs += one.runs()
            continue
        if not _export(_solid(one, f'The part "{name}" must be'), alone, rough):
            raise ValueError("build123d could not write the STL")
        found.append(Path(alone).read_bytes()[84:])
        os.unlink(alone)
        runs.append({"triangles": len(found[-1]) // 50})
    if not found:
        raise ValueError(f'The part "{name}" is empty: nothing was chosen for it')
    return b"".join(found), runs


def _plain(said):  # noqa: ANN001, ANN202
    """Words and numbers, so that it can be written down. A build123d Vector is three numbers."""

    if said is None or isinstance(said, (str, int, float)):
        return said
    if isinstance(said, dict):
        return {str(name): _plain(one) for name, one in said.items()}
    try:
        return [_plain(one) for one in said]
    except TypeError:
        raise ValueError(f"What is said about a part takes words and numbers, not {type(said).__name__}") from None


# Rounding that does not fit is the most common way for a build to fail, and one edge of many is enough. So an
# edge or corner that cannot be rounded stays sharp, the others are rounded, and the result says how many were left.
ROUNDING = {"Mixin3D": {"fillet": 1, "chamfer": 2}, "Face": {"fillet_2d": 1, "chamfer_2d": 2}, "Wire": {"fillet_2d": 1, "chamfer_2d": 2}}
ROUNDING_SECONDS = 5.0  # for looking which ones fit; what has not been tried by then stays sharp


class Rounding:
    """build123d's own rounding methods, each made to do what it can. For this process only, which is thrown away."""

    def __init__(self) -> None:
        self.applied = False
        self.begin()

    def begin(self) -> None:
        """Another drawing."""

        self.left_sharp = 0
        self.until: float | None = None

    def apply(self) -> None:
        import build123d

        if self.applied:
            return
        self.applied = True
        for owner in (build123d.Part, build123d.Face, build123d.Wire):
            for base in owner.__mro__:
                for name, place in ROUNDING.get(base.__name__, {}).items():
                    if name in vars(base) and not hasattr(vars(base)[name], "strict"):
                        setattr(base, name, self._as_far_as_it_fits(vars(base)[name], place))
        build123d.RectangleRounded = self._rectangle(build123d.RectangleRounded)

    def _as_far_as_it_fits(self, strict, place: int):  # noqa: ANN001, ANN202
        """``place``: where the method takes its edges or corners, counted after ``self``."""

        def rounded(shape, *given, **named):  # noqa: ANN001, ANN002, ANN003, ANN202
            which = "edge_list" if "edge_list" in named else "vertices" if "vertices" in named else None
            corners = list(named[which] if which else given[place])

            def with_these(some):  # noqa: ANN001, ANN202
                return strict(shape, *given, **{**named, which: some}) if which else strict(shape, *given[:place], some, *given[place + 1 :], **named)

            try:
                return with_these(corners)
            except Exception:  # noqa: BLE001 - the CAD kernel has many
                if self.until is None:
                    self.until = time.monotonic() + ROUNDING_SECONDS
                kept, result = self._those_that_fit(with_these, corners, [], shape)
                self.left_sharp += len(corners) - len(kept)
                return result

        rounded.strict = strict
        return rounded

    def _those_that_fit(self, with_these, some: list, kept: list, result):  # noqa: ANN001, ANN202
        """Add as many of ``some`` as fit to those that do, halving the ones that do not."""

        if some and time.monotonic() < self.until:
            try:
                return [*kept, *some], with_these([*kept, *some])
            except Exception:  # noqa: BLE001
                if len(some) > 1:
                    for half in (some[: len(some) // 2], some[len(some) // 2 :]):
                        kept, result = self._those_that_fit(with_these, half, kept, result)
        return kept, result

    def _rectangle(self, strict):  # noqa: ANN001, ANN202
        class RectangleRounded(strict):
            """With the largest corners that fit, when those asked for do not."""

            def __init__(inner, width, height, radius, *more, **named) -> None:  # noqa: ANN001, ANN002, ANN003, N805
                super().__init__(width, height, min(radius, 0.499 * min(width, height)), *more, **named)

        return RectangleRounded


ROUNDING_HERE = Rounding()
FILES_HERE: dict = {}
OUTLINE = "outline/"  # before the name of a flat drawing among the files that a program takes


def _files(given: dict):  # noqa: ANN202
    """What ``step`` is in the program. While somebody moves a slider the files stay open."""

    if not given:
        return None
    if "files" not in FILES_HERE:
        sys.path.append(str(Path(__file__).resolve().parent))
        import real

        FILES_HERE["files"] = real.Files(given)
    FILES_HERE["files"].begin()
    return FILES_HERE["files"]


BESIDE = 1000  # made/drawn.py


def _keep_drawn(given, path: str) -> None:  # noqa: ANN001
    """What the program drew itself, kept as exactly as the parts of a STEP file are (``box_reading/exact.py``): for whoever loads a part.

    Each named part has the number of its place in the program, from 1. A design in one piece is part 1. Of one that is made of parts of
    a STEP file, those lie with their file, and what the program drew beside them is here: the first such thing of the part in place 3
    is number 3001, the next one 3002 (``BESIDE``).
    """

    import io
    import zipfile

    import numpy as np
    from OCP.BinTools import BinTools
    from OCP.BRepTools import BRepTools

    sys.path.append(str(Path(__file__).resolve().parent))
    import reshape

    named = [(name, one["shape"] if isinstance(one, dict) else one) for name, one in given.items()] if isinstance(given, dict) else [("", given)]
    about, clouds, around, shapes = [], [], [], []
    each_one = []
    for number, (name, one) in enumerate(named, 1):
        some = _with_real_ones(one)
        if some:
            each_one += [(number * BESIDE + at, name, drawn) for at, drawn in enumerate((drawn for drawn in some if not hasattr(drawn, "runs")), 1)]
        else:
            each_one.append((number, name, one))
    for number, name, one in each_one:
        shape = _solid(one, f'The part "{name}" must be').wrapped
        points, corners = reshape.mesh(shape)
        solids, volume, valid = reshape.weighed(shape)
        rounds = [[each.hole, round(each.d, 4), np.round(each.at, 5).tolist(), np.round(each.along, 9).tolist(), round(each.long, 4)] for each in sorted(reshape.rounds(shape), key=lambda each: -each.d * each.long)[:200]]
        about.append({"part": number, "name": str(name), "points": len(points), "corners": len(corners), "low": points.min(axis=0).tolist(), "high": points.max(axis=0).tolist(), "solids": solids, "mm3": volume, "valid": valid, "rounds": rounds})
        clouds.append(points)
        around.append(corners)
        shapes.append((number, shape))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as packed:
        packed.writestr("index.json", json.dumps({"format": 1, "parts": about, "places": []}, ensure_ascii=False))
        for name, each, kind in (("points", clouds, "<f4"), ("corners", around, "<i4")):
            with io.BytesIO() as written:
                np.save(written, (np.concatenate(each) if each else np.zeros((0, 3))).astype(kind), allow_pickle=False)
                packed.writestr(f"{name}.npy", written.getvalue())
        alone = Path(path).with_name("shape")
        for number, shape in shapes:
            BRepTools.Clean_s(shape)
            BinTools.Write_s(shape, str(alone))
            packed.write(alone, f"shapes/{number}.bin")
        alone.unlink(missing_ok=True)


def _outlines(given: dict):  # noqa: ANN202
    """What ``outline`` is in the program: the shapes of flat drawings."""

    if not given:
        return None
    if "outlines" not in FILES_HERE:
        sys.path.append(str(Path(__file__).resolve().parent))
        import flat

        FILES_HERE["outlines"] = flat.Outlines(given)
    return FILES_HERE["outlines"]


def main(argv: list[str], sizes: dict | None = None) -> int:
    """Draw what the request says. ``sizes``: the same program once more, roughly, with these."""

    request_path, result_path = map(Path, argv[1:3])
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
        source = request["code"]
        params = request["params"] if sizes is None else sizes
        output = request["stl"]
        ROUNDING_HERE.begin()
        ROUNDING_HERE.apply()
        taken = request.get("files") or {}
        files = _files({name: where for name, where in taken.items() if not name.startswith(OUTLINE)})
        outlines = _outlines({name.removeprefix(OUTLINE): where for name, where in taken.items() if name.startswith(OUTLINE)})
        namespace = {"__builtins__": {**SAFE_BUILTINS, **({"step": files} if files else {}), **({"outline": outlines} if outlines else {})}, "__name__": "custom_cad"}
        exec(compile(source, "<custom CAD>", "exec"), namespace, namespace)  # noqa: S102 - source passed the parent AST policy
        given, parts = namespace["build"](params), None
        if _with_real_ones(given):
            given = {"Whole": given}
        if isinstance(given, dict):
            given = {name: _drawn_cord(one) for name, one in given.items()}
        if sizes is None and request.get("exact"):
            _keep_drawn(given, request["exact"])
        if isinstance(given, dict):
            parts = _export_parts(given, output, sizes is not None)
        elif not _export(_solid(given), output, sizes is not None):
            raise ValueError("build123d could not write the STL")
        real = isinstance(given, dict) and any(_with_real_ones(one["shape"] if isinstance(one, dict) else one) for one in given.values())
        if sizes is None and request.get("step") and not (_step_of_a_machine(given, request["step"], request["name"]) if real else _step(_named(given, request["name"]), request["step"])):
            raise ValueError("build123d could not write the STEP file")
        # Real parts that got another shape are kept beside the drawing, as exactly as those of the file are. Not while a slider moves.
        changed = bool(files and parts and sizes is None and files.keep(str(Path(output).with_name("changed.real"))))
        result = {"ok": True, "left_sharp": ROUNDING_HERE.left_sharp, "parts": parts, "notes": files.notes() if files else [], "changed": changed}
    except Exception as exc:  # Child sends a structured, parent-sanitised failure only.  # noqa: BLE001
        result = {"ok": False, "exception": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}
    beside = result_path.with_suffix(".new")
    beside.write_text(json.dumps(result), encoding="utf-8")
    os.replace(beside, result_path)  # whole or not there: somebody may be waiting for it
    return 0


def wait() -> None:
    """Load the drawing library, which takes longer than most drawings, and draw when the input ends.

    While somebody moves a slider the input stays open, and each line of it holds the sizes for one more rough drawing.
    A box draws one program only: a line can bring sizes, and never another program.
    """

    if sys.platform != "darwin":  # the box doesn't know who you are, and the drawing library asks, to look for your fonts
        os.getlogin = lambda: "nobody"
    if sys.platform == "win32":
        platform.system = lambda: "Windows"  # it would ask a service of Windows, wait for a second, and be refused
    # Finding round shapes in a scan is the one part that needs a machine-learning library. No drawing asks for it.
    scans = types.ModuleType("build123d.brep_from_stl")
    scans.detect_primitives = None  # type: ignore[attr-defined]
    sys.modules[scans.__name__] = scans
    try:
        import build123d  # noqa: F401
        from OCP.BRepMesh import BRepMesh_IncrementalMesh  # noqa: F401
        from OCP.BRepTools import BRepTools  # noqa: F401
        from OCP.StlAPI import StlAPI_Writer  # noqa: F401
    except ImportError:
        pass  # the job says so itself, in its own words
    Path(sys.argv[2]).with_name("ready").touch()
    for line in sys.stdin.buffer:
        main(sys.argv, json.loads(line))


if __name__ == "__main__":
    wait()
    status = main(sys.argv)
    sys.stderr.flush()
    # At once: Python would take half a second to tidy up the drawing library, for a process that is thrown away.
    os._exit(status)
