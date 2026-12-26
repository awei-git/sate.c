# openai/swarm — archaeology file (stage 2, Phase A)

What this file fixes before any conversion starts: which code, which behaviour, which tests, and
where SATE.C's layers are missing. It contains no conversion code. Phase B starts only after the
stage 1 parent shape is frozen ([`../README.md`](README.md)).

## 1. Pinned upstream

| Item | Value |
|---|---|
| Repository | https://github.com/openai/swarm (MIT) |
| Commit | `6af0b4caf37dca4526dfd98e9fbd8ce36e7eeb22` (2026-04-15, "Pin pre-commit hook revisions to immutable commits (#83)") |
| Status | README: "experimental, educational", replaced by the OpenAI Agents SDK; "stateless between calls" |
| Declared deps | `openai>=1.33.0` (no upper bound), `instructor`, `numpy`, `pytest`, `requests`, `tqdm`, `pre-commit`; `python_requires >=3.10` |

## 2. Size (measured at the pin)

| Part | Files | Lines |
|---|---:|---:|
| Tracked files, whole repo | 288 | — |
| All `.py` | 62 | 3,724 |
| `swarm/` package | 6 | 512 (`core.py` 292, `util.py` 87, `repl/repl.py` 87, `types.py` 41, `__init__.py` 4, `repl/__init__.py` 1) |
| `tests/` | 4 `.py` | 291 (+ `tests/test_runs/test_20240402-113647.json`) |
| `examples/` | 52 `.py` | 2,921 (9 scenario directories) |

Same numbers as the earlier selection read; nothing changed at this pin.

## 3. Upstream tests, run with no changes

Two environments, same result: **6 passed**.

```
# A. current interpreter, newest resolvable deps
Python 3.15.2, openai 3.69.1, pydantic 2.14.4
$ uv pip install -e . pytest && python -m pytest -v
tests/test_core.py::test_run_with_simple_message PASSED
tests/test_core.py::test_tool_call PASSED
tests/test_core.py::test_execute_tools_false PASSED
tests/test_core.py::test_handoff PASSED
tests/test_util.py::test_basic_function PASSED
tests/test_util.py::test_complex_function PASSED
6 passed in 2.36s

# B. 2024-era pin (upstream ships no lock file; openai pinned to the Oct 2024 line)
Python 3.12.2, openai 1.51.0, pydantic 2.14.4
$ uv pip install -e . pytest "openai==1.51.0" && python -m pytest -q
6 passed in 0.91s
```

Upstream's 6 tests cover: one plain reply, one tool call, `execute_tools=False`, one handoff,
and two `function_to_json` schemas. Not covered: streaming, `max_turns`, context injection,
`Result` merging, missing tools, tool exceptions, multiple tool calls in one message, handoff
loops. The 17 example evals (triage 4, weather 6, airline 7) call a live model and need a key;
`examples/triage_agent/evals_util.py:6` builds an OpenAI client at import time, so even
collection fails without `OPENAI_API_KEY`.

**Verdict on the baseline:** it stands (no stop condition from the work order is triggered), but
it is thin. L1 proves 6 behaviours; the golden set (§5) carries the rest.

## 4. Behaviour contract

What a caller can observe. Each line names the golden case that freezes it. Line numbers are
`swarm/core.py` at the pin unless stated.

| # | Contract | Where | Golden |
|---|---|---|---|
| B-01 | `run()` returns `Response(messages, agent, context_variables)`; `messages` holds only the messages produced in this call, not the input history | `run` 231–292 | S01, S23 |
| B-02 | Every request is `[system: instructions] + history`; history is passed through unchanged | `get_chat_completion` 32–69 | S23 |
| B-03 | Callable instructions receive a `defaultdict(str)` copy of the context, so a missing key reads as `""` | 41–46 | S02 |
| B-04 | Tools are derived from function signatures (`util.function_to_json`): `str/int/float/bool/list/dict/None` map to JSON types, anything else to `"string"`; parameters without a default are required; the docstring is the description | `util.py` 31–87 | S27 |
| B-05 | A parameter named `context_variables` is hidden from the schema and injected at call time | 51–56, 120–121 | S05 |
| B-06 | Injection tests `co_varnames`, which includes locals: a function with a *local* named `context_variables` is called with an unexpected keyword and raises `TypeError` (upstream bug, kept as contract) | 120 | S21 |
| B-07 | With no tools, `tools` is `None` and `parallel_tool_calls` is not sent; with tools, `parallel_tool_calls` and `tool_choice` come from the agent | 58–67 | S01, S18, S19 |
| B-08 | `model_override` replaces the agent's model in the request | 59 | S17 |
| B-09 | Tool results: `str` kept; other values `str()`-cast; `Agent` becomes a handoff with value `{"assistant": name}`; `Result` passes through | `handle_function_result` 71–87 | S03, S04, S07 |
| B-10 | `Result.context_variables` is merged into the run's context; the next turn's instructions see it | 133, 284 | S06, S08 |
| B-11 | Tools get the run's own context dict, so in-place mutation is visible in the response; the caller's dict and messages are deep-copied and never changed | 121, 253–254 | S20 |
| B-12 | Handoff: the returned agent becomes the active agent for the next model call, in the same message list, with no return path; loops are allowed and unbounded except by `max_turns` | 134–135, 285–286 | S07, S09 |
| B-13 | Several tool calls in one message run in order; context updates merge in order; the last handoff wins | 100–136 | S10 |
| B-14 | An unknown tool name yields a tool message `Error: Tool X not found.` and the run continues | 103–113 | S11 |
| B-15 | `execute_tools=False` ends the run after the first message with tool calls, unexecuted | 275 | S12, S26 |
| B-16 | `max_turns` counts *messages appended* (assistant and tool), not model turns: `max_turns=2` with one tool call stops before the second model call | 257 | S13, S14 |
| B-17 | A tool exception or malformed JSON arguments propagates out of `run()`; the partial history is lost to the caller | 114, 122 | S15, S16 |
| B-18 | Nothing gates a tool call: an unapproved refund tool runs as soon as the model asks | — | S22 |
| B-19 | Streaming yields `{"delim":"start"}`, the raw deltas (the first carries `sender` = active agent), `{"delim":"end"}` per model call, then one `{"response": Response}` | `run_and_stream` 139–229 | S24, S25, S26 |
| B-20 | In streaming, the *stored* message's `sender` is the starting agent's name even after a handoff (upstream bug: `agent.name` instead of `active_agent.name`), so the final message says `triage` while billing wrote it | 158 | S25 |
| B-21 | Streaming lacks the `and active_agent` loop guard that `run()` has | 154 vs 257 | — (unreachable: a handoff always sets an agent) |
| B-22 | REPL (`repl/repl.py`): reads `input()`, appends the returned messages and continues with `response.agent`; this is the only place a conversation persists across calls, and only in process memory | `repl.py` 60–87 | — (interactive, not frozen) |

B-06, B-20 and B-21 are upstream bugs. The contract keeps them: L1/L2 are about equivalence, and
fixing them is an improvement to be measured after the equivalence tag, not inside it.

## 5. Golden set

[`golden.py`](../../tests/golden/swarm/golden.py): 27 cases (26 scripted runs + the schema table), expected
outputs in [`expected/`](../../tests/golden/swarm/expected/), sealed by
[`MANIFEST.sha256`](../../tests/golden/swarm/MANIFEST.sha256).

- **Method.** A scripted client stands in for `OpenAI()`: it returns prepared completions (or
  stream chunks) in order and records every request. Each case records the projected requests
  (model, tools, tool choice, stream flag, messages), the tool calls made, the response or the
  event stream, the final agent and context, any exception, unused script steps, and whether the
  inputs were left unchanged.
- **Projection.** Messages keep `role, content, sender, tool_calls, tool_call_id, tool_name`. SDK
  serialisation extras (`refusal`, `audio`, `annotations`, ...) are dropped, so the fixtures do
  not depend on the openai package version. Checked: the same expected files pass on openai
  1.51.0 and 3.69.1.
- **Recorded from upstream** at the pin, before any conversion code exists, so the conversion
  cannot shape its own baseline.
- **Mutation check.** A copy of `swarm/` with the B-06 and B-20 bugs fixed fails exactly
  `S21` and `S25` (25/27 equal), so the gate detects behaviour changes.
- **Run.** `cd tests/golden/swarm && python golden.py check` with upstream installed (`pip install
  -e <swarm checkout>`); `SWARM_IMPL=<module>` points the same cases at a conversion.

| Case | Freezes |
|---|---|
| S01–S02 | plain reply; callable instructions with a missing key |
| S03–S06 | tool call; non-string result and default arg; context injection hidden from schema; `Result` context merge seen next turn |
| S07–S10 | handoff by `Agent`; by `Result`; A→B→A→B loop; three calls in one message, last handoff wins |
| S11–S16 | missing tool; `execute_tools=False`; `max_turns` counts messages; `max_turns=1`; tool exception; malformed arguments |
| S17–S21 | model override; `tool_choice` and parallel flag; handoff to a tool-less agent; in-place context mutation; local-variable injection bug |
| S22 | unapproved refund runs (the unauthorised-action seed for Phase B) |
| S23 | history carried, only new messages returned |
| S24–S26 | streaming: plain; tool + handoff (sender bug); `execute_tools=False` |
| S27 | `function_to_json` for the 8 library functions |

**Limits.** Model replies are hand-scripted, not captured from a live model. The 17 example evals
were not recorded: they need a live key, which this run did not have. Recording them (at
temperature 0, a pinned model, with the transcript stored) would add realistic routing traces; it
is listed as an open item, not a precondition, because the scripted cases already reach every
branch of `core.py` named above.

## 6. Layer gap diagnosis

| Layer | What swarm has | Missing | Evidence |
|---|---|---|---|
| **S** (Create: restore, scope, budget) | Deep copies of inputs; `max_turns` | No persisted state: a crash mid-run (B-17) loses the partial history, the active agent and the context. No budget in money or time. No obligation record. `max_turns` counts messages, so it is not a turn budget (B-16) | S13, S15, S16 |
| **A** (Act) | The whole framework: `while` loop, model call, tool dispatch, handoff | Nothing structural; the coupling points below are the conversion work | — |
| **T** (Eval) | None. Upstream's evals live outside the framework (`examples/*/evals.py`, live model, pytest asserts on the first tool call) | No in-loop judgment; no accept/revise; no evidence on the output; nothing checks a tool call before it runs (B-18) | S22 |
| **E** (Improve, Adopt change) | None | No proposals, no versions, no rollback. Instructions and functions are plain Python values | — |
| **.C** (contact) | Peer handoff: a tool returns an `Agent` | Edges are undeclared (any function may return any agent), loops are unbounded (S09), no hop cap, no record of who owned what, all agents share the full message list and context | S07–S10 |

HURM coupling points (where the conversion has to cut):

| Support | Swarm binding | Coupling to untangle |
|---|---|---|
| H · Human | `repl.input()`; nothing else | No approval gate between "model asks for tool" and "tool runs" |
| U · toolUse | `Agent.functions` + reflection (`function_to_json`, `co_varnames`) | Tool return values carry control flow (handoff) and state (context): U, C and M are one channel |
| R · Runtime | `Swarm.run` loop, `max_turns`, the OpenAI client | Loop limit is in messages; no recovery; streaming is a second copy of the loop (`run_and_stream`) that has already drifted (B-20, B-21) |
| M · Memory | `messages` list and `context_variables` dict, both in process memory | Shared by every agent, unversioned, mutable in place by any tool (B-11) |

## 7. Module order for Phase B (plan only)

Bottom-up, rerunning L1 (6 upstream tests) and L2 (27 golden cases) after each step:
`types` → `util` (schema reflection) → context/memory extraction → tool dispatch separated from
handoff → loop onto the core lifecycle → REPL as the Human binding. `run_and_stream` is a separate
module after `run`.

Mapping decided in the earlier selection read and kept here: one `Swarm` run is one SATE.C system;
each `Agent` is a Worker in it; handoff maps to `interactions.assembly: handoff`, **not** to
`parent`. The prototype's handoff today is a fixed two-agent, after-delivery producer→evaluator
chain, which cannot hold B-12/B-13; see
[`../architecture-check.md`](architecture-check.md) entries A-1 to A-4.

## 8. Corrections to earlier estimates

- "Strong tests": 6 deterministic tests; see §3.
- "~5 files, <800 lines": 6 files, 512 lines.
- "Strongly depends on the parent shape freeze": the dependency is on the handoff assembly, not
  on parent (§7).
