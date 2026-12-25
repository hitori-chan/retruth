"""Windows programs and their answers.

A PE file keeps no symbols and no relocations of its calls, stripped or not.
The object file has them, each function and variable in a section of its own,
and the linker's map says where it put each.
"""

import re
import struct
from pathlib import Path

UNWIND = ["-funwind-tables"]  # a 64-bit program always has one: its ABI says so
# Each target's Clang flags, and its relocations for a call, and for an address
# in the data.
TARGETS = {
    "win64": (["--target=x86_64-pc-windows-msvc", *UNWIND], {4}, {1}),
    "win32": (["--target=i686-pc-windows-msvc"], {0x14}, {6}),
    "winarm64": (
        ["--target=aarch64-pc-windows-msvc", *UNWIND, "-mllvm", "-aarch64-min-jump-table-entries=4"],
        {3},
        {14},
    ),
}
KINDS = {
    # as programs come: a library that imports and exports, and a program that
    # says nothing of where its addresses are, but on ARM64, which wants that
    "dll": (["-DIMPORTS"], ["/dll", "/noentry", "/export:start"]),
    "exe": (["-U__PIC__"], ["/entry:start", "/subsystem:console"]),
}


def kinds(program: str) -> list[str]:
    """`offsets` is a library for the calls of `memcpy` and the like in it,
    which are no other on Windows."""
    return ["exe"] if program == "offsets" else list(KINDS)


LINK = ["/nologo", "/nodefaultlib", "/debug:none", "/opt:noref,noicf", "/Brepro"]
MACHINE = {"win64": "i386:x86-64", "win32": "i386", "winarm64": "arm64"}
THUNK = {"win64": 6, "win32": 6, "winarm64": 12}  # the linker's jump to an import, in bytes


class Object:
    """An object file: its symbols, each (section's number, offset in it),
    and each section's name, size and relocations (offset, type, symbol)."""

    def __init__(self, path: Path):
        b = path.read_bytes()
        _, n, _, symbols, count, optional, _ = struct.unpack_from("<HHIIIHH", b)
        text = symbols + 18 * count

        def string(at: int) -> str:
            return b[text + at : b.index(b"\0", text + at)].decode()

        names = {}
        self.symbols = {}
        i = 0
        while i < count:
            raw, value, section, _, kind, more = struct.unpack_from("<8sIhHBB", b, symbols + 18 * i)
            zero, at = struct.unpack("<II", raw)
            names[i] = raw.rstrip(b"\0").decode() if zero else string(at)
            if section >= 0 and kind in (2, 3):  # external, static
                self.symbols[names[i]] = (section, value)
            i += 1 + more
        self.sections = {}
        for k in range(n):
            raw, _, _, size, _, relocs, _, many, _, flags = struct.unpack_from(
                "<8sIIIIIIHHI", b, 20 + optional + 40 * k
            )
            rows = [struct.unpack_from("<IIH", b, relocs + 10 * r) for r in range(many)]
            name = raw.rstrip(b"\0").decode()
            self.sections[k + 1] = (name, size, flags, [(at, kind, names[s]) for at, s, kind in rows])

    def imports(self) -> list[str]:
        return [n.removeprefix("__imp_") for n, (s, _) in self.symbols.items() if not s and n.startswith("__imp_")]


def link(run, linker: str, target: str, kind: str, tmp: Path) -> None:
    """`a` from `a.o`, and `a.map`."""
    files = [tmp / "a.o"]
    imports = Object(tmp / "a.o").imports()
    if imports:
        named = [n.removeprefix("_") if target == "win32" else n for n in imports]
        (tmp / "a.def").write_text("\n".join(["LIBRARY other.dll", "EXPORTS", *named]) + "\n")
        run("llvm-dlltool", "-m", MACHINE[target], "-d", tmp / "a.def", "-l", tmp / "a.lib")
        files.append(tmp / "a.lib")
    fixed = ["/fixed"] if kind == "exe" and target != "winarm64" else []
    run(
        Path(linker).with_name("lld-link"),
        *LINK,
        *KINDS[kind][1],
        *fixed,
        f"/map:{tmp / 'a.map'}",
        f"/out:{tmp / 'a'}",
        *files,
    )


def sections(pe: Path) -> list[tuple[str, int, bytes]]:
    """Each section's name, address and bytes."""
    b = pe.read_bytes()
    at = struct.unpack_from("<I", b, 0x3C)[0] + 4
    n, optional = struct.unpack_from("<2xH12xH", b, at)
    head = at + 20
    base = struct.unpack_from("<Q", b, head + 24)[0]
    if struct.unpack_from("<H", b, head)[0] == 0x10B:  # 32 bits
        base = struct.unpack_from("<I", b, head + 28)[0]
    out = []
    for k in range(n):
        name, size, rva, raw, start = struct.unpack_from("<8sIIII", b, head + optional + 40 * k)
        out.append((name.rstrip(b"\0").decode(), base + rva, b[start : start + min(raw, size)]))
    return [("", base, b""), *out]


def dead_traps(code: bytes, relocs: list, never: set[str], target: str) -> int:
    """How many bytes of an ARM64 function are the `brk #1` Clang puts after a
    call that never returns, which nothing runs."""
    if target != "winarm64":
        return 0
    n = 0
    for at in range(4, len(code), 4):
        before, word = struct.unpack_from("<II", code, at - 4)
        if word != 0xD4200020 or not (before >> 26 == 0x25 or before & 0xFFFFFC1F == 0xD63F0000):  # bl, blr
            continue
        called = [s for where, kind, s in relocs if where < at and (kind == 3 or s.startswith("__imp_"))]
        n += 4 * bool(called and called[-1].removeprefix("__imp_") in never)
    return n


def answers(run, tmp: Path, target: str, never: set[str], nops: dict[int, int]) -> dict:
    """What the object file and the map say, as `build.answers` says it. Those
    named in `never` don't return, and nothing runs the `nops`."""
    _, call_types, address_types = TARGETS[target]
    obj, pe = Object(tmp / "a.o"), sections(tmp / "a")
    text = next((at, at + len(code)) for name, at, code in pe if name == ".text")
    rows = re.findall(r"^ \d{4}:[0-9a-f]{8} +(\S+) +([0-9a-f]{16}) +(.*)$", (tmp / "a.map").read_text(), re.MULTILINE)
    mapped = {name: int(at, 16) for name, at, _ in rows}

    def plain(name: str) -> str:  # 32 bits: C's names have a `_` before them
        return name.removeprefix("_") if target == "win32" else name

    functions, data, tables, home = {}, {}, {}, {}
    for name, (section, offset) in obj.symbols.items():
        if not section or name not in mapped:
            continue
        _, size, flags, _ = obj.sections[section]
        if flags & 0x20:  # code
            functions[plain(name)] = (mapped[name], size)
            home[section] = plain(name)
        elif name.startswith("??_7") and "type_info" not in name:
            tables[name] = (section, mapped[name] - offset)
        elif not name.startswith(("??", ".", "__imp_", "__unnamed")):
            data[plain(name)] = (mapped[name], size)
            home[section] = plain(name)
    calls, uses = {f: [] for f in functions}, {v: set() for v in data}
    held = {f: set() for f in functions}  # the variables with its address
    for section, (_, _, _, relocs) in obj.sections.items():
        holder = home.get(section)
        for at, kind, symbol in relocs:
            symbol = plain(symbol)
            if holder in functions and symbol in functions and kind in call_types:
                calls[symbol].append(functions[holder][0] + at)
            elif holder in functions and symbol in data:
                uses[symbol].add(holder)
            elif holder in data and symbol in functions:
                held[symbol].add(holder)
    through = {f: sorted(set().union(*(uses[v] for v in vs))) for f, vs in held.items() if vs}
    file = {name: (at, code) for name, at, code in pe}[".text"]
    relocs_of = {home[s]: sorted(r[3]) for s, r in obj.sections.items() if home.get(s) in functions}

    def unrun(name: str, at: int, size: int) -> int:
        code = file[1][at - file[0] :][:size]
        aligned = sum(n for a, n in nops.items() if at <= a < at + size)
        return aligned + dead_traps(code, relocs_of[name], never, target)

    mine = {at for at, _ in functions.values()}
    others = {at for at in mapped.values() if text[0] <= at < text[1] and at not in mine}  # the linker's
    vtables = {}
    for name, (section, start) in tables.items():
        # "const io::File::`vftable'{for `Reader'}"
        owner = run("llvm-undname", name).strip().split("\n")[-1].removeprefix("const ").split("::`vftable'")[0]
        rows = [(at, plain(s)) for at, k, s in obj.sections[section][3] if k in address_types]
        slots = [(start + at, functions[s][0]) for at, s in rows if s in functions]
        vtables[owner] = sorted([*vtables.get(owner, []), *slots])
    return {
        "base": pe[0][1],
        "vtables": vtables,
        "text": list(text),
        "functions": {n: (at, size, unrun(n, at, size)) for n, (at, size) in functions.items()},
        "stubs": sorted((at, THUNK[target]) for at in others),
        "data": data,
        "calls": {f: sorted(set(at)) for f, at in calls.items()},
        "through": {f: fs for f, fs in through.items() if fs},
        "uses": {v: sorted(fs) for v, fs in uses.items()},
    }
