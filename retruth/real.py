"""Asks a tool about a real program without its symbols, and compares the
functions it finds with them.

They are the program's own, or in its debug file, where a distribution keeps
them apart. What the small programs in `src/` leave out shows here: cold parts,
the C runtime's code, thousands of functions.
"""

import tempfile
from pathlib import Path

from .build import readobj, run
from .tools import Tool, ToolError

# Its debug file would give the names away: a tool may find that by these.
LEADS = [".note.gnu.build-id", ".gnu_debuglink", ".gnu_debugdata"]


def real(tool: Tool, program: Path, symbols: Path) -> int:
    """Prints what is wrong; how much."""
    at, lo, hi, base = truth(program, symbols)
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "real").mkdir()
        bare = Path(tmp) / "real" / program.name
        run("llvm-objcopy", "--strip-all", *(f"--remove-section={s}" for s in LEADS), program, bare)
        tool.open(bare, base)
    found = {a for a in tool.functions() if lo <= a < hi}
    try:
        gaps = [a for a in tool.gaps() if lo <= a < hi]
    except ToolError as e:
        print(f"WRONG  gaps: refused: {e}")
        gaps = []
    tool.close()
    whole = {a: n for a, n in at.items() if ".cold" not in n}
    wrong = {
        "missing": [f"{a:#x} {n}" for a, n in whole.items() if a not in found],
        "a part of a function": [f"{a:#x} {at[a]}" for a in found if a in at and a not in whole],
        "no function": [f"{a:#x}" for a in found if a not in at],
        "gap": [f"{a:#x}" for a in gaps],
    }
    for what, rows in wrong.items():
        for row in sorted(rows):
            print(f"WRONG  {what}: {row}")
    counts = ", ".join(f"{len(rows)} {what}" for what, rows in wrong.items())
    print(f"{program.name}: {len(whole.keys() & found)} of {len(whole)} functions; {counts}")
    return sum(map(len, wrong.values()))


def truth(program: Path, symbols: Path) -> tuple[dict[int, str], int, int, int]:
    """The functions of `.text`, where that is, and the program's lowest
    address."""
    out = readobj(program, "--sections", "--program-headers")
    text = next(s["Section"] for s in out["Sections"] if s["Section"]["Name"]["Name"] == ".text")
    lo, hi = text["Address"], text["Address"] + text["Size"]
    base = min(
        h["ProgramHeader"]["VirtualAddress"]
        for h in out["ProgramHeaders"]
        if h["ProgramHeader"]["Type"]["Name"] == "PT_LOAD"
    )
    at = {}
    for s in (row["Symbol"] for row in readobj(symbols, "--symbols")["Symbols"]):
        name = s["Name"]["Name"]
        a = s["Value"]
        if s["Type"]["Name"] == "Function" and lo <= a < hi and ".cold" in at.get(a, ".cold"):
            at[a] = name
    if not at:
        raise SystemExit(f"{symbols} has no symbols of {program}'s functions")
    return at, lo, hi, base
