"""A room for each person: one whole Open Maker in a locked box without a network, with their designs and nothing of anybody else's.

It wakes when they come and sleeps when they are gone. What is in a box is never trusted: it could hold a program that broke out of the drawing
box, so nothing from in there is followed, neither a link nor a name.
"""

from __future__ import annotations

import http.client
import json
import os
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from desk import Desk, DeskServer, Ledger, put, read_key
from people import People

HERE = Path(__file__).resolve().parent
WAKES_SECONDS = 90.0
FOLDERS = ("designs", "settings", "home", "tmp", "run")


def built_for(program: Path) -> str:
    """Where the program believes it lies: its environment leads to a Python at this path, so in each box both lie there, wherever they are outside."""

    place, found, _ = os.readlink(program / "read" / ".venv" / "bin" / "python").partition("/shared/")
    if not found or not place.startswith("/") or ".." in place:
        raise OSError("program/read/.venv has to lead to a Python in program/shared")
    return place


class NotYet(Exception):
    """What the page waits for (``web/src/lib/awake.ts``): waking, full or failed."""

    def __init__(self, code: str, says: str, place: int = 0) -> None:
        super().__init__(says)
        self.code, self.place = code, place


class ToRoom(http.client.HTTPConnection):
    """A line to the socket file in somebody's box. The file is opened first and then used through that: a link put in its place leads nowhere."""

    def __init__(self, file: Path, timeout: float) -> None:
        super().__init__("127.0.0.1:8765", timeout=timeout)
        self._file = file

    def connect(self) -> None:
        held = os.open(self._file, os.O_PATH | os.O_NOFOLLOW)
        try:
            if not stat.S_ISSOCK(os.fstat(held).st_mode):
                raise ConnectionRefusedError("no socket")
            self.sock = socket.socket(socket.AF_UNIX)
            self.sock.settimeout(self.timeout)
            self.sock.connect(f"/proc/self/fd/{held}")
        finally:
            os.close(held)


class Room:
    def __init__(self, rooms: Rooms, id_: str) -> None:
        self.rooms, self.id = rooms, id_
        self.place = rooms.home / "rooms" / id_
        self.state, self.last, self.open, self.lock = "asleep", time.monotonic(), 0, threading.Lock()
        self._space, self._measured = 0, 0.0
        for name in FOLDERS:
            (self.place / name).mkdir(parents=True, exist_ok=True, mode=0o700)
        desk_place = rooms.home / "desks" / id_
        desk_place.mkdir(parents=True, exist_ok=True, mode=0o700)
        said = rooms.said
        self.desk = Desk(id_, rooms.ledger, key=lambda: read_key(rooms.home / said["key_file"]), limit=lambda: 100 * rooms.people.limit(id_, said["limit"]), all_limit=lambda: 100 * float(said["all_limit"]), upstream=rooms.upstream)
        self._desk_server = DeskServer(desk_place / "ai.sock", self.desk)
        threading.Thread(target=self._desk_server.serve_forever, name=f"desk-{id_}", daemon=True).start()
        keys = rooms.home / "keys"
        keys.mkdir(exist_ok=True, mode=0o700)
        if not (keys / id_).is_file():
            put(keys / id_, secrets.token_hex(32))
        self.key = (keys / id_).read_text("ascii")

    @property
    def unit(self) -> str:
        return f"{self.rooms.said['units']}-{self.id}.service"

    @property
    def sleeps(self) -> bool:
        return self.state in ("asleep", "failed")

    def line(self, timeout: float = 600) -> ToRoom:
        return ToRoom(self.place / "run" / "om.sock", timeout)

    def headers(self) -> dict[str, str]:
        return {"Host": "127.0.0.1:8765", "Cookie": f"open-maker-8765={self.key}"}

    def health(self, timeout: float = 5) -> dict[str, Any] | None:
        line = self.line(timeout)
        try:
            line.request("GET", "/api/health", headers=self.headers())
            answer = line.getresponse()
            said = json.loads(answer.read(5_000_000))
            return said["data"] if answer.status == 200 and isinstance(said, dict) and isinstance(said.get("data"), dict) else None
        except (OSError, http.client.HTTPException, ValueError, KeyError):
            return None
        finally:
            line.close()

    def _opens_its_page(self) -> None:
        """The door gives the page itself. Open Maker loads its drawing library when somebody asks for it, so it is asked for here."""

        line = self.line(10)
        try:
            line.request("GET", "/", headers=self.headers())
            line.getresponse().read()
        except (OSError, http.client.HTTPException):
            pass
        finally:
            line.close()

    def is_busy(self) -> bool:
        if self.open or self.desk.now or time.monotonic() - self.desk.last < 60:
            return True
        health = self.health()
        return bool(health and health.get("busy"))

    def space(self) -> int:
        """How many bytes lie in there. Measured once a minute at most."""

        if time.monotonic() - self._measured > 60 or not self._measured:
            total, waits = 0, [self.place]
            while waits:
                try:
                    with os.scandir(waits.pop()) as inside:
                        for one in inside:
                            if one.is_dir(follow_symlinks=False):
                                waits.append(Path(one.path))
                            else:
                                total += one.stat(follow_symlinks=False).st_blocks * 512
                except OSError:
                    continue
            self._space, self._measured = total, time.monotonic()
        return self._space

    def wake(self) -> None:
        said, home = self.rooms.said, self.place
        subprocess.run(["systemctl", "--user", "stop", self.unit], capture_output=True, check=False)
        subprocess.run(["systemctl", "--user", "reset-failed", self.unit], capture_output=True, check=False)
        for old in (home / "tmp").iterdir():  # `rmtree` follows no link
            shutil.rmtree(old, ignore_errors=True) if old.is_dir() and not old.is_symlink() else old.unlink(missing_ok=True)
        (home / "run" / "om.sock").unlink(missing_ok=True)
        put(home / "settings" / "page.key", self.key)
        if self.rooms.shelf and not (home / "settings" / "our-designs.zip").exists():
            shutil.copyfile(self.rooms.shelf, home / "settings" / "our-designs.zip")
        around = {
            "HOME": "/me/home", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONUNBUFFERED": "1", "TMPDIR": "/me/tmp", "NUMPY_MADVISE_HUGEPAGE": "0",
            "OPEN_MAKER_HOSTED": "1", "ANTHROPIC_API_KEY": self.desk.word, "ANTHROPIC_BASE_URL": "http://127.0.0.1:8099", "OPEN_MAKER_ACCOUNT_OUT": "/-/you",
            "OPEN_MAKER_NAME": said["name"], "OPEN_MAKER_SOURCE": said["source"], "OPEN_MAKER_WALL": "120", "OPEN_MAKER_SKETCHES": "1", **({"OPEN_MAKER_OWN_KEY": "1"} if said["own_keys"] else {}),
        }  # fmt: skip
        etc = [part for one in ("ld.so.cache", "ld.so.conf", "ld.so.conf.d", "fonts", "alternatives", "localtime") for part in ("--ro-bind-try", f"/etc/{one}", f"/etc/{one}")]
        box = [
            "/usr/bin/bwrap", "--die-with-parent", "--new-session", "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-net", "--unshare-uts", "--unshare-cgroup-try", "--hostname", "workshop", "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64", *etc, "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",  # noqa: S108 - inside the box
            "--ro-bind", str(self.rooms.program / "read"), f"{self.rooms.inside}/read", "--ro-bind", str(self.rooms.program / "shared"), f"{self.rooms.inside}/shared", "--ro-bind", str(HERE / "inside.sh"), "/inside.sh",
            "--ro-bind", str(self.rooms.home / "desks" / self.id), "/desk", *(part for name in FOLDERS for part in ("--bind", str(home / name), f"/me/{name}")),
            "--chdir", f"{self.rooms.inside}/read", "--clearenv", *(part for name, value in around.items() for part in ("--setenv", name, value)), "/bin/bash", "/inside.sh", self.rooms.inside,
        ]  # fmt: skip
        limits = {"MemoryMax": f"{said['memory_gb']}G", "MemorySwapMax": "0", "TasksMax": "1500", "CPUWeight": "30", "IOWeight": "30", "OOMPolicy": "stop"}
        command = ["systemd-run", "--user", "-q", "--collect", f"--unit={self.unit}", *(part for name, value in limits.items() for part in ("-p", f"{name}={value}")), *box]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
            until = time.monotonic() + WAKES_SECONDS
            while done.returncode == 0 and time.monotonic() < until and self._runs():
                if self.health(20):
                    self._opens_its_page()
                    self.last, self.state = time.monotonic(), "awake"
                    return
                time.sleep(0.15)
            print(f"[rooms] {self.id} did not wake: {done.stderr.strip()[:300] or 'no answer'}", file=sys.stderr, flush=True)
        except (OSError, subprocess.TimeoutExpired) as exc:
            print(f"[rooms] {self.id} did not wake: {exc}", file=sys.stderr, flush=True)
        self.sleep("failed")

    def _runs(self) -> bool:
        """A box that could not be made is over at once, and nobody has to wait for it."""

        return subprocess.run(["systemctl", "--user", "is-active", "-q", self.unit], capture_output=True, check=False).returncode == 0

    def sleep(self, state: str = "asleep") -> None:
        subprocess.run(["systemctl", "--user", "stop", self.unit], capture_output=True, check=False)
        self.state = state


class Rooms:
    def __init__(self, home: Path, said: dict[str, Any], people: People, program: Path, upstream: str = "https://api.anthropic.com") -> None:
        self.home, self.said, self.people, self.program, self.upstream = home, said, people, program, upstream
        self.inside = built_for(program)
        self.ledger = Ledger(home / "spent.json")
        self.shelf = home / "our-designs.zip" if (home / "our-designs.zip").is_file() else None
        self._all: dict[str, Room] = {}
        self._lock = threading.Lock()
        self._ends = threading.Event()
        self._sweep()

    def _sweep(self) -> None:
        """Those of an earlier start. Their desks are gone, so they could not ask anything any more."""

        subprocess.run(["systemctl", "--user", "stop", f"{self.said['units']}-*.service"], capture_output=True, check=False)

    def of(self, id_: str) -> Room:
        with self._lock:
            if id_ not in self._all:
                self._all[id_] = Room(self, id_)
            return self._all[id_]

    def awake(self, id_: str, again: bool = False) -> Room:
        """Their room when it is awake. Otherwise it begins to wake, and the page hears that it isn't there yet."""

        room = self.of(id_)
        with self._lock:
            room.last = time.monotonic()
            if room.state == "awake":
                return room
            if room.state == "failed" and not again:
                room.state = "asleep"  # the next question tries it anew
                raise NotYet("failed", "It could not start.")
            if room.state == "asleep":
                up = [one for one in self._all.values() if not one.sleeps]
                if len(up) >= int(self.said["at_once"]):
                    idle = next((one for one in sorted(up, key=lambda one: one.last) if one.state == "awake" and time.monotonic() - one.last > 120 and not one.is_busy()), None)
                    if idle is None:
                        raise NotYet("full", "All places are taken at the moment.", 1)
                    idle.sleep()
                room.state = "waking"
                threading.Thread(target=room.wake, name=f"wakes-{id_}", daemon=True).start()
        raise NotYet("waking", "It is getting ready.")

    def fell(self, room: Room) -> None:
        """Nobody answered in there any more."""

        with self._lock:
            if room.state == "awake":
                room.state = "asleep"

    def watch(self) -> None:
        while not self._ends.wait(30):
            for room in list(self._all.values()):
                gone = room.id not in {id_ for id_, one in self.people.all().items() if not one.get("gone")}
                late = time.monotonic() - room.last > 60 * float(self.said["sleep_minutes"])
                if room.state == "awake" and (gone or (late and not room.is_busy())):
                    with self._lock:
                        room.sleep()

    def close(self) -> None:
        self._ends.set()
        self._sweep()
