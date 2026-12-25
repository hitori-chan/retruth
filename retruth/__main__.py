"""python -m retruth build | verify | run TOOL [FILTER...] | real TOOL PROGRAM [DEBUG-FILE]"""

import fnmatch
import json
import sys
import time
import tomllib
from collections import Counter
from pathlib import Path

from . import ROOT, build
from .check import check
from .real import real
from .tools import TOOLS, Tool, ToolError


def gaps(name: str) -> list[str]:
    """What a tool gets wrong for now: `*` is any text, and a line may name
    several things (`x64/ends.* calls start|stop`), each a gap of its own."""
    out = []
    for line in tomllib.loads((ROOT / "known" / f"{name}.toml").read_text()).get("known", {}):
        *head, names = line.split(" ", 2)
        out += [" ".join([*head, one]) for one in names.split("|")]
    return out


def results(tool: Tool, file: Path) -> list[tuple[str, str | None]]:
    """What `check` says of one program."""
    truth = json.loads(file.with_name(file.name + ".json").read_text())
    try:
        tool.open(file, truth["base"], truth.get("sections"))
        return list(check(tool, truth))
    except ToolError as e:
        return [("opens", f"refused: {e}")]
    finally:
        tool.close()


def run(name: str, filters: list[str]) -> int:
    known = gaps(name)
    files = sorted(p.with_suffix("") for p in (ROOT / "bin").glob("*/*.json"))
    files = [f for f in files if not filters or any(p in f"{f.parent.name}/{f.name}" for p in filters)]
    if not files:
        raise SystemExit("no program matches")
    tool = TOOLS[name]()
    total, asked, used = Counter(), [], set()
    try:
        print(tool.version())
        for file in files:
            t = time.monotonic()
            where = f"{file.parent.name}/{file.name}"
            count = Counter()
            for question, problem in results(tool, file):
                full = f"{where} {question}"
                asked.append(full)
                here = [g for g in known if fnmatch.fnmatchcase(full, g)]
                count["right" if not problem else "known" if here else "wrong"] += 1
                if problem and here:
                    used.update(here)
                elif problem:
                    print(f"WRONG  {full}: {problem}")
            total += count
            also = f", {count['known']} known" if count["known"] else ""
            print(f"{where}: {count['right']} of {count.total()} right{also}, {time.monotonic() - t:.0f} s")
    finally:
        tool.end()
    fixed = [g for g in known if g not in used and fnmatch.filter(asked, g)]
    for gap in fixed:  # answered now: take it off the list
        print(f"FIXED  {gap}: remove it from known/{name}.toml")
    print(f"{total['right']} right, {total['wrong']} wrong, {total['known']} known gaps")
    return 1 if fixed or total["wrong"] else 0


def main() -> int:
    match sys.argv[1:]:
        case ["build"]:
            build.main()
            return 0
        case ["verify"]:
            return 1 if build.verify() else 0
        case ["run", name, *filters] if name in TOOLS:
            return run(name, filters)
        case ["real", name, program, *debug] if name in TOOLS and len(debug) < 2:
            tool = TOOLS[name]()
            try:
                print(tool.version())
                return 1 if real(tool, Path(program), Path(*debug or [program])) else 0
            finally:
                tool.end()
    print(__doc__, file=sys.stderr)
    return 2


try:
    sys.exit(main())
except ToolError as e:  # of a question that all the others need
    sys.exit(str(e))
