"""Object files and their answers.

Nothing is linked: each section starts at 0, and a relocation says which
symbol a place in it is for. An answer is a number, so each section gets
addresses of its own here, the code first. A tool gives them others; what it
says goes by the section's name (`tools.py`).
"""

import re
from pathlib import Path

NO_TABLES = ["-fno-asynchronous-unwind-tables", "-fno-unwind-tables"]
KINDS = {
    # a firmware's: functions side by side, and so are variables
    "o": ["-fno-pic", "-fno-function-sections", "-fno-data-sections", *NO_TABLES],
    # a library's: each in its own section, other files' variables by the GOT
    "pic.o": ["-fPIC", "-funwind-tables"],
}
# Each target's relocations for a call, and how far from it the call is: on
# RISC-V it is on the `auipc` before the `jalr`.
TARGETS = {
    "x64": {"R_X86_64_PLT32": 0},
    "arm64": {"R_AARCH64_CALL26": 0, "R_AARCH64_JUMP26": 0},
    "riscv64": {"R_RISCV_CALL_PLT": 4},
}
FIRST, APART = 0x1000, 0x100


def layout(readobj, obj: Path) -> dict[str, tuple[int, int]]:
    """Each section that is in memory: where it is here, and its size."""
    rows = [s["Section"] for s in readobj(obj, "--sections")["Sections"]]
    held = [(s["Name"]["Name"], s["Size"], {f["Name"] for f in s["Flags"]["Flags"]}) for s in rows if s["Size"]]
    held = [s for s in held if "SHF_ALLOC" in s[2]]
    out, at = {}, FIRST
    for name, size, _ in sorted(held, key=lambda s: "SHF_EXECINSTR" not in s[2]):
        if name in out:
            raise SystemExit(f"{obj}: two sections are named {name}")
        out[name] = (at, size)
        at = (at + size + APART) // APART * APART
    return out


def answers(readobj, obj: Path, target: str, nops: dict[int, int], no_code) -> dict:
    """What `build.answers` says, by the relocations of the object itself.
    `calls` has the functions of other files too, by their names."""
    places = layout(readobj, obj)
    d = readobj(obj, "--sections", "--syms", "-r")
    sections = {s["Section"]["Index"]: s["Section"] for s in d["Sections"]}
    code_in = {i for i, s in sections.items() if "SHF_EXECINSTR" in {f["Name"] for f in s["Flags"]["Flags"]}}

    def start(index: int) -> int | None:
        return places.get(sections[index]["Name"]["Name"], (None,))[0]

    functions, data, marks, others = {}, {}, {}, set()
    for s in (s["Symbol"] for s in d["Symbols"]):
        name, kind, index = s["Name"]["Name"], s["Type"]["Name"], s["Section"]["Value"]
        if s["Section"]["Name"] == "Undefined":
            others.add(name)
        elif kind in ("Function", "Object") and s["Size"] and not name.startswith(".L"):
            if s["Binding"]["Name"] == "Local":
                raise SystemExit(f"{obj}: {name} is static: its relocations name its section")
            (functions if kind == "Function" else data)[name] = (start(index) + s["Value"], s["Size"])
        elif name[:2] in ("$x", "$d") and start(index) is not None:
            marks[start(index) + s["Value"]] = name[:2]

    def holder(address: int, of: dict) -> str | None:
        return next((n for n, (a, size) in of.items() if a <= address < a + size), None)

    calls = {f: [] for f in functions}
    uses, held = {v: set() for v in data}, {f: set() for f in functions}  # held: the variables with its address
    for group in d["Relocations"]:
        index = sections[group["SectionIndex"]]["Info"]
        if start(index) is None:
            continue
        for r in (r["Relocation"] for r in group["Relocs"]):
            at, kind, symbol = start(index) + r["Offset"], r["Type"]["Name"], r["Symbol"]["Name"]
            if index in code_in:
                if kind in TARGETS[target] and (symbol in functions or symbol in others):
                    calls.setdefault(symbol, []).append(at + TARGETS[target][kind])
                elif symbol in data:
                    uses[symbol].add(holder(at, functions))
            elif symbol in functions and (v := holder(at, data)):
                held[symbol].add(v)
    through = {f: sorted(set().union(*(uses[v] for v in vs))) for f, vs in held.items() if vs}
    text = [places[sections[i]["Name"]["Name"]] for i in code_in if start(i) is not None]

    def unrun(at: int, size: int) -> int:
        return no_code(at, size, target, marks, b"", set()) + sum(n for a, n in nops.items() if at <= a < at + size)

    return {
        "base": 0,
        "sections": places,
        "vtables": {},
        "text": [min(at for at, _ in text), max(at + size for at, size in text)],
        "functions": {n: (at, size, unrun(at, size)) for n, (at, size) in functions.items()},
        "stubs": [],
        "data": data,
        "calls": {f: sorted(set(at)) for f, at in calls.items()},
        "through": {f: fs for f, fs in through.items() if fs},
        "uses": {v: sorted(fs) for v, fs in uses.items()},
    }


def survives(name: str, places: dict[str, list[str]], bodies: dict[str, str]) -> None:
    """Stops a build where a function no longer uses the variable that a
    `//? uses` line has it for."""
    for place, fs in places.items():
        for f in fs:
            if not re.search(rf"@{place.split('+')[0]}\b", bodies[f]):
                raise SystemExit(f"{name}: {f} no longer uses {place}")
