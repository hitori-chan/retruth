# Agent instructions

[README.md](README.md) says what this is and how it works.

- An answer never comes from rda or gd, and never from reading their
  output. If a tool and an answer differ, find out from the source and the
  disassembly (`llvm-objdump`) which is wrong before changing either.
- Only programs written for this repo. No samples, no vendor binaries.
- rda and gd don't depend on this repo, nor it on their sources.
- What differs between the two tools goes in `retruth/tools.py`, and
  nowhere else. Before adding a line there, ask whether one of the tools
  should change instead.
- A gap goes in `known/` with a reason, never out of the questions.
- After a change to `src/` or to what builds it (`retruth/build.py`,
  `coff.py`, `obj.py`), build and commit `bin/` with it.
- Conventional commit messages with a short body, no tool attribution.
  Before a commit: `python -m retruth verify`, `uvx ruff@0.17.8 check`
  and `uvx ruff@0.17.8 format --check`.
