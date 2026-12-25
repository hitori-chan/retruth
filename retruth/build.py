"""Builds `src/` for every target, and each build's answers beside it.

The answers come from the build before it is stripped: its symbols say what
the functions are, the linker's relocations what each refers to and from
where, `offsetof` where a member is. `//?` lines in the source say the rest.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path

from . import ROOT, coff, obj

# Each target's Clang flags, and the relocations its linker writes for a call.
# For ARM64 and PowerPC, Clang makes comparisons of a switch as small as ours,
# unless told otherwise.
TARGETS = {
    "x64": (["--target=x86_64-linux-gnu"], {"R_X86_64_PLT32"}),
    "x86": (["--target=i686-linux-gnu"], {"R_386_PLT32", "R_386_PC32"}),
    "arm64": (
        ["--target=aarch64-linux-gnu", "-mllvm", "-aarch64-min-jump-table-entries=4"],
        {"R_AARCH64_CALL26", "R_AARCH64_JUMP26"},
    ),
    "arm": (["--target=armv7-linux-gnueabi", "-marm"], {"R_ARM_CALL", "R_ARM_JUMP24"}),
    "thumb": (["--target=armv7-linux-gnueabi", "-mthumb"], {"R_ARM_THM_CALL", "R_ARM_THM_JUMP24"}),
    "riscv64": (
        ["--target=riscv64-linux-gnu", "-march=rv64gc"],
        {"R_RISCV_CALL_PLT", "R_RISCV_JAL", "R_RISCV_RVC_JUMP"},
    ),
    "mips": (["--target=mips-linux-gnu"], {"R_MIPS_JALR", "R_MIPS_26"}),
    "ppc64le": (
        ["--target=powerpc64le-linux-gnu", "-mllvm", "-ppc-min-jump-table-entries=4"],
        {"R_PPC64_REL24", "R_PPC64_REL24_NOTOC"},
    ),
    "ppc32": (
        ["--target=powerpc-linux-gnu", "-msecure-plt", "-mllvm", "-ppc-min-jump-table-entries=4"],
        {"R_PPC_REL24", "R_PPC_PLTREL24", "R_PPC_LOCAL24PC"},
    ),
}
KINDS = {
    # as programs come: a library with an unwind table, a firmware without
    "so": (["-fPIC", "-funwind-tables"], ["-shared"]),
    "exe": (["-fno-pic", "-fno-asynchronous-unwind-tables", "-fno-unwind-tables"], ["-static", "-e", "start"]),
}
FLAGS = ["-O2", "-ffreestanding", "-fno-stack-protector", "-ffunction-sections", "-fdata-sections"]
CXX_FLAGS = ["-std=c++20", "-fno-exceptions"]
# Rust's names of the targets it is built for, and its flags for each kind: a
# library's own calls are direct, as in one that exports little.
RUST = {"x64": "x86_64-unknown-linux-gnu", "arm64": "aarch64-unknown-linux-gnu"}
RUST_KINDS = {
    "so": (["-Crelocation-model=pie", "-Cforce-unwind-tables=yes"], ["-Bsymbolic"]),
    "exe": (["-Crelocation-model=static", "-Cforce-unwind-tables=no"], []),
}
RUST_FLAGS = ["--crate-type=lib", "--edition=2024", "-Copt-level=2", "-Cpanic=abort", "-Ccodegen-units=1"]


def run(*args) -> str:
    p = subprocess.run([str(a) for a in args], check=False, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit(f"{' '.join(map(str, args))}\n{p.stderr}")
    return p.stdout


def linker() -> str:
    """`ld.lld`, or the one Rust brings."""
    found = shutil.which("ld.lld")
    if not found and shutil.which("rustc"):
        lib = Path(run("rustc", "--print", "target-libdir").strip())
        found = shutil.which("ld.lld", path=str(lib.parent / "bin" / "gcc-ld"))
    if not found:
        raise SystemExit("no ld.lld: install lld, or Rust, which brings one")
    return found


def readobj(path, *options) -> dict:
    out = run("llvm-readobj", "--elf-output-style=JSON", *options, path)
    return json.loads(out)[0]


def answers_in(source: str) -> list[tuple[str, str, str]]:
    """The `//? KIND SUBJECT: ANSWER` lines."""
    return re.findall(r"^//\? (\w+) (.+?):(?: (.+))?$", source, re.MULTILINE)


def offsets(src: Path, flags: list, members: list[str], tmp: Path) -> dict:
    """Where each `STRUCT.MEMBER` is in this target, and its size."""
    if not members:
        return {}
    exprs = []
    for m in members:
        struct, path = m.replace("[*]", "[0]").split(".", 1)
        exprs += [f"__builtin_offsetof(struct {struct}, {path})", f"sizeof(((struct {struct} *)0)->{path})"]
    c = tmp / f"offsets{src.suffix}"
    c.write_text(
        f'#include "{src}"\nextern const unsigned answers[];\nconst unsigned answers[] = {{{", ".join(exprs)}}};\n'
    )
    run("clang", *FLAGS, *flags, "-S", "-emit-llvm", c, "-o", tmp / "offsets.ll")
    line = re.search(r"@answers = .*?\[(.*)\]", (tmp / "offsets.ll").read_text())[1]
    n = [int(x) for x in re.findall(r"i32 (\d+)", line)]
    return {m: (n[2 * i], n[2 * i + 1]) for i, m in enumerate(members)}


def no_code(at: int, size: int, target: str, marks: dict, code: bytes, ended: set[int]) -> int:
    """How many bytes of a function are no code: ARM's constants and tables;
    64-bit PowerPC's traceback table at its end and the word LLVM puts after a
    jump out of the function, all zeros, and the `ld r2,24(r1)` the linker
    puts after a call, where that never returns (`ended`) or is the last."""
    if target == "ppc64le":
        words = {at + i: code[i : i + 4] for i in range(0, size, 4)}
        zeros = {a for a, word in words.items() if word == bytes(4)}
        loads = {a for a, word in words.items() if word == bytes.fromhex("180041e8")}
        return 4 * (len(zeros) + sum(a in ended or a + 4 in zeros for a in loads))
    inside = sorted((a, m) for a, m in marks.items() if at <= a < at + size)
    return sum(b - a for (a, m), (b, _) in pairwise([*inside, (at + size, "")]) if m == "$d")


def never_run(elf: Path, target: str, sections: dict | None = None) -> dict[int, int]:
    """The `nop`s behind a jump, which align the loop after them: where each
    is, and how long. x86 and PowerPC have them. `sections`: an object file's,
    where each is taken to be."""
    jump = {"x86": "jmp", "x64": "jmp", "win32": "jmp", "win64": "jmp", "ppc64le": "b", "ppc32": "b"}.get(target)
    if not jump:
        return {}
    rows = re.findall(
        r"^(?:Disassembly of section (.*):|\s*([0-9a-f]+):((?: [0-9a-f]{2})+)\s+(\S+))",
        run("llvm-objdump", "-d", "-w", elf),
        re.MULTILINE,
    )
    out, skipped, start = {}, False, 0
    for section, at, code, name in rows:
        if section:
            start, skipped = (sections or {}).get(section, (0,))[0], False
        skipped = name in (jump, jump + "q", jump + "l") or (skipped and "nop" in name)
        if skipped and "nop" in name:
            out[start + int(at, 16)] = len(code.split())
    return out


def answers(elf: Path, unlinked: Path, target: str, never: set[str]) -> dict:
    """What the unstripped build says: its functions (address, size, bytes of
    it that are no code, where those named in `never` don't return), its
    variables (address, size), the sites that call each function, the
    functions that may call it through a variable, and those that use each
    variable."""
    call_types = TARGETS[target][1]
    mine = {s["Symbol"]["Name"]["Name"] for s in readobj(unlinked, "--syms")["Symbols"]}
    d = readobj(elf, "-l", "--sections", "--syms", "-r")
    loads = [p["ProgramHeader"] for p in d["ProgramHeaders"]]
    base = min(p["VirtualAddress"] for p in loads if p["Type"]["Name"] == "PT_LOAD")
    sections = [s["Section"] for s in d["Sections"]]
    text = next(s for s in sections if s["Name"]["Name"] == ".text")
    symbols = [s["Symbol"] for s in d["Symbols"]]

    def named(kind: str) -> dict:
        rows = [s for s in symbols if s["Type"]["Name"] == kind and s["Size"]]
        return {s["Name"]["Name"]: (s["Value"], s["Size"]) for s in rows}

    marks = {s["Value"]: s["Name"]["Name"][:2] for s in symbols if s["Name"]["Name"][:2] in ("$a", "$t", "$d")}
    code, data = named("Function"), named("Object")
    tables = {n: data.pop(n) for n in list(data) if n.startswith("_ZT")}  # C++'s vtables and type information
    if target == "thumb":  # the lowest bit says Thumb
        code = {n: (at & ~1, size) for n, (at, size) in code.items()}
    functions = {n: v for n, v in code.items() if n in mine}
    stubs = sorted((at, size) for n, (at, size) in code.items() if n not in mine)  # the linker's
    relocs = {}  # section -> [(address, type, symbol, addend)]
    for group in d["Relocations"]:
        section = sections[group["SectionIndex"]]
        rows = relocs.setdefault(section["Name"]["Name"], [])
        for r in (r["Relocation"] for r in group["Relocs"]):
            rows.append((r["Offset"], r["Type"]["Name"], r["Symbol"]["Name"], r.get("Addend", 0)))
    toc = {at: symbol for at, _, symbol, _ in relocs.get(".rela.toc", [])}
    toc_at = next((s["Address"] for s in sections if s["Name"]["Name"] == ".got"), 0)
    toc_at = next((s["Value"] for s in symbols if s["Name"]["Name"] == ".toc"), toc_at)

    def holder(address: int) -> str:
        return next(n for n, (a, size) in functions.items() if a <= address < a + size)

    calls, uses = {f: [] for f in functions}, {v: set() for v in data}
    for at, kind, symbol, addend in relocs.get(".rela.text", relocs.get(".rel.text", [])):
        if symbol == ".toc":  # PowerPC: a cell that holds the address
            symbol = toc[toc_at + addend]
        if kind in call_types and symbol in functions:
            calls[symbol].append(at)
        elif symbol in data:
            uses[symbol].add(holder(at))
    # a variable that holds a function's address: its users may call it
    through = {f: set() for f in functions}
    for at, _, symbol, _ in (
        r for section, rows in relocs.items() if ".data" in section or ".rodata" in section for r in rows
    ):
        if symbol in functions:
            for v, (a, size) in data.items():
                if a <= at < a + size:
                    through[symbol] |= uses[v]
    at_word = {at: symbol for rows in relocs.values() for at, _, symbol, _ in rows}
    file = elf.read_bytes()
    ended = {at + 4 for at, _, symbol, _ in relocs.get(".rela.text", []) if symbol in never}

    nops = never_run(elf, target)

    def body(at: int, size: int) -> bytes:
        start = text["Offset"] + at - text["Address"]
        return file[start : start + size]

    return {
        "base": base,
        "vtables": vtables(tables, at_word, functions, 8 if "64" in target else 4),
        "text": [text["Address"], text["Address"] + text["Size"]],
        "functions": {
            n: (
                at,
                size,
                no_code(at, size, target, marks, body(at, size), ended)
                + sum(n for a, n in nops.items() if at <= a < at + size),
            )
            for n, (at, size) in functions.items()
        },
        "stubs": stubs,
        "data": data,
        "calls": {f: sorted(set(at)) for f, at in calls.items()},
        "through": {f: sorted(fs) for f, fs in through.items() if fs},
        "uses": {v: sorted(fs) for v, fs in uses.items()},
    }


def vtables(tables: dict, at_word: dict, functions: dict, word: int) -> dict:
    """Each class's vtables: a `_ZTV` symbol has one after another, each with
    how far into the object it is, the class's type, and the functions."""
    names = [n for n in tables if n.startswith("_ZTV")]
    out = {}
    for name in names:
        at, size = tables[name]
        slots = {}
        for a in range(at, at + size, word):
            symbol = at_word.get(a)
            if symbol in functions:
                slots[a] = functions[symbol][0]
        out[run("llvm-cxxfilt", name).strip().removeprefix("vtable for ")] = sorted(slots.items())
    return out


def compiled(src: Path, target: str, kind: str, flags: list, tmp: Path) -> None:
    """`a.o`, and `a.ll`: the optimized code before it is any processor's."""
    if src.suffix == ".rs":
        rust = [*RUST_FLAGS, *RUST_KINDS[kind][0], f"--target={RUST[target]}"]
        run("rustc", *rust, "--crate-name=a", "--emit=obj,llvm-ir", f"--out-dir={tmp}", src)
    else:
        run("clang", *FLAGS, *flags, "-c", src, "-o", tmp / "a.o")
        run("clang", *FLAGS, *flags, "-S", "-emit-llvm", src, "-o", tmp / "a.ll")


def optimized(tmp: Path) -> tuple[str, dict[str, str]]:
    """The optimized code, and each function's."""
    text = (tmp / "a.ll").read_text()
    return text, dict(re.findall(r'^define .*?@"?([^"(\s]+)"?\((.*?)^}', text, re.MULTILINE | re.DOTALL))


def constants(program: Path, target: str) -> list[tuple[int, bytes]]:
    """The sections for data that is only read: each one's address and bytes."""
    places = obj.layout(readobj, program) if program.suffix == ".o" else {}
    if target in coff.TARGETS:
        return [(at, held) for name, at, held in coff.sections(program) if name == ".rdata"]
    file = program.read_bytes()
    sections = [s["Section"] for s in readobj(program, "--sections")["Sections"]]
    found = [s for s in sections if s["Name"]["Name"].startswith(".rodata")]
    return [
        (places.get(s["Name"]["Name"], (s["Address"],))[0], file[s["Offset"] : s["Offset"] + s["Size"]]) for s in found
    ]


def literals(text: str, program: Path, target: str) -> dict[str, int]:
    """Each string literal in the optimized code, and where it is. One that
    the compiler made numbers of is nowhere."""
    held = constants(program, target)
    out = {}
    for quoted in re.findall(r'^@\S+ = (?:private|linkonce_odr) .*?constant [^"]*c"([^"]*)"', text, re.MULTILINE):
        data = re.sub(rb"\\([0-9A-F]{2})", lambda m: bytes([int(m[1], 16)]), quoted.encode()).removesuffix(b"\0")
        try:
            literal = data.decode()
        except UnicodeDecodeError:
            continue
        if not all(c.isprintable() or c in "\n\t" for c in literal):
            continue  # a table of small numbers
        at = [start + m.start() for start, b in held for m in re.finditer(re.escape(data), b)]
        if len(at) > 1:
            raise SystemExit(f"{literal!r} is in {program.name} more than once")
        if at:
            out[literal] = at[0]
    return out


def never_return(text: str, bodies: dict[str, str]) -> dict:
    """The functions without a return, and each import: whether it's declared
    to have none."""
    groups = set(re.findall(r"^attributes #(\d+) = {.*?\bnoreturn\b", text, re.MULTILINE))
    imports = re.findall(r"^declare .*?@(\w+)\(.*\).*?#(\d+)", text, re.MULTILINE)
    return {
        "stops": sorted(f for f, body in bodies.items() if not re.search(r"^\s+ret ", body, re.MULTILINE)),
        "imports": {f: group in groups for f, group in imports},
    }


def survives(src: Path, bodies: dict[str, str], claims: dict) -> None:
    """Stops a build whose compiler removed what a `//?` line speaks of: the
    optimized code has each constant, each call with those arguments, those
    cases and as many accesses."""

    def has(f: str, number: int) -> bool:
        return any(re.search(rf"(?<![\w%.]){n}\b", bodies[f]) for n in (number, -number, number - (1 << 32)))

    for value, fs in claims["const"].items():
        for f in fs:
            if not has(f, int(value, 0)):
                raise SystemExit(f"{src.name}: {f} no longer has {value}")
    for f, values in claims["args"].items():
        calls = [
            re.findall(r"i32 (?:\w+ )*(-?\d+)", row)
            for b in bodies.values()
            for row in re.findall(rf"@{f}\((.*?)\)", b)
        ]
        if [str(v) for v in values] not in calls:
            raise SystemExit(f"{src.name}: no call of {f} with those arguments, but {calls}")
    for f, values in claims["switch"].items():
        cases = [int(v) for v in re.findall(r"^\s+i\d+ (-?\d+), label", bodies[f], re.MULTILINE)]
        if sorted(cases) != values:
            raise SystemExit(f"{src.name}: {f} has the cases {cases}")
    claims["at"] = {v: here for v, rows in claims["at"].items() if (here := [r for r in rows if r[0] in bodies])}
    for value, rows in claims["at"].items():
        for f in {f for f, _ in rows}:  # by the memory it touches at all: the offset may be a sum
            if not re.search(r"= load |^\s+store |atomicrmw|cmpxchg|@llvm\.mem|@mem", bodies[f], re.MULTILINE):
                raise SystemExit(f"{src.name}: {f} no longer has an access at {value}")
    for f, rows in claims["mem"].items():
        n = len(re.findall(r"= load |^\s+store ", bodies[f], re.MULTILINE))
        if n != len(rows):
            raise SystemExit(f"{src.name}: {f} has {n} accesses, not {len(rows)}")


def declared(src: Path, target: str, flags: list, tmp: Path, program: str = "a") -> dict:
    """The answers in the source, for one target, and in the optimized code."""
    out = {"const": {}, "args": {}, "mem": {}, "switch": {}, "class": {}, "at": {}}
    lines = answers_in(src.read_text())
    accesses = {f: [a.strip().split() for a in text.split(",")] for kind, f, text in lines if kind == "mem"}
    at = offsets(src, flags, sorted({m for rows in accesses.values() for _, m in rows}), tmp)
    for kind, subject, text in lines:
        if kind == "mem":
            out["mem"][subject] = [(how, *at[m]) for how, m in accesses[subject]]
        elif kind == "const":
            out["const"][subject] = text.split()
        elif kind == "class":
            out["class"][subject] = text.split()
        elif kind == "at":
            out["at"][subject] = sorted(a.strip().split()[::-1] for a in text.split(","))
        elif kind == "uses":
            out.setdefault("places", {})[subject] = text.split()
        elif kind in ("args", "switch"):
            out[kind][subject] = [int(v, 0) for v in text.split()]
        else:
            raise SystemExit(f"{src}: no answers of the kind {kind!r}")
    text, bodies = optimized(tmp)
    survives(src, bodies, out)
    obj.survives(src.name, out.get("places", {}), bodies)
    return out | never_return(text, bodies) | {"strings": literals(text, tmp / program, target)}


def not_returning(said: dict) -> set[str]:
    return {*said["stops"], *(f for f, stops in said["imports"].items() if stops)}


def build(src: Path, target: str, kind: str) -> dict[str, str]:
    """The program and its answers: each file's name under `bin/`, and its hash."""
    windows, objects = target in coff.TARGETS, kind in obj.KINDS
    flags = (coff.TARGETS if windows else TARGETS)[target][0]
    if src.suffix == ".cpp":
        flags = flags + CXX_FLAGS
    compile_flags, link_flags = (obj.KINDS[kind], []) if objects else (coff.KINDS if windows else KINDS)[kind]
    if target == "ppc32":  # -fPIC's code reaches a variable through a cell that no relocation there names
        compile_flags = [f.replace("-fPIC", "-fpic") for f in compile_flags]
    if src.suffix == ".rs":
        link_flags = link_flags + RUST_KINDS[kind][1]
    out = ROOT / "bin" / target / f"{src.stem}.{kind}"
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        compiled(src, target, kind, flags + compile_flags, tmp)
        if windows:
            coff.link(run, linker(), target, kind, tmp)
            said = declared(src, target, flags + compile_flags, tmp)
            truth = coff.answers(run, tmp, target, not_returning(said), never_run(tmp / "a", target)) | said
            shutil.copy(tmp / "a", out)
        elif objects:
            said = declared(src, target, flags + compile_flags, tmp, "a.o")
            nops = never_run(tmp / "a.o", target, obj.layout(readobj, tmp / "a.o"))
            truth = obj.answers(readobj, tmp / "a.o", target, nops, no_code) | said
            # a relocation says which variable, a line which part of it
            for place in said.get("places", {}):
                truth["uses"].pop(place.split("+")[0], None)
            shutil.copy(tmp / "a.o", out)
        else:
            run(linker(), *link_flags, "--emit-relocs", tmp / "a.o", "-o", tmp / "a")
            said = declared(src, target, flags + compile_flags, tmp)
            truth = answers(tmp / "a", tmp / "a.o", target, not_returning(said)) | said
            # as rustc's own `-C strip` leaves it: the compiler's name is in there
            keep = ["--keep-section=.comment"] if src.suffix == ".rs" else []
            run("llvm-strip", "--strip-all", *keep, tmp / "a", "-o", out)
    text = json.dumps(truth, indent=1, sort_keys=True)
    text = re.sub(r"\[\s+([^\[\]{}]*?)\s+\]", lambda m: "[" + re.sub(r"\s+", " ", m[1]) + "]", text)
    said_in = out.with_name(out.name + ".json")
    said_in.write_text(text + "\n")
    out.chmod(0o644)  # nobody runs one
    return {f"{target}/{f.name}": hashlib.sha256(f.read_bytes()).hexdigest() for f in (out, said_in)}


def main() -> None:
    os.environ["LC_ALL"] = "C"
    sources = sorted((ROOT / "src").iterdir())
    linked = [s for s in sources if s.stem != "objects"]
    jobs = [(s, t, k) for s in linked for t in (RUST if s.suffix == ".rs" else TARGETS) for k in KINDS]
    jobs += [(s, t, k) for s in linked if s.suffix != ".rs" for t in coff.TARGETS for k in coff.kinds(s.stem)]
    jobs += [(s, t, k) for s in sources if s.suffix == ".c" for t in obj.TARGETS for k in obj.KINDS]
    with ThreadPoolExecutor() as pool:
        files = {name: sha for built in pool.map(lambda j: build(*j), jobs) for name, sha in built.items()}
    built = {
        "compiler": run("clang", "--version").split("\n")[0],
        "linker": run(linker(), "--version").split(" (")[0],
        "flags": FLAGS,
        "c++": CXX_FLAGS,
        "targets": {t: flags for t, (flags, _) in TARGETS.items()},
        "kinds": KINDS,
        "objects": obj.KINDS,
        "windows": {
            "targets": {t: flags for t, (flags, *_) in coff.TARGETS.items()},
            "kinds": coff.KINDS,
            "linker": coff.LINK,
        },
        "rust": {
            "compiler": run("rustc", "--version").strip(),
            "flags": RUST_FLAGS,
            "targets": RUST,
            "kinds": RUST_KINDS,
        },
        "sha256": files,
    }
    (ROOT / "bin" / "built.json").write_text(json.dumps(built, indent=1) + "\n")
    print(f"{len(jobs)} programs and their answers")


def verify() -> int:
    """Whether `bin/` holds the programs and the answers that `built.json`
    says were built, and no more: how many files don't fit."""
    root = ROOT / "bin"
    said = json.loads((root / "built.json").read_text())["sha256"]
    have = {f"{p.parent.name}/{p.name}": hashlib.sha256(p.read_bytes()).hexdigest() for p in root.glob("*/*")}
    bad = sorted(k for k in said.keys() | have.keys() if said.get(k) != have.get(k))
    for k in bad:
        print(f"{k}: {'not there' if k not in have else 'not in built.json' if k not in said else 'other bytes'}")
    return len(bad)
