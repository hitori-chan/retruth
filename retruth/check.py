"""Asks a tool about a program, and compares what it says with the answers."""

from collections import Counter

from .tools import Tool, ToolError

NOWHERE = 0x7EEE0000  # in none of the programs


def check(tool: Tool, truth: dict):
    """(question, what is wrong or None) for each question there is."""
    lo, hi = truth["text"]
    functions = {n: (at, size) for n, (at, size, _) in truth["functions"].items()}

    def holder(address: int) -> str:
        return next((n for n, (a, size) in functions.items() if a <= address < a + size), hex(address))

    def stub(address: int) -> bool:  # the linker's code between functions
        return any(a <= address < a + size for a, size in truth["stubs"])

    def differ(want, got) -> str | None:
        want, got = Counter(want), Counter(got)
        missing, extra = sorted((want - got).elements()), sorted((got - want).elements())
        parts = [
            f"{what} {', '.join(map(str, rows))}" for what, rows in (("missing", missing), ("extra", extra)) if rows
        ]
        return "; ".join(parts) or None

    def ask(question, answer):
        try:
            return question, answer()
        except ToolError as e:
            return question, f"refused: {e}"

    try:
        found, stopping = tool.functions(), tool.stops()
    except ToolError as e:
        yield "functions", f"refused: {e}"
        return
    for name, (at, size, no_code) in truth["functions"].items():
        got = found.get(at)
        wrong = "missing" if got is None else f"{got} bytes, not {size}"
        # with what is no code of it or without, and without the padding before that
        right = got is not None and size - no_code - 4 < got <= size
        yield f"function {name}", None if right else wrong
    mine = {at for at, _ in functions.values()}
    extra = [hex(a) for a in found if lo <= a < hi and a not in mine and not stub(a)]
    yield "function (no others)", f"extra {', '.join(extra)}" if extra else None

    stops = {holder(a) for a in stopping if lo <= a < hi and not stub(a)}
    for name in truth["stops"]:
        yield f"stops {name}", None if name in stops else "said to return"
    extra = sorted(stops - set(truth["stops"]))
    yield "stops (no others)", f"extra {', '.join(extra)}" if extra else None
    for name, never in truth["imports"].items():

        def stops_import(name=name, never=never):
            got = tool.import_stops(name)
            return None if got == never else f"said {'never to' if got else 'to'} return"

        yield ask(f"stops {name}", stops_import)

    def gaps():
        return differ([], [_loc(a, functions) for a in tool.gaps() if lo <= a < hi and not stub(a)])

    def nowhere():
        try:
            return f"an answer: {tool.refs(NOWHERE)}"
        except ToolError as e:  # for the address, which it names, and not for a failure of its own
            return None if tool.at(NOWHERE)[2:] in str(e).lower() else f"refused: {e}"

    yield ask("gaps", gaps)
    yield "an address that isn't there", nowhere()

    for name, sites in truth["calls"].items():

        def calls(name=name, sites=sites):
            # a relocation is inside the instruction it is for, or on it
            where = functions[name][0] if name in functions else name  # another file's
            got = [a for a in tool.refs(where) if lo <= a < hi and not stub(a)]
            got = {next((s for s in sites if 0 <= s - a < 8), a) for a in got}
            through = truth["through"].get(name, [])
            # its own loop to its start is no call, and has no relocation
            got = {a for a in got if a in sites or holder(a) not in (*through, name)}
            return differ([_loc(s, functions) for s in sites], [_loc(a, functions) for a in got])

        yield ask(f"calls {name}", calls)
    for name, users in truth["uses"].items():
        at = truth["data"][name][0]
        yield ask(
            f"uses {name}", lambda at=at, users=users: differ(users, {holder(a) for a in tool.refs(at) if lo <= a < hi})
        )
    for place, users in truth.get("places", {}).items():
        yield ask(
            f"uses {place}", lambda p=place, u=users: differ(u, {holder(a) for a in tool.refs(p) if lo <= a < hi})
        )
    for value, users in truth["const"].items():
        yield ask(
            f"const {value}", lambda v=value, u=users: differ(u, {holder(a) for a in tool.const(v) if lo <= a < hi})
        )
    for name, values in truth["args"].items():

        def args(name=name, values=values):
            got = tool.args(functions[name][0])
            return None if [[_int(a) for a in row] for row in got] == [values] else f"got {got}"

        yield ask(f"args {name}", args)
    for name, values in truth["switch"].items():

        def switch(name=name, values=values):
            asked = [*values, max(values) + 1, 0x7777]
            return differ(values, [v for v in asked if tool.has_case(functions[name][0], v)])

        yield ask(f"switch {name}", switch)
    for value, rows in truth["at"].items():

        def at(value=value, rows=rows):
            got = {(holder(a), how) for how, a in tool.touching(value) if lo <= a < hi}
            return differ([f"{how} {f}" for f, how in rows], [f"{how} {f}" for f, how in got])

        yield ask(f"at {value}", at)
    if truth["strings"]:
        yield from strings(tool, truth["strings"])
    if truth["class"]:
        yield from classes(tool, truth)
    for name, rows in truth["mem"].items():

        def mem(name=name, rows=rows):
            text = "{} {:#x} ({} bytes)".format
            return differ([text(*r) for r in rows], [text(*r) for r in tool.accesses(functions[name][0])])

        yield ask(f"mem {name}", mem)


def strings(tool: Tool, literals: dict):
    """Each literal is a string of its own, and no string starts inside one
    or runs into one."""
    try:
        found = tool.strings()
    except ToolError as e:
        yield "string (no others)", f"refused: {e}"
        return
    for text, at in literals.items():
        got = found.get(at)
        yield f"string {text!r}", None if got == text else "missing" if got is None else f"got {got!r}"
    spans = [(at, at + len(text.encode())) for text, at in literals.items()]
    extra = [
        f"{at:#x} {text!r}"
        for at, text in sorted(found.items())
        if at not in literals.values() and any(at < end and start < at + len(text.encode()) for start, end in spans)
    ]
    yield "string (no others)", f"extra {', '.join(extra)}" if extra else None


def classes(tool: Tool, truth: dict):
    """What the type information says: the program's classes and no others,
    the direct bases of each, and every slot of its vtables."""
    try:
        found = tool.classes()
    except ToolError as e:
        yield "class (no others)", f"refused: {e}"
        return
    extra = sorted(set(found) - set(truth["class"]) - set(truth["vtables"]))
    yield "class (no others)", f"extra {', '.join(extra)}" if extra else None
    for name, bases in truth["class"].items():
        got = found.get(name)
        yield f"class {name}", None if got == bases else "missing" if got is None else f"bases {got}, not {bases}"
        want = [tuple(s) for s in truth["vtables"].get(name, [])]
        if not want:
            continue  # abstract: the compiler made none
        try:
            got = tool.slots(name)
            # a tool may say what a slot holds by name alone
            wrong = [f"{at:#x}" for at, f in want if at not in got or got[at] not in (None, f)]
            wrong += [f"extra {at:#x}" for at in got if at not in dict(want)]
        except ToolError as e:
            wrong = [f"refused: {e}"]
        yield f"slots {name}", ", ".join(wrong) or None


def _loc(address: int, functions: dict) -> str:
    for name, (at, size) in functions.items():
        if at <= address < at + size:
            return f"{name}+{address - at:#x}"
    return hex(address)


def _int(text: str):
    try:
        return int(text, 0)
    except ValueError:
        return text
