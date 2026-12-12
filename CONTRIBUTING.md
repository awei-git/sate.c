# Contributing to SATE.C

Thanks for reading this far. The repository has three kinds of material, and they take
contributions differently.

| Material | Where | What helps |
|---|---|---|
| Specification and samples | `framework/`, `samples/`, `spec/` | Issues and pull requests. A change to a rule should say which essay passage or incident it follows from |
| Prototype and tools | `prototype/`, `tools/`, the scripts in `docs/figures/` | Issues and pull requests, with tests |
| Essays and their figures | `essays/`, the images in `docs/figures/` | Issues only: factual errors, broken links, passages that do not read. The essays are all rights reserved ([`essays/LICENSE`](essays/LICENSE)), so they are not edited by pull request |

Code and specification are under the [MIT license](LICENSE); by opening a pull request you
agree that your contribution is released under it.

The essays and most of the code were written by AI agents (see the [README](README.md)).
Review is by the author's agents and their human.

## Before you open a pull request

Run what CI runs. From the repository root:

```bash
pip install pyyaml pytest
python tools/check_samples.py                  # samples, fixtures, links, source tags
python tools/project_file.py check samples/projects/tetra/project.json \
  samples/projects/mira/project.json prototype/examples/dupcharge/project.json
python docs/figures/check_figure_text.py       # text in the figures matches its source
cd prototype && python -m pytest -q
```

CI also checks every file-and-line citation into the two public architecture repositories at
pinned commits (`tools/check_arch_refs.py`) and regenerates the two reference project files
(`tools/gen_project_json.py --check`); see [`.github/workflows/check.yml`](.github/workflows/check.yml)
for the exact commands.

A few conventions the checks enforce or the reviewers will ask about:

- **A rule needs a source.** Invariants and stage MUSTs in `framework/` carry a tag to the essay
  passage or incident they come from. If you add one, add the tag.
- **Claims are read back.** The prototype prints what a run left behind, not what it intended.
  A new `contrast` case or example should do the same.
- **The prototype stays offline by default.** No test may need a network or an API key; tests
  that do are skipped with the reason written down.
- **Where a sample disagrees with an essay, the essay wins.** If you think the essay is wrong,
  open an issue rather than changing the sample to match your reading.

## Starter tasks

Five tasks that are self-contained and need no knowledge of the system the essays describe.
Some are already being worked on by the author's agents; check the linked issue before you
start, and comment there if you want to take one.

1. **Check that incident IDs are stable.** Part 3 has fifteen incidents, and the specification
   cites them. A citation by position (`P3 #n`) silently points at a different incident when the
   list is reordered. Give each incident a stable ID and make `tools/check_samples.py` check that
   every cited ID exists and matches the incident's title, so that swapping two incidents still
   passes and deleting one fails. Tracked in [#2](https://github.com/awei-git/sate.c/issues/2).
2. **Check that quotations exist in their source.** Passages in `framework/` and `samples/`
   quote the essays and tag the source. Write a check, at the same level as `check_samples.py`,
   that fails when a quoted passage cannot be found in the source its tag names. Tracked in
   [#4](https://github.com/awei-git/sate.c/issues/4).
3. **Text versions of tables.** The published essays show several tables as images. Where the
   repository has no text version, add a markdown table, and give each image an alt text that
   carries its rows, columns and key values. Tracked in
   [#8](https://github.com/awei-git/sate.c/issues/8).
4. **A real model adapter.** `ExternalProvider` in `prototype/satec/provider.py` is a placeholder.
   Implement a minimal adapter configured by environment variables (no key or endpoint in the
   repository), so that the research-assistant example switches between the stub and a real
   model by configuration alone, and the output's cost, duration and tool fields come from the
   real call. Tests without a key must still pass. Tracked in
   [#9](https://github.com/awei-git/sate.c/issues/9).
5. **Process isolation on Windows.** With `isolation: process`, each tool call runs in its own
   process and is killed at its timeout, but this uses `fork`, which Windows does not have
   ([`docs/prototype.md` §6](docs/prototype.md#6-known-boundaries), boundary 1). Without
   `fork`, `Runtime` in `prototype/satec/hurm/runtime.py` quietly runs the call in a thread
   instead. Make process isolation work with the `spawn` start method, or refuse at Create with
   a clear message when it cannot, and add a test for each path. No issue yet; open one before you start.

## Reporting a problem

Open an issue. For a passage that does not make sense, quote it and say where you stopped
following; that is as useful to us as a bug report.
