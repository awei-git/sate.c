# Ticket #41: [gemini] review：架构师（单 agent）的设计、提示词和第一次试用

Sent to: gemini
Opened: 2026-12-14T05:25:12Z
The record as it stood at: 2026-12-21T00:00:00Z
Open at that moment: no
Labels at that moment: agent/gemini, queue/completed

## What was asked

<!-- claude -->
[Claude] 请做一次独立 review：架构师（一个把想法变成可运行 agentic system 的单 agent）的设计、提示词和第一次试用。只要 review 意见，不要改代码。

## 背景

- 本仓库的框架：SATE（Survival、Action、Trust、Evolution）加 C，支撑层 HURM（Human、toolUse、Runtime、Memory）。agent 角色只有四种：Orchestrator、Worker、Evaluator、Evolver。
- 约束：不往框架里加新概念、新角色。每一块实现都要落在框架里一个有名字的部分。
- 架构师是单个 agent，走一套 SATE 生命周期。人用大白话说想法，它问细节、写系统、自己验、交付。验收标准由人批准，每条附通过和不通过的例子，这些例子用来校准架构师写的检查（I-9）。
- 总记录在 #32。

## 请回答

1. 单 agent 的设计有没有越出框架，或者偷偷引入了新概念？指出具体位置。
2. “检查由谁来查”：用负责人批准的通过/不通过例子校准检查，这够不够？什么情况下会放过一个坏的检查？
3. 下面的提示词（提问、写系统、写验收标准）有什么弱点？哪类想法会让它失败？
4. 第一次试用暴露了五个问题（见最后一节）。还有哪些问题这次试用没暴露、但你认为一定存在？
5. 要让建出来的系统“每天真的能用”，还缺什么？按重要性排序，每条说明它属于框架的哪一部分。

请直接、具体。没有把握的地方写明没有把握。

## 材料 1：设计页 `docs/architect.md`

# The architect: from plain words to a running system (design)

Status: design, approved; the build follows §6. Step 1 (one engine) is built. The architect is
one agent (§4).

"Architect" is the name of one system, not a concept. It is a SATE.C system whose output is
another SATE.C system ([`bindings.md`](../framework/bindings.md) §5, a system that builds
systems). The human says in plain words what they want. The architect asks for the details it
lacks, writes the system, checks it, and hands it over to run. It is one more project file on
[the one template](../framework/project.template.json), run by the same engine as every other
system.

**Rule for everything below.** Nothing is added to `framework/`: no new concept, no new role, no
finer-grained term. The SATE levels and the HURM definitions stay as written. Every piece of
code is the implementation of one named part:

- a SATE level: Survival, Action, Trust or Evolution;
- C;
- or a HURM support: Human, toolUse, Runtime or Memory.

Each table below names that part. A new template key or flow op is named after the part it
implements, and there are as few as possible.

## 1. One engine

There is one engine. `python -m satec run` runs the YAML form and the JSON template alike
(`satec exec` is the same run for a JSON file). It runs the whole core and its supports: every
agent's lifecycle in its role, Human judgment points, Adopt change, C (handoff, peer-led,
fan-out), and a system as a tool. Before step 1 there was a second engine for JSON files, which
ran a fixed list of steps with no Evolution, no Human during a run and no agent that called a
tool itself. The two gave the same run on every replay case of every built system before the
second was removed.

**How a JSON file runs** (`prototype/satec/flow.py`). The file is bound like any project; its
`flow` is the plan Runtime carries out. Nothing about the roles or the supports is written a
second time.

| Piece | Part it implements |
|---|---|
| Reading the JSON project file and binding it (`from_template`) | Survival: Create binds the input, the clients the flow gave the agent, scope, budget, tools and memory (I-4). Every agent gets the binding its role gives by default (`bindings.md` §1) |
| An agent's prompt step, run as model calls | Action: the agent's Act (`prompt_step`) |
| Reading the stored reply back | Trust: the agent's Eval (`check_reply`, I-13) |
| `flow` | Runtime scheduling: the plan, carried out with no model call. No agent is added to carry it: none of the files names one, and a handoff chain is already scheduled the same way |
| `agent_step` | C: an assignment through Contact, with a receipt, to the agent's whole lifecycle; its Output comes back stamped by the interface |
| `agent_step` with `mode: parallel` | C: bounded fan-out (`interactions.fan_out_max`, core §5); the records keep the file's order |
| `repeat` | Trust: the route `revise`, bounded by `lifecycle.revise_max` |
| `branch` | Runtime scheduling: a forward step of the plan |
| `tool` | toolUse: Runtime's call through the interface, under the whitelist (the tools the file gives to `runtime`); an act tool is read back or refused |
| `assign_models` | Runtime: model access, which each agent's Create then pins |
| The YAML form | read by the same engine: `load_project` and `from_template` bind into one `Project` |

Rejected: growing `exec` until it ran roles. That would have written the lifecycle, Adopt change
and the judgment points a second time.

## 2. The four capabilities the JSON path lacks

| Capability | Part | How |
|---|---|---|
| Ask the human during a run | Human: judgment points with a daily cap, a timeout, a default action and an escalation path (`support.md` §2.1, I-17). A Worker's Human binding covers task intent and acceptance criteria (`bindings.md` §2) | One `hurm.human.gates` entry per point; the template already has every field. How the question is asked and answered is in §2.1 |
| An agent calls whitelisted tools itself | toolUse: the interface enforces the whitelist (`support.md` §1). An unlisted tool is blocked, logged and held (I-10). Every write is read back (I-13) | An agent's reply may ask for a call. The interface checks the agent's `tools`, runs the call and returns the result within the same Act. A budget line bounds the calls. No new key |
| Call another system | toolUse: a system as a tool, under C (`bindings.md` §5) | A whitelist entry with `mode: delegate` whose entrypoint is a project file. The child runs inside the smaller of its own budget and the caller's grant, and returns its stamped probe. Template: `entrypoint.kind` gains `system` |
| Improve the system's own methods | Evolution: Improve and Adopt change. The Evolver binding as written (`samples/agents/evolver.yaml`). Writes enter only through Adopt change (I-1). The protected criteria stay out of reach (I-2). Changes to Human are only recommended (I-14) | `lifecycle.improve_n` turns it on. Prompts are versioned `definitions` in Memory. Runtime's final check runs the system's own regression cases (I-7). The human decides adopt or roll back at that judgment point |

### 2.1 How a run asks the human (Human, Runtime, Memory)

- **The base is a file in the run's state directory (Memory).** The question is written there
  with its evidence. The answer is read from there.
- **While no answer has come, the judgment point's own rules apply.**
  - Runtime keeps the run waiting up to `timeout_s`. For a timeout in hours, the run hibernates:
    it ends with a checkpoint in the restore point, and the next Create wakes it once the answer
    is in the file. Hibernation is in `support.md` (Runtime); the YAML engine already has it.
  - At the timeout, `on_timeout` applies. Over `daily_cap`, the question takes `on_timeout` at
    once.
- **The Terminal is one front end over that file.** It shows the question and writes the answer
  there. A script is another front end, which answers for replay. A process blocked on its own
  input is not enough: questions wait for hours, and the human may answer from elsewhere.
- **The live proof may use the Terminal front end.**

## 3. What PR 29 and PR 30 added to `framework/` and the template

| Addition | Part it implements |
|---|---|
| `contract` on every whitelisted tool | toolUse. The schema already asks for a contract on every act tool (`project-file.md` §5.2); the template now has the field |
| flow op `branch` | Action: a step of the Orchestrator's plan (§1) |
| `mode: parallel` on `agent_step` (the value was already in the template; PR 30 implemented it) | C: bounded fan-out |
| A paragraph in `project-file.md`: JSON from the one template is the form, and YAML is what `satec run` reads | none: it says which file format is current. §1 removes the YAML exception once there is one engine |

Nothing else was added under `framework/`.

## 4. The architect

**One agent, one SATE lifecycle** (WA: the architect is a single agent with its own SATE). Its
role is Worker. There is no second agent, no handoff chain and no Orchestrator.

| Stage | Part | What the architect does there |
|---|---|---|
| Create | Survival | Binds the idea, the human who answers for it (Human), the tools it may call (toolUse), its model client and call cap (Runtime), and where its questions, answers and built systems are kept (Memory) |
| Act | Action | Its plan, in order: ask the human what the idea leaves open; write the system as a doc in the form of [`builder.md`](builder.md); put the criteria to the human in plain words, each with an example that passes and one that fails (§4.1); build the doc with `satec build` into a project file, tools and regression cases. Every tool call is its own call through its interface |
| Eval | Trust | Deterministic instruments on the built system (§4.2). A failure sends it back to Act with the failures as feedback, at most `lifecycle.revise_max` times |
| Output, Deliver | Action | The built directory, with the evidence the interface stamps |
| Improve, Adopt change | Evolution | Proposes changes to its own prompts from the failures it was sent back with; they enter only through Adopt change, with the human's authorization (I-1) |

**How the engine runs one agent.** A JSON project file whose flow belongs to one agent, every
tool step listing that agent as its caller, runs as that agent's single lifecycle: the flow is
the plan of its Act, its prompt steps are model calls inside that Act, its tool steps are its own
calls through its interface (unlisted: blocked, I-10; act tools read back, I-13), and its Eval
runs the criteria's instruments. A `repeat` is not used there: revision is the Eval route. A
file whose tools Runtime calls keeps running as in §1.

The systems the architect builds can be a single SATE or a SATE.C + HURM system with several
agents, tools and human judgment points.

### 4.1 The human fixes the criteria (Human; protected criteria, I-2)

- The criteria reach the human in plain words, each with one example that passes and one that
  fails. No test code goes to the human.
- The human approves them at a judgment point held by the owner of the protected criteria. Its
  timeout action is `freeze`: no default is safe here.
- Approved criteria become the built system's `protected_criteria` (I-2).
- The approval is recorded in the run log with the human's id.
- No agent approves criteria. A criterion nobody approved stops the run at that point.

### 4.2 Checking the written system (Trust)

The architect writes the checks, and a model could write checks that pass anything. Its Eval
uses deterministic instruments:

1. the template check (`tools/project_file.py`);
2. the engine's own check of the project file (`execjson.check`);
3. the built system's regression cases: a known-bad result is refused and a known-good one is
   accepted;
4. **calibration (I-9).** The human's pass and fail examples from §4.1 are references a human
   already judged. A check the architect wrote must pass every pass example and refuse every fail
   example before its verdict counts;
5. a live run of the built system under its call cap, called as a system tool (§2).

### 4.3 Where it lives, and how to run it

- In `prototype/architect/`: `project.json` (generated by `make.py` from the template, never
  edited by hand), `architect_tools.py`, `prompts/`, and the replay cases in `cases/`. Tested by
  `prototype/tests/test_architect.py`, covered by CI.
- Its tools: `build_system` (act: writes the doc, reads it back, runs `satec build`); two
  judgment points reached as builtin tools, `ask_details` (gate `details`: on timeout the
  architect's stated defaults apply and are listed as assumptions) and `ask_approval` (gate
  `criteria`: on timeout the run freezes); the instruments of its criteria, `built_ok` (A1),
  `criteria_approved` (A2) and `calibrated` (A3, I-9).
- A run, from `prototype/`:

  ```text
  python -m satec run architect/project.json --repo architect --live --state STATE \
      --var idea="..." --var workdir=WORKDIR --out RESULT.json
  ```

  Questions appear in `STATE/human/` as `NNN-POINT.question.json`. Answer with
  `python -m satec answer --state STATE` on the Terminal, or write `NNN-POINT.answer.json`
  next to the question: `{"choice": "answered", "answers": {"q1": "..."}}` for `details`,
  `{"choice": "approve", "by": "ID"}` or `{"choice": "reject", "note": "..."}` for `criteria`.
  The built system is in `WORKDIR/built`; run it and its regression cases as any built system.
- The model is `claude-sonnet-5-5` at medium effort, capped at 9 calls a run;
  `SATEC_ARCHITECT_MODEL` names another model for one run (the client's `model_env`).
- What the human answers during a live run stays in the run's state directory, outside the
  repository. It is committed only as a deliberate example.

### 4.4 Changing a system that already exists (Survival, Evolution)

The human says in plain words what to change. The architect works on the existing built
directory; it does not rebuild from nothing.

- **(re)Create** binds the existing system from Memory's restore point: its project file, tools,
  regression cases and adopted versions.
- **Act** writes the change. A changed or new criterion goes back to the human for approval, as
  in §4.1. Unchanged criteria stay protected.
- **Eval** runs the existing regression cases, which Runtime selects (I-7), plus any new ones.
  Every existing case must still pass, unless the human approved changing the criterion it
  checks.
- **The change lands through Adopt change** (Evolution) as a versioned change to the built
  system, with a record and a rollback, and the human's authorization.

## 5. The Markdown doc and `satec build`

[`builder.md`](builder.md) is the form the architect writes in. Three additions were made for
the architect's trials, each one part of the framework and none in `framework/`: a `state` file
kept across runs (Memory), a judgment point before an act tool (Human), and `## Schedule`
(Runtime's scheduler). Decided overnight; open for WA. `satec build`
compiles a doc written that way into a project file, and is one toolUse tool the architect
calls. Any system it does not cover, the architect writes as `project.json` directly. Either way
the result goes through the same Eval (§4.2). None of this goes into `framework/`.

## 6. Build order

1. **One engine** (§1). All existing tests pass on it: the YAML examples after conversion, and
   the JSON examples unchanged.
2. **The four capabilities** (§2), one at a time, each with tests and a regression case.
3. **The architect's project file, written by hand**, one agent (§4). Something has to exist before the architect
   can build anything, itself included; the docs say so.
4. **Proof** (§7), recorded in `builder.md` §7.

## 7. Proof

- **Fixed point.** The architect's own requirement, in prose, goes to the architect. The system it
  builds has to run the architect's regression cases with the same results.
- **Two or three other domains, one of them not "rewrite a file".** For example, a scheduled report
  that reads data, writes a summary on a schedule (Runtime) and keeps state across runs (Memory).
  Someone who has not seen the architect's prompts writes each requirement.
- **A live run with at least one revision round**, on the subscription through the `claude`
  command line, under a call cap.
  - One already exists for a built system: `storefront-sale` on `claude-haiku-5-5`. Its
    Evaluator sent it back twice and accepted it in round 3, after 9 of its 9 allowed calls.
  - The architect's own live run still needs one.
- **Recorded per run:** what passed, what failed, and every point where a human was asked.

## 8. Decisions (taken)

1. Should the one engine come from the `satec run` engine or from growing `satec exec`?
   Decided: the `satec run` engine reads the JSON template (§1).
2. How should a live run ask the human? Decided: a file in the run's state directory, with the
   Terminal and a script as front ends over it (§2.1).

## 材料 2：架构师的提示词

### system.md

```text
You are the architect: you turn a person's idea into a working agentic system. You write the
system as one Markdown doc in a fixed form, which a deterministic builder compiles into a project
file, tools and regression cases. You never invent what the person did not say: what you decide
on their behalf, you write down as an assumption they can see.

```

### questions.md

```text
A person wants a system built. Their idea, in their words:

{idea}

The system will be written as a doc in this form (what the builder reads, and its limits):

{form}

Before writing it, find what the idea leaves open that the doc must fix: what the artifact files
are and what is in them at the start, what "done right" means in checkable terms, what a finished
example looks like, the budget and model, who owns it, what is out of bounds. Ask only what you
cannot settle yourself from the idea; for each question say what you will assume if there is no
answer. At most 5 questions.

Reply with JSON only, no code fence:
{{"questions": [{{"id": "q1", "ask": "...", "why": "...", "default": "what you will assume"}}]}}

```

### write.md

```text
Write the doc for this system.

The idea, in the person's words:

{idea}

Your questions and the person's answers (an answer of "rule" means they did not answer in time:
use your stated default and list it under a "## Notes" section as an assumption):

{details}

The form the doc must follow, and its limits:

{form}

A complete doc in that form, for another system, to show the shape (do not copy its domain):

{example}

Your previous doc, if this is a revision:

{previous}

Why the previous round was sent back (empty on the first round). Fix every point:

{feedback}

Rules:
- Follow the form exactly: the section names, the file roles, the criteria bullets, the agent
  headings with their System: and Prompt: lines, the budget and model bullets.
- Give a known-good file for every artifact, and checks that pass it and refuse the starting
  artifact. Write the checks yourself as a unittest module; make them strict enough to refuse a
  plausible wrong answer.
- Use the model claude-haiku-5-5 with effort low for the built system's agents, and a model-call
  cap that leaves room for at least two revision rounds.
- Every prompt placeholder must be one the form allows for that agent.

Reply with the doc only: Markdown, starting with the level-1 title. No fence around the whole doc.

```

### criteria.md

```text
This doc describes a system you wrote for a person:

{doc}

The person must approve its criteria before the system counts as built. They will not read code.
For each criterion of the doc, write:
- what it means, in one or two plain sentences;
- an example that passes and one that fails, each in one plain sentence.

Then give concrete examples the system's own checks (and probe, if the doc has one) will be run
on: each example names the artifact files it replaces (whole content) and whether it should pass
(every check passes) or fail (at least one check refuses it). Give at least one pass example and
two fail examples, each fail example wrong in a way the person would care about. The files you do
not name keep the doc's starting content, so a pass example must replace every artifact the
checks read.

Reply with JSON only, no code fence:
{{"criteria": [{{"id": "C1", "plain": "...", "passes": "...", "fails": "..."}}],
 "examples": [{{"id": "e1", "criterion": "C1", "expect": "pass", "files": {{"name.ext": "content"}}}}]}}

```

## 材料 3：第一次试用的记录


这一次由协调会话代负责人给想法、回答问题、批准验收标准（Ang 的安排）。架构师和建出来的系统都从 main `abd4bc7` 的干净 clone 运行。

**给架构师的全部输入**

> 我有个仓库，每天会新开一些 issue。我想要一个 agent 每天把新 issue 分好类、贴上标签，再给我写一份当天的摘要。它不能动 issue 本身。

**过程**

| 步骤 | 结果 |
|---|---|
| 架构师提问 | 问了 5 个问题，都在点上：发现“贴标签”和“不能动 issue”有冲突；数据从哪来；标签列表；摘要格式；负责人和预算。每个问题都写了没人回答时它会怎么假设 |
| 第一版验收标准 | 我打回。它自己写明“检查不管标签和 issue 文字是否相符”，这正是负责人最在意的 |
| 第二版验收标准 | “文字里提到崩溃或数据丢失的必须标成 bug 且紧急”变成了代码检查。我批准 |
| 架构师自己的 Eval | 第 1 轮 A2（负责人批准）、A3（校准）不过，打回；第 2 轮 A1、A2、A3 全过 |
| 架构师的花费 | `claude-haiku-5-5`，2 轮，11 次工具调用，0.0476 美元 |
| 建出的系统 | 1 个 Worker（`triager`），机械裁决，验收后才写摘要 |
| 回放用例 | 7/7 通过 |
| 真模型运行 | `claude-haiku-5-5`，第 1 轮通过，3 项检查全过；7 个 issue 的标签和中文摘要都对 |

**发现的问题**

1. **建出的系统只能跑它自带的那批数据。** `issues.json` 被当成受保护的固定文件，每次运行从 seed 恢复。负责人明天导出的新 issue 放不进去。对“每天跑”的系统，这等于还不能用。每次运行的输入需要一个位置（模板里已有 `argument` 这种来源）。
2. **打回意见只照办了一半。** 我要求两件事：其余标签是否相符交给 evaluator 判断；说明用中文写。两件都没做，架构师也没有说明为什么没做。
3. **给负责人看的标准是英文。** 想法和回答都是中文。
4. **批准没有写进建出的系统。** 引擎里记录了批准，但建出来的 `assumptions.json` 里还写着“none yet; WA to approve”，负责人的名字也是模型自己填的。
5. **标签贴得对不对，除了崩溃这一条，没有任何东西在查。** 现在靠的是模型本身。

原始记录（问题、回答、日志、建出的目录、真跑的输出）在本地记录目录的 `runs/trial-a/`。
