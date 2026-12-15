# Mira: architecture of a multi-agent production system

> **An application example of [SATE.C](../../README.md).** Mira is a multi-agent production system; this directory holds its design documents and infrastructure modules, as a worked example of the framework applied to a real system. It was previously published as a separate repository, `mira-architecture` (now archived), at commit `5fe14fc`; the content here is that extract. The same system written as a SATE.C project file is in [`samples/projects/mira/`](../../samples/projects/mira/).

Mira is a personal multi-agent system that produces research notes, technical and creative writing, publishing, podcasts and short technical videos. It is built and operated by one person; most of the code is written by coding agents working from GitHub issues, so most of the engineering effort goes into the environment around them: how work is dispatched, how output is judged, how changes reach production, and how the system stays alive.

This directory is a curated extract. It contains the design documents and the infrastructure modules, copied from the private production repositories and scrubbed. Content pipelines, prompts, judge rubrics and datasets are not included.

## System at a glance

```mermaid
flowchart LR
    owner([Owner]) -->|issues, approvals| gh[(GitHub<br/>source + task bus)]
    gh --> orch[Orchestrator agent<br/>assigns and accepts]
    orch --> gh
    gh --> disp[Dispatcher<br/>up to 12 parallel workers]
    disp --> workers[Headless coding agents]
    workers -->|PRs| gh
    gh -->|review by a<br/>different model| gh

    subgraph AWS
        wb[Workbench VM<br/>no production credentials]
        prod[Production host<br/>signed releases only]
    end
    workers -->|SSM session| wb
    gh -->|reviewed source| builder[Trusted builder<br/>CodeBuild + KMS]
    builder -->|signed release| prod
    prod --> out[Articles, podcasts,<br/>reports]

    subgraph On-premises
        mac[Mac + NAS<br/>private data]
    end
    workers -.->|local access only| mac

    evals{{Eval harnesses}} -.->|gate| workers
    evals -.->|gate| prod
```

## Design principles

1. **Evaluation defines quality.** Every pipeline has an evaluation harness. All harnesses emit the same verdict shape: a pass, fail or partial verdict per criterion, the evidence for it, and a directive the producing agent can execute. There are no aggregate scores, so an average can never hide a regression.
2. **Production evidence, or it is not done.** A task is complete when the production run, its artifact and its delivery receipt exist. A passing test, a local sample or a submitted command does not count.
3. **Agents never hold production credentials.** Agents work on GitHub and on a workbench VM. The production host accepts only releases whose build was signed by a builder the agents cannot reach, delivered through a fixed command.
4. **Plain, inspectable substrates.** GitHub issues are the task bus, files were the first mobile transport, receipts are append-only. Humans and agents read the same state.
5. **Every external call has a timeout, and liveness is observable.** A hung call should cost minutes, never a day.

## What is in this directory

| Path | Contents | Status in production |
|---|---|---|
| [`evals/`](evals/) | Verdict schema, loop rule, spec runner with content-addressed receipts, contract checker, paired-acceptance rule for self-improvement proposals | Contract CI and the daily deterministic gates run; paired acceptance is merged and has been calibrated on simulated data only |
| [`release/`](release/) | Signed-release verifier and installer for the production host, with the fixed SSM document and the CodeBuild signer template | Installed; first used in October 2026 for one workload, including an activate-and-rollback drill |
| [`dispatch/`](dispatch/) | GitHub-issue dispatcher that runs headless coding-agent workers in parallel, plus its liveness probe | Live |
| [`runtime/`](runtime/) | Survival kernel: a stdlib-only supervisor for the on-premises runtime | Ran the on-premises runtime from June to October 2026; retired with it when production moved to AWS |
| [`bridge/`](bridge/) | File-based phone-to-agent protocol over iCloud Drive | First mobile transport; superseded |
| [`docs/`](docs/) | Design documents | |

Each code directory has its own README and tests. From this directory:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

## Design documents

- [Evaluation-first design](docs/evals.md): the verdict contract, the loop rule, judge calibration, report tiers, paired acceptance.
- [Coordination](docs/coordination.md): GitHub as the task bus, the dispatch protocol, the dispatcher, cross-model review, the acceptance checklist.
- [Deployment](docs/deployment.md): three layers, two AWS planes, the signed-release chain, the on-premises tier, alternatives considered.
- [Mobile access](docs/mobile-access.md): from a file bus to an authenticated bridge.
- [Runtime survival](docs/runtime.md): the supervisor and the failure modes it is built against.

## Implemented and designed

| Component | State |
|---|---|
| GitHub issue dispatch, parallel workers, cross-model review | Implemented, in daily use |
| Verdict contract, loop rule for one verdict, contract CI, spec runner, receipts | Implemented |
| Deterministic publishing gates | Implemented, run daily |
| LLM judges calibrated against human labels | Rule enforced in the runner (an uncalibrated judge cannot gate); calibration is in progress per harness |
| Paired acceptance for self-improvement proposals | Implemented, calibrated on simulated data |
| Production host: no inbound ports, hardened container units, mutation workflows disabled | Implemented |
| Signed-release chain | Implemented for one workload; second workload pending |
| Workbench VM for agents | Implemented |
| Cloudflare Access and Tunnel facade for web consoles | Designed, configuration written, not deployed |

## Read as a SATE.C system

SATE.C describes a system by five layers and four supports. The layers are the needs an agent system has to meet, in order: **S**urvival, **A**ction, **T**rust, **E**volution, and **C** for what happens between agents. The supports are **HURM**: Human, toolUse, Runtime, Memory. The framework text is in [`framework/`](../../framework/); the lifecycle it runs is Create, Act, Eval, Improve, Adopt change.

Where each layer lands in this system:

| Layer | In this directory |
|---|---|
| Survival | A timeout on every external call and the liveness probe ([`dispatch/`](dispatch/)); the supervisor for the on-premises runtime ([`runtime/`](runtime/), [docs/runtime.md](docs/runtime.md)) |
| Action | Headless coding-agent workers started by the dispatcher, one issue each, up to a bounded number in parallel |
| Trust | Eval harnesses and the verdict contract ([`evals/`](evals/)); review by a different model; the signed-release chain ([`release/`](release/)) |
| Evolution | Paired acceptance for self-improvement proposals ([`evals/acceptance/`](evals/acceptance/)); the owner's merge for reusable skills |
| C (between agents) | GitHub issues as the task bus: route label, state labels, the claim marker ([docs/coordination.md](docs/coordination.md)) |

Where each support lands (HURM):

| Support | In this directory |
|---|---|
| Human | The owner writes the issues, approves the criteria and merges changes to skills; the release approval is a human step in the chain ([docs/deployment.md](docs/deployment.md)) |
| toolUse | The tools each worker's command line allows; the fixed delivery command that is the only way a release reaches the production host |
| Runtime | The dispatcher, its launcher and the supervisor; units under [`release/units/`](release/units/) |
| Memory | The issue thread, the repositories, and append-only receipts: humans and agents read the same state |

Correspondence with the framework text:

| In this directory | In the framework |
|---|---|
| GitHub issues as the task bus: route label, state labels, the claim marker | Contact between agents: an assignment counts as sent only when the receiver confirms it, and each task has one owner |
| Orchestrator agent, dispatcher and headless workers | An Orchestrator and a pool of Workers, with bounded fan-out and bounded waits |
| Model and effort per issue, and the execution receipt | Create binds the model; the Output states the model that actually ran |
| A timeout on every external call, and the liveness probe | Runtime recovery for both failures: a dead process and one that is alive and stuck |
| Review by a different model | An Evaluator separated from the producer; collision between model families |
| Harnesses, the verdict contract, the loop rule ([evals](docs/evals.md)) | Eval against criteria fixed before the work, with a verdict per criterion |
| Calibration before a judge may gate | An Evaluator's veto only after calibration; today the runner refuses every judge in gate mode |
| Paired acceptance for self-improvement proposals | Improve: a candidate is compared with a pinned baseline before it can be adopted |
| Cross-model review and the owner's merge for skills | Adopt change: a human authorizes a reusable change |
| Signed-release chain ([deployment](docs/deployment.md)) | A tool that changes production, with read-back and a receipt; the build key no agent can reach is part of the fence |
| Stakes levels and the acceptance checklist | The permission package, and the points where the human still decides |

What the reading leaves open, each a field in the project file:

- No cost is recorded per run; runs per issue are capped by count (per wake-up and per 24 hours), not by cost.
- The loop rule is computed for one verdict; no loop driver in this extract builds the must-fix and no-regression sets from the previous round.
- An adopted prompt or skill change has no rollback path in this extract.
- An interrupted task has no restore point for its working state; the dispatcher starts the issue again from the thread.
- The release approval is no longer independent of the agent side (the known trade-off in [deployment](docs/deployment.md)).
- The component that writes self-improvement proposals is not in this extract; the rule that accepts or rejects one is.

The research platform these agents build and operate is the other example, [Tetra](../tetra/); in the framework's terms it is a child system that this one calls as a tool.

## Not included

Content pipelines and prompts, judge rubrics, evaluation datasets (they contain private writing and photographs), the orchestrator agent (it runs on a separate VM), and the history of the private repositories.
