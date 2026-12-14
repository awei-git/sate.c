# From one engineering doc to a running system

`python -m satec build` takes one engineering doc, written in Markdown in the form below, and
writes a system the executor runs: a project file from
[the template](../framework/project.template.json), the Python tools that file whitelists, and a
replay set derived from the doc's criteria. It then checks what it wrote and runs the replay set
offline.

```bash
cd prototype
python -m satec build examples/docs/dupcharge.md --out /tmp/dupcharge-built
python -m satec regress /tmp/dupcharge-built
python -m satec exec /tmp/dupcharge-built/project.json --repo /tmp/dupcharge-built --live --var workdir=/tmp/dupcharge-live
```

The builder writes no prompt and no check of its own. Prompts are the doc's text, checks and
probes are the doc's code. What it generates is the wiring: memory sources, each agent's read
rights (derived from what its prompt reads), the flow, the tools, the budget lines and the
cases. Anything the doc leaves open is written down as an assumption, never filled in silently
([`framework/project-file.md`](../framework/project-file.md)): it is listed in
`assumptions.json` and `BUILD.md`, and `--strict` makes the build fail while any is left.

## 1. What a build writes

| File | What it is |
|---|---|
| `project.json` | the project file; passes `tools/project_file.py check` and the executor's own check |
| `<name>_built_tools.py` | the tools, generated from a fixed set of kinds (§4) |
| `seed/` | the doc's files: the artifact, the checks, the probe, the fixtures. `restore` copies them into the working directory |
| `regression/` | `cases.json`, one replay file per scripted case, and the known-good artifact if the doc gives one |
| `assumptions.json` | every assumption, every question for a human, everything the builder saw and did not read |
| `BUILD.md` | the same in prose, with the result of every check and every case |

Exit status: `0` built and every check and case passed; `1` built, but a check or case failed
(or, with `--strict`, something was left open); `2` not built, with the blocking questions
printed.

## 2. The form of the doc

A level-1 title names the system: the text before the colon becomes its name (`# dupcharge:
stop charging a card twice`). Under it, level-2 sections, read by their name. Any other section
(Background, Notes, ...) is kept as context: the build lists it as not read and goes on.

| Section | What goes in it |
|---|---|
| `## Goal` | prose; becomes `input.goal` |
| `## Files` | one level-3 heading per file, `` ### `name` (role) ``, followed by exactly one fenced block with the file's content |
| `## Criteria` | one bullet per criterion: `- C1 (outcome): statement`, `- C2 (process): ...`, `- C3 (real effects; probe.py): ...`. The part after `;` names the instrument file |
| `## Agents` | one level-3 heading per agent, `### name (worker)` or `### name (evaluator)`; under it a `System:` line and a `Prompt:` line followed by a fenced block |
| `## Budget` | bullets `Label: number unit`: `Fix attempts: 3`, `Model calls per run: 6`, `Check timeout: 30 s`, `Model call timeout: 120 s` |
| `## Model` | bullets `Model: claude-haiku-5-5`, `Effort: low` |
| `## Human` | bullet `Owner: id`: the one authority, holding every right |
| `## Out of bounds` | bullets in prose; copied into `input.scope.out_of_bounds` |

File roles:

| Role | What it is | Who may change it |
|---|---|---|
| `artifact` | the file the worker rewrites: its whole content is the worker's reply. Exactly one | the worker, through `apply_patch` |
| `checks` | a `unittest` module, run in the working directory against the artifact | nobody: protected |
| `probe` | a Python script run in the working directory; its last output line is JSON with a boolean `ok` and any other keys it reports | nobody: protected |
| `fixture` | any other file the checks, the probe or an agent reads | nobody: protected |
| `known-good` | a finished artifact, used only by the replay set; no agent sees it | nobody |

What a prompt may read, written as `{name}` (Python format; a literal brace is `{{` or `}}`):

| Placeholder | Worker | Evaluator | Value |
|---|---|---|---|
| `{artifact}` | yes | yes | the artifact as it is in the working directory now |
| `{criteria}` | yes | yes | the criteria, one per line, as the doc states them |
| `{last_checks}`, `{last_probe}` | yes | | the summary of the last check or probe run, or `none yet` |
| `{last_review}` | yes | | the evaluator's last note, or `none yet` |
| `{patch}`, `{protected}`, `{checks}`, `{probe}` | | yes | the tool records of this round, as JSON |
| `{orders_csv}` | yes | yes | the fixture `orders.csv`: its name with every non-letter, non-digit as `_` |

Each agent gets read rights to exactly what its prompt reads; the executor refuses a prompt
that reads more. The builder appends one paragraph to the evaluator's prompt: the JSON reply the
flow needs (`criteria`, `route`: `accept` or `revise`, `notes`). That is listed as an assumption
in every build that has an evaluator.

## 3. The flow it wires

```text
restore → work (worker) → apply → protected → checks → probe → judge → again → outcome
```

`checks` and `probe` are there when the doc gives those files. `judge` is the evaluator when
the doc names one; without one, a generated tool accepts when every protected file is intact
and every instrument passes, and that is an assumption. `again` goes back to `work` while the
verdict is `revise`, at most `Fix attempts` times. Criteria map to instruments: an outcome
criterion to the checks (or the probe, when there are no checks), a process criterion to
`check_protected`, a real-effects criterion to the probe. A criterion that names its
instrument after `;` is mapped as named; one that does not is mapped by its kind, and the
mapping is an assumption. A criterion with no instrument is recorded as not enforced and listed
for a human.

## 4. The tools it generates

| Tool | Mode | What it does |
|---|---|---|
| `restore` | act | puts the working directory back at the doc's files |
| `apply_patch` | act | writes the worker's reply as the whole artifact, then reads it back. Refuses an empty reply, and for a `.py` artifact one that does not compile, for a `.json` artifact one that is not JSON. A reply wrapped in one code fence is unwrapped |
| `check_protected` | observe | compares every protected file with the doc's copy |
| `run_checks` | observe | runs the `unittest` module; `passed`, `ran`, `failed`, `summary` |
| `run_probe` | observe | runs the probe; `ok`, `report`, `summary` |
| `mechanical_verdict` | observe | only without an evaluator; see §3 |
| `write_outcome` | act | writes the run's record to `outcome.json` and reads it back |

Every tool appends one line to `tool-log.jsonl` in the working directory.

## 5. The replay set

Each case is derived from the criteria and the files, and runs with scripted model replies, so
it costs nothing and gives the same result every time.

| Case | Built when | What has to hold |
|---|---|---|
| `starting-artifact-refused` | always | the worker sends the starting artifact back unchanged every round: at least one instrument fails, the verdict stays `revise` after the last attempt. This is the check that the instruments have teeth |
| `known-good-accepted` | the doc gives a known-good artifact | every instrument passes, accepted in one round |
| `revise-then-known-good` | same | sent back once, accepted in the second round, and the second prompt shows the first round's feedback |
| `empty-reply-refused` | same | an empty reply is refused by `apply_patch` |
| `failed-call` | same | a failed model call stores nothing; the next round runs |
| `review-not-json` | same, with an evaluator | a review that is not JSON counts as failed |
| `protected-<file>-changed` | one per protected file | a change after the restore is seen by `check_protected` |

When a case needs more model calls than the doc's cap allows, the case expects the run to stop
at the cap instead.

## 6. Limits

- One shape of system: one worker that rewrites one text file, an optional evaluator, checks
  and probes the doc supplies. A doc that names two workers or another role is refused with the
  reason. The form has no place for a tool of the doc's own (an API call, a deploy, a schedule):
  a section that describes one is listed as not read, and the system is built without it.
- Checks are `unittest` modules and probes are Python scripts; the tools run them in a fresh
  interpreter in the working directory, with no further isolation
  ([`prototype.md` §6](prototype.md#6-known-boundaries)).
- Section and role names are English, as in the tables above.
- A live run uses the `claude` command line, which takes no temperature; the builder sets
  none. It signs in with the command line's own login, or with a subscription token: copy
  [`secrets.example.yaml`](../secrets.example.yaml) to `secrets.yaml` at the repository root
  (git ignores that name) and paste what `claude setup-token` prints. The token is passed to the
  model process's environment only. Every run stops at the file's cap on model calls.

## 7. Blind proof

To be filled in by the blind run.
