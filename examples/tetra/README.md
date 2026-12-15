# Tetra: architecture of a point-in-time investment research platform

> **An application example of [SATE.C](../../README.md).** Tetra is a point-in-time research platform; this directory holds its design documents and the modules that implement its research discipline, as a worked example of the framework applied to a real system. It was previously published as a separate repository, `tetra-architecture` (now archived), at commit `3e1929b`; the content here is that extract. The same system written as a SATE.C project file is in [`samples/projects/tetra/`](../../samples/projects/tetra/).

Tetra is a personal research platform for public markets. It collects market, macro, news, prediction-market and alternative data, runs analysis, evaluates strategies, and serves the results through a web console, a phone app and daily reports. It is built and operated by one person, mostly through coding agents.

The engineering that matters is the research discipline built into the data layer and the run path:

- a backtest can only see what was knowable at the time;
- history cannot be rewritten without detection;
- every test is fixed before its data is seen;
- every model output is scored against what actually happened.

This directory is a curated extract: the design documents and the modules that implement those properties, with their tests. Portfolio-specific code, data and prompts stay private.

## System at a glance

```mermaid
flowchart LR
    src[Market, macro, news,<br/>prediction markets,<br/>alternative data] --> ingest[Ingest]
    ingest --> main[(Analytics tables)]
    main --> analysis[Factor and signal analysis]
    analysis --> llm[LLM debate<br/>role-split data]
    llm --> ledger[(Signal ledger<br/>hash-chained)]
    ledger --> score[Offline scoring<br/>vs realized returns]
    analysis --> report[Reports, web console,<br/>phone app]

    src --> fwd[Forward capture]
    fwd --> pit[(Point-in-time store<br/>append-only, bitemporal)]
    pit --> chain[Run hash chain] --> anchor[(Git anchor<br/>outside the database)]
    pit --> studies[Studies and backtests]
    prereg{{Pre-registration gate}} -.-> studies
    prereg -.-> score

    studies --> lab[Strategy lab:<br/>backtest, stress, scenarios]
    lab --> paper[Paper books<br/>drift-guarded]
```

## Design principles

1. **No lookahead by construction.** Every record carries the time it became true in the market and the time the system received and processed it. One visibility predicate serves historical replay and the live run, so they cannot disagree.
2. **Append-only, tamper-evident history.** Database triggers reject updates and deletes. Each capture run commits to the rows it wrote through a hash chain, and the chain head is anchored in a git repository outside the database. A verifier recomputes everything offline from the tables alone.
3. **Fix the test before seeing the data.** Analysis code refuses to produce results unless its protocol is registered, hash-frozen and merged to the main branch. Every attempt is counted.
4. **Paper before claims.** A strategy is reported only after backtests, stress tests, scenarios and a paper-trading observation period. Paper books refuse to advance when the code that runs them no longer matches the code they were opened with.
5. **Score every model call.** Every directional call the LLM layer makes is written to a hash-chained ledger and later scored against realized returns under a pre-registered protocol.
6. **Stages degrade; they do not cascade.** A failed stage is recorded and the next stage still runs. Every run leaves a receipt.
7. **Deploy by export.** Servers receive a filtered, privacy-scanned archive of one commit. No git history, no deploy keys.

## What is in this directory

| Path | Contents | Status in production |
|---|---|---|
| [`pit/`](pit/) | Point-in-time store, visibility predicate, replay modes, SQL schema with append-only triggers | Live for the research database |
| [`forward/`](forward/) | Forward-capture hash chain, git anchor, row digest v2, offline verifier, deployment package | Code and package complete; the daily capture timer is awaiting installation |
| [`prereg/`](prereg/) | Pre-registration registry and freeze checks | Enforced by every study and scoring entry point |
| [`strategy_lab/`](strategy_lab/) | Paper-book ledger, drift-guarded daily driver, long-only backtest engine | Paper books advance daily on the on-premises scheduler |
| [`signal_eval/`](signal_eval/) | Signal ledger, attempt log, outcome scoring | Records every debate run; scoring runs on demand |
| [`pipeline/`](pipeline/) | Five-stage daily run with per-stage receipts | Implemented and tested; the scheduled job still runs the earlier four-step chain |
| [`llm/`](llm/) | Provider clients with tier routing; debate role assignment and round structure | Part of the daily analysis stage, switchable per host; data access replaced here by an interface |
| [`deploy/`](deploy/) | Git-less export with privacy scan, hardened systemd units, bootstrap and self-check | Live on the cloud workbench |
| [`security/`](security/) | API-key redaction for HTTP logs; Cloudflare Access JWT verification | Redaction live; Access verification ready, facade not deployed |
| [`rust/`](rust/) | Domain core (policy and risk engines, state machine) in Rust | Standalone; not yet wired into the Python path |

From this directory:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest
```

## Design documents

- [Point-in-time data](docs/point-in-time.md): time classes, replay modes, append-only storage, forward capture, the hash chain and its verifier.
- [Research discipline](docs/research-discipline.md): pre-registration, the strategy lifecycle, paper books, signal scoring.
- [Daily pipeline and deployment](docs/pipeline.md): the stage runner, receipts, the workbench deployment.
- [LLM analysis layer](docs/llm-layer.md): the role-split debate, provider routing, how its output is held to account.

## Implemented and designed

| Component | State |
|---|---|
| Daily ingest, factors, analysis and report on the cloud workbench | Scheduled, running |
| Five-stage platform day (ingest, snapshots, strategy evaluation, signals, paper) | Implemented and tested; replacing the four-step chain in the scheduler is the next step |
| Point-in-time store and replay tests | Implemented for the research database |
| Forward capture with hash chain and git anchor | Implemented; daily timer packaged, not yet installed |
| Pre-registration gate | Implemented, enforced |
| Paper books with drift guard | Running daily |
| 20-trading-day observation period before a strategy is reported | Counted from the verified paper ledger and written to every daily run line; `paper_daily.py --check-observation` exits non-zero until it is complete. This extract has no reporting step that calls the check |
| Signal ledger and outcome scoring | Implemented; scoring protocol in draft |
| Web console behind Cloudflare Access | Application-side verification implemented; facade not deployed |
| Rust domain core | Implemented as a standalone crate with tests; not wired in |

## Read as a SATE.C system

SATE.C describes a system by five layers and four supports. The layers are the needs an agent system has to meet, in order: **S**urvival, **A**ction, **T**rust, **E**volution, and **C** for what happens between agents. The supports are **HURM**: Human, toolUse, Runtime, Memory. The framework text is in [`framework/`](../../framework/).

Tetra is the simplest shape the framework has: four agents (three analysts and a synthesizer), each bound to a persona and one slice of the data, one model call per round, no tools. Most of the engineering sits around the agents, in the data layer and the run path.

| Layer | In this directory |
|---|---|
| Survival | Stages degrade and do not cascade; a time limit per stage, a deadline on a debate run, a timeout on every model request; a receipt per run ([`pipeline/`](pipeline/), [docs/pipeline.md](docs/pipeline.md)) |
| Action | The three analysts and the synthesizer ([`llm/debate.py`](llm/debate.py)); paper books and the strategy lab |
| Trust | Signal ledger and outcome scoring ([`signal_eval/`](signal_eval/)); the pre-registration gate ([`prereg/`](prereg/)); hash chains and the git anchor ([`forward/`](forward/)) |
| Evolution | Wired and switched off: scored history can be turned into a text per analyst role, and no caller passes it yet (see below) |
| C (between agents) | Split data and a different provider per role where enough are present, so that errors do not line up |

| Support | In this directory |
|---|---|
| Human | The owner registers protocols and decides what is reported; the observation-period check is a command the owner runs |
| toolUse | None for the analysts: data access is an interface the extract replaces |
| Runtime | Timers and hardened systemd units ([`deploy/`](deploy/), [`forward/deploy/`](forward/deploy/)); export of one commit, privacy-scanned |
| Memory | The point-in-time store, append-only with database triggers ([`pit/`](pit/)); the hash-chained signal ledger; one visibility predicate for replay and live runs |

Correspondence with the framework text:

| In this directory | In the framework |
|---|---|
| Three analysts and a synthesizer ([`llm/debate.py`](llm/debate.py)) | Four agents in the simplest shape: each is bound to a persona and one slice of the data, makes one model call per round and is given no tools. The analysts are Workers; the synthesizer does the collecting and combining half of an Orchestrator, while the plan and the assignment are fixed in code |
| Split data, and a different provider per role where enough are present | Collision: agents set against each other so that their errors do not line up |
| Signal ledger and outcome scoring ([`signal_eval/`](signal_eval/)) | Eval of real effects, separated from the agents that produced the calls |
| Pre-registration gate ([`prereg/`](prereg/)) | The fence: the definition of better is fixed before results exist, and no producer can change it |
| Point-in-time store, hash chains, git anchor | Memory with one read rule, and status claims tied to evidence that can be recomputed |
| The stage runner's `measure`, the paper driver's checks, the anchor's re-check, the signal recorder's read-back of both ledgers | Read-back after a write |
| Timers; a timeout on every model request, a deadline on a debate run, a time limit per pipeline stage inside the unit's limit | Runtime: scheduling and recovery |
| A receipt per run | The evidence half of an Output |

What a debate run records about itself: `status` (`success`, `degraded` or `failed`) with the list of failed calls; which client, vendor and model played each role and wrote the synthesis; which roles shared a client, vendor or model; how many of the synthesis's conflicts carry a ruling; whether the ledger write was confirmed. A copy without free text (error classes and counts) goes into the attempt-log entry of the run, which the run's signals point to through `run_id`.

What the reading leaves open:

- The Improve step is wired and switched off. `signal_eval.score.track_record_blocks` turns a scoring report into one text per analyst role and `run_debate(track_record=...)` puts it into the round-1 slot; no caller passes it, so scored history does not come back to the analysts.
- A run in which roles share a client, vendor or model is flagged in `independence`. Nothing acts on the flag: role assignment and the synthesis order are the same as without it.
- The synthesis is asked which side it takes on each conflict, and conflicts without a ruling are counted. A run with unruled conflicts is not held back.
- The observation-period check is a command. Nothing in this extract runs it before a result is reported.
- The scoring protocol is a draft, so every scoring report is exploratory.

The coding agents that build and operate the platform, and the dispatch, review and release rules they work under, are the other example, [Mira](../mira/).

## Not included

Portfolio and account code, tax logic, private data, prompts, the agent integration, the phone app, and the history of the private repository.
