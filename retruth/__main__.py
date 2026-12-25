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
from .tools import TOOLS, ToolError


def covers(gap: str, question: str) -> bool:
    """Whether the known gap is about the question: `*` is any text, and it
    may name several things (`x64/ends.* calls start|stop`)."""
    *head, names = gap.split(" ", 2)
    return any(fnmatch.fnmatchcase(question, " ".join([*head, name])) for name in names.split("|"))


def run(name: str, filters: list[str]) -> int:
    known = tomllib.loads((ROOT / "known" / f"{name}.toml").read_text()).get("known", {})
    files = sorted(p.with_suffix("") for p in (ROOT / "bin").glob("*/*.json"))
    files = [f for f in files if not filters or any(p in f"{f.parent.name}/{f.name}" for p in filters)]
    if not files:
        raise SystemExit("no program matches")
    tool = TOOLS[name]()
    count, used, bad = Counter(), set(), 0
    asked = []
    try:
        print(tool.version())
        for file in files:
            t = time.monotonic()
            truth = json.loads(file.with_name(file.name + ".json").read_text())
            where = f"{file.parent.name}/{file.name}"
            try:
                tool.open(file, truth["base"], truth.get("sections"))
            except ToolError as e:
                results = [("opens", str(e))]
            else:
                try:
                    results = list(check(tool, truth))
                finally:
                    tool.close()
            wrong = 0
            for question, problem in results:
                full = f"{where} {question}"
                asked.append(full)
                gap = next((k for k in known if covers(k, full)), None)
                if problem and gap:
                    used.add(gap)
                    count["known"] += 1
                elif problem:
                    wrong += 1
                    print(f"WRONG  {full}: {problem}")
                else:
                    count["right"] += 1
            count["wrong"] += wrong
            print(f"{where}: {len(results) - wrong} of {len(results)}, {time.monotonic() - t:.0f} s")
    finally:
        tool.end()
    for gap in known.keys() - used:  # answered now: take it off the list
        if any(covers(gap, q) for q in asked):
            bad += 1
            print(f"FIXED  {gap}: remove it from known/{name}.toml")
    print(f"{count['right']} right, {count['wrong']} wrong, {count['known']} known gaps")
    return 1 if bad or count["wrong"] else 0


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


sys.exit(main())
