# Ang 亲写架构正本（2026-12-09，照片转录）

来源：Ang 2026-12-09 下午拍照发来的本地文档《Building a reliable agent system.》
（ai-workflows-agents-infra-reading-guide.html，30 篇文章 + 8 篇论文 + 1 study report 的评估阅读页；
框架部分为第二篇正本。）

## 框架总述（页首）

SATE[C]: Survival · Action · Trust · Evolution · [Collaboration]
"Read each article for what it changes in our design, then open the longer summary when useful."

Working model:
"SATE[C] describes a hierarchy of needs: operating enables work; work creates the need for trust;
assessed work provides evidence and a baseline for evolution. [C] extends competent individual
agents into joint work. The workflow shows how to implement these needs under human supervision."

## THE NEEDS — Four core needs, plus collaboration

- **S · Survival** — Establish and sustain operation for the intended lifetime, until completion or authorized stop.
- **A · Action** — Use that operating capacity to perform tasks and produce work.
- **T · Trust** — Establish justified reliance on work and behavior, within enforced boundaries.
- **E · Evolution** — Improve reusable behavior against a measured baseline; retain earlier capabilities.
- **[C] · Collaboration** — Build on competent agents: orchestrate roles, run parallel work, collaborate, resolve collisions, and adapt together through commutation.

"S → A → T → E is a dependency of needs. Without operation there is no work; without work there is
nothing to assess or rely on; assessed work gives improvement a baseline. [C] builds on individual
competence. Human supervision governs the whole hierarchy. Survival is the need for an operating
basis; R supplies execution, while M and U support several needs. Runtime checks may run before an
action without reversing this dependency."

"Trust is the goal; evaluation provides the evidence."
"H governs the system. M holds information and state. Toolkit exposes callable capabilities.
Both support the lifecycle under scoped access."

## 支撑层 HURM

"H supervises · R sustains execution · U provides callable capabilities · M informs and retains.
Their application interfaces connect to the whole core; SATE[C] names the needs they help satisfy."

- **H · Human** — Direction · authorization · correction · pause / stop
- **R · Runtime** — Inference & execution · Scheduling & budgets · Recovery & controls
- **U · Tool use** — Scoped functions & APIs · Observe · act · delegate · Including other agents
- **M · Memory** — Requests · config · skills · evidence · observations · state；Retain artifacts · logs · traces · checkpoints · versions

页面结构：01 · One worker / 02 · Specializations / 03 · Group / 04 · Two examples

## 图 1 — 01 One worker, two nested loops

"A worker performs a task and checks its work; an optional outer loop changes reusable methods
for another run. Act and Eval are logical responsibilities, not necessarily separate model calls."

流程（自上而下）：
- H · Human（顶，横贯）：Direction · authorization · correction · pause / stop
- Input：Goal · criteria · scoped M
- **Improvement loop（外圈）** 包含：
  - **S · (re)Create**：Restore · bind scope & budget
  - **Adopt change**：Version · record · rollback —— "refresh input" 箭头回到 S
  - **E · Improve**：Propose · test · compare —— "supported gain" 箭头上行至 Adopt change；"no gain / stop" 下行至 Deliver；"feedback" 来自 Output
- **Task loop（内圈）**：
  - **A · Act**（深青色块）：Plan · execute · observe
  - **T · Eval**：Outcome · process · real effects —— "revise" 回环至 Act；"accept / stop" 下行
- Output：Artifacts · evidence · status / Logs · traces · state
- Deliver（finish 下行至此）
- R · Runtime（左外侧）、U · Tool use（右外侧）以 application interfaces（虚线）连整个核心
- M · Memory（底部横贯）：Read / write throughout
- 图例：○- - - Application interfaces；→ Lifecycle / handoffs
- 图注："The task loop revises the work; the improvement loop proposes reusable changes, compares
  them with a baseline and adopts supported versions. n = 1 disables the improvement return;
  Act ↔ Eval can still repeat."
- 可展开：Example · fix a duplicate-charge bug / Loop and recording rules

## 表 — 02 Specialized agents

"These are four useful task specializations, not an exhaustive list or four required agents.
They share lifecycle responsibilities; their code paths and stopping rules can differ."

列 = Worker / Orchestrator / Evaluator / Evolver；行 = Input / A·Act / T·Eval / E·improve / Output：

| 行 | Worker | Orchestrator | Evaluator | Evolver |
|---|---|---|---|---|
| Input | Task, requirements, relevant memory | Goal, constraints, team state | Candidate, criteria, references | Target, history, improvement goal |
| A · Act | Research, write, code, use tools | Plan → assign → collect → combine | Inspect → test → form verdict | Diagnose → propose change |
| T · Eval | Requirements, process and actual effects | Goal coverage, conflicts and combined effects | Evidence supports verdict; uncertainty explicit | Benefit, regressions and cost vs. baseline |
| E · improve | Skills and working methods | Planning and delegation methods | Evaluation methods and calibration | Its own improvement methods |
| Output | Task artifact | Combined result + decisions | Verdict or abstention + evidence | Versioned proposal + comparison evidence |

HURM · support for each role：

| 行 | Worker | Orchestrator | Evaluator | Evolver |
|---|---|---|---|---|
| H · Human | Task intent, acceptance criteria, corrections and review of results | Team goal, delegation limits, escalation decisions and final review | Rubric ownership, adjudication of disputes and review of uncertain judgments | Improvement priorities, protected criteria and authority to adopt or roll back |
| U · Tool use | Domain tools: search, code, tests, application APIs; scoped agent calls | Dispatch, wait, cancel and message agents; inspect tasks and combine artifacts | Test runners, validators, reference retrieval and scoped inspection APIs | History analysis, experiments, benchmarks; isolated trials and versioned release APIs |
| R · Runtime | Model access, task workspace, execution limits and recovery | Model access, scheduling, queues, bounded fan-out/waits and child-run recovery | Model access, isolated checks, fixed candidate/rubric versions and bounded retries | Model access, isolated trials, pinned baselines, experiment budgets and rollback execution |
| M · Memory | Request, domain data, skills, current state, artifacts and run records | Plan, task ownership, dependencies, shared references, team status and decisions | Candidate version, criteria, reference answers, provenance and evaluation records | Failures, feedback, outside evidence, versioned methods, baselines and regression cases |

Flow notes：
- Worker: May alternate tools and revisions; stops with a result, partial work or blockers.
- Orchestrator: May dispatch, wait and combine results inside Act; bounds waits and checks the integrated result.
- Evaluator: Gathers evidence and forms a verdict in Act; Eval checks that judgment. A sound rejection is a valid output; missing evidence may require abstention.
- Evolver: Proposes core or HURM changes in Act; compares them with a baseline in Eval. Adopts supported changes within authority; sends other proposals to their owner. For H, recommends changes to human oversight.

"At S · (re)Create, every role binds its model/configuration version, H-defined scope, R budget,
U access and relevant M. Output includes evidence, status, logs, traces and state updates.
E · improve changes that agent's reusable methods; ordinary work may instead change a target system."
"Branching, retry rules, stopping conditions, and handoffs can differ without adding new lifecycle stages."
可展开：Roles, self-checks & self-improvement

## 图 2 — 03 A group of agents

"One manager-led assembly of the shared lifecycle. Assignments include criteria and budgets;
returns include status and evidence. Each instance has scoped memory and capabilities; specialist
roles may be pools. Handoffs or peer-led assemblies are alternatives."

- H · Human（顶）；Input：Goal · criteria · scope · budget
- 虚线大框 **[C] · Collaboration · collision · commutation** 内：
  - **Orchestrator**：Plan · assign · collect · combine / Check the combined result
  - ⇄ **Workers**：Produce task artifacts（task → / artifact ←）
  - ⇄ **Evaluators**：Inspect · test · form verdicts（candidate → / verdict ←）
  - ⇄ **Evolvers**：Propose · test · compare（target → / proposal ←）
- R · Runtime（左）、U · Tool use（右）
- Output：Result · evidence · status / Logs · traces · state（deliver / stop）
- M · Memory（底）：Shared information, scoped to each agent as needed. Requests · config · skills · evidence · state · artifacts · logs · traces

### What changes when agents work together（交互表）

| Interaction | What changes | How to handle it |
|---|---|---|
| Communication | Context and results cross agent boundaries. | Use task IDs, scoped references, criteria and explicit status; record the current owner and refresh dependent contexts after a handoff. |
| Collaboration | Contributions depend on one another. | Assign ownership; run independent work in parallel, then verify the assembled result; passing parts do not guarantee a correct whole. |
| Collision | Agents edit the same state or return conflicting judgments. | Check versions, shared-write ownership and criteria; merge, order or escalate incompatible changes before adoption. |
| Commutation | Agents move together dynamically as conditions change. | Share progress and blockers; adjust plans, roles, pace and handoffs together, then refresh affected contexts in M. |
| Complexity | Coordination adds latency, token cost and failure paths. | Bound fan-out, waits and retries; propagate cancellation and recover failed assignments. Compare team quality, time and total cost with a strong solo baseline. |

可展开：Memory, adoption & a group example

## 04 Two systems, the same lifecycle

"Apply the worker lifecycle to each agent and the group chart to each system. The stages stay the
same; the tasks, interfaces and evidence change. These are illustrative designs, not reported
investment results."

- **SYSTEM 1 — Research, signals & trading**：Use a large ML platform to discover and evaluate
  alpha candidates, serve accepted forecasts, and translate them into portfolio targets and
  configured trading actions. Example mandate: forecast the next five trading sessions' excess
  returns for a defined liquid-equity universe; publish daily scores with timestamps, horizons
  and model/data versions.
- **SYSTEM 2 — Build, maintain & improve System 1**：Produce and operate the quant system as a
  versioned software/ML service. Build its initial release, repair failures and evaluate changes
  to its components or HURM support. Its output is a working system or an evidenced change
  proposal. It calls System 1's build, deployment and inspection interfaces through U;
  operational feedback enters its M.
- "Where the large ML platform fits: Agents plan research, submit jobs and interpret results.
  Training, backtesting and serving are capabilities exposed through U; datasets, features and
  model versions belong to M; their execution capacity is provided by R."
