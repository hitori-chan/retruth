"""rda and gd as one: the same questions, and rows in one form.

The two take the same commands and give nearly the same fields. What differs
is here and nowhere else.
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import ClassVar


class Tool:
    name = ""
    dirs: ClassVar[dict[str, str]]  # what keeps it out of the user's own files
    more: ClassVar[dict[str, str]] = {}  # other settings it runs with
    jobs = 1  # how many programs at once, if none says: what a machine with 16 GB has room for

    def __init__(self):
        wanted = os.environ.get(self.name.upper(), self.name)
        found = shutil.which(wanted)
        if not found:
            raise SystemExit(f"no {wanted}: put {self.name} on the PATH, or its path in {self.name.upper()}")
        self.command = os.path.abspath(found)  # it runs in another directory
        # not under a directory whose name starts with a dot: Ghidra refuses it
        self.dir = Path(tempfile.mkdtemp(prefix="retruth-"))
        self.work = self.dir / "work"
        self.work.mkdir()
        self.env = os.environ | self.more | {k: str(self.dir / v) for k, v in self.dirs.items()}
        self.program = ""
        self.base = 0
        self.places = []  # an object file's sections: the answers' address, the size, the tool's address

    def run(self, *args) -> str:
        which = ["-d", self.program] if self.program and args[0] != "open" else []
        limit = 3600 if args[0] == "open" else 600  # seconds: none takes as long, unless it hangs
        try:
            p = subprocess.run(
                [self.command, *which, *map(str, args)],
                check=False,
                cwd=self.work,
                env=self.env,
                capture_output=True,
                text=True,
                timeout=limit,
            )
        except subprocess.TimeoutExpired:
            raise ToolError(f"{args[0]}: no answer in {limit} s") from None
        if p.returncode:
            raise ToolError(p.stderr.strip().split("\n")[0] or f"exit code {p.returncode}")
        return p.stdout

    def rows(self, *args) -> list[dict]:
        return [json.loads(line) for line in self.run(*args, "--limit", 0, "-o", "jsonl").splitlines()]

    def version(self) -> str:
        return self.run("--version").split("\n")[0]

    def open(self, file: Path, base: int, sections: dict | None = None) -> None:
        """Opens a copy of `file`, whose lowest address is `base`; the answers
        of an object file have its `sections` at addresses of their own."""
        self.program = f"{file.parent.name}-{file.name}"
        shutil.copy(file, self.work / self.program)
        self.run("open", self.program, "-q")
        self.base, self.places = 0, []
        if not sections:
            self.base = self.lowest(json.loads(self.run("info", "--json"))) - base
            return
        starts = {r["name"]: r["start"] for r in self.rows("mem", "map")}
        if left := sections.keys() - starts.keys():
            raise ToolError(f"no section {', '.join(sorted(left))}")
        self.places = [(at, size, int(starts[name], 16)) for name, (at, size) in sections.items()]

    def lowest(self, info: dict) -> int:
        return int(info["imagebase"], 16)

    def close(self) -> None:
        try:
            self.run("close", "-q", "--no-save")
        except ToolError:
            pass  # it didn't open, or is closed already

    def end(self) -> None:
        """Leaves nothing behind: no process of the tool's, and no files."""
        self.program = ""
        self.close()
        shutil.rmtree(self.dir)

    # ── the questions; addresses are the file's own ──

    def at(self, address: int | str) -> str:
        """The tool's address of one; a name is one everywhere."""
        if isinstance(address, str):
            return address
        shift = next((start - at for at, size, start in self.places if at <= address < at + size), self.base)
        return hex(address + shift)

    def _address(self, text: str) -> int:
        """The answers' address of one of the tool's; -1 of one in no section
        of an object file, as another file's function is."""
        address = int(text, 16)
        if not self.places:
            return address - self.base
        return next((at + address - start for at, size, start in self.places if start <= address < start + size), -1)

    def functions(self) -> dict[int, int]:
        return {self._address(r["address"]): r["size"] for r in self.rows("fn", "ls")}

    def stops(self) -> list[int]:
        """The functions that never return."""
        return [self._address(r["address"]) for r in self.rows("fn", "ls") if r.get("noret")]

    def import_stops(self, name: str) -> bool:
        return json.loads(self.run("fn", "get", name, "--json")).get("noret", False)

    def refs(self, address: int | str) -> list[int]:
        """Where `address` is referred to from."""
        return [self._address(r["from"]) for r in self.rows("xref", "to", self.at(address))]

    def const(self, value: str) -> list[int]:
        return [self._address(r["address"]) for r in self.rows("find", "const", value)]

    def args(self, address: int) -> list[list[str]]:
        """Each call's arguments, as text."""
        rows = self.rows("find", "calls", self.at(address), "--args")
        return [[r[k] for k in sorted((k for k in r if k.startswith("arg")), key=lambda k: int(k[3:]))] for r in rows]

    def has_case(self, address: int, value: int) -> bool:
        """The C of a function shows its switch's case `value`."""
        try:
            return any(r["code"] for r in json.loads(self.run("dec", self.at(address), "--case", value, "--json")))
        except ToolError as e:
            if str(value) in str(e):
                return False  # it names the case that isn't there
            raise

    def gaps(self) -> list[int]:
        """Where code is that no function holds, but for padding."""
        return [self._address(r["address"]) for r in self.rows("fn", "gaps") if not r.get("padding")]

    def accesses(self, address: int) -> list[tuple[str, int, int]]:
        """(read or write, offset, size) of each access in a function."""
        how = {"load": "read", "store": "write"}
        rows = self.rows("fn", "mem", self.at(address))
        return [(how.get(r["kind"], r["kind"]), int(r.get("offset", "0"), 16), r["size"]) for r in rows]

    def touching(self, offset: str) -> list[tuple[str, int]]:
        """(read or write, where) of each access at `offset` from a pointer,
        whichever it is."""
        sign, n = ("-", offset[1:]) if offset.startswith("-") else ("+", offset)
        return [(r["kind"], self._address(r["from"])) for r in self.rows("xref", "to", f"*($p {sign} {n})")]

    def strings(self) -> dict[int, str]:
        return {self._address(r["address"]): r["value"] for r in self.rows("str", "ls")}

    def classes(self) -> dict[str, list[str]]:
        """Each class's direct bases."""
        return {r["class"]: r.get("bases", []) for r in self.rows("class", "ls")}

    def slots(self, name: str) -> dict[int, int | str]:
        """Where each slot of a class's vtables is, and the function it holds:
        its address, or what the tool says that is none."""
        slots = self.rows("class", "slots", name)
        if any("value" in r for r in slots):
            return {
                self._address(r["address"]): self._address(r["value"]) if "value" in r else r["target"] for r in slots
            }
        # a slot has its function's name alone
        at = {r["name"]: self._address(r["address"]) for r in self.rows("fn", "ls")}
        return {self._address(r["address"]): at.get(r["target"], r["target"]) for r in slots}


class ToolError(Exception):
    pass


class Rda(Tool):
    name = "rda"
    jobs = 6
    dirs: ClassVar = {
        "XDG_DATA_HOME": "data",
        "XDG_CACHE_HOME": "cache",
        "XDG_CONFIG_HOME": "config",
        "IDA_NEXUS_STATE_DIR": "nexus",
    }

    def rows(self, *args) -> list[dict]:
        # a virtual call that may reach the function says so: it is no answer
        return [r for r in super().rows(*args) if not (args[:2] == ("xref", "to") and "slot" in r)]


class Gd(Tool):
    name = "gd"
    jobs = 3
    more: ClassVar = {"GHIDRA_HEADLESS_MAXMEM": "1G"}
    dirs: ClassVar = {
        "XDG_STATE_HOME": "state",
        "XDG_CACHE_HOME": "cache",
        "XDG_CONFIG_HOME": "config",
        "GD_PROJECTS_DIR": "projects",
    }

    def rows(self, *args) -> list[dict]:
        # a virtual call that may reach the function says so: it is no answer
        return [r for r in super().rows(*args) if not r.get("maybe")]


TOOLS = {"rda": Rda, "gd": Gd}
