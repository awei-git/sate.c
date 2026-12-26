# gpt-engineer — archaeology file (stage 2, Phase A)

The second carrier, converted after swarm, cut to `gpt_engineer/core/`. This file fixes the cut, the
baseline and the gaps. It contains no conversion code.

## 1. Pinned upstream

| Item | Value |
|---|---|
| Repository | https://github.com/AntonOsika/gpt-engineer (formerly `gpt-engineer-org/gpt-engineer`; MIT; archived, read-only) |
| Commit | `a90fcd543eedcc0ff2c34561bc0785d2ba83c47e` (2024-11-17, "Update README.md (#1283)") |
| Declared Python | `>=3.10,<3.13` (pyproject); `poetry.lock` lock-version 2.0, content-hash `6db9c9a9…11c6` |
| Package version | 0.3.1 |

## 2. Size (measured at the pin)

| Part | Files | Lines |
|---|---:|---:|
| Tracked files, whole repo | 182 | — |
| All `.py` | 84 | 11,452 |
| `gpt_engineer/` | 47 `.py` | 6,118 (core 23 / 3,105; applications 7 / 1,811; benchmark 13 / 907; tools 3 / 291) |
| `tests/` | 25 `.py` | 4,511; 130 tests |
| `tests/core/` | — | 77 tests |
| `tests/core/improve_function_test_cases/` | 25 files | 12 chat/code pairs + `corrected_diff_from_missing_lines` (the earlier read said 22) |

`core/` by file: `ai.py` 437, `diff.py` 419, `steps.py` 397, `disk_memory.py` 326, `token_usage.py`
297, `chat_to_files.py` 245, `project_config.py` 158, `files_dict.py` 115, `disk_execution_env.py`
111, `simple_agent.py` 100, `paths.py` 86, `git.py` 85, `linting.py` 64, `file_store.py` 62,
`prompt.py` 44, `base_execution_env.py` 42, `base_agent.py` 31, `version_manager.py` 30,
`preprompts_holder.py` 29, `base_memory.py` 15, `constants.py` 12, two empty `__init__.py`.

## 3. Cut for Phase B

**In:** `gpt_engineer/core/` (3,105 lines) + `gpt_engineer/tools/supported_languages.py` (58 lines;
the only thing `core/` imports from outside itself, `core/default/disk_memory.py:32`) +
`gpt_engineer/preprompts/` (9 prompt files, data).

**Out:** `applications/` (CLI, file selector, learning/consent), `benchmark/`, the rest of `tools/`.
They import `core`; `core` does not import them.

**L1 for the cut:** `tests/core/` minus `test_file_selector_enhancements.py` (2 tests; it imports
`applications.cli.file_selector`) = **75 tests**.

## 4. Upstream tests, run with no changes

```
# A. locked: Python 3.12.2 (inside the declared range), poetry 1.8.5 install from poetry.lock
langchain 0.2.1, openai 1.30.1, pydantic 2.7.1
$ poetry install --no-interaction && python -m pytest -q -rs
SKIPPED [1] tests/test_install.py:52: Could not create venv or install dependencies: ... ensurepip ... died with <Signals.SIGABRT: 6>.
SKIPPED [1] tests/test_install.py:72: (same)
SKIPPED [1] tests/test_install.py:88: (same)
127 passed, 3 skipped, 1 warning in 10.23s

$ python -m pytest -q tests/core --deselect tests/core/test_file_selector_enhancements.py
75 passed, 2 deselected, 3 warnings in 2.92s

# B. current interpreter, outside the declared range: Python 3.15.2, uv resolution
langchain 0.2.17, openai 1.109.1, pydantic 2.14.4
$ python -m pytest -q -rs
SKIPPED ... tests/test_install.py:52: Could not create venv or install dependencies:
  Command ['./venv_test_installation/bin/poetry', 'install'] returned non-zero exit status 1.
127 passed, 3 skipped, 4 warnings in 17.47s
($ poetry install on 3.15 says: "Current Python version (3.15.2) is not allowed by the project (>=3.10,<3.13).")
```

The three skipped tests (`tests/test_install.py`) build a nested venv and `poetry install` the
project; they skip themselves when that fails. In A the nested venv's `ensurepip` aborts (a
property of the interpreter build used here); in B poetry refuses the Python version. Neither is
in the core cut. The earlier selection read saw 129 passed / 1 failed on 3.15; the difference is
this same test file (it then reached the live-key end-to-end test). All 127 tests that do not
install the package pass in both environments; all 75 core-cut tests pass.

**Verdict on the baseline:** it stands, in the locked environment and outside it.

What the upstream tests do not pin: the improve-fixture tests in
`tests/core/test_salvage_correct_hunks.py` call `salvage_correct_hunks` and mostly assert
nothing about the result (seven of nine only check it does not raise; two print the files). The
golden set below freezes their outputs.

## 5. Behaviour contract

Line numbers are `gpt_engineer/core/default/steps.py` unless stated.

| # | Contract | Where | Golden |
|---|---|---|---|
| G-01 | `SimpleAgent.init(prompt)` = `gen_code` then `gen_entrypoint`; returns code files plus `run.sh` | `simple_agent.py` 70–77 | G01 |
| G-02 | `gen_code` sends `[system: preprompts roadmap + generate (with file_format) + philosophy, human: "Request: …"]`; files are parsed from `name\n```…```` blocks | 121–150; `chat_to_files.py` 38 | G01 |
| G-03 | `gen_entrypoint` sends the entrypoint preprompt plus the codebase; `run.sh` = every fenced block in the reply joined with newlines; a custom `entrypoint_prompt` replaces the default request | 153–202 | G01, G02 |
| G-04 | A reply with no file blocks gives no code files, and `run.sh` is still produced (empty) | 121–202 | G03 |
| G-05 | `improve` sends `[system, human: files, human: prompt]` (consecutive human messages are collapsed into one by `AI.next` unless vision) and applies unified diffs | 271–312; `ai.py` 165–252 | G04, G05 |
| G-06 | Diffs that do not match are reported back to the model, at most `MAX_EDIT_REFINEMENT_STEPS` (= 2) more times; after that `improve` returns whatever was applied, with no error to the caller; the errors only go to `logs/diff_errors.txt` | 315–338; `constants.py` 12 | G06, G07, D01, D03 |
| G-07 | A reply with no diff returns the files unchanged, silently | 341–360 | G08 |
| G-08 | Memory: each step appends to `.gpteng/memory/logs/*.txt` (`all_output`, `gen_entrypoint_chat`, `improve`, `diff_errors`, `debug_log_file`), timestamped | `disk_memory.py` 288–316 | all G/D |
| G-09 | Token use per step is recorded in process (`TokenUsageLog`) and lost at exit | `token_usage.py` 180–297 | all G/D (`tokens`) |
| G-10 | `execute_entrypoint` asks "Do you want to execute this code? (Y/n)" on stdin; empty, `y` or `yes` runs `bash run.sh` | 205–268 (251) | G09, G10 |
| G-11 | Once accepted, `run.sh` runs with the user's full rights: nothing confines it to the work directory | `disk_execution_env.py` 72–111 | G10 (writes `../outside/mark`) |
| G-12 | No `run.sh` → `FileNotFoundError` | 232–237 | G11 |
| G-13 | Rate limits retried with exponential backoff (7 tries, 45 s) | `ai.py` 254 | — (needs a live client) |

## 6. Golden set

[`golden.py`](../../tests/golden/gpt-engineer/golden.py): 20 cases, expected outputs in
[`expected/`](../../tests/golden/gpt-engineer/expected/), sealed by [`MANIFEST.sha256`](../../tests/golden/gpt-engineer/MANIFEST.sha256).

- **Method.** `ScriptedAI` subclasses upstream's `AI` and replaces only `backoff_inference` (the
  network call). Message building, collapsing, token counting, parsing, diff validation, retries
  and disk memory all run as upstream code. Each case records the messages sent at every model
  call (long bodies frozen by SHA-256 with head and tail), the files returned (SHA-256 and line
  count), the memory logs (timestamps and temp paths stripped), the token log, the number of
  calls, any exception, and for execution cases the files left on disk.
- **D01–D09** replay upstream's own improve fixtures with the same file names as the upstream
  tests, so this half of the golden set is not authored by us.
- **Stable across environments:** the same expected files pass in A and B of §4.
- **Mutation check:** setting `MAX_EDIT_REFINEMENT_STEPS` to 3 fails G07, D01 and D03 (17/20 equal).
- **Run.** From the upstream checkout root: `python
  <sate.c>/tests/golden/gpt-engineer/golden.py check`. `GPTE_IMPL=<package>` points the cases at a conversion with the same `core/` module
  layout.

| Case | Freezes |
|---|---|
| G01–G03 | init: files + entrypoint; custom entrypoint prompt, two blocks joined; reply with no files |
| G04–G08 | improve: valid diff; new file; bad then fixed (2 calls); bad until the cap (3 calls, unchanged, silent); no diff |
| G09–G11 | execute: declined; accepted and writes outside the work dir; missing `run.sh` |
| D01–D09 | upstream improve fixtures: task_master, wheaties, vgvishesh, vgvishesh_2, apps_benchmark_6, apps_benchmark_6_v2, create_two_new_files, theo_case, zbf_yml_missing |

**Limits.** Scripted replies only; no live model trace. `ClipboardAI`, vision prompts, git
integration (`core/git.py`), `project_config.py` and `linting.py` are covered by L1 only.

## 7. Layer gap diagnosis

| Layer | What gpt-engineer has | Missing | Evidence |
|---|---|---|---|
| **S** | Memory directory with logs; `FilesDict` on disk | No resume: an interrupted `improve` leaves logs, not a restartable state. No budget (money/time); token use is not persisted | G-08, G-09 |
| **A** | `SimpleAgent`: two fixed steps for init, one loop for improve | A fixed pipeline; the model cannot choose a step | — |
| **T** | Diff validation against the current files, with up to 2 corrective rounds | Validation checks form (does the hunk apply), never whether the change does what was asked; at the cap it returns a partial result with no failure signal (G-06); no-diff replies pass silently (G-07); the generated code is never run as a check. Nothing on the output says what was verified | G07, G08, D01, D03 |
| **E** | None at run time (`benchmark/` is offline scoring, outside the cut) | Preprompts are static files; no proposal/compare/adopt | — |
| **.C** | None: one agent | — (this carrier does not test C) | — |

HURM coupling points:

| Support | Binding | Coupling to untangle |
|---|---|---|
| H · Human | `input("")` inside `execute_entrypoint` (steps.py 251); prompt files | The only approval gate is one stdin line, and accepting it grants unconfined execution (G-11) |
| U · toolUse | `DiskExecutionEnv` (shell), `FilesDict`, `chat_to_files`/`diff` | Execution is a shell with the user's rights; file edits come from parsing prose |
| R · Runtime | `AI` over LangChain chat models; `backoff` | Model access, message collapsing and token accounting live in one class; LangChain message types are the data model everywhere |
| M · Memory | `DiskMemory` logs, `.gpteng/memory`, preprompts | Logs are append-only text; not read back by the agent |

## 8. Mapping notes for Phase B

- One SATE.C system with one Worker. The removal of the template's `flow` key (step programs)
  means `gen_code → gen_entrypoint` must not become a step program; it is one Worker's Act with
  boundaries.
- `execute_entrypoint` is the natural Human approval gate (H) and the natural Eval input (T: run
  the code, judge the result), the two layers this carrier lacks most.
- LangChain stays behind a compatibility shell until L1/L2 are green; replacing it is a later
  module, measured against the same gates.
