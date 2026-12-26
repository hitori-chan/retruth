# retruth

A test suite for two command lines that answer questions about a binary:
[rda](https://github.com/hitori-chan/rda), which asks IDA, and
[gd](https://github.com/hitori-chan/gd), which asks Ghidra. It asks them
about programs whose answers are known: which functions there are, who
calls them, who uses a variable or a constant, what a call passes, which
members a function reads. It tests these answers, not how decompiled C
reads, and doesn't compare the two tools.

## Use

```
git clone https://github.com/hitori-chan/retruth && cd retruth
python -m retruth run rda              # every program
python -m retruth run gd x64/ so       # those whose TARGET/PROGRAM has one of these
python -m retruth run gd -j 2          # two at once; else as many as fit in 16 GB
RDA=/path/to/rda python -m retruth run rda
```

It needs Python 3.11 or later, with no packages, and the tool it asks:
`rda` with IDA, or `gd` with Ghidra, on the `PATH` or named by `RDA` or
`GD`. All of them take rda some two minutes, with the temporary directory
(`TMPDIR`) in memory: on a disk, several times that.

The small programs leave out what real ones have: cold parts, a C runtime,
thousands of functions. For those, `real` takes the symbols away from a
program and compares the functions a tool finds with them:

```
python -m retruth real rda a.out                    # an ELF file that has its symbols
python -m retruth real gd /usr/bin/find find.debug  # one that has them in a debug file
```

It needs LLVM's tools. Such a program is for your own use: neither it nor
its answers go into this repository.

A run works in temporary directories of its own, never in your databases
or projects, and deletes them at the end. Each wrong answer is a line; the
exit code is 1 if there is one that `known/` doesn't list, or one it lists
that is now right. A tool that fails is wrong too.

## Where the answers come from

Never from rda or gd. `python -m retruth build` compiles each program in
`src/` for each target (`x64`, `x86`, `arm64`, `arm`, `thumb`, `riscv64`,
`mips`, `ppc64le`, `ppc32`) as a library with an unwind table (`.so`) and a
program without one (`.exe`, also ELF), takes the answers from that build,
and only then strips it. Windows' targets (`win64`, `win32`, `winarm64`:
`retruth/coff.py`) are a library that imports (`.dll`) and a program
(`.exe`); a PE file keeps no symbols and no relocations of its calls, so
theirs come from the object file and the linker's map:

| Question | Answer from |
|---|---|
| `function`: where each starts and how long it is, and that there are no others | the symbols |
| `calls`: every site that calls a function, and no other | the linker's relocations |
| `uses`: every function that uses a variable, and no other | the same; a place in one, by a name and an offset, a `//?` line |
| `gaps`: no code is outside every function, but for padding | the symbols |
| `stops`: each function that never returns, and no other | the compiler's optimized code, which has a return or none |
| `const`: the functions that have a constant | a `//?` line |
| `string`: each literal is a string of its own, and nothing else is one there | the compiler's optimized code; where it is, the build |
| `args`: what the one call of a function passes | a `//?` line |
| `switch`: every case of a switch, and no other | a `//?` line |
| `class`: each class with its direct bases, and no other | a `//?` line |
| `slots`: where each slot of a class's vtables is, and the function it holds | the symbols and the linker's relocations |
| `at`: the functions that read or write an offset from any pointer, and no other | a `//?` line |
| `mem`: each member a function reads or writes, its offset and size | a `//?` line, and `offsetof` for the target |

x64, arm64 and riscv64 also have each C program as object files, whose
relocations nothing has resolved (`retruth/obj.py`): `.o`, with functions
and variables side by side as in a firmware's, and `.pic.o`, each in a
section of its own as in a library's, with other files' variables through
the GOT. They keep their symbols, which their relocations need. `objects.c`
has what only they have, and is built as nothing else. Each section starts
at 0 there, so the answers give each an address of its own, and a tool's
addresses are converted to those by the section's name.

One more question is about an address that isn't there: a tool must refuse
it, by its number, and not give an empty answer.

A `//?` line stands beside the function it is about:

```c
//? mem pick: read dev.in[2].b[1], read dev.in[*].c
//? const 0x12345: far
//? at 0x804: read rmw, write rmw
//? args many: 0x11 0x22 0x33
//? switch kind: 0 1 2 3
//? uses other+0x40: field_of_it
```

The build stops if the compiler removed what a line speaks of. A function
with a `mem` line uses no global variable.

A `uses` line without a function says that nobody uses that place.

The programs and their answers are in `bin/`, with the compiler, the
flags and each file's hash in `bin/built.json`. Building needs Clang,
LLVM's tools, lld (Rust's will do, `lld-link` with it), and Rust with
its x86-64 and arm64 Linux targets. The same bytes come out with the
versions `built.json` names; `python -m retruth verify` checks the
files against it.

`strings.rs` is there for its literals, which have no NUL between them. It
is built for x64 and arm64 alone.

## Known gaps

`known/rda.toml` and `known/gd.toml` list what a tool gets wrong for now:

```toml
"ppc64le/library.* const *" = "9.5: a constant two instructions make"
```

A key is a question as a `WRONG` line has it; `*` is any text. A gap needs
a reason and the version of IDA or Ghidra it was seen with. Name the
question as closely as you can, several names as `calls get|put`: a pattern
hides all it matches.

## Layout

| | |
|---|---|
| `src/` | the programs' sources |
| `retruth/build.py` | the targets, the build and its answers |
| `retruth/coff.py` | the same for Windows |
| `retruth/obj.py` | the same for object files |
| `retruth/tools.py` | rda and gd as one; every difference between them |
| `retruth/check.py` | the questions |
| `retruth/real.py` | a real program's functions |

## License

[GPL-3.0](LICENSE) or later. retruth is an independent project, not
affiliated with Hex-Rays or the NSA.
