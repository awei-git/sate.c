# microsoft/autogen, AgentChat: archaeology file (Phase A)

What has to be fixed before any conversion starts: which code, which behaviour, which tests, and
where SATE.C's layers are missing. There is no conversion code here, and no proposal for any. The
method and the gates are those already used for openai/swarm and gpt-engineer: L1 is upstream's own
tests, unchanged; L2 is the sealed golden set replaying equal; L3 is both again after every module.

## 1. Pinned upstream, and the cut

| Item | Value |
|---|---|
| Repository | https://github.com/microsoft/autogen |
| Commit | `8390985108cb1e3881f5f7297765758d8ad2540c` (2026-11-12, "docs: build stable and 0.7.5 from caution docs branch (#8476)"), fetched 2026-12-25 |
| Package | `autogen-agentchat` 0.7.5, on `autogen-core` 0.7.5. Its `src` was last changed by `17d3aef9f` (2025-09-17) |
| Status | README: the project is archived and no longer maintained; the successor is Microsoft Agent Framework |
| License | Code: MIT (`LICENSE-CODE`). Documentation: CC-BY-4.0 (`LICENSE`). No upstream code is copied here. The fixtures hold inputs and outputs only; some of those outputs contain upstream's default selection prompt and feedback sentences |

**In the cut:** the two-agent conversation backbone (`RoundRobinGroupChat` with `AssistantAgent`
and `UserProxyAgent`, and the stop conditions) and one way of choosing who speaks in a group
(`SelectorGroupChat`).

**Why this cut.** Swarm hands control from one agent to another; gpt-engineer is one agent. What
neither has is a *manager* that owns the turn, and a *model* that decides who acts next. Those two
are what AutoGen is known for, and both sit in one package with a deterministic test suite.
Taking turns is the smallest form of the first, model selection the smallest form of the second,
and they share one base class, so the cut has no loose half.

**Out:** `Swarm`, `GraphFlow`, `MagenticOne`, teams inside teams, `SocietyOfMindAgent`,
`CodeExecutorAgent`, AutoGen Studio, the .NET half, and `autogen-ext` (model clients, tools).
`autogen-core` is a dependency of the cut, not part of it.

## 2. Size (measured at the pin)

| Part | Files | Lines |
|---|---:|---:|
| Tracked files, whole repo | 1,837 | |
| All `.py` | 546 | 112,463 |
| `autogen-agentchat/src` | 44 `.py` | 11,085 |
| `autogen-agentchat/tests` | 20 `.py` | 11,141 |
| `autogen-core/src` (dependency) | 67 `.py` | 9,166 |
| **The cut** | | **6,698** |

The cut, file by file (under `autogen_agentchat/`): `teams/_group_chat/` `_base_group_chat.py` 834,
`_selector_group_chat.py` 730, `_round_robin_group_chat.py` 328, `_base_group_chat_manager.py` 326,
`_chat_agent_container.py` 213, `_events.py` 113, `_sequential_routed_agent.py` 72; `agents/`
`_assistant_agent.py` 1,703, `_user_proxy_agent.py` 249, `_base_chat_agent.py` 245;
`conditions/_terminations.py` 614; `messages.py` 693; `base/` and `state/` 578 together. Lines
include docstrings, which are long in these files.

## 3. Upstream tests, run with no changes

```
$ uv sync --locked --all-extras --python 3.12 --no-install-package llama-cpp-python
$ cd python/packages/autogen-agentchat && python -m pytest -n auto -q -rsxXf
376 passed, 5 skipped, 164 warnings in 14.26s        # Python 3.12.2
376 passed, 5 skipped, 164 warnings in 15.58s        # Python 3.11.13, the version upstream's CI uses
```

The versions are upstream's own, from `python/uv.lock` (pydantic 2.10.6, openai 1.93.0, pytest
8.3.4). `git status` in the checkout was empty afterwards. No test failed.

What did not run, one by one:

| Test | Reason given | Why |
|---|---|---|
| `test_assistant_agent.py:3467`, `:3503`, `:3540` | `ANTHROPIC_API_KEY` not found | Calls a live model |
| `test_group_chat_endpoint.py:83` | `GEMINI_API_KEY` not set | Calls a live model |
| `test_group_chat_endpoint.py:98` | `OPENAI_API_KEY` not set | Calls a live model |

One locked package was left out: `llama-cpp-python` 0.3.8 would not compile on this machine
(CMake configuration). It is an extra of `autogen-ext`, outside the cut, and no test of
`autogen-agentchat` was skipped or failed for want of it.

**Verdict on the baseline:** it stands. Only `autogen-agentchat`'s tests were run, because the cut
is inside it; those of core, ext and Studio were not.

## 4. Behaviour contract

What a caller can observe. Each line names the golden case that freezes it; the names are the
first three characters of the files in `tests/golden/autogen/expected/`. Lines marked **†** are
defects or silent failures listed in section 7. The contract keeps them: L1 and L2 are about being
the same, and mending comes after, where it can be measured.

Paths: *manager* is `_base_group_chat_manager.py`, *container* `_chat_agent_container.py`, *team*
`_base_group_chat.py`, *selector* `_selector_group_chat.py`, *assistant* `_assistant_agent.py`.

**The team and its turns**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-01 | Agents speak one at a time in the order given, and wrap around | `_round_robin_group_chat.py` 72–82 | D01 |
| B-02 | Every agent hears the task and every other agent's reply, but only the final message of a turn, not its tool calls. Its own reply is in its context as an assistant message, the others' as user messages with a source | container 56–66, 144–149 | D01, D08 |
| B-03 | The result holds the task, then every message and event in order, then a stop reason in words | team 540–564 | D01, D08 |
| B-04 | `max_turns` counts turns, not messages, and starts again after a run that ended normally | manager 210–227 | D01, D05 |
| B-05 | A run without a task continues where the last ended: same histories, next speaker | team 456–458, `_round_robin_group_chat.py` 72–82 | D05 |
| B-06 | With no task and no history, the first model is called with the system message alone | manager 104–132 | D07 |
| B-07 | `reset()` clears histories, order, turn count and previous speaker (but see B-23) | `_round_robin_group_chat.py` 51–56, selector 108–114 | D06, S20 |
| B-08 | Refused with `ValueError`: an empty task list, a task that is not a string, message or list, `max_turns=0`, no participants, two of one name, a name that is not an identifier, one participant for a selector | team 456–481, manager 61–68 | D25 |
| B-09 | A second run while one is going is refused, and the first is not disturbed | team 483–485 | D26 |
| B-10 | Streamed pieces are shown as they come and left out of the result | team 557–560 | D27 |
| B-11 | State saved as JSON and loaded into a new team restores histories, unheard messages, turn count, and next or previous speaker | container 197–213, `_round_robin_group_chat.py` 58–70, selector 116–132 | D20, S19 |

**Stopping**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-12 | A stop condition sees the messages since its last call, after each turn, and once on the task before anyone speaks | manager 127, 159, 195–209 | D02–D04 |
| B-13 | † A stop word in the task ends the run with no agent called. The message limit counts the task | `_terminations.py` 83–94, 132–147 | D04, D02 |
| B-14 | `\|` stops on either, `&` on both, each remembering that it was met | `base/_termination.py` | D28 |
| B-15 | A token limit adds up the usage on the messages, and stops after the turn that reached it | `_terminations.py` 275–289 | D29 |
| B-16 | A handoff to a name, a source, a tool by name, a text message, and an outside signal each stop a run. A tool summary is not a text message | `_terminations.py` 332–556, 588–604 | D33 |

**An agent's turn**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-17 | With default settings a tool call costs one model call: the tool's text is the reply, as a `ToolCallSummaryMessage` | assistant 1316–1327, 1498–1534 | D08 |
| B-18 | With reflection, a second call is made with no tools and `tool_choice="none"`, and its text is the reply | assistant 1409–1496 | D09 |
| B-19 | With `max_tool_iterations` above 1 the loop goes on until a reply is text; at the cap, the last result is the reply | assistant 1149–1327 | D10, D11 |
| B-20 | Several calls in one message run at once; results keep the order of the calls | assistant 1200–1212 | D15 |
| B-21 | † An exception in a tool, malformed arguments and an unknown tool each become a result with `is_error` true, and the run goes on. The other agents receive only the text | assistant 1545–1625 | D12–D15 |
| B-22 | Nothing stands between a model's request for a tool and the tool running | assistant 1536–1615 | D16 |
| B-23 | An error in an agent ends the run: `RuntimeError`, with the original type and traceback as text. An error before the first turn keeps its own type. † The team is damaged afterwards | container 150–159, team 553–554, manager 153–156 | D17–D19, D32, S15, S24 |
| B-24 | The first of several handoffs in one message wins, with a Python warning. Ordinary calls in that message travel with it as context, † as assistant and tool messages in the receiver's history | assistant 1328–1407 | D24 |
| B-25 | † When turns are fixed, a handoff's target is not followed | `_round_robin_group_chat.py` 72–82 | D23 |
| B-26 | Tool schemas come from the function's signature and docstring; a parameter without a default is required | `autogen_core.tools` | D31 |
| B-27 | † Memory is asked before each turn, and what it returns is added to the history each time | assistant 1028–1053 | D34 |
| B-28 | A bounded history sends the last n messages, so the task itself drops out | `autogen_core.model_context` | D35 |
| B-29 | A person takes a turn like any agent: a request event, then one string from `input_func`. No time limit. If the input fails, the run ends with an error | `_user_proxy_agent.py` 186–237 | D21, D22 |
| B-30 | Cancelling raises `CancelledError`; † the turn under way may still finish and be heard by the others | team 544–549 | D30 |

**A model picks the speaker**

| # | Contract | Where | Golden |
|---|---|---|---|
| B-31 | One request with one message: roles, candidates and the conversation as `source: text`. It is a system message for OpenAI families and a user message for all others. The list of roles is always everyone, whoever the candidates are | selector 203–243 | S01, S12, S18 |
| B-32 | The previous speaker is left out of the candidates unless repeats are allowed | selector 195–199 | S01, S03 |
| B-33 | With one candidate the model is not asked. In a group of two it is asked once, and after that they alternate | selector 211–214 | S02 |
| B-34 | No name, several names, or the previous speaker's name is answered with a sentence of feedback, and the model is asked again, up to 3 times by default | selector 246–300 | S04–S06 |
| B-35 | † After the last attempt the previous speaker goes again, or the first candidate if there is none, and the run does not say so | selector 302–308 | S07, S08, S14 |
| B-36 | A name counts as a whole word and case-sensitively; spaces or `\_` may stand for underscores. "not planner" picks planner | selector 310–341 | S21 |
| B-37 | A selector function goes first; when it returns nothing, the candidate function and the model decide. A name that is not in the team is an error | selector 161–177 | S09, S11, S28 |
| B-38 | A candidate function narrows the list the model is shown; an empty list or a stranger is an error. † The model's answer is not held to the list | selector 180–194, 274 | S12, S13, S15, S27 |
| B-39 | The choice is visible in the stream only with `emit_team_events` | manager 230–238 | S17, S25 |
| B-40 | A custom prompt is a Python format string; any other brace in it raises `KeyError` | selector 236–238 | S22 |
| B-41 | † Tokens spent on choosing are not in the result and no limit counts them | selector 246–272 | S16 |

## 5. Golden set

`tests/golden/autogen/golden.py`: **63 cases** (35 with two agents taking turns, D; 28 with a model
picking the speaker, S), expected outputs in `expected/`, sealed by `MANIFEST.sha256`.

- **Method.** Characterization tests, also called golden-master tests: record what the old code
  does, seal it, and hold the new code to it. A scripted model stands in for the real one through
  `autogen_core`'s public `ChatCompletionClient` interface. It returns prepared replies in order and
  records every request. Each case holds the requests, the stream, the stop reason, any exception,
  the tools that ran, and how many prepared replies nobody asked for.
- **What is left out of a record.** Message ids and times, which differ on every run, and everything
  after the first line of an error, which is a traceback with local paths.
- **Recorded from upstream** at the pin, before any conversion code exists, so a conversion
  cannot shape its own baseline.
- **Repeats.** 20 replays in a row on Python 3.12.2 and one on 3.11.13, all 63/63 equal.
- **Coverage.** The cases reach 92% of the selector's statements, 90% of the manager's, 84% of round
  robin's, 82% of the assistant's, 81% of the stop conditions', 80% of the team's, 76% of the human
  proxy's and 71% of the container's.

**Does it notice a change?** Eleven copies of upstream, each with one change, and one copy with none:

| Change | Cases that differ |
|---|---|
| None | none, 63/63 |
| List of active speakers cleared at the start of a run | D18, D19, S24 |
| Turn count cleared at the start of a run | D30, S23 |
| Model's answer looked up among the candidates only | S06, S07, S13 |
| The selector function's choice remembered as previous speaker | S09, S10 |
| Selection history cleared before a state is loaded | S19 |
| Unheard messages cleared before the agent runs | D18 |
| Stop word ignored in the user's message | D04 |
| Tool errors reported as successes | D12, D15 |
| Round robin starts from the first agent in every run | D05, D20 |
| One word of the feedback sentence changed | S04, S08, S14, S16, S25 |
| `max_turns` off by one | 48 of the 63 |

**Is the seal real?** One byte of one expected file changed (`a1` to `z1` in D01):

```
$ python golden.py check
expected/ does not match MANIFEST.sha256 (fixtures were edited)
DIFF D01_two_agents_alternate_and_hear_each_other
62/63 cases equal
$ echo $?
1
```

With the byte put back: `63/63 cases equal`, exit 0. `tests/test_golden_autogen.py` repeats the seal
check, and the check that an edited, a missing and an added file are each found, in every run of
this repository's tests. The replay itself needs upstream, so it is not in CI.

**Run.** In upstream's environment (section 3):

```
python <sate.c>/tests/golden/autogen/golden.py check                    # upstream
AUTOGEN_IMPL=<package> python <sate.c>/tests/golden/autogen/golden.py check   # a conversion
```

**Limits.** Replies are written by hand, not captured from a live model, so the set says what the
framework does with a reply, not what a model would say. Not covered: teams inside teams, pausing
and resuming, `TimeoutTermination` (it depends on the clock), structured output, images, saving a
team's *configuration*, a caller's own runtime, and tools that stream.

## 6. Layer gap diagnosis

What is there, what is missing, and where something exists but in another shape. A diagnosis only.

| Layer | There | Missing | Exists, in another shape | Evidence |
|---|---|---|---|---|
| **S** (Create: restore, scope, budget) | `save_state` and `load_state` for a whole team, in JSON; stop conditions; `max_turns` | Nothing saves by itself: a run that dies between saves is gone. No statement of the job separate from the first message. No limit in money | Budgets are stop conditions, checked after a turn, so they are passed before they are noticed, and the selector's spending is outside them. What a condition has counted is not in the saved state. A failed run leaves its turn count and its active speaker behind | D18–D20, D29, D30, S16, S19, S23 |
| **A** (Act) | The larger part of the package: the agent's loop, tools, turns, selection | Nothing structural | The agent's own loop (tools) and the team's loop (turns) have separate caps, and neither knows of the other | D10, D11 |
| **T** (Eval) | Nothing that judges. An error flag on each tool result | No verdict on a reply, no accept or revise, no evidence attached to an output | Being *finished* is a matter of words in the text ("TERMINATE") or of a count, and is reported in the same field as running out of turns. The error flag stops at the agent that ran the tool | D03, D04, D12, S07 |
| **E** (Improve, Adopt change) | Nothing | No proposal, no version, no trial, no way back | A team can be written out as a configuration, which could carry a version, but the selector function cannot, as its docstring says | |
| **.C** (contact) | A manager that owns the turn; broadcast; a model, a function or a fixed order that picks the next speaker | No record of who owes what to whom; no return path; no cap on contact between a given pair | The *next speaker* is decided, not the *next task*: nothing says what the chosen agent was chosen for. A handoff names a receiver, and these two teams do not follow it. Everyone hears everything | D01, D23, S01, S07, S13 |

HURM, the four supports:

| Support | In AutoGen | Where the shape differs |
|---|---|---|
| **H** · Human | `UserProxyAgent`, a participant with a turn | A person is asked when the turn order comes round, not when something needs an answer. No approval before a tool runs (B-22). No time limit on waiting, and a failed input ends the run (B-29) |
| **U** · toolUse | Workbenches, function tools, handoffs as tools | Reading and acting are not told apart. A handoff is a tool whose result is control flow |
| **R** · Runtime | `autogen_core`'s message runtime inside each team, cancellation, token counts on messages | The turn state lives in the manager's private fields, some of which reset neither saves nor clears (D19). Retries and time limits are left to the model client |
| **M** · Memory | A history per agent, a second copy of the conversation in the manager, a third for the selector, and an optional memory store | Three copies that can come apart (S19, D18). Memory is read by adding to the history (D34); nothing in the cut writes to it, and entries carry no source or date unless the caller adds them |

## 7. Upstream defects and silent failures

Each was reproduced at the pin and is frozen by the case named. "Silent" means the caller gets no
exception and nothing in the result says so; some write a line to the trace log.

**Defects: the code does not do what its own documentation or its own checks say.**

| # | Symptom | Trigger | Evidence |
|---|---|---|---|
| U-1 | A team that has had one agent error never works properly again. Each later run ends after a single turn with "The group chat is stopped.", as if it were done. `reset()` does not mend it. **Silent** | Any exception in an agent, such as a model service being down for a moment, then another run of the same team. The failed agent stays in `_active_speakers` (manager 84, 153–156, 193), which nothing clears | D18, D19, S24 |
| U-2 | After an agent error, the agent's next request holds the same messages twice. **Silent** | As U-1, for an `AssistantAgent`: its history already has the messages, and the container's buffer is cleared only after a success (container 133, 144) | D18 |
| U-3 | The run after a failed or cancelled one gets fewer turns than `max_turns`. **Silent** | The turn count goes back to 0 only when a run ends normally (manager 205, 223). Seen: 1 turn instead of 3 after a cancelled run, 1 instead of 2 after the selection model failed | D30, S23 |
| U-4 | An agent the candidate function excluded speaks anyway. **Silent** | The model answers with that agent's name: the answer is checked against all participants, not the candidates (selector 274) | S13 |
| U-5 | The previous speaker is refused although the candidate function listed it. The docstring says `allow_repeated_speaker` is ignored when a candidate function is set | The model picks the previous speaker (selector 287–300). It costs extra model calls, and after the last attempt the fallback picks the same agent | S27 |
| U-6 | The same agent speaks twice in a row although repeats are off. **Silent** | A selector function picks it, then returns nothing on the next turn: its choices are not recorded as previous speaker (selector 170–177) | S10 |
| U-7 | The selection prompt holds the whole conversation twice. **Silent** | `load_state` on a selector team that has already been used: it adds to the history without clearing it (selector 124–132) | S19 |
| U-8 | The selection model's tokens are missing from the result, and `TokenUsageTermination` does not count them. In the case, 90 tokens are used and 30 reported, and a limit of 45 does not stop the run. **Silent** | Any selector team in which the model is asked | S16 |

**Silent by design: it works as written, and the caller is not told.**

| # | Symptom | Trigger | Evidence |
|---|---|---|---|
| U-9 | A selection that failed looks like one that succeeded. The agent barred from repeating speaks again, or one outside the candidate list does | The model names nobody valid in 3 attempts. The fallback is in the docstring; that it happened is only in the trace log | S07, S08, S14 |
| U-10 | A tool's failure reaches the other agents, and the selection model, as an ordinary reply ("tool failed") | Any tool error with default settings. A custom summary format can add the flag | D12, S26 |
| U-11 | The run ends with no agent called, and the stop reason reads as success | The stop word is in the user's own task, as in "say TERMINATE when done". `sources=` avoids it | D04 |
| U-12 | A handoff is announced ("Transferred to carol"), and someone else speaks next | An agent with handoffs in a round-robin team | D23 |
| U-13 | The same memory is added to the history again on every turn, so the prompt grows with copies | Any `ListMemory` on an agent that speaks more than once | D34 |
| U-14 | Another agent's tool calls enter the receiver's history as assistant messages, as if they were its own | A handoff in the same message as ordinary tool calls. Upstream's open issue [#8238](https://github.com/microsoft/autogen/issues/8238) describes the same thing | D24 |
| U-15 | A reply the caller never saw is in the other agents' histories | Cancelling while an agent's model call is returning | D30 |

Except for U-14, a search of upstream's issues by key terms found no report of these. That was a
short search, not proof that there is none.
