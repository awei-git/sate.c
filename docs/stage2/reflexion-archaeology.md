# noahshinn/reflexion — archaeology file (stage 2, Phase A)

What this file fixes before any conversion starts: which code, which behaviour, which tests, and
where SATE.C's layers are missing. It contains no conversion code.

**The upstream test baseline does not stand.** The repository has one test script and it cannot
start, for a reason in upstream itself (§3). Level 1 of the equivalence gate, "upstream's own tests
pass unchanged", therefore has nothing to run. Upstream was not edited to make it pass. What can
carry the gate instead is the golden set recorded here (level 2, §5) and the re-execution of
upstream's published logs (§8). Whether that is enough to start Phase B is for the owner to decide.

## 1. Pinned upstream

| Item | Value |
|---|---|
| Repository | https://github.com/noahshinn/reflexion (MIT, © 2023 Noah Shinn), code of the paper [Reflexion](https://arxiv.org/abs/2303.11366) |
| Commit | `218cf0ef1df84b05ce379dd4a8e47f17766733a0` (2025-01-13), fetched 2026-12-25, 176 commits |
| Submodules | `lazzzy` at `404c06a5bf6201596b45d28f092aefe017306cd9`, `leetcode_env` at `228163abdc983712bebfd8e26f7e7d360830e648` |
| Status | README: a rerun may not be feasible for individual developers (access to GPT-4, API charges), and points to the logs it ships |
| Pinned deps | HotPotQA: `langchain 0.0.162`, `openai 0.27.4`, `tiktoken 0.4.0`. Programming: `openai 0.27.0`, `tenacity 8.1.0`, `astunparse 1.6.3` |

## 2. Size (measured at the pin)

| Part | Files | Lines |
|---|---:|---:|
| Tracked files, whole repo (most are logs) | 436 | — |
| All `.py` | 55 | 5,418 |
| `hotpotqa_runs/` | `agents.py`, `react.py`, `environment.py`, `util.py`, `mocks.py`, `tests.py`, ... | 393, 172, 101, 66, 42, 13 |
| `programming_runs/`, the loops | `reflexion.py`, `reflexion_ucs.py`, `main.py` | 101, 183, 126 |
| `programming_runs/`, the parts | `py_generate.py`, `rs_executor.py`, `model.py`, `generator_utils.py`, `py_executor.py` | 382, 372, 263, 208, 95 |
| `alfworld_runs/` | `alfworld_trial.py`, `main.py`, `env_history.py`, `generate_reflections.py` | 161, 119, 52, 47 |
| `webshop_runs/` | `webshop_trial.py` | 311 |

There is no shared library. The four folders are four programs that repeat one idea: try, judge,
write a reflection, try again with the reflection in the prompt. ALFWorld and WebShop hold copies
of the same files.

## 3. Upstream tests, run with no changes

Python 3.10 with upstream's pinned packages. Local paths are cut from the output.

```
$ python tests.py                                  # hotpotqa_runs, the only test script
ModuleNotFoundError: No module named 'react_cls'
exit=1

$ python -m pytest --collect-only                  # programming_runs
no tests collected in 1.69s
exit=5
```

**0 passed, 0 failed, 0 skipped: no upstream test runs.** `react_cls.py` was deleted in `c2159d4`
("NBs and README") and `tests.py` still imports it. The script would not be a test of its own even
with the module back: it imports the mocks, does not use them, and would call a live model.

The self-checks at the bottom of some files were run too:

| Command | Result | Reason |
|---|---|---|
| `python -m executors.py_executor` | Prints a result, then **never exits** (stopped after 30 s) | upstream: §7, D-02 |
| `python -m executors.rs_executor` | `json.decoder.JSONDecodeError: Expecting value: line 1 column 5 (char 4)`, exit 1 | upstream: the last line of its own sample is only spaces, and the parser skips only empty lines |
| `python generators/parse.py` | prints, exit 0 | — |
| `python main.py --help` | `ModuleNotFoundError: No module named 'lazzzy.ucs'` | the README's clone command does not fetch the submodules; works with them |
| `leetcode_env`, its own tests (submodule, another repository) | `10 passed in 0.02s` | — |
| Vendored human-eval sanity check | `IndentationError` as shipped; `{'pass@1': np.float64(0.4999999999999999)}` in a copy with its `exec` line enabled | deliberate, its README says so; the value is the one it promises |

Not run: anything that calls a live model (no key in this run), ALFWorld and WebShop against their
real environments (a game engine and a web shop to install; the loops were driven with a stand-in),
the local Hugging Face models, and the LeetCode judge (a remote service with an account).

## 4. Behaviour contract

What an observer outside the code can see. Each line names the golden cases that freeze it. "Hidden
test" is the benchmark's own; "generated tests" are written by the model.

### Programming (`programming_runs/`)

| # | Contract | Where | Golden |
|---|---|---|---|
| B-01 | For each item: ask for tests, ask for code, run the generated tests. If they pass, run the hidden test once and stop | `reflexion.py` 33–52 | P01 |
| B-02 | If they fail: ask for a reflection on the last code and its test results, then ask for new code with the last code, results and reflection as a six-message chat. Earlier reflections are logged but **not sent again** | 57–73 | P02, P04 |
| B-03 | The hidden test is run when the generated tests pass, or at the last iteration whatever they say. Its result never reaches a prompt | 81–88 | P05 |
| B-04 | `max_iters` counts code attempts in one pass. With `max_iters=1`, code that fails its generated tests is never tried on the hidden test | 57, 81 | P06 |
| B-05 | Code that passes its generated tests and fails the hidden one ends the item: no reflection, and no further pass even when `pass_at_k` is larger | 47–52 | P03 |
| B-06 | A further pass starts over with new tests and new code; the log keeps the reflections of all passes | 33 | P07 |
| B-07 | No usable generated test counts as "all passed" | `py_executor.py` 18–30 | P08, P26 |
| B-08 | Generated tests: a line is kept if it holds an `assert` and parses as Python. **Of those kept, one is drawn at random, without a seed, and only that one is run** | `generator_utils.py` 101–145, 189–194; `reflexion.py` 37 | P10, P28 |
| B-09 | Code is read from a fenced block; without one, the first function is cut out of the text; with neither, the run ends with an `AssertionError` | `parse.py` 5–45 | P11, P12 |
| B-10 | Test feedback is one text: passed tests, then failed tests each with the value or error found | `py_executor.py` 39–46 | P02, P26 |
| B-11 | Log: one JSON line per finished item, with `is_solved`, `reflections`, `implementations`, `test_feedback`, `solution`. An item that ends the run is not logged | `reflexion.py` 93–98 | P01–P18 |
| B-12 | Resume: skip as many items as the log has lines, by position and not by id; the printed accuracy starts again from zero | `utils.py` 51–74 | P09 |
| B-13 | Requests: tests and reflections at temperature 0.2, code at 0.0 (0.75 in the tree search), 1,024 tokens. Six tries on a provider error, then the run ends | `model.py`, `generator_utils.py` | P01, P18, P24 |
| B-14 | `simple`: no generated tests, up to `pass_at_k` tries, the hidden test picks. The tries are the same request at temperature 0.0 | `simple.py` | P20 |
| B-15 | `immediate-refinement`: new code from the test results without a reflection. `immediate-reflexion`: a reflection without test results | files of that name | P21, P22 |
| B-16 | `reflexion-ucs`: a search over code states, the state being which generated tests pass; if no state passes them all, the one that fails fewest is tried on the hidden test. `max_iters` is not used | `reflexion_ucs.py` 57–170 | P24, P25 |
| B-17 | Rust: `cargo check` for compile errors, then errors are read from what `cargo run` prints | `rs_executor.py` 88–320 | R01–R03 |

### Questions (`hotpotqa_runs/agents.py`)

| # | Contract | Where | Golden |
|---|---|---|---|
| B-18 | One ReAct step is two model calls, thought then action, and one observation; `Finish[x]` ends the trial | 191–235 | Q01 |
| B-19 | A trial is halted after `max_steps` (6) steps or above 3,896 prompt tokens | 252–253 | Q06 |
| B-20 | `run()` first reflects on the trial before it, if that one ended and its answer does not match **the gold answer**; then it starts a new trial | 292–296 | Q02 |
| B-21 | `REFLEXION` adds a reflection per failed trial, without a limit, and sends them all; `LAST_ATTEMPT` sends the last trace and calls no model; the third strategy sends both and keeps only the newest reflection | 298–313 | Q03, Q04, Q05 |
| B-22 | Observations: unknown action, page not found, failed search and lookup before search are all text the model reads, not errors | 217–231 | Q09 |
| B-23 | An action not of the form `Name[argument]` ends the run with a `TypeError`; so does `Finish[]` | 201, 336–346 | Q08, Q14 |
| B-24 | Answers are compared without case, punctuation, articles and extra spaces | 373–390 | Q14 |
| B-25 | Line breaks inside a model reply are removed, not replaced, so words join: `one\ntwo` becomes `onetwo` | 348–349 | Q02, Q14 |
| B-26 | In a trace above 1,600 tokens the largest observations are cut first; if there is none left to cut, `IndexError` | 363–371 | Q15 |
| B-27 | The chain-of-thought agent makes one step per trial and has a strategy that sends the same prompt again | 73–104 | Q11, Q12 |
| B-28 | Default models: `gpt-3.5-turbo`, temperature 0, 100 tokens to act with a stop at the line end, 250 to reflect | 162–167, 272–282 | Q16 |
| B-29 | A trial's report counts right, wrong and halted agents, and prints each trace | `util.py` | Q17 |

### Household tasks (`alfworld_runs/`)

| # | Contract | Where | Golden |
|---|---|---|---|
| B-30 | A game ends on success, after 49 steps, or when the same action is given twice in a row | `alfworld_trial.py` 57–78, `env_history.py` | W01, W02, W06 |
| B-31 | After a trial, each unsolved game gets a reflection. All are kept; the last three reach the prompt | `generate_reflections.py` 29–47 | W02, W03 |
| B-32 | A reply under five characters is asked for again, up to six times, at temperatures 0.0 to 1.0; then an empty action is played, which counts as a repeat and ends the game | `alfworld_trial.py` 22–43 | W04 |
| B-33 | A provider error ends the process with exit code 1 | 39–43 | — (read, not frozen) |

The defects among these lines are listed in §7. The contract keeps them: levels 1 and 2 are about
equivalence, and a repair is an improvement to be measured after it.

## 5. Golden set

[`golden.py`](../../tests/golden/reflexion/golden.py): 54 cases, expected outputs in
[`expected/`](../../tests/golden/reflexion/expected/), sealed by
[`MANIFEST.sha256`](../../tests/golden/reflexion/MANIFEST.sha256).

- **Method.** Upstream's own functions run with a scripted model in place of the two OpenAI
  endpoints (or of the callable the question agents take), a three-page encyclopedia, and a
  two-line household game. Recorded: every request, the log rows, the progress lines, the agent's
  state after each trial, how the call ended, and replies left unused.
- **Clean room.** No upstream text is stored. A message to the model is kept as its length, its
  sha256 and those of its lines that come from the case itself. A changed prompt is therefore
  caught, but the fixture does not show what changed.
- **One process per case**, because the code under test leaves names and threads behind (§7).
- **Recorded from upstream** at the pin, before any conversion code exists.
- **Repeatable.** Recorded on Python 3.10; `check` gives 54/54 there and on Python 3.11, with
  upstream's pinned packages.
- **Tamper check.** One bit of one byte of `P02.json` changed, in a copy:

  ```
  $ python golden.py check P01
  SEAL BROKEN expected/P02.json
  1/1 cases equal; seal BROKEN
  exit=1
  ```

  [`test_golden_sealed_reflexion.py`](../../tests/test_golden_sealed_reflexion.py) repeats this
  for an edited, a missing and an added file, without needing upstream.
- **Mutation check.** Upstream was changed in a copy, one change at a time:

  | Change | Cases that differ |
  |---|---|
  | A timeout is reported as a timeout | P14 |
  | Generated code runs in a namespace of its own | P15, P17 |
  | The completion model says it is not a chat model | P19 |
  | The tree search logs the code it found | P24 |
  | Strategy `NONE` does nothing | Q07 |
  | Two reflections are sent in place of three | W03 |
  | One word of the reflection prompt | Q02, Q03, Q05, Q06, Q10, Q11, Q16 |

- **Run.** Clone upstream at the pin with its submodules, install its HotPotQA requirements plus
  `jsonlines`, `astunparse` and `pyyaml`, then
  `REFLEXION_IMPL=<checkout> python golden.py check`. The same variable points the cases at a
  conversion that keeps upstream's file names and signatures. No key is needed. `tiktoken` fetches
  its vocabulary once from the network.

| Cases | Freeze |
|---|---|
| P01–P08 | the loop: right at once; reflect; passes one test but not the other; never right; last iteration; one iteration; two passes; no tests |
| P09–P13 | resume; test filter; reply without a fence; without code; code that exits |
| P14–P19 | endless loop; leaked names, with and without; the judge replaced; provider down; completion model |
| P20–P25 | the other strategies |
| P26–P28 | the Python executor alone; the process that does not exit; how many tests are used |
| R01–R03 | what is read from cargo's output, old and new |
| Q01–Q17 | the ReAct and chain-of-thought agents, their text helpers, default models, report |
| W01–W06 | the household loop and its reflections |

**Limits.** Model replies are written by hand, not captured. Not frozen: WebShop (read only; its loop
is a copy of ALFWorld's with other limits), the LeetCode judge (its import is broken, D-09), local
models, and real `cargo` runs (tried by hand, §7, but too tied to a toolchain for a fixture).

## 6. Layer gap diagnosis

Diagnosis only. "Shape misfit" means that something is there, but not in a shape SATE.C can hold.

| Layer | Existing | Missing | Shape misfit | Evidence |
|---|---|---|---|---|
| **S** (Create: restore, scope, budget) | An append-only log per item; resume; `max_iters`, `pass_at_k`, `max_steps` | No budget in money or time. No record of an item that was begun and not finished | Resume is by line count, not by item: another order of the dataset would skip the wrong items. Reflections of a resumed run are not read back. The question agents keep everything in process memory | P09, P13, P18 |
| **A** (Act) | Everything: prompts, model calls, code generation, ReAct steps | — | Four copies of the loop. Generated code runs inside the process that judges it | P13, P17 |
| **T** (Eval) | The strongest layer: generated tests, hidden test, exact match, environment success; evidence is fed back as text | No "cannot tell": no tests, a broken build and a pass read the same | One test drawn at random is the whole in-loop judge of the programs. In the question agents the **gold answer decides who may reflect and try again**, so an accept signal of the benchmark serves as the loop's feedback | P08, P28, R03, Q02 |
| **E** (Improve, Adopt change) | Reflection is a proposal for the next attempt | No version, no comparison with the attempt before, no rollback: the last attempt wins even if an earlier one passed more tests. Nothing learned outlives its item | It is improvement *within* one task. Nothing is adopted into the worker, so it is a revision loop of T and A more than an E | P04, Q03 |
| **.C** (contact) | None | Actor, test writer and reflector are three roles of one function, without separate identity, budget or record | — | P02 |

HURM coupling points (where a conversion has to cut):

| Support | Binding | Coupling to untangle |
|---|---|---|
| H · Human | None: starting the command is the only contact | No place to approve the execution of generated code |
| U · toolUse | Python `exec`, `cargo`, the encyclopedia, the game | The code executor has the full rights of the process: files, network, the judge's own names |
| R · Runtime | `for` over the dataset; `tenacity` retries; threads as a timeout | Threads cannot be stopped, so the timeout does not end anything (P27). An unexpected reply ends the whole run (P12, Q08) |
| M · Memory | The list of reflections | Four policies in four places: all are sent (questions), the newest only (programming; questions with last attempt), the last three (ALFWorld), none across items |

## 7. Upstream defects and silent failures

Separate from the contract. **S** marks those that give a wrong result without an error. Found by
running unless marked "read".

| # | What happens | Trigger | Evidence |
|---|---|---|---|
| D-01 | The only test script cannot start | always | §3 |
| D-02 **S** | A Python timeout is reported to the model as `'PropagatingThread' object has no attribute 'ret'`, never as a timeout, and the process cannot exit afterwards | generated code that does not end | P14, P27 |
| D-03 **S** | Items share one namespace: a name defined by one item's code is there for all later items, so verdicts depend on order, **in the published logs too** | names left out, or defined again, by other items | P15, P16; table below |
| D-04 **S** | Generated code can replace the judge's own functions; every later item then passes | code that defines a function named `function_with_timeout` | P17 |
| D-05 **S** | Generated code that calls `exit()` ends the whole run, with exit code 0 and nothing in the log | `SystemExit` in generated code | P13 |
| D-06 **S** | Rust: the exit status is not checked. A program that calls `process::exit(1)`, that aborts, or that failed to **link** counts as passed | those programs, on cargo 1.68.2 and 1.101.0 | R03, and real cargo runs |
| D-07 **S** | Rust: with a current toolchain a failed test is seen, but its feedback is empty, so the reflection has nothing to go on | the new form of the panic message | R02; 1.68.2 gives both values |
| D-08 | Two paths cannot start: completion models (`'GPTDavinci' object has no attribute 'is_chat'`) and `--strategy test-acc` (`'str' object has no attribute 'is_chat'`) | choosing them | P19, P23 |
| D-09 | `--is_leetcode` cannot start: `No module named 'executors.leetcode_env.leetcode_env.leetcode_types'` | the pinned submodule names that file `types.py` | run |
| D-10 **S** | The tree search logs the first code as `solution`, not the one that was found | the first code is not the answer | P24. Of 151 and 148 items logged as solved in two published logs, the logged code of 139 and 142 passes |
| D-11 **S** | Without a usable generated test, code counts as passed and is not improved | a reply without a valid `assert` | P08 |
| D-12 **S** | One generated test out of all, drawn without a seed, decides whether code is reflected on; the generator's own default is five. Two runs with the same replies can differ | always, in every strategy that asks for tests | P28 |
| D-13 | One reply without code, or one malformed action, ends the whole run | such a reply | P12, Q08 |
| D-14 **S** | The last bracket of an unfenced reply is lost (`rstrip` is given a set of characters where a suffix was meant) | an unfenced reply that ends in `]`, `/` or a letter of `PYTHON` | P11 |
| D-15 **S** | Accuracy printed after a resume is too low: it counts solved items in the dataset, not in the log | resume | P09 |
| D-16 **S** | `simple` with `pass_at_k` above 1 repeats the same request at temperature 0.0 | that setting | P20 |
| D-17 | Strategy `NONE` ends the ReAct agent with `NotImplementedError` | calling `ReactReflectAgent` with it; the notebooks do not | Q07 |
| D-18 **S** | A chain-of-thought trial with an unknown action is neither right nor wrong and is in no count | an action other than `Finish` | Q13 |
| D-19 **S** | A halted trial keeps the answer of the trial before it | halt after a wrong answer | Q10 |
| D-20 **S** | ALFWorld writes reflections with `text-davinci-003`, whatever `--model` says | always | W02 |
| D-21 **S** | ALFWorld skips a game of unknown type without a word and counts it as failed | a type outside its six; the standard set has none | W05 |
| D-22 **S** | Published HotPotQA summaries lose questions: reflexion trials 2 and 5 add up to 99, trial 6 to 98, trial 7 to 99; base trial 3 to 99 | cause not established | logs |
| D-23 | Log file names disagree with their content: "8_trials" holds 5, one "5_trials" holds 6 | — | logs |
| D-24 | `transform_asserts` (Rust) drops the result of its `replace`; `max_iters` has no effect in the tree search | — | read |

**D-03 in the published logs.** Every logged solution was run again, each in a clean process with no
network. Then the same log was run in order in one process through upstream's own executor. The
second way gives back every logged verdict, so the shared namespace is the cause of the difference:

| Log (Python, GPT-4 unless stated) | Items | Logged as solved | Solved in a clean process | One process, same verdicts |
|---|---:|---:|---:|---:|
| `simple`, HumanEval, second log | 164 | 141 | 140 | 164/164 |
| `simple`, HumanEval, davinci-003 | 164 | 96 | 93 | 164/164 |
| `simple`, MBPP | 397 | 318 | 324 | 397/397 |
| `simple`, MBPP, second log | 397 | 320 | 325 | 397/397 |
| `reflexion`, MBPP | 397 | 306 | 311 | 397/397 |
| `reflexion`, MBPP, third log | 257 | 204 | 206 | not run |

The error goes both ways and is small. It does not change which method is ahead in these logs.

## 8. Baseline

### What was run, and what was not

**Run: re-execution of the published HumanEval logs**, no model. Each logged solution against the
hidden test, in a clean process:

| Log | Logged | Clean process | Same verdict |
|---|---:|---:|---:|
| Reflexion, GPT-4, Python | 150/164 (91.5%) | 150/164 | 164/164 |
| `simple`, GPT-4 | 134/164 (81.7%) | 134/164 | 164/164 |
| `simple`, GPT-4, second log | 141/164 (86.0%) | 140/164 | 163/164 |
| `simple`, GPT-3.5 | 42/164 (25.6%) | 42/164 | 164/164 |

The paper's pass@1 of 91% against 80% for GPT-4 matches the first two lines. Two things to know
before it is used as a target:

- The two GPT-4 `simple` logs differ by seven items. Against the second, the gain is 9 items, not 16.
- In the Reflexion log, 134 items are solved with no reflection, 6 more with one, 2 with two and 8
  after nine. So this run allowed ten attempts, while the run script in the repository says
  `--max_iters 2`. Cut at two attempts, the log gives 140/164 (85.4%). The log also lacks two fields
  that the code at the pin always writes: it comes from an earlier version.

**Counted from the logs, not run: HotPotQA**, 100 questions, right answers in the first and the last trial:

| Agent | No reflection | Reflexion | Last attempt | Both |
|---|---|---|---|---|
| ReAct | 34 → 34 (5 trials) | 32 → 51 (5), 53 (7) | — | — |
| Chain of thought, context given | — | 61 → 72 (5), 75 (8) | 62 → 66 | 63 → 74 |
| Chain of thought, no context | 32 → 33 | 32 → 40 | 32 → 38 | 31 → 35 |

These gains are measured with the gold answer deciding who may try again (B-20). An agent without
that signal cannot be expected to reach them.

**Not run: anything that asks a live model for new text.** This run had no OpenAI key. A key would not
have given the paper's numbers either: `text-davinci-003` was shut down on 2024-01-04, and `gpt-4`
and `gpt-3.5-turbo` on 2026-10-23 ([OpenAI's deprecations](https://developers.openai.com/api/docs/deprecations),
read 2026-12-25). **The paper's numbers can no longer be reproduced through OpenAI's API.** They are a
reference to cite, not a target to hit.

### Plan for a comparison before and after conversion

Data and scripts, all at the pin:

| Benchmark | Data | Entry point |
|---|---|---|
| HumanEval, Python, 164 items | `programming_runs/benchmarks/humaneval-py.jsonl`, sha256 `ca2ab630…eeace4` | `run_simple.sh`, `run_reflexion.sh`, with `--max_iters 10` to match the published run and 2 as shipped |
| HotPotQA, 100 questions, distractor setting | `hotpotqa_runs/data/hotpot-qa-distractor-sample.joblib`, sha256 `b3e49c0a…c37b9790` | `notebooks/ReactQA.ipynb` (5 trials; only agents not yet right are run again), as a script |

1. **Record once, replay on both sides.** A local proxy stands between upstream and the provider, stores
   each request with its reply, and counts the cost. Upstream runs once through it. The conversion then
   gets its replies from the store. A request that is not in the store is a difference in behaviour, found at
   that request. The draw of the generated test (D-12) needs the same seed on both sides, set by the script that
   starts them. This separates "the conversion changed something" from "the model answered differently",
   which two live runs cannot do, and the second run costs nothing. It is the usual record-and-replay
   test for code around a paid service. Encyclopedia searches are recorded in the same way, because the live
   pages change.
2. **Pass condition.** The same requests in the same order, same verdict for every item, same count of solved
   items per trial. HumanEval is judged in a clean process per item in addition to upstream's own way (D-03).
3. **Live comparison, only for a claimed improvement** after equivalence. Same items, same model, paired
   by item, at least three runs a side. Two GPT-4 logs without any change differ by seven items out of
   164, so a smaller difference in single runs shows nothing.

Model: a choice for the owner, since the original is gone. Whichever is taken, the result is a new baseline, not
a reproduction. `gpt-4o-mini` accepts the old request format but is shut down on 2027-01-14. A small current
model such as `gpt-5.6-luna` stays longer; whether it accepts these requests (temperature, stop, the token
limit) has not been tried. An open-weights model with pinned weights is the only one that can be run again in
later years. The proxy maps the model name, so upstream needs no edit.

Cost of one recording, at `gpt-5.6-luna` list prices ([$0.20 in, $1.20 out per million tokens](https://developers.openai.com/api/docs/pricing), read 2026-12-25):

| Part | Calls | Tokens in / out | Cost |
|---|---:|---:|---:|
| HumanEval, Reflexion, as in the published log | 716 | about 0.44 M / 0.05 M | about $0.15 |
| HumanEval, Reflexion, if all 164 items use ten attempts | 3,280 | under 9.8 M / 3.4 M | under $6.10 |
| HumanEval, `simple` | 164 | under 0.2 M / 0.17 M | under $0.30 |
| HotPotQA ReAct, 5 trials, if no question is ever solved, each of two arms | 6,000 + 400 | under 25.1 M / 0.7 M | under $5.90 |

The first line is an estimate: its number of calls is the log's, its tokens come from sending the logged solution
at each attempt. The others are upper limits from the code's own limits (3,896 tokens a prompt for ReAct, 1,024
and 100 or 250 a reply), except the 3,000 tokens a prompt assumed for HumanEval. Together under about $18.50. **Proposed
hard limit: $20 for one full recording, enforced by the proxy.** Tokens a model spends on hidden reasoning are billed
as output and are not in these figures; the limit is what holds then.

## 9. Module order for Phase B (plan only, if it is approved)

Rerun the golden set after each step: text helpers (`EM`, `parse_action`, `format_step`, `parse`) → model
access behind one interface → executors → the programming loop → the question agents → the other
strategies. ALFWorld and WebShop last, or not at all: both need an environment to install, and one of their models is gone.

## 10. Corrections to earlier expectations

- "Upstream's tests must pass with zero edits": there are none that can run.
- "HumanEval 91% against 80%" holds for the published logs, with ten attempts and the lower of two baselines.
- "Reproduce the baseline" cannot mean the original models: they are shut down.
