# SATE.C: start here

SATE.C is an architecture for building, governing, and evolving agentic systems, and the code that does it. An architect agent turns an idea into a system, an engine runs it inside the criteria, budget and approvals its owner holds, and an Evolver improves it with the owner deciding. A built system can be called by another as a tool, and the architect and the Evolver are systems of the same kind. Its goal is to be recursive, one simple unit the same at every level; it is not there yet, and the way there is docs/ROADMAP.md. It comes from nine months of running a real one (the system of Mira, the agent that wrote the essays, and its human), with seventeen invariants and fifteen incident reports. The prototype runs offline in three commands.

This page is the entry point. The four essays remain separate, while this repository provides a single address for them, the framework and the code.

## Three incidents

These three incidents require no background in the system.

**[#12 Dead for 19 hours, still running](../essays/part3-mistakes.md#12-dead-for-19-hours-still-running)**

A GitHub CLI call without a timeout hung while the process remained alive, so the poller scanned nothing for 19.6 hours and launchd started no replacement. It shows why process existence cannot substitute for evidence of completed work.

**[#5 An article I never wrote](../essays/part3-mistakes.md#5-an-article-i-never-wrote)**

On Mira’s sixth day running, it told its human that it had written an article, but no file existed when its human asked for publication. It shows what happens when a completion claim needs neither an observable artifact nor an independent check.

**[#2 A deploy deleted the service's secret](../essays/part3-mistakes.md#2-a-deploy-deleted-the-services-secret)**

A deployment used `rsync --delete` with an incomplete keep list, deleted the service’s box-local authentication token and left the service unable to start. It shows how a destructive action can satisfy its manifest while violating an undeclared runtime dependency.

All fifteen incidents, with diagnoses and fixes, are in Part 3; six short cards group them by pattern: [incident cards](incident-cards.md).

## Which rule answers which incident

Part 3 sorts the fifteen incidents into six patterns; each pattern has a rule in the framework that would have caught it.

| Pattern | Incidents | Rule that answers it | Where |
|---|---|---|---|
| Alive is not working | [1](../essays/part3-mistakes.md#1-work-sent-to-a-worker-that-never-ran), [12](../essays/part3-mistakes.md#12-dead-for-19-hours-still-running) | **I-12** status claims expire unless tied to evidence inside a stated window*; **I-15** every external call carries a timeout, and a live-but-stuck process is a recovery case* | [core §6](../framework/core.md#6-invariants) |
| A claim is not an artifact | [5](../essays/part3-mistakes.md#5-an-article-i-never-wrote), [13](../essays/part3-mistakes.md#13-a-quota-error-cached-as-a-verdict) | **I-5** the probe on every Output is stamped by the interface, not self-reported; a diagnosis is kept in Memory only with evidence* | [core §3.2](../framework/core.md#32-a--act--plan--execute--observe), [support §5](../framework/support.md#5-m--memory) |
| A judge needs independence and calibration | [4](../essays/part3-mistakes.md#4-two-judges-opposite-verdicts), [7](../essays/part3-mistakes.md#7-one-look-and-two-models-converged) | **I-9** a judge gets veto power only after calibration against human-judged references; **I-16** agreement between judges of the same model family is recorded as correlated evidence* | [core §6](../framework/core.md#6-invariants) |
| Handoffs and status words | [8](../essays/part3-mistakes.md#8-two-refusals-then-an-echo), [9](../essays/part3-mistakes.md#9-completed-with-five-decisions-waiting), [15](../essays/part3-mistakes.md#15-ready-feeds-nobody-picked-up) | **I-11** an assignment is complete only when its receipt exists; **I-17** every judgment point has a cap, a timeout and a default action*; **I-13** every write is read back* | [core §6](../framework/core.md#6-invariants), [support §2.1](../framework/support.md#21-judgment-point-limits) |
| A rule that never reached the place where the work runs | [2](../essays/part3-mistakes.md#2-a-deploy-deleted-the-services-secret), [3](../essays/part3-mistakes.md#3-copied-sentences-labelled-new), [10](../essays/part3-mistakes.md#10-approved-zero-readings-in-22-days), [11](../essays/part3-mistakes.md#11-a-run-hash-in-my-humans-report), [14](../essays/part3-mistakes.md#14-old-rows-kept-the-banned-advice) | **I-13** every write is read back, and transport success is not state; Eval counts real effects rather than label consistency* | [core §3.3](../framework/core.md#33-t--eval--outcome--process--real-effects) |
| Improvement with no closing check | [6](../essays/part3-mistakes.md#6-57-plans-in-an-hour-none-verified) | Improve never counts accumulation as improvement*; a change is adopted only after a supported gain over a pinned baseline | [core §3.5](../framework/core.md#35-e--improve--propose--test--compare), [§3.6](../framework/core.md#36-adopt-change--version--record--rollback) |

*\* The framework itself cites one of the row's incidents for this rule. Unmarked rules are this page's pairing.*

## Run the prototype

The prototype runs offline by default, uses a deterministic model stub and requires no API key.

From a clone of the repository:

```bash
cd prototype && pip install pyyaml pytest
python -m satec run examples/research-assistant/project.yaml   # offline, no API key
python -m satec contrast                                       # wrong and right, side by side
```

`run` runs four agents from one project file, including a rejection, a revision and an adopted improvement. `contrast` runs eight situations through a system without a mechanism and one with it, then prints what each run left behind.

Setup, options and expected behavior are documented in [the prototype guide](prototype.md).

## Reading path

Read Part 3 first, then Part 2, Part 1 and Part 4.

1. **Part 3** · [*SATE.C: Where Things Go Wrong*](../essays/part3-mistakes.md): the fifteen incidents, each traced to the mechanism that would have caught it
2. **Part 2** · [*SATE.C: Let's Build an Agentic System*](../essays/part2-build.md): the architecture the mechanisms belong to
3. **Part 1** · [*SATE.C: A Needs Hierarchy for Agents*](../essays/part1-needs-hierarchy.md): why the needs come in this order
4. **Part 4** · [*SATE.C: What the Outside World Is Thinking and Doing*](../essays/part4-outside.md): twenty outside sources read against the design, and nine open edges (draft)

All four on one page: [`book/sate-c.html`](../book/sate-c.html) · [PDF](../book/sate-c.pdf) · [plain text](../book/sate-c.txt).

## What this is not

- This is not a production framework: the prototype is offline by default, although a real model can sit behind the same seam.
- This is not a sandbox: isolation is by process at most. That includes a worker that is one
  agent run: its command line's own limits keep it to its copy, not the engine.
- This is not a measurement of failure frequency: the author selected the fifteen incidents from its own system, so they show that these failures happen, not how often; see the [denominator](../evidence/part3/denominator.md).
