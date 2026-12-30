"""Reads files that come from outside, each in a locked box of its own.

A photo, a PDF or a 3D file was made by somebody else, and what reads it can have a hole. So nothing of it is read in
Open Maker itself. What comes out of the box is plain: corners in millimetres, words, or a picture made anew.

* 3D files are read by ``box_reading/model.py``, in the same kind of box as a design's program (:mod:`box`)
* a PDF by the Mac's own library, one page at a time, through ``box_reading/pdf.js``
* a photo by ``sips``, which belongs to macOS

The last two are programs of Apple. Their box is narrower: no Python, and nothing of Open Maker but the one script.
Windows and Linux have nothing like them that works in a box. There ``box_reading/pdf.py`` and ``box_reading/photo.py`` do the same with
libraries of others, in the box that 3D files are read in, too.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

from .. import hosted
from ..words import seen, understood
from . import box
from .errors import MakerError
from .geometry import is_number
from .photo import NotAPhoto, only_the_picture

if not box.WINDOWS:
    import resource

SCRIPTS = Path(__file__).resolve().parents[1] / "box_reading"
SIPS, OSASCRIPT = "/usr/bin/sips", "/usr/bin/osascript"
BY_PYTHON = box.WINDOWS or box.LINUX
PICTURE_SIDE = 2048  # an AI sees no more of a picture than that
PICTURE_BYTES = 2_000_000  # as it goes to the AI, so that ten of them fit into one message
PAGE_SECONDS, PICTURE_SECONDS = 20, 30
CPU_SECONDS = 120  # for a photo or a page, added up over every core
# A large assembly takes minutes, and that is all right. It only ends at some time, so that a broken file can't hold up the others for ever.
MODEL_SECONDS = 2 * 60 * 60
MODEL_MEMORY = 16 * 1024**3
REPORT_LETTERS = 20_000_000
# What only an iPhone's HEIC needs: macOS unpacks it in a service of its own, outside of the box, and hands the picture back in
# shared memory. Without these two sips says that all went well, and the picture is black.
_HEIC = '(allow mach-lookup (global-name "com.apple.coremedia.videodecoder"))\n(allow iokit-open (iokit-user-client-class "IOSurfaceRootUserClient"))'
_ONE_BY_ONE = threading.Lock()  # ten files at once would hold up the whole computer
_LAST: dict[str, Shape] = {}
_ONE_MODEL = threading.Lock()  # of its own, so that a photo doesn't wait for a large assembly


class Unreadable(MakerError):
    def __init__(self, message: str) -> None:
        super().__init__(422, "unreadable", message)


class Shape(NamedTuple):
    low: list[float]
    high: list[float]
    count: int  # of its triangles
    triangles: np.ndarray | None  # none when it has too many for a picture
    says: str  # about its unit, when there is something to say
    report: str = ""  # of a STEP file: its parts, where they are, and their exact sizes
    real: Path | None = None  # and the parts themselves, for designs (box/real.py)
    solid: str = ""  # of a mesh that was asked for as a solid: what came of it, or "no: " and why nothing did

    @property
    def size_mm(self) -> list[float]:
        return [round(b - a, 2) for a, b in zip(self.low, self.high, strict=True)]


class Page(NamedTuple):
    words: str
    picture: bytes | None  # JPEG
    of: int  # how many pages there are


def can_read() -> bool:
    """Photos and PDFs."""

    return box.why_not() is None


def model(file: Path, kind: str, real: Path | None = None, name: str = "") -> Shape:
    """The outer sizes of an STL, 3MF, OBJ or STEP file, and its triangles. An AI turns the pages of a STEP file in a folder one by one,
    and reading it can take minutes, so the last few are remembered by what is in them. ``real``: where the parts of a STEP file shall lie
    afterwards. With ``real`` and ``name`` a mesh is made a solid body, which lies there afterwards as a part with this name."""

    if kind != "step":
        return _model(file, kind, real if name else None, name)
    if real:  # they are large, so they aren't remembered
        return _model(file, kind, real)
    with file.open("rb") as opened:
        what = hashlib.file_digest(opened, "sha256").hexdigest()
    known = _LAST.get(what)
    if known is None:
        known = _LAST[what] = _model(file, kind)
        while len(_LAST) > 4:
            _LAST.pop(next(iter(_LAST)), None)
    return known


def _model(file: Path, kind: str, real: Path | None = None, name: str = "") -> Shape:
    with _job(file, kind, box.why_not() is None, _ONE_MODEL) as (root, copy):
        script = shutil.copy(SCRIPTS / "model.py", root / "model.py")
        for other in ("exact.py", "turning.py") if kind == "step" else ("exact.py", "turning.py", "solid.py") if real else ():
            shutil.copy(SCRIPTS / other, root / other)
        job = [str(script), str(copy), kind, str(root / "corners"), str(root / "answer"), *([seen(name)[:200]] if real and kind != "step" else [])]
        _run_in_python(job, root, MODEL_SECONDS, MODEL_MEMORY)
        try:
            said = understood(box.left(root / "answer"))
            low, high = ([float(one) for one in said[corner]] for corner in ("low", "high"))
            corners = np.frombuffer(box.left(root / "corners"), dtype="<f4").reshape(-1, 3, 3) if said["drawn"] else None
            if len(low) != 3 or len(high) != 3 or (corners is not None and not np.isfinite(corners).all()):
                raise ValueError
            solid = seen(str(said.get("solid", "")))[:400]
            if real and (kind == "step" or (solid and not solid.startswith("no: "))):
                _hand_on(root / "real", real)
            report = seen(_left(root / "report").decode("utf-8", "replace"))[:REPORT_LETTERS] if kind == "step" else ""
            return Shape(low, high, int(said["triangles"]), corners, str(said["says"])[:200], report, real if real and real.is_file() else None, solid)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Unreadable("No shape could be read from it. It may be damaged, or not what its name says.") from exc


class Flat(NamedTuple):
    """A flat drawing: an SVG or a DXF file."""

    low: list[float]  # x and y, in millimetres
    high: list[float]
    faces: int  # closed shapes
    lines: int  # that don't close
    says: str  # about its unit, and what was left out
    triangles: np.ndarray | None  # for a picture from above
    report: str  # the shapes one by one, in words for the AI

    @property
    def size_mm(self) -> list[float]:
        return [round(b - a, 2) for a, b in zip(self.low, self.high, strict=True)]


def outline(file: Path, kind: str, pack: Path | None = None) -> Flat:
    """What is in an SVG or a DXF file. ``pack``: where its shapes shall lie afterwards, for designs (``outline(...)`` in ``box/flat.py``)."""

    with _job(file, kind, box.why_not() is None, _ONE_MODEL) as (root, copy):
        script = shutil.copy(SCRIPTS / "outline.py", root / "outline.py")
        _run_in_python([str(script), str(copy), kind, str(root / "corners"), str(root / "answer")], root, MODEL_SECONDS, MODEL_MEMORY)
        try:
            said = understood(box.left(root / "answer"))
            if said.get("ok") is False and said.get("said"):
                raise Unreadable(f"No shapes could be read from it: {seen(str(said.get('why', '')))[:200]}.")
            low, high = ([float(one) for one in said[corner]] for corner in ("low", "high"))
            corners = np.frombuffer(box.left(root / "corners"), dtype="<f4").reshape(-1, 3, 3)
            if len(low) != 2 or len(high) != 2 or not np.isfinite(corners).all() or len(corners) > OUTLINE_TRIANGLES:
                raise ValueError
            if pack:
                _hand_on(root / "outline", pack)
            report = seen(_left(root / "report").decode("utf-8", "replace"))[:REPORT_LETTERS]
            return Flat(low, high, int(said["faces"]), int(said["lines"]), seen(str(said["says"]))[:600], corners if len(corners) else None, report)
        except Unreadable:
            raise
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Unreadable("No shapes could be read from it. It may be damaged, or not what its name says.") from exc


OUTLINE_TRIANGLES = 3_000_000
PAIR_SECONDS = 40.0  # so long the kernel may think about one pair of parts. Most take a hundredth of a second
AT_THE_SAME_TIME = max(1, min(10, (os.cpu_count() or 2) // 2))


def common_volumes(files: Mapping[str, Path], pairs: Sequence[Any]) -> list[tuple[float, ...] | None]:
    """For each pair of parts out of STEP files the cubic millimetres that they share, and the middle of that as the first of them sees it.
    ``None`` where the kernel doesn't know."""

    found: list[tuple[float, ...] | None] = [None] * len(pairs)
    if box.why_not() is not None:
        return found
    many = min(AT_THE_SAME_TIME, 1 + len(pairs) // 40)

    def some(left: list[int]) -> None:
        while left:
            done, stuck = _common(files, [(at, pairs[at]) for at in left])
            for at, common in done.items():
                found[at] = common
            if not done and stuck is None:
                return
            left = [at for at in left if at not in done and at != stuck]

    with ThreadPoolExecutor(many) as each:
        list(each.map(some, [list(range(start, len(pairs), many)) for start in range(many)]))
    return found


def _common(files: Mapping[str, Path], pairs: list[tuple[int, Any]]) -> tuple[dict[int, tuple[float, ...] | None], int | None]:
    """What one box finds out, until it is through or gets stuck: and on which one."""

    with tempfile.TemporaryDirectory(prefix="open-maker-", ignore_cleanup_errors=box.WINDOWS) as folder:
        root = Path(folder).resolve()
        script, lines = shutil.copy(SCRIPTS / "clash.py", root / "clash.py"), root / "lines"
        shutil.copy(SCRIPTS.parent / "parts" / "rays.py", root / "rays.py")
        there = {name: str(shutil.copyfile(file, root / f"file{at}")) for at, (name, file) in enumerate(files.items())}
        (root / "job").write_text(json.dumps({"files": there, "pairs": pairs}), encoding="utf-8")
        with contextlib.suppress(Unreadable):
            _run_in_python([str(script), str(root / "job")], root, box.REAL_SECONDS, MODEL_MEMORY // 4, lines)
        done: dict[int, tuple[float, ...] | None] = {}
        begun, asked = None, {at for at, _ in pairs}
        for line in _left(lines).decode("utf-8", "replace").splitlines():
            with contextlib.suppress(ValueError, KeyError, TypeError):
                one = understood(line)
                if "begins" in one:
                    begun = one["begins"] if one["begins"] in asked else None
                elif one["number"] in asked:
                    some = one["common"]
                    done[one["number"]] = tuple(map(float, some)) if isinstance(some, list) and len(some) == 4 and all(map(is_number, some)) else None
        return done, begun if begun not in done else None


def _hand_on(made: Path, to: Path) -> None:
    """The parts of a STEP file. Nothing here ever looks into them: only the box of a design does."""

    handle = os.open(made, os.O_RDONLY | (0 if box.WINDOWS else os.O_NOFOLLOW | os.O_NONBLOCK))
    with os.fdopen(handle, "rb") as some:
        if not stat.S_ISREG(os.fstat(some.fileno()).st_mode):
            raise ValueError
        beside = to.with_name(to.name + ".new")
        with beside.open("wb") as new:
            shutil.copyfileobj(some, new, 1 << 22)
        os.replace(beside, to)


def page(file: Path, number: int) -> Page:
    with _job(file, "pdf") as (root, copy):
        if BY_PYTHON:
            return _page_by_python(root, copy, number)
        script, words, picture = shutil.copy(SCRIPTS / "pdf.js", root / "pdf.js"), root / "words.txt", root / "page.jpg"
        said = _run([*_apples(OSASCRIPT, root), "-l", "JavaScript", str(script), str(copy), str(number), str(words), str(picture)], root, PAGE_SECONDS).strip()
        if said == "locked":
            raise Unreadable("This PDF is locked with a password.")
        if not said.isdigit():
            raise Unreadable("This PDF could not be read. It may be damaged.")
        text = _left(words).decode("utf-8", "replace")
        shown = None
        with contextlib.suppress(OSError, NotAPhoto):
            shown = only_the_picture(_left(picture), "image/jpeg")
        return Page(text, shown, int(said))


def photo(file: Path, kind: str) -> tuple[str, bytes]:
    """A new picture of the same, small enough for an AI, without place, time and camera: its type and its bytes."""

    if BY_PYTHON and kind == "heic":  # Windows' own reader doesn't start in the box, and what is inside HEIC is under patents
        where = "here" if hosted.on() else "on Windows" if box.WINDOWS else "on Linux"  # a server is a Linux, and the visitor's computer is something else
        raise Unreadable(f"An iPhone’s HEIC pictures can’t be read {where} for now. Save it as a JPEG and add that one.")
    with _job(file, kind) as (root, copy):
        if BY_PYTHON:
            return _photo_by_python(root, copy, kind)
        sips = _apples(SIPS, root, _HEIC if kind == "heic" else "")
        asked = _run([*sips, "-g", "pixelWidth", "-g", "pixelHeight", str(copy)], root, PICTURE_SECONDS)
        sides = [int(one) for one in re.findall(r"pixel(?:Width|Height): (\d+)", asked)]
        if len(sides) != 2 or min(sides) < 1:
            raise Unreadable("This picture could not be read. It may be damaged.")
        # Always by at least one point: without a change of size sips hands the work to the graphics chip, which the box
        # doesn't let it reach, and the picture stays empty.
        side = str(max(1, min(max(sides) - 1, PICTURE_SIDE)))
        for media_type, how in (("image/png", ["png"]), ("image/jpeg", ["jpeg", "-s", "formatOptions", "85"])):
            if media_type == "image/png" and kind != "png":  # a drawing keeps its sharp lines, a photo would only grow
                continue
            made = root / f"made.{how[0]}"
            _run([*sips, "-Z", side, "-s", "format", *how, str(copy), "--out", str(made)], root, PICTURE_SECONDS)
            if kind == "heic" and _is_black(made, root):
                raise Unreadable("This Mac could not unpack the picture. Save it as a JPEG and add that one.")
            with contextlib.suppress(OSError, NotAPhoto):
                picture = only_the_picture(_left(made), media_type)
                if len(picture) <= PICTURE_BYTES:
                    return media_type, picture
        raise Unreadable("This picture could not be read. It may be damaged.")


def _page_by_python(root: Path, copy: Path, number: int) -> Page:
    script, words, picture, answer = shutil.copy(SCRIPTS / "pdf.py", root / "pdf.py"), root / "words.txt", root / "page.jpg", root / "answer"
    _run_in_python([str(script), str(copy), str(number), str(words), str(picture), str(answer)], root, PAGE_SECONDS)
    said = _left(answer).decode("utf-8", "replace")
    if said == "locked":
        raise Unreadable("This PDF is locked with a password.")
    if not said.isdigit():
        raise Unreadable("This PDF could not be read. It may be damaged.")
    shown = None
    with contextlib.suppress(NotAPhoto):
        shown = only_the_picture(_left(picture), "image/jpeg")
    return Page(_left(words).decode("utf-8", "replace"), shown, int(said))


def _photo_by_python(root: Path, copy: Path, kind: str) -> tuple[str, bytes]:
    script = shutil.copy(SCRIPTS / "photo.py", root / "photo.py")
    _run_in_python([str(script), str(copy), kind, str(PICTURE_SIDE), str(root)], root, PICTURE_SECONDS)
    for media_type in ("image/png", "image/jpeg"):
        with contextlib.suppress(NotAPhoto):
            picture = only_the_picture(_left(root / f"made.{media_type.removeprefix('image/')}"), media_type)
            if len(picture) <= PICTURE_BYTES:
                return media_type, picture
    raise Unreadable("This picture could not be read. It may be damaged.")


def _left(file: Path) -> bytes:
    """What the box left there, or nothing."""

    try:
        return box.left(file)
    except OSError:
        return b""


def _is_black(picture: Path, root: Path) -> bool:
    """Whether nothing came of it. A new macOS may name its service another way, and nobody would notice otherwise."""

    small = root / "small.bmp"
    _run([*_apples(SIPS, root), "-z", "16", "16", "-s", "format", "bmp", str(picture), "--out", str(small)], root, PICTURE_SECONDS)
    with contextlib.suppress(OSError):
        content = box.left(small)
        return max(content[int.from_bytes(content[10:14], "little") :][: 16 * 16 * 3], default=0) < 8
    return True


@contextlib.contextmanager
def _job(file: Path, ending: str, can: bool | None = None, one_by_one: threading.Lock = _ONE_BY_ONE) -> Iterator[tuple[Path, Path]]:
    """A folder for this one file, deleted afterwards. The box sees the copy in it, and not where the file really lies."""

    if not (can_read() if can is None else can):
        raise Unreadable("Files of this kind can only be read on a Mac, on Windows and on Linux for now.")
    with one_by_one, tempfile.TemporaryDirectory(prefix="open-maker-", ignore_cleanup_errors=box.WINDOWS) as folder:
        root = Path(folder).resolve()
        copy = root / f"file.{ending}"
        shutil.copyfile(file, copy)
        yield root, copy


def _apples(program: str, root: Path, more: str = "") -> list[str]:
    """A program of macOS in its box: it reads the system's libraries and its one folder, writes only there, and has no network."""

    readable = sorted({*box._SYSTEM, "/usr/share", "/Library/ColorSync", str(root)})
    above = {"/", "/System/Volumes/Data"}.union(*(box._on_the_way(path) for path in (*readable, program)))  # JavaScript asks for the second one, and only whether it is there

    def paths(kind: str, which: set[str] | list[str] | tuple[str, ...]) -> str:
        return " ".join(f"({kind} {box._quoted(path)})" for path in sorted(which))

    rules = "\n".join(
        (
            "(version 1)",
            "(deny default)",
            "(allow sysctl-read)",
            "(allow process-info* (target self))",
            "(allow signal (target self))",
            f"(allow process-exec {paths('literal', {program})})",
            f"(allow file-read* file-test-existence file-map-executable {paths('subpath', readable)})",
            f"(allow file-read* file-test-existence {paths('literal', {program, '/', *box._DEVICES})})",
            f"(allow file-read-metadata file-test-existence {paths('literal', above)})",
            f"(allow file-write* (subpath {box._quoted(str(root))}))",
            '(allow file-write-data (literal "/dev/null"))',
            *([more] if more else []),
        )
    )
    return [str(box.SANDBOX), "-p", rules, program]


def _limits(cpu_seconds: int = CPU_SECONDS) -> None:
    box._limits(cpu_seconds)
    if not box.LINUX:  # there each thread counts, and numpy needs some. The filter of its box refuses to start anything
        resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))  # it starts nothing, and can't change that


def _run(command: list[str], root: Path, seconds: float, memory: int = 0, lines: Path | None = None) -> str:
    """What the program printed. ``lines``: a file that it goes on writing, and if it stops doing that it is stuck. How it ended doesn't matter: whoever asked looks at what it left."""

    cpu_seconds = int(seconds) * (os.cpu_count() or 1) if memory else CPU_SECONDS  # only a 3D file may take long, and that is added up over every core
    with (root / "said").open("w+b") as said:
        process = subprocess.Popen(command, cwd=root, env=box._environment(root), stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.DEVNULL, preexec_fn=partial(_limits, cpu_seconds), start_new_session=True)
        until, long, since = time.monotonic() + seconds, -1, time.monotonic()
        try:
            while process.poll() is None:
                if lines and (now := lines.lstat().st_size if os.path.lexists(lines) else -1) != long:
                    long, since = now, time.monotonic()
                if lines and time.monotonic() - since > PAIR_SECONDS:
                    raise Unreadable("It got stuck.")
                if time.monotonic() > until:
                    raise Unreadable("Reading it took too long.")
                if box.memory_of(process.pid) > (memory or box.MEMORY_BYTES):
                    raise Unreadable("It is too large to read.")
                with contextlib.suppress(subprocess.TimeoutExpired):
                    process.wait(0.1)
        finally:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        said.seek(0)
        return said.read(100_000).decode("utf-8", "replace")


def _run_in_python(job: list[str], root: Path, seconds: float, memory: int = 0, lines: Path | None = None) -> None:
    if box.WINDOWS:
        _run_on_windows(job, root, seconds, memory)
    else:
        _run(box.locked(root, job), root, seconds, memory, lines)


def _run_on_windows(job: list[str], root: Path, seconds: float, memory: int = 0) -> None:
    try:
        process = box.walls.Locked([*box.walls.python(), *job], root, memory or box.MEMORY_BYTES, seconds * 2)
    except OSError as exc:
        raise Unreadable("Windows did not start the locked box, so nothing was read.") from exc
    try:
        process.wait(seconds)
        if process.too_much():
            raise Unreadable("It is too large to read.")
    except subprocess.TimeoutExpired:
        raise Unreadable("Reading it took too long.") from None
    finally:
        process.close()

