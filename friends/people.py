"""Who may come in, and what each of them may spend. ``friends.json`` holds the settings and ``people.json`` the people.

    python3 people.py HOME list
    python3 people.py HOME add EMAIL NAME [--limit 10]
    python3 people.py HOME limit NAME DOLLARS
    python3 people.py HOME remove NAME          they can't come in any more. Their designs stay until you delete their folder

The door reads both files anew whenever they change, so nothing has to be started again.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import threading
from pathlib import Path
from typing import Any, NamedTuple

from desk import NAME, Ledger, put

EMAIL = re.compile(r"[^@\s,;<>\"']{1,64}@[^@\s,;<>\"']{1,190}\.[^@\s,;<>\"']{2,60}\Z")
USUAL: dict[str, Any] = {
    "origin": "",  # the address that friends open: https://cad.example.com
    "team": "",  # of Cloudflare Access: https://my-team.cloudflareaccess.com
    "aud": "",  # the "Application Audience (AUD) Tag" of the application there
    "port": 8780,
    "source": "",  # where the source code of what runs lies, as section 13 of the licence asks. Else what stands in source.txt beside this file
    "key_file": "key",  # with the shared Anthropic key
    "own_keys": True,  # a person may use a key of their own
    "limit": 10.0,  # US dollars a month for each, unless something else stands beside the person
    "all_limit": 50.0,  # and for everybody together
    "at_once": 3,  # so many copies run at the same time
    "memory_gb": 8,  # for each of them
    "space_gb": 5,  # for the designs of each
    "keep_free_gb": 10,  # on the disk. Below that nothing new is taken
    "sleep_minutes": 20,
    "units": "open-maker-friend",
}


class Person(NamedTuple):
    id: str
    email: str
    name: str
    limit: float


class Wrong(Exception):
    pass


def settings(home: Path) -> dict[str, Any]:
    given = json.loads((home / "friends.json").read_text("utf-8"))
    if unknown := set(given) - set(USUAL):
        raise Wrong(f"friends.json: nobody knows {', '.join(sorted(unknown))}")
    beside = Path(__file__).resolve().with_name("source.txt")
    said = USUAL | ({"source": beside.read_text("utf-8").strip()} if beside.is_file() else {}) | given
    here = re.fullmatch(r"http://127\.0\.0\.1:\d+", said["origin"])  # to try it on this computer (try_it.py)
    if not here and not re.fullmatch(r"https://[a-z0-9.-]+\.[a-z]{2,}", said["origin"]):
        raise Wrong("friends.json: “origin” is the address that friends open, such as https://cad.example.com")
    if not re.fullmatch(r"http://127\.0\.0\.1:\d+" if here else r"https://[a-z0-9-]+\.cloudflareaccess\.com", said["team"]):
        raise Wrong("friends.json: “team” is the address of your team at Cloudflare, such as https://my-team.cloudflareaccess.com")
    if not re.fullmatch(r"[0-9a-f]{64}", said["aud"]):
        raise Wrong("friends.json: “aud” is the Application Audience (AUD) Tag, 64 letters and digits")
    if not here and not re.fullmatch(r"https://[\w.~/%@+-]+", said["source"], re.ASCII):
        raise Wrong("friends.json: “source” is the address of the source code of this very version. The licence asks for it as soon as others use it")
    return said


class People:
    """The list, read anew when the file is another one. When it can't be read nobody comes in."""

    def __init__(self, home: Path) -> None:
        self.file, self._lock, self._stamp, self._all = home / "people.json", threading.Lock(), (0, 0, 0), dict[str, dict[str, Any]]()

    def all(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            try:
                now = self.file.stat()
                if (stamp := (now.st_mtime_ns, now.st_size, now.st_ino)) != self._stamp:
                    said = json.loads(self.file.read_text("utf-8"))
                    if not isinstance(said, dict) or not all(NAME.match(id_) and isinstance(one, dict) and isinstance(one.get("email"), str) for id_, one in said.items()):
                        raise ValueError
                    self._all, self._stamp = said, stamp
            except FileNotFoundError:
                self._all, self._stamp = {}, (0, 0, 0)
            except (OSError, ValueError):
                print("[people] people.json can't be read, so nobody comes in", file=sys.stderr, flush=True)
                self._all, self._stamp = {}, (0, 0, 0)
            return dict(self._all)

    def by_email(self, email: str, usual: float) -> Person | None:
        wanted = email.strip().lower()
        for id_, one in self.all().items():
            if one["email"].lower() == wanted and not one.get("gone"):
                return _person(id_, one, usual)
        return None

    def limit(self, id_: str, usual: float) -> float:
        one = self.all().get(id_)
        return _person(id_, one, usual).limit if one and not one.get("gone") else 0.0

    def save(self, all_: dict[str, dict[str, Any]]) -> None:
        put(self.file, json.dumps(all_, indent=1, ensure_ascii=False))


def _person(id_: str, one: dict[str, Any], usual: float) -> Person:
    limit = one.get("limit")
    return Person(id_, one["email"], str(one.get("name") or id_)[:40], float(limit) if type(limit) in (int, float) and limit >= 0 else usual)


def main() -> int:
    parser = argparse.ArgumentParser(description="Who may come in.")
    parser.add_argument("home", type=Path)
    does = parser.add_subparsers(dest="do", required=True)
    does.add_parser("list")
    add = does.add_parser("add")
    add.add_argument("email")
    add.add_argument("name")
    add.add_argument("--limit", type=float, help="US dollars a month")
    limit = does.add_parser("limit")
    limit.add_argument("name")
    limit.add_argument("dollars", type=float)
    does.add_parser("remove").add_argument("name")
    given = parser.parse_args()
    people = People(given.home)
    all_ = people.all()
    if given.do == "list":
        usual, ledger = float(json.loads((given.home / "friends.json").read_text("utf-8")).get("limit", USUAL["limit"])), Ledger(given.home / "spent.json")
        for id_, one in all_.items():
            who = _person(id_, one, usual)
            print(f"{id_:<16} {who.email:<36} ${ledger.of(id_) / 100:.2f} of ${who.limit:.2f} this month{'   removed' if one.get('gone') else ''}")
        print(f"Together ${ledger.together() / 100:.2f} this month")
        return 0
    if given.do == "add":
        id_ = re.sub(r"[^a-z0-9]+", "-", given.name.lower()).strip("-")[:30]
        if not NAME.match(id_) or not EMAIL.match(given.email):
            raise SystemExit("It needs an email address and a name that begins with a letter from a to z.")
        if any(one["email"].lower() == given.email.lower() and not one.get("gone") and other != id_ for other, one in all_.items()):
            raise SystemExit("Somebody with this address is there already.")
        if id_ in all_ and all_[id_]["email"].lower() != given.email.lower():
            raise SystemExit(f"“{id_}” is there already with another address. Whoever has a name has its designs, so choose another one.")
        all_[id_] = {"email": given.email.lower(), "name": given.name, **({"limit": given.limit} if given.limit is not None else {})}
    elif given.name not in all_:
        raise SystemExit(f"Nobody here is called {given.name}. See: list")
    elif given.do == "limit":
        all_[given.name]["limit"] = given.dollars
    else:
        all_[given.name]["gone"] = True
    people.save(all_)
    print("Done. It counts at once. They also have to be on the list of your application at Cloudflare Access.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
