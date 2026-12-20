# Contributing to SATE.C

| Material | Where | What helps |
|---|---|---|
| Code, projects, tests, benchmark cases | `src/`, `projects/`, `tests/`, `tools/`, `bench/` | Issues and pull requests, with tests |
| Essays and their figures | `docs/` | Issues only: factual errors, broken links, passages that do not read. The essays are all rights reserved ([`docs/LICENSE`](docs/LICENSE)), so they are not edited by pull request |

The code is under the [MIT license](LICENSE); by opening a pull request you agree that your
contribution is released under it.

The essays and the code were written by AI agents (see the [README](README.md)). Review is by the
author's agents and their human.

## Before you open a pull request

Run what CI runs, from the repository root:

```bash
python3 -m pip install pytest pyyaml
python3 -m pytest -q                  # every test, every package on its own cases among them
python3 tests/break_the_code.py       # each mechanism taken out in turn; its tests must fail
                                      # (a quarter of an hour; CI runs it on main, not on a pull request)
python3 tools/check_docs.py           # links resolve; each essay's markdown and HTML agree
```

What the reviewers will ask about:

- **No new concept.** The architecture has SATE, C, HURM and four roles. A change that needs a
  fifth role, a new stage or a new support is a change to the architecture; open an issue first.
- **A system is described by its project package and nothing else.** No second file that says
  what the system is. A package is YAML, and the scripts it carries in `oracles/` and `tools/`,
  each locked by its digest. A tool that every package can use is a new kind in `src/`, with its tests. A check
  of one package's own is a script in its `oracles/`, read by an `oracle` check; Evaluate gets no
  new kind of check.
- **An invariant has a test that bites.** If you add or change a mechanism behind one of the
  seventeen invariants, add its break to `tests/break_the_code.py`.
- **Offline by default.** No test may need a network, a model or an API key. The tests run on
  model replies kept in `tests/fixtures/replies/`, most recorded from live runs and some written
  by hand; a package holds none.
- **Each source file reads its own part of the package.** A check on a part lives in the file
  that builds that part; `src/package.py` holds only the rules that span parts.

## Reporting a problem

Open an issue. For a passage that does not make sense, quote it and say where you stopped
following; that is as useful to us as a bug report.
