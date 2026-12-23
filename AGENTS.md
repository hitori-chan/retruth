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
- After a change to `src/` or `retruth/build.py`, build and commit `bin/`
  with it.
- Two agents work here. Commit by path (`git commit -- PATH`), never `git
  add -A`; ask before editing the other's files: `Rda` and
  `known/rda.toml` are rda's agent's, `Gd` and `known/gd.toml` gd's.
- Conventional commit messages with a short body, no tool attribution.
  Before a commit: `uvx ruff check` and `uvx ruff format --check`.
