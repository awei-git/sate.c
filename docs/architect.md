# The architect: from plain words to a running system (design)

Status: design, for review before the build. Nothing on this page is implemented yet.

The architect is a SATE.C system whose output is another SATE.C system. The human says in plain
words what they want. The architect asks for the details it lacks, writes the system, checks it
and hands it over to run. It is one more project file on
[the one template](../framework/project.template.json), run by the same engine as every other
system ([`bindings.md`](../framework/bindings.md) §5: a system that builds systems).

Its first version is written by hand: something has to exist before it can build anything,
including itself. Every later version is built by the architect from its own requirement (§6).

## 1. One engine first

The repository has two engines today:

- `satec run` reads the YAML form. It has the framework's role semantics:
  - every agent runs the full lifecycle;
  - Evaluator and Evolver bindings, Adopt change, Human judgment points;
  - handoff and peer-led assembly, pools, fan-out, a system called as a tool, the auditor,
    the queue.
- `satec exec` reads the JSON template. It has four flow ops and none of the above:
  - an evaluator is only a prompt that returns JSON;
  - a run cannot ask the human;
  - no agent calls a tool itself.

The architect needs both halves, so the two become one:

- **The `satec run` engine reads the JSON template.** `core.Agent`, `System`, the interface,
  HURM and `AdoptGate` stay as they are. A loader maps the template's keys onto them. The
  template already has most of what is needed: `hurm.human.gates` carries the I-17 fields,
  `agents[].tools` the per-agent tool list, `agents[].role` the four roles, and `lifecycle` both
  `revise_max` and `improve_n`.
- **`satec exec`'s ops become stage methods of that engine.** Stage methods are already looked up
  by name (`methods.lookup`):

  | `satec exec` today | In the one engine |
  |---|---|
  | `agent_step` (a prompt step) | a Worker's or Evaluator's Act: the agent's `steps` run as model calls |
  | `flow` | the Orchestrator's plan: assign → collect → combine (`bindings.md` §1). Only a system with several agents has one |
  | `repeat` | the Eval route `revise`, bounded by `lifecycle.revise_max` |
  | `branch` | a step of the Orchestrator's plan |
  | `tool` | a call through the interface, under the whitelist |
  | parallel `agent_step` | bounded fan-out (`interactions.fan_out_max`) |

  One Worker with an Evaluator runs as a handoff (`interactions.assembly: handoff`), with no
  Orchestrator.
- **The YAML form becomes an input the loader converts.** The research-assistant example keeps
  producing its expected output. Then `satec run` and `satec exec` are one command.

The other way to get one engine would be to grow `satec exec` until it has the role semantics.
That means writing the lifecycle, Adopt and the judgment points a second time, so this page
recommends against it.

## 2. What the engine lacks, and the framework part each one is

| Needed | Framework part | What changes |
|---|---|---|
| Ask the human during a run | H: judgment points (`support.md` §2.1, I-17). A Worker's H binding covers task intent and acceptance criteria (`bindings.md` §2). Escalation comes "with evidence and one small question" (P1 §Action) | One `hurm.human.gates` entry per point, each with its cap, timeout, timeout action and escalation path. The engine asks through `Human.decide`. Answers come from the console (the Terminal), a file in the state directory, or a script (replay) |
| An agent calls whitelisted tools itself | U: the interface enforces the whitelist (`support.md` §1). A missing tool is blocked, logged and held (I-10). Every write is read back (I-13) | An agent's reply may ask for a call. The interface checks the agent's `tools`, runs the call (with read-back for an act tool) and gives the result back within the same Act. Each step is bounded by a budget line on tool calls. No new key |
| Call another system as a tool | U: delegate mode; recursion (`bindings.md` §5). The `satec run` engine already does this for YAML (`system.<name>`) | A whitelist entry with `mode: delegate` whose entrypoint names a project file. The child runs inside the smaller of its own budget and the caller's grant, and returns its stamped probe. Template: `entrypoint.kind` gains `system` |
| Evolver and Adopt change on the JSON path | The Evolver binding as written (`samples/agents/evolver.yaml`); Adopt change (I-1); protected criteria (I-2); H decides adopt or roll back (I-14, I-17) | `lifecycle.improve_n` turns it on. Prompts and methods are `definitions`, versioned through Adopt. Runtime's final check is the system's own replay set (I-7). The criteria and their instruments are outside every agent's write scope |

Each new key goes into the template and nowhere else (`project-file.md` §13).

## 3. The architect

The four roles, as `bindings.md` defines them. No other role.

| Agent | Role | Act | Output |
|---|---|---|---|
| `asker` | Worker | Turns the human's words into a requirement: goal, criteria in plain words with pass and fail examples, budget, and what stays open. Asks the human at its judgment points | `requirement.json` |
| `designer` | Worker | Writes the system: `project.json` (flow included), the tools and their tests, the regression cases. Calls `satec build` as a tool when the requirement fits the Markdown pattern (§4) | a built directory |
| `checker` | Evaluator, binding as written | Judges the built directory with its instruments (§3.2) | verdict per criterion, or abstention |
| `evolver` | Evolver, binding as written | Diagnoses the failures the Workers were sent back with and proposes method changes, through Adopt | versioned proposal |
| `coordinator` | Orchestrator | Plan: asker → human approves the criteria → designer ⇄ checker → Output | the combined result |

### 3.1 The human fixes the criteria

The criteria reach the human in plain words, each with one example that passes and one that
fails. No test code goes to the human.

- The human approves them at the judgment point `acceptance_criteria` (authority: the owner of
  the protected criteria; cap, timeout and `on_timeout: freeze`, since no default is safe here).
- Approved criteria become the built system's `protected_criteria` (I-2).
- The approval is recorded in the run log with the human's id.
- No agent approves criteria. A drafted criterion that nobody approved stops the run at that
  point.

### 3.2 The gate, and who checks the checks

The `designer` writes the checks, and an LLM could write checks that pass anything. The
`checker`'s instruments are deterministic:

1. the template check (`tools/project_file.py`);
2. the executor's own check;
3. the built system's replay set: a known-bad result is refused, a known-good one is accepted
   (the cases `satec build` already derives);
4. **calibration (I-9).** The human's pass and fail examples from §3.1 are the reference answers.
   Every check the designer wrote must pass each pass example and refuse each fail example.
   Until it does, the check has no veto;
5. a live run of the built system, under its call cap, called as a system tool (§2).

### 3.3 Where it lives

- Under `prototype/architect/`: its project file, its tools, its regression cases and their
  tests.
- Run by `python -m satec`, covered by CI, and linked from `README.md`, `docs/prototype.md`
  and `docs/builder.md`.
- What the human answers during a live run stays in the run's state directory, outside the
  repository. It is committed only as a deliberate example.

## 4. The Markdown form

[`builder.md`](builder.md) is frozen as one ready-made pattern: the "rewrite files until the
checks pass" family. Nothing more is added to it. The `designer` may write the Markdown form and
call `satec build` as a tool, or write `project.json` directly. Either way the result passes the
same gate (§3.2). New shapes (schedules, memory across runs, agents that call tools) are written
as project files, not as Markdown sections.

## 5. Build order

1. **One engine** (§1). The JSON loader and the stage methods. All existing tests pass on it:
   the YAML examples through the converter, and the `satec exec` examples unchanged.
2. **The four capabilities** (§2), one at a time, each with tests and a replay case.
3. **The architect's project file, written by hand** (the bootstrap), with its regression cases.
4. **Proof** (§6), recorded in `builder.md` §7.

## 6. Proof

- **Fixed point.** The architect's own requirement, in prose, goes to the architect. The system it
  builds has to run the architect's regression cases with the same results.
- **Two or three other domains, one of them not "rewrite a file".** For example a scheduled report
  that reads data, writes a summary on a schedule and keeps state across runs. Each requirement
  is written by someone who has not seen the architect's prompts.
- **A live run with at least one revision round**, on the subscription through the `claude`
  command line, under a call cap. One already exists for a built system: `storefront-sale` on
  `claude-haiku-5-5` was sent back twice by its Evaluator and accepted in round 3, using 9 of its
  9 allowed calls. The architect's own run still needs one.
- **Recorded per run:** what passed, what failed, and every point where a human was asked.

## 7. Decisions for the human

1. **One engine through the `satec run` engine** (recommended, §1), or grow `satec exec`
   instead?
2. **How a live run asks.** Recommended: in the Terminal, through the console. A file in the state
   directory works for runs nobody is watching. Which one should the live proof use?
